"""No-API-key fallbacks: extractive NLP so every Studio feature still works offline."""
import random
import re
from collections import Counter

from retrieval import STOP, tokenize

_SPLIT = re.compile(r"(?<=[.!?\u06d4\u061f])\s+|\n{2,}|\n(?=[-\u2022*]\s)")
_WORD = re.compile(r"\w+", re.UNICODE)
_YEAR = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")


def sentences(text, min_words=5, max_words=60):
    seen, out = set(), []
    for s in _SPLIT.split(text):
        s = " ".join(s.split())
        n = len(s.split())
        if min_words <= n <= max_words and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)
    return out


def _words(text):
    return [w for w in _WORD.findall(text.lower()) if w not in STOP and len(w) >= 4 and not w.isdigit()]


def keywords(text, n=12):
    return [w for w, _ in Counter(_words(text)).most_common(n)]


def _scores(sents, text):
    f = Counter(_words(text))
    out = []
    for s in sents:
        ws = _words(s)
        out.append(sum(f[w] for w in ws) / (len(ws) ** 0.6) if ws else 0)
    return out


def top_sentences(text, n=6, min_words=6, max_words=45):
    sents = sentences(text, min_words, max_words)
    if not sents:
        return []
    sc = _scores(sents, text)
    best = sorted(range(len(sents)), key=lambda i: -sc[i])[:n]
    return [sents[i] for i in sorted(best)]


def answer(question, hits):
    """Extractive answer from retrieved passages, with [n] citations."""
    q = set(tokenize(question))
    cands = []
    for h in hits:
        for s in sentences(h["text"], 4, 70):
            ov = len(q & set(tokenize(s)))
            if ov:
                cands.append((ov, h["score"], s, h["num"]))
    if not cands:
        return "I couldn't find anything about that in the selected sources."
    cands.sort(key=lambda x: (-x[0], -x[1]))
    picked, seen = [], set()
    for _, _, s, num in cands:
        if s.lower() not in seen:
            seen.add(s.lower())
            picked.append((s, num))
        if len(picked) == 4:
            break
    lines = "\n".join(f"- {s} [{num}]" for s, num in picked)
    return f"Here is what your sources say (offline mode, extracted passages):\n\n{lines}"


def guide(text):
    return {
        "summary": " ".join(top_sentences(text, 3)) or text[:300],
        "topics": [k.title() for k in keywords(text, 6)],
        "questions": [f"What does the material say about {k}?" for k in keywords(text, 4)],
    }


def briefing(text, title="Notebook"):
    kws = keywords(text, 8)
    pts = top_sentences(text, 8)
    md = f"# Briefing: {title}\n\n## Executive Summary\n" + " ".join(top_sentences(text, 3)) + "\n\n"
    md += "## Key Themes\n" + "\n".join(f"- **{k.title()}**" for k in kws) + "\n\n"
    md += "## Key Points\n" + "\n".join(f"- {p}" for p in pts)
    return md


def study_guide(text):
    cards = flashcards(text, 8)
    md = "# Study Guide\n\n## Short-Answer Questions\n"
    md += "\n".join(f"{i+1}. Explain: **{c['front']}**" for i, c in enumerate(cards))
    md += "\n\n## Answer Key\n" + "\n".join(f"{i+1}. {c['back']}" for i, c in enumerate(cards))
    md += "\n\n## Glossary of Key Terms\n" + "\n".join(f"- **{c['front']}**: {c['back']}" for c in cards)
    return md


def faq(text, n=8):
    cards = flashcards(text, n)
    return "# FAQ\n\n" + "\n\n".join(
        f"**Q: What does the material say about {c['front']}?**\n\nA: {c['back']}" for c in cards
    )


def timeline(text):
    events = []
    for s in sentences(text, 4, 50):
        m = _YEAR.search(s)
        if m:
            events.append((int(m.group(1)), s))
    if not events:
        return "# Timeline\n\nNo dates or years were found in the selected sources."
    events.sort(key=lambda x: x[0])
    return "# Timeline\n\n" + "\n".join(f"- **{y}**: {s}" for y, s in events[:25])


def flashcards(text, n=10):
    sents = sentences(text, 6, 40)
    sc = dict(zip(sents, _scores(sents, text)))
    cards, used = [], set()
    for kw in keywords(text, n * 3):
        cand = [s for s in sents if re.search(rf"\b{re.escape(kw)}\b", s, re.I) and s not in used]
        if not cand:
            continue
        best = max(cand, key=lambda s: sc[s])
        used.add(best)
        cards.append({"front": kw.title(), "back": best})
        if len(cards) >= n:
            break
    return cards


def quiz(text, n=6, seed=7):
    kws = keywords(text, 40)
    kwset = set(kws)
    sents = sentences(text, 8, 35)
    if not sents:
        return []
    sc = dict(zip(sents, _scores(sents, text)))
    rnd = random.Random(seed)
    qs, used = [], set()
    for s in sorted(sents, key=lambda x: -sc[x]):
        cand = [w for w in _WORD.findall(s) if w.lower() in kwset and len(w) >= 4]
        if not cand:
            continue
        ans = max(cand, key=lambda w: len(w)).lower()
        if ans in used:
            continue
        pool = [k for k in kws if k != ans]
        if len(pool) < 3:
            continue
        opts = [ans] + rnd.sample(pool, 3)
        rnd.shuffle(opts)
        blank = re.sub(rf"\b{re.escape(ans)}\b", "_____", s, count=1, flags=re.I)
        qs.append({
            "question": f"Fill in the blank: {blank}",
            "options": opts,
            "answer": opts.index(ans),
            "explanation": f"Original sentence: {s}",
        })
        used.add(ans)
        if len(qs) >= n:
            break
    return qs


def mindmap(text, title="Notebook"):
    sents = sentences(text, 6, 40)
    kids, used = [], set()
    for kw in keywords(text, 6):
        subs = []
        for s in sents:
            if s not in used and re.search(rf"\b{re.escape(kw)}\b", s, re.I):
                used.add(s)
                subs.append({"title": (s[:70] + "...") if len(s) > 70 else s, "children": []})
            if len(subs) == 2:
                break
        kids.append({"title": kw.title(), "children": subs})
    return {"title": title, "children": kids}


def podcast(text, title="your sources", length=10):
    pts = top_sentences(text, length)
    turns = [{"speaker": "Host A", "text": f"Welcome to the deep dive. Today we're looking at {title}."},
             {"speaker": "Host B", "text": "Let's get into the main ideas."}]
    reacts = ["Right, and that matters because", "Here's another key point:", "Also worth noting:", "Building on that,"]
    for i, p in enumerate(pts):
        turns.append({"speaker": "Host A" if i % 2 == 0 else "Host B", "text": f"{reacts[i % 4]} {p}"})
    turns.append({"speaker": "Host B", "text": "That's the quick overview. Thanks for listening."})
    return {"turns": turns}
