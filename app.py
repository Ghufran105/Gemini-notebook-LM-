"""NotebookLM-style research notebook. Run:  streamlit run app.py"""
import json
import os
import re

import streamlit as st

import audio
import studio
from llm import LLM, MODELS
from sources import Source, from_text, from_url, ingest_many

st.set_page_config(page_title="Notebook Clone", page_icon="📓", layout="wide")

st.markdown(
    """<style>
.block-container{padding-top:1.5rem}
.pill{display:inline-block;padding:2px 10px;margin:2px;border-radius:14px;background:rgba(120,120,160,.18);font-size:.82rem}
.fcard{padding:2.2rem 1.5rem;border-radius:14px;border:1px solid rgba(120,120,160,.35);text-align:center;font-size:1.15rem;min-height:140px}
</style>""",
    unsafe_allow_html=True,
)

ss = st.session_state
for k, v in {"sources": [], "chat": [], "notes": [], "studio": {}, "guides": {}, "flash_i": 0,
             "flip": False, "audio": None, "active": None, "up_key": 0, "nb_title": "Untitled notebook"}.items():
    ss.setdefault(k, v)


def _default_key():
    try:
        v = st.secrets.get("GROQ_API_KEY", "")
    except Exception:
        v = ""
    return v or os.environ.get("GROQ_API_KEY", "")


# ---------------- callbacks ----------------
def del_source(sid):
    ss.sources = [s for s in ss.sources if s.id != sid]
    ss.guides = {}


def add_note(text, title="Note"):
    if text.strip():
        ss.notes.append({"title": title, "text": text.strip()})


def ask(q):
    ss.pending_q = q


def go_card(delta):
    n = len(ss.studio.get("flashcards", {}).get("data", []))
    if n:
        ss.flash_i = (ss.flash_i + delta) % n
        ss.flip = False


def flip():
    ss.flip = not ss.flip


# ---------------- sidebar ----------------
with st.sidebar:
    st.text_input("Notebook title", key="nb_title")
    with st.expander("⚙️ AI settings", expanded=False):
        key = st.text_input("Groq API key (optional)", type="password", value=_default_key(), key="api_key",
                            help="Leave empty to use the free offline mode.")
        model = st.selectbox("Model", MODELS, key="model")
        max_chars = st.slider("Context size (characters)", 6000, 30000, 16000, 2000, key="max_chars",
                              help="Lower it if you hit Groq rate limits.")
    llm = LLM(key, model)
    st.caption("🟢 AI mode: Groq" if llm.available else "🟡 Offline mode (no API key): basic extractive answers")

    st.subheader("Sources")
    for _kind, _msg in ss.pop("flash", []):
        (st.success if _kind == "ok" else st.error)(_msg)
    t_up, t_link, t_paste = st.tabs(["Upload", "Link", "Paste"])
    with t_up:
        files = st.file_uploader("Drop files here. They are added automatically.",
                                 accept_multiple_files=True,
                                 type=["pdf", "docx", "txt", "md", "csv", "html", "htm", "json"],
                                 key=f"up_{ss.up_key}")
        if files:
            with st.spinner("Reading files..."):
                new, errs = ingest_many([(f.name, f.getvalue()) for f in files])
            ss.sources.extend(new)
            ss.guides = {}
            ss.flash = ([("ok", f"Added {len(new)} file(s)")] if new else []) + [("err", e) for e in errs]
            ss.up_key += 1
            st.rerun()
    with t_link:
        with st.form("link_form", clear_on_submit=True):
            url = st.text_input("Website or YouTube URL", key="url_in", placeholder="https://...")
            go_link = st.form_submit_button("➕ Add link (or press Enter)", key="add_link")
        if go_link:
            try:
                with st.spinner("Fetching..."):
                    src = from_url(url)
                ss.sources.append(src)
                ss.guides = {}
                ss.flash = [("ok", f"Added: {src.title}")]
                st.rerun()
            except Exception as e:
                st.error(str(e))
    with t_paste:
        with st.form("paste_form", clear_on_submit=True):
            pt = st.text_input("Title (optional)", key="paste_title")
            px = st.text_area("Paste text", height=140, key="paste_text")
            go_text = st.form_submit_button("➕ Add text", key="add_text")
        if go_text:
            try:
                ss.sources.append(from_text(pt, px))
                ss.guides = {}
                ss.flash = [("ok", "Text added")]
                st.rerun()
            except Exception as e:
                st.error(str(e))

    if not ss.sources:
        st.info("No sources yet. Add a file, link, or text.")
    for i, s in enumerate(ss.sources):
        c1, c2 = st.columns([6, 1])
        icon = {"pdf": "📕", "docx": "📘", "web": "🌐", "youtube": "▶️", "note": "🗒️"}.get(s.kind, "📄")
        s.enabled = c1.checkbox(f"{icon} [{i+1}] {s.title[:40]}", value=s.enabled, key=f"en_{s.id}",
                                help=f"{len(s.text.split()):,} words")
        c2.button("🗑", key=f"del_{s.id}", on_click=del_source, args=(s.id,))

    st.divider()
    st.download_button(
        "💾 Save notebook (.json)",
        json.dumps({"title": ss.nb_title, "sources": [s.to_dict() for s in ss.sources], "notes": ss.notes,
                    "chat": ss.chat}, ensure_ascii=False),
        file_name=re.sub(r"\W+", "_", ss.nb_title) + ".json", mime="application/json", key="save_nb")
    nb = st.file_uploader("Load notebook", type=["json"], key="load_nb")
    if nb is not None and st.button("Load", key="do_load"):
        try:
            d = json.loads(nb.getvalue().decode("utf-8"))
            ss.sources = [Source.from_dict(x) for x in d.get("sources", [])]
            ss.notes, ss.chat = d.get("notes", []), d.get("chat", [])
            ss.nb_title = d.get("title", "Untitled notebook")
            ss.studio, ss.guides = {}, {}
            st.rerun()
        except Exception as e:
            st.error(f"Invalid notebook file: {e}")

# ---------------- main ----------------
st.title(f"📓 {ss.nb_title}")
enabled = [s for s in ss.sources if s.enabled]
st.caption(f"{len(enabled)} of {len(ss.sources)} sources selected · "
           f"{sum(len(s.text.split()) for s in enabled):,} words")

tab_chat, tab_studio, tab_notes = st.tabs(["💬 Chat", "🎛️ Studio", "🗒️ Notes"])

# ---- Chat ----
with tab_chat:
    if not enabled:
        st.info("👈 Add a source and tick it to start chatting.")
    else:
        sig = "nb:" + ",".join(s.id for s in enabled)
        with st.expander("✨ Notebook guide", expanded=sig in ss.guides):
            if st.button("Generate guide", key="gen_guide"):
                with st.spinner("Reading your sources..."):
                    ss.guides[sig] = studio.guide(llm, ss.sources, max_chars)
            g = ss.guides.get(sig)
            if g:
                st.write(g["summary"])
                st.markdown(" ".join(f"<span class='pill'>{t}</span>" for t in g["topics"]), unsafe_allow_html=True)
                for j, q in enumerate(g["questions"]):
                    st.button(f"❓ {q}", key=f"sq_{j}", on_click=ask, args=(q,))

    for i, m in enumerate(ss.chat):
        with st.chat_message(m["role"]):
            st.markdown(m["content"])
            if m["role"] == "assistant":
                if m.get("warning"):
                    st.warning(m["warning"])
                if m.get("hits"):
                    with st.expander("Cited passages"):
                        for h in m["hits"]:
                            st.markdown(f"**[{h['num']}] {h['title']}**")
                            st.caption(h["text"][:600] + ("..." if len(h["text"]) > 600 else ""))
                st.button("📌 Save to notes", key=f"savechat_{i}", on_click=add_note,
                          args=(m["content"], "Saved answer"))

    q = st.chat_input("Ask about your sources... (press Enter)", key="chat_in")
    q = q or ss.pop("pending_q", None)
    if q and not enabled:
        st.warning("Add a source in the sidebar first, and make sure it is ticked.")
    elif q:
        ss.chat.append({"role": "user", "content": q})
        with st.spinner("Thinking..."):
            r = studio.chat_answer(llm, ss.sources, q, ss.chat[:-1])
        ss.chat.append({"role": "assistant", "content": r["text"], "hits": r["hits"], "warning": r["warning"]})
        st.rerun()
    if ss.chat and st.button("Clear chat", key="clear_chat"):
        ss.chat = []
        st.rerun()

# ---- Studio ----
with tab_studio:
    st.write("Turn your sources into study material.")
    c1, c2 = st.columns([3, 1])
    focus = c1.text_input("Customize (optional): what should it focus on?", key="focus",
                          placeholder="e.g. focus on chapter 2, explain for a beginner")
    length = c2.selectbox("Audio length", ["Short", "Default", "Long"], index=1, key="a_len")
    icons = {"audio": "🎧", "briefing": "📄", "study_guide": "📚", "faq": "❔",
             "timeline": "🕰️", "mindmap": "🧠", "flashcards": "🃏", "quiz": "📝"}
    cols = st.columns(4)
    for n, (kind, label) in enumerate(studio.STUDIO_KINDS.items()):
        if cols[n % 4].button(f"{icons[kind]} {label}", key=f"gen_{kind}", use_container_width=True,
                              disabled=not enabled):
            try:
                with st.spinner(f"Creating {label}..."):
                    ss.studio[kind] = studio.generate(kind, llm, ss.sources, focus, max_chars, length)
                ss.active = kind
                ss.audio = None
                ss.flash_i, ss.flip = 0, False
                for k in [k for k in ss.keys() if str(k).startswith("quiz_")]:
                    del ss[k]
            except Exception as e:
                st.error(str(e))

    res = ss.studio.get(ss.active) if ss.active else None
    if res:
        kind, data = res["kind"], res["data"]
        st.divider()
        st.subheader(f"{icons[kind]} {studio.STUDIO_KINDS[kind]}")
        st.caption("Made with Groq" if res["engine"] == "groq" else "Made with the offline engine")
        if res["warning"]:
            st.warning(res["warning"])

        if isinstance(data, str):
            st.markdown(data)
            st.download_button("⬇️ Download (.md)", data, file_name=f"{kind}.md", key=f"dl_{kind}")
            st.button("📌 Save to notes", key=f"sn_{kind}", on_click=add_note,
                      args=(data, studio.STUDIO_KINDS[kind]))

        elif kind == "flashcards":
            i = ss.flash_i % len(data)
            card = data[i]
            st.progress((i + 1) / len(data), text=f"Card {i+1} / {len(data)}")
            st.markdown(f"<div class='fcard'>{card['back'] if ss.flip else card['front']}</div>",
                        unsafe_allow_html=True)
            b1, b2, b3 = st.columns(3)
            b1.button("⬅️ Prev", key="fc_prev", on_click=go_card, args=(-1,), use_container_width=True)
            b2.button("🔄 Flip", key="fc_flip", on_click=flip, use_container_width=True)
            b3.button("Next ➡️", key="fc_next", on_click=go_card, args=(1,), use_container_width=True)

        elif kind == "quiz":
            with st.form("quiz_form"):
                for i, qq in enumerate(data):
                    st.radio(f"{i+1}. {qq['question']}", qq["options"], index=None, key=f"quiz_{i}")
                submitted = st.form_submit_button("Check answers")
            if submitted:
                score = 0
                for i, qq in enumerate(data):
                    pick = ss.get(f"quiz_{i}")
                    ok = pick is not None and qq["options"].index(pick) == qq["answer"]
                    score += ok
                    msg = f"{i+1}. {'✅' if ok else '❌'} Correct answer: **{qq['options'][qq['answer']]}**"
                    if qq["explanation"]:
                        msg += f" — {qq['explanation']}"
                    st.markdown(msg)
                st.success(f"Score: {score} / {len(data)}")

        elif kind == "mindmap":
            st.graphviz_chart(studio.tree_to_dot(data), use_container_width=True)
            with st.expander("Outline view"):
                st.markdown(studio.tree_to_md(data))

        elif kind == "audio":
            for t in data:
                with st.chat_message("user" if t["speaker"] == "Host A" else "assistant"):
                    st.markdown(f"**{t['speaker']}:** {t['text']}")
            if st.button("🔊 Generate audio (needs internet)", key="make_audio"):
                try:
                    with st.spinner("Recording the hosts..."):
                        ss.audio = audio.synthesize(data)
                except Exception as e:
                    st.error(str(e))
            if ss.audio:
                st.audio(ss.audio[0], format="audio/mp3")
                st.caption(f"Voices: {ss.audio[1]}")
                st.download_button("⬇️ Download MP3", ss.audio[0], file_name="overview.mp3", key="dl_mp3")

# ---- Notes ----
with tab_notes:
    new = st.text_area("Write a note", key="new_note", height=100)
    if st.button("Add note", key="add_note_btn"):
        add_note(new, "My note")
        st.rerun()
    if not ss.notes:
        st.info("Notes you write or save from chat/Studio appear here.")
    for i, n in enumerate(ss.notes):
        with st.container(border=True):
            st.markdown(f"**{n['title']}**")
            st.markdown(n["text"])
            cc = st.columns([1, 1, 4])
            if cc[0].button("🗑 Delete", key=f"dn_{i}"):
                ss.notes.pop(i)
                st.rerun()
            if cc[1].button("➕ As source", key=f"ns_{i}"):
                ss.sources.append(Source(Source.from_dict({}).id, n["title"], "note", n["text"], origin="note"))
                ss.guides = {}
                st.rerun()
    if ss.notes:
        st.download_button("⬇️ Export all notes (.md)",
                           "\n\n---\n\n".join(f"## {n['title']}\n\n{n['text']}" for n in ss.notes),
                           file_name="notes.md", key="dl_notes")
