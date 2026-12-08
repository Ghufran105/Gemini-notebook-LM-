import io
import json
from unittest.mock import patch, MagicMock

import pytest

import offline, retrieval, studio
from llm import LLM, LLMError, parse_json
from sources import Source, from_text, from_upload, youtube_id, html_to_text, _check_public_url

TEXT = (
    "The Mughal Empire was founded in 1526 by Babur after the Battle of Panipat. "
    "Akbar expanded the empire significantly during his reign from 1556 to 1605. "
    "Akbar introduced administrative reforms and promoted religious tolerance across the empire. "
    "Shah Jahan built the Taj Mahal in Agra between 1632 and 1653 as a mausoleum. "
    "Aurangzeb ruled until 1707 and expanded the empire to its largest territorial extent. "
    "After Aurangzeb the empire declined because of weak successors and regional rebellions. "
    "Trade, architecture and Persian culture flourished under the empire for centuries. "
    "The empire collected land revenue through the mansabdari system designed by Akbar. "
)


def srcs(n=1):
    return [from_text(f"Doc{i}", TEXT) for i in range(n)]


# ---------- ingestion ----------
def test_text_and_empty():
    assert from_text("", TEXT).title == "Pasted text"
    with pytest.raises(ValueError):
        from_text("x", "hi")


def test_txt_upload_and_unsupported():
    s = from_upload("a.txt", TEXT.encode())
    assert s.kind == "text" and "Babur" in s.text
    with pytest.raises(ValueError):
        from_upload("a.pptx", b"x")


def test_pdf_upload():
    from reportlab.pdfgen import canvas
    b = io.BytesIO()
    c = canvas.Canvas(b)
    y = 800
    for line in TEXT.split(". ")[:6]:
        c.drawString(40, y, line[:90]); y -= 20
    c.save()
    s = from_upload("x.pdf", b.getvalue())
    assert s.kind == "pdf" and "Akbar" in s.text


def test_docx_upload():
    from docx import Document
    d = Document(); d.add_paragraph(TEXT); b = io.BytesIO(); d.save(b)
    s = from_upload("x.docx", b.getvalue())
    assert s.kind == "docx" and "Taj Mahal" in s.text


def test_html_and_youtube_id():
    t, body = html_to_text("<html><title>T</title><body><script>x</script><p>Hello world paragraph.</p></body></html>")
    assert t == "T" and "Hello" in body and "x" not in body.split()
    assert youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert youtube_id("https://example.com") is None


def test_ssrf_blocked():
    for u in ("http://127.0.0.1/x", "http://localhost:8501", "ftp://a.com", "http://192.168.1.1"):
        with pytest.raises(ValueError):
            _check_public_url(u)


def test_source_roundtrip():
    s = from_text("a", TEXT)
    assert Source.from_dict(s.to_dict()) == s


# ---------- retrieval ----------
def test_bm25_finds_right_chunk():
    long = from_text("Big", ("Filler words about cooking pasta and tomatoes. " * 80) + TEXT)
    ix = retrieval.Index([(1, long)])
    hits = ix.search("Who built the Taj Mahal?", 3)
    assert "Taj" in hits[0]["text"]


def test_generic_query_spreads():
    ix = retrieval.Index([(1, srcs()[0]), (2, srcs()[0])])
    assert len(ix.search("summarize everything", 4)) >= 1


def test_chunk_overlap():
    ch = retrieval.chunk_text("w " * 500, 180, 30)
    assert len(ch) >= 3


# ---------- offline engine ----------
def test_offline_all_kinds():
    for kind in studio.STUDIO_KINDS:
        r = studio.generate(kind, LLM(""), srcs(), "", 16000)
        assert r["engine"] == "offline" and r["data"], kind
    assert "1526" in offline.timeline(TEXT)
    q = offline.quiz(TEXT, 5)
    assert q and all(x["options"][x["answer"]] and len(set(x["options"])) == 4 for x in q)
    assert offline.flashcards(TEXT, 5)
    mm = offline.mindmap(TEXT, "T")
    assert "digraph" in studio.tree_to_dot(mm) and studio.tree_to_md(mm).startswith("- T")


def test_offline_chat_has_citation():
    r = studio.chat_answer(LLM(""), srcs(2), "Who built the Taj Mahal?", [])
    assert r["engine"] == "offline" and "Taj" in r["text"] and "[" in r["text"]


def test_offline_no_match():
    r = studio.chat_answer(LLM(""), srcs(), "zzzqqq xylophone", [])
    assert r["text"]


def test_no_enabled_sources():
    s = srcs(); s[0].enabled = False
    assert studio.chat_answer(LLM(""), s, "hi", [])["engine"] == "none"
    with pytest.raises(ValueError):
        studio.generate("faq", LLM(""), s)


def test_urdu_text_works():
    ur = "پاکستان ایک خوبصورت ملک ہے۔ اس کا دارالحکومت اسلام آباد ہے۔ لاہور ایک بڑا شہر ہے جہاں تاریخی عمارتیں ہیں۔ " * 5
    s = [from_text("اردو", ur)]
    assert studio.chat_answer(LLM(""), s, "دارالحکومت", [])["hits"]


# ---------- Groq (mocked HTTP) ----------
def fake(content, status=200):
    m = MagicMock(); m.status_code = status; m.text = content
    m.json.return_value = {"choices": [{"message": {"content": content}}]}
    return m


def test_groq_chat_and_payload():
    with patch("llm.requests.post", return_value=fake("Answer [1]")) as p:
        r = studio.chat_answer(LLM("k", "m"), srcs(), "Who built the Taj Mahal?", [{"role": "user", "content": "x"}])
    assert r["engine"] == "groq" and r["text"] == "Answer [1]"
    body = p.call_args.kwargs["json"]
    assert body["model"] == "m" and "Taj" in body["messages"][0]["content"]
    assert p.call_args.kwargs["headers"]["Authorization"] == "Bearer k"


def test_groq_json_kinds():
    cases = {
        "flashcards": {"cards": [{"front": "a", "back": "b"}]},
        "quiz": {"questions": [{"question": "q?", "options": ["a", "b", "c", "d"], "answer": 2, "explanation": "e"}]},
        "mindmap": {"title": "T", "children": [{"title": "x", "children": []}]},
        "audio": {"turns": [{"speaker": "Host A", "text": "hi"}, {"speaker": "Host B", "text": "yo"}]},
    }
    for kind, payload in cases.items():
        with patch("llm.requests.post", return_value=fake("```json\n" + json.dumps(payload) + "\n```")):
            r = studio.generate(kind, LLM("k"), srcs())
        assert r["engine"] == "groq", kind
    assert r["data"][1]["speaker"] == "Host B"


def test_groq_markdown_kind():
    with patch("llm.requests.post", return_value=fake("# Brief")):
        assert studio.generate("briefing", LLM("k"), srcs())["data"] == "# Brief"


def test_groq_failures_fall_back():
    with patch("llm.requests.post", return_value=fake("bad", 401)):
        r = studio.chat_answer(LLM("k"), srcs(), "Taj Mahal", [])
        assert r["engine"] == "offline" and "401" in r["warning"]
        g = studio.generate("quiz", LLM("k"), srcs())
        assert g["engine"] == "offline" and "Groq failed" in g["warning"]
    with patch("llm.requests.post", return_value=fake("not json at all")):
        g = studio.generate("flashcards", LLM("k"), srcs())
        assert g["engine"] == "offline"
    with patch("llm.time.sleep"), patch("llm.requests.post", return_value=fake("x", 429)):
        with pytest.raises(LLMError):
            LLM("k").chat([{"role": "user", "content": "x"}])


def test_guide_both_modes():
    assert studio.guide(LLM(""), srcs())["topics"]
    p = json.dumps({"summary": "S", "topics": ["a"], "questions": ["q"]})
    with patch("llm.requests.post", return_value=fake(p)):
        assert studio.guide(LLM("k"), srcs())["summary"] == "S"


def test_parse_json_variants():
    assert parse_json('Here: {"a": 1} thanks') == {"a": 1}
    with pytest.raises(LLMError):
        parse_json("nope")


def test_context_sampling_limit():
    big = [from_text("Big", "word " * 100000)]
    assert len(studio.build_context(big, 8000)) < 9500


def test_ingest_many_mixed():
    from sources import ingest_many
    ok, errs = ingest_many([("a.txt", TEXT.encode()), ("b.pptx", b"x"), ("c.txt", b"hi"), ("d.md", TEXT.encode())])
    assert [x.title for x in ok] == ["a.txt", "d.md"] and len(errs) == 2


def _pdf(pages_fn, n):
    from reportlab.pdfgen import canvas
    b = io.BytesIO(); c = canvas.Canvas(b)
    for i in range(n):
        pages_fn(c, i); c.showPage()
    c.save(); return b.getvalue()


def test_pdf_watermark_removed_body_kept():
    def page(c, i):
        c.drawString(40, 20, "www.besturdubooks.net " * 4)
        c.drawString(40, 700, f"Chapter {i}: Akbar expanded the empire and introduced reforms across many provinces in year {1556+i}.")
        c.drawString(40, 680, "Trade and architecture flourished under strong rulers for several centuries afterwards.")
        c.drawString(40, 660, "The administration collected revenue using a carefully designed system of ranks and land grants.")
    s = from_upload("book.pdf", _pdf(page, 6))
    assert "besturdubooks" not in s.text and "Akbar" in s.text


def test_pdf_watermark_only_gives_clear_error():
    def page(c, i):
        c.drawString(40, 20, "www.besturdubooks.net " * 6)
        c.rect(50, 100, 400, 500)  # pretend scanned image
    with pytest.raises(ValueError, match="almost no readable text"):
        from_upload("scan.pdf", _pdf(page, 8))
