"""Source ingestion: files, web pages, YouTube transcripts, pasted text."""
import io
import ipaddress
import re
import socket
import uuid
from dataclasses import dataclass, asdict
from urllib.parse import urlparse

import requests

MAX_CHARS_PER_SOURCE = 400_000  # keeps memory and speed sane
UA = {"User-Agent": "Mozilla/5.0 (compatible; NotebookClone/1.0)"}


@dataclass
class Source:
    id: str
    title: str
    kind: str  # pdf | docx | text | web | youtube | note
    text: str
    origin: str = ""
    enabled: bool = True

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        return Source(
            id=d.get("id") or uuid.uuid4().hex[:8],
            title=d.get("title", "Untitled"),
            kind=d.get("kind", "text"),
            text=d.get("text", ""),
            origin=d.get("origin", ""),
            enabled=bool(d.get("enabled", True)),
        )


def _uid():
    return uuid.uuid4().hex[:8]


def clean(text: str) -> str:
    text = text.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_CHARS_PER_SOURCE]


def _need_text(text: str, what: str) -> str:
    text = clean(text)
    if len(text) < 20:
        raise ValueError(
            f"Could not find readable text in {what}. "
            "If it is a scanned PDF/image, OCR is not supported."
        )
    return text


_URL = re.compile(r"(?:https?://|www\.)[^\s]+", re.I)


def _strip_boilerplate(pages):
    """Remove watermarks, headers and footers that repeat across many pages."""
    from collections import Counter

    n = len(pages)
    if n < 3:
        return pages
    need = max(3, int(0.3 * n))
    line_pages = Counter()
    for pg in pages:
        for ln in {l.strip() for l in pg.splitlines() if l.strip()}:
            line_pages[ln] += 1
    bad_lines = {ln for ln, c in line_pages.items() if c >= need and len(ln) < 120}
    url_count = Counter(u.lower().rstrip(".,;)") for pg in pages for u in _URL.findall(pg))
    bad_urls = [u for u, c in url_count.items() if c >= need]
    out = []
    for pg in pages:
        t = "\n".join(l for l in pg.splitlines() if l.strip() not in bad_lines)
        for u in bad_urls:
            t = re.sub(re.escape(u), " ", t, flags=re.I)
        out.append(t)
    return out


def _check_pdf_quality(pages):
    n = len(pages)
    text = " ".join(pages)
    words = len(text.split())
    if n >= 3 and words < 15 * n:
        raise ValueError(
            f"This PDF has almost no readable text ({words} words in {n} pages after removing "
            "repeated watermarks). It is probably scanned pages (images). OCR is not supported yet."
        )
    nonspace = [c for c in text if not c.isspace()]
    if len(nonspace) > 200 and sum(c.isalpha() for c in nonspace) / len(nonspace) < 0.5:
        raise ValueError(
            "The text in this PDF looks garbled (often old Urdu/Arabic fonts that do not "
            "copy as real text). Try another copy of the book, or a DOCX/TXT version."
        )


def read_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise ValueError("This PDF is password-protected.")
    pages = []
    for p in reader.pages:
        try:
            pages.append(p.extract_text() or "")
        except Exception:
            pages.append("")
    pages = _strip_boilerplate(pages)
    _check_pdf_quality(pages)
    return "\n\n".join(pages)


def read_docx(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    return "\n\n".join(parts)


def _decode(data: bytes) -> str:
    for enc in ("utf-8", "utf-16", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", errors="ignore")


def html_to_text(html: str):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg"]):
        tag.decompose()
    title = (soup.title.string or "").strip() if soup.title and soup.title.string else ""
    root = soup.find("article") or soup.find("main") or soup.body or soup
    blocks = []
    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li", "blockquote", "pre"]):
        t = " ".join(el.get_text(" ", strip=True).split())
        if len(t) > 2:
            blocks.append(t)
    return title, "\n\n".join(blocks)


def from_upload(name: str, data: bytes) -> Source:
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    if ext == "pdf":
        text, kind = read_pdf(data), "pdf"
    elif ext == "docx":
        text, kind = read_docx(data), "docx"
    elif ext in ("html", "htm"):
        _, text = html_to_text(_decode(data))
        kind = "text"
    elif ext in ("doc", "ppt", "pptx", "xls", "xlsx", "png", "jpg", "jpeg", "zip"):
        raise ValueError(f".{ext} files are not supported. Use PDF, DOCX, TXT, MD or CSV.")
    else:
        text, kind = _decode(data), "text"
    return Source(_uid(), name, kind, _need_text(text, name), origin=name)


def from_text(title: str, text: str) -> Source:
    title = (title or "").strip() or "Pasted text"
    return Source(_uid(), title, "text", _need_text(text, "the pasted text"), origin="pasted")


def _check_public_url(url: str):
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise ValueError("Please enter a full URL starting with http:// or https://")
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except socket.gaierror:
        raise ValueError("Could not resolve that website address.")
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ValueError("Private/local addresses are not allowed.")


def from_url(url: str) -> Source:
    url = url.strip()
    if youtube_id(url):
        return from_youtube(url)
    _check_public_url(url)
    try:
        r = requests.get(url, headers=UA, timeout=20)
        r.raise_for_status()
    except requests.RequestException as e:
        raise ValueError(f"Could not fetch the page: {e}")
    ctype = r.headers.get("content-type", "").lower()
    if "pdf" in ctype or url.lower().endswith(".pdf"):
        text, title = read_pdf(r.content), url.rsplit("/", 1)[-1]
    else:
        r.encoding = r.encoding or "utf-8"
        title, text = html_to_text(r.text)
        title = title or urlparse(url).netloc
    return Source(_uid(), title[:90], "web", _need_text(text, "that page"), origin=url)


_YT = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/)|youtu\.be/)([\w-]{11})")


def youtube_id(url: str):
    m = _YT.search(url or "")
    return m.group(1) if m else None


def from_youtube(url: str) -> Source:
    vid = youtube_id(url)
    if not vid:
        raise ValueError("That does not look like a YouTube link.")
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        raise ValueError("youtube-transcript-api is not installed.")
    langs = ["en", "en-US", "en-GB", "ur", "hi", "ps"]
    try:
        try:  # new API (>=1.0)
            fetched = YouTubeTranscriptApi().fetch(vid, languages=langs)
            text = " ".join(s.text for s in fetched)
        except AttributeError:  # old API
            data = YouTubeTranscriptApi.get_transcript(vid, languages=langs)
            text = " ".join(s["text"] for s in data)
    except Exception as e:
        raise ValueError(
            "Could not get a transcript for this video (it may have no captions, or "
            f"YouTube is blocking this server). Details: {type(e).__name__}"
        )
    title = f"YouTube {vid}"
    try:
        o = requests.get(
            "https://www.youtube.com/oembed", params={"url": url, "format": "json"}, timeout=8
        ).json()
        title = o.get("title", title)
    except Exception:
        pass
    return Source(_uid(), title[:90], "youtube", _need_text(text, "the transcript"), origin=url)


def ingest_many(files):
    """files: [(name, bytes)] -> (list_of_sources, list_of_error_strings). Never raises."""
    ok, errs = [], []
    for name, data in files:
        try:
            ok.append(from_upload(name, data))
        except Exception as e:
            errs.append(f"{name}: {e}")
    return ok, errs
