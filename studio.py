"""Chat + Studio generators. Uses Groq when a key is set; otherwise (or on error) the offline engine."""
import re

import offline
from llm import LLM, LLMError, parse_json
from retrieval import Index

GROUND = (
    "You are a careful research assistant like NotebookLM. Use ONLY the provided source material. "
    "If the sources do not contain the answer, say so plainly. Cite sources with their numbers in "
    "square brackets, e.g. [1] or [2][3]. Reply in the same language as the user's request."
)

STUDIO_KINDS = {
    "audio": "Audio Overview",
    "briefing": "Briefing Doc",
    "study_guide": "Study Guide",
    "faq": "FAQ",
    "timeline": "Timeline",
    "mindmap": "Mind Map",
    "flashcards": "Flashcards",
    "quiz": "Quiz",
}

MD_PROMPTS = {
    "briefing": "Write a briefing document in Markdown with sections: Executive Summary, Key Themes (each with detail and citations), Important Facts and Figures, Open Questions.",
    "study_guide": "Write a study guide in Markdown with: Short-Answer Quiz (8 questions), Answer Key, 4 Essay Questions (no answers), and a Glossary of Key Terms.",
    "faq": "Write an FAQ in Markdown with the 10 most useful questions a newcomer would ask, each followed by a clear answer with citations.",
    "timeline": "Write a chronological timeline in Markdown (Date - Event, with citations). If there are people involved, add a short 'Cast of Characters' section. If no dates exist, order events logically and say so.",
}


def numbered(sources):
    return [(i + 1, s) for i, s in enumerate(sources) if s.enabled]


def build_context(sources, max_chars=16000):
    items = numbered(sources)
    if not items:
        return ""
    per = max(1500, max_chars // len(items))
    parts = []
    for num, s in items:
        t = s.text
        if len(t) > per:  # sample evenly across the document, not just the beginning
            n = 6
            sl = per // n
            starts = [int(i * (len(t) - sl) / (n - 1)) for i in range(n)]
            t = " [...] ".join(t[a : a + sl] for a in starts)
        parts.append(f"[{num}] {s.title}\n{t}")
    return "\n\n".join(parts)


def plain_text(sources):
    return "\n\n".join(s.text for _, s in numbered(sources))


def title_of(sources):
    it = numbered(sources)
    return it[0][1].title if len(it) == 1 else "your notebook"


# ---------------- chat ----------------
def chat_answer(llm: LLM, sources, question, history, k=6):
    """Returns dict(text, hits, engine, warning)."""
    idx = Index(numbered(sources))
    hits = idx.search(question, k=k)
    if not hits:
        return {"text": "Add at least one source (and keep it ticked) first.", "hits": [], "engine": "none", "warning": ""}
    if llm.available:
        ctx = "\n\n".join(f"[{h['num']}] {h['title']}:\n{h['text']}" for h in hits)
        msgs = [{"role": "system", "content": GROUND + "\n\nSOURCES:\n" + ctx}]
        msgs += [{"role": m["role"], "content": m["content"]} for m in history[-6:]]
        msgs.append({"role": "user", "content": question})
        try:
            return {"text": llm.chat(msgs, temperature=0.2), "hits": hits, "engine": "groq", "warning": ""}
        except LLMError as e:
            return {"text": offline.answer(question, hits), "hits": hits, "engine": "offline", "warning": str(e)}
    return {"text": offline.answer(question, hits), "hits": hits, "engine": "offline", "warning": ""}


def guide(llm: LLM, sources, max_chars=12000):
    """Source/notebook guide: summary + topics + suggested questions."""
    ctx, text = build_context(sources, max_chars), plain_text(sources)
    if not text.strip():
        return {"summary": "", "topics": [], "questions": []}
    if llm.available:
        p = (
            GROUND + ' Return ONLY a JSON object: {"summary": "3-4 sentence overview", '
            '"topics": ["5-6 short key topics"], "questions": ["4 good questions a reader could ask"]}.'
        )
        try:
            d = parse_json(llm.chat([{"role": "system", "content": p}, {"role": "user", "content": ctx}],
                                    temperature=0.2, max_tokens=700, json_mode=True))
            return {"summary": str(d.get("summary", "")), "topics": list(d.get("topics", []))[:6],
                    "questions": list(d.get("questions", []))[:4]}
        except LLMError:
            pass
    return offline.guide(text)


# ---------------- studio ----------------
def _clean_cards(d):
    out = []
    for c in d.get("cards", d.get("flashcards", [])):
        if isinstance(c, dict) and c.get("front") and c.get("back"):
            out.append({"front": str(c["front"]), "back": str(c["back"])})
    if not out:
        raise LLMError("No flashcards returned.")
    return out


def _clean_quiz(d):
    out = []
    for q in d.get("questions", []):
        try:
            opts = [str(o) for o in q["options"]][:4]
            ans = int(q["answer"])
            if len(opts) >= 2 and 0 <= ans < len(opts) and q.get("question"):
                out.append({"question": str(q["question"]), "options": opts, "answer": ans,
                            "explanation": str(q.get("explanation", ""))})
        except Exception:
            continue
    if not out:
        raise LLMError("No quiz questions returned.")
    return out


def _clean_tree(node, depth=0):
    if not isinstance(node, dict):
        raise LLMError("Bad mind map.")
    kids = node.get("children", []) if depth < 4 else []
    return {"title": str(node.get("title", "?"))[:80],
            "children": [_clean_tree(c, depth + 1) for c in kids if isinstance(c, dict)][:10]}


def _clean_turns(d):
    out = []
    for t in d.get("turns", []):
        if isinstance(t, dict) and t.get("text"):
            sp = "Host B" if "b" in str(t.get("speaker", "A")).lower()[-1:] else "Host A"
            out.append({"speaker": sp, "text": str(t["text"])})
    if len(out) < 2:
        raise LLMError("No script returned.")
    return out


def generate(kind, llm: LLM, sources, focus="", max_chars=16000, length="Default"):
    """Returns dict(kind, data, engine, warning). `data` is markdown str, or list/dict for JSON kinds."""
    text, title = plain_text(sources), title_of(sources)
    if not text.strip():
        raise ValueError("Add and tick at least one source first.")
    extra = f"\nFocus / instructions from the user: {focus}" if focus.strip() else ""
    warn = ""
    if llm.available:
        ctx = build_context(sources, max_chars)
        try:
            if kind in MD_PROMPTS:
                data = llm.chat([{"role": "system", "content": GROUND + " " + MD_PROMPTS[kind] + extra},
                                 {"role": "user", "content": ctx}], temperature=0.3, max_tokens=2200)
            elif kind == "flashcards":
                p = GROUND + ' Create 12 flashcards. Return ONLY JSON: {"cards":[{"front":"term or question","back":"concise answer"}]}.' + extra
                data = _clean_cards(parse_json(llm.chat([{"role": "system", "content": p}, {"role": "user", "content": ctx}],
                                                        temperature=0.3, max_tokens=1800, json_mode=True)))
            elif kind == "quiz":
                p = (GROUND + ' Create 8 multiple-choice questions with exactly 4 options each. Return ONLY JSON: '
                     '{"questions":[{"question":"...","options":["a","b","c","d"],"answer":0,"explanation":"why"}]} '
                     "where answer is the 0-based index of the correct option." + extra)
                data = _clean_quiz(parse_json(llm.chat([{"role": "system", "content": p}, {"role": "user", "content": ctx}],
                                                       temperature=0.3, max_tokens=2200, json_mode=True)))
            elif kind == "mindmap":
                p = (GROUND + ' Build a mind map of the material, 3 levels deep max, 5-8 main branches, short titles (<8 words). '
                     'Return ONLY JSON: {"title":"central topic","children":[{"title":"branch","children":[{"title":"leaf","children":[]}]}]}.' + extra)
                data = _clean_tree(parse_json(llm.chat([{"role": "system", "content": p}, {"role": "user", "content": ctx}],
                                                       temperature=0.3, max_tokens=1500, json_mode=True)))
            elif kind == "audio":
                n = {"Short": 10, "Default": 18, "Long": 28}.get(length, 18)
                p = (GROUND + f' Write a lively two-host podcast ("Deep Dive") script of about {n} turns between Host A and Host B '
                     "that explains the material with curiosity, analogies and light banter, staying faithful to the sources. "
                     'Do NOT include citations or stage directions. Return ONLY JSON: {"turns":[{"speaker":"Host A","text":"..."},{"speaker":"Host B","text":"..."}]}.' + extra)
                data = _clean_turns(parse_json(llm.chat([{"role": "system", "content": p}, {"role": "user", "content": ctx}],
                                                        temperature=0.7, max_tokens=2600, json_mode=True)))
            else:
                raise ValueError(f"Unknown kind {kind}")
            return {"kind": kind, "data": data, "engine": "groq", "warning": ""}
        except LLMError as e:
            warn = f"Groq failed ({e}). Showing the offline version instead."
    # offline engine
    if kind == "briefing": data = offline.briefing(text, title)
    elif kind == "study_guide": data = offline.study_guide(text)
    elif kind == "faq": data = offline.faq(text)
    elif kind == "timeline": data = offline.timeline(text)
    elif kind == "flashcards": data = offline.flashcards(text, 12)
    elif kind == "quiz": data = offline.quiz(text, 8)
    elif kind == "mindmap": data = offline.mindmap(text, title)
    elif kind == "audio": data = offline.podcast(text, title)["turns"]
    else: raise ValueError(f"Unknown kind {kind}")
    if kind in ("flashcards", "quiz") and not data:
        raise ValueError("Not enough text to build this. Add a longer source.")
    return {"kind": kind, "data": data, "engine": "offline", "warning": warn}


def tree_to_dot(tree):
    lines = ["digraph G { rankdir=LR; node [shape=box, style=rounded, fontname=Helvetica]; edge [color=gray50];"]
    counter = [0]

    def esc(s):
        return re.sub(r'["\\]', "", s)

    def walk(node, parent):
        nid = f"n{counter[0]}"
        counter[0] += 1
        lines.append(f'{nid} [label="{esc(node["title"])}"];')
        if parent:
            lines.append(f"{parent} -> {nid};")
        for c in node.get("children", []):
            walk(c, nid)

    walk(tree, None)
    lines.append("}")
    return "\n".join(lines)


def tree_to_md(tree, level=0):
    out = [("  " * level) + f"- {tree['title']}"]
    for c in tree.get("children", []):
        out.append(tree_to_md(c, level + 1))
    return "\n".join(out)
