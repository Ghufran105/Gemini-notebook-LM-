"""Pure-Python BM25 retrieval (no API key, no heavy dependencies)."""
import math
import re
from collections import Counter

STOP = set(
    """a about above after again all also am an and any are as at be because been before being below between
both but by can could did do does doing down during each few for from further had has have having he her here
hers him his how i if in into is it its just me more most my no nor not of off on once only or other our out
over own same she should so some such than that the their them then there these they this those through to too
under until up very was we were what when where which while who whom why will with would you your yours
also may might shall one two""".split()
)

_TOK = re.compile(r"\w+", re.UNICODE)


def stem(w: str) -> str:
    for suf in ("ingly", "edly", "ing", "ed", "es", "s", "ly"):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def tokenize(text: str):
    return [stem(w) for w in _TOK.findall(text.lower()) if w not in STOP and len(w) > 1]


def chunk_text(text: str, words: int = 180, overlap: int = 30):
    toks = text.split()
    if not toks:
        return []
    step = max(1, words - overlap)
    out = []
    for i in range(0, len(toks), step):
        out.append(" ".join(toks[i : i + words]))
        if i + words >= len(toks):
            break
    return out


class Index:
    """Build over [(number, Source)]; number is the citation number shown to the user."""

    def __init__(self, numbered_sources):
        self.docs = []
        for num, s in numbered_sources:
            for ch in chunk_text(s.text):
                self.docs.append({"num": num, "title": s.title, "text": ch, "tf": Counter(tokenize(ch))})
        self.N = len(self.docs)
        self.avgdl = (sum(sum(d["tf"].values()) for d in self.docs) / self.N) if self.N else 0
        self.df = Counter()
        for d in self.docs:
            for t in d["tf"]:
                self.df[t] += 1

    def search(self, query: str, k: int = 6):
        if not self.N:
            return []
        q = tokenize(query)
        k1, b = 1.5, 0.75
        scored = []
        for i, d in enumerate(self.docs):
            dl = sum(d["tf"].values()) or 1
            s = 0.0
            for t in q:
                f = d["tf"].get(t, 0)
                if not f:
                    continue
                idf = math.log(1 + (self.N - self.df[t] + 0.5) / (self.df[t] + 0.5))
                s += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * dl / self.avgdl))
            scored.append((s, i))
        scored.sort(reverse=True)
        top = [(s, i) for s, i in scored[:k] if s > 0]
        if not top:  # generic query ("summarize this"): spread evenly over the material
            step = max(1, self.N // k)
            top = [(0.0, i) for i in range(0, self.N, step)][:k]
        return [{**{x: self.docs[i][x] for x in ("num", "title", "text")}, "score": s} for s, i in top]
