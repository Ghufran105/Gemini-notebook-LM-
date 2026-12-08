"""Drives the real Streamlit UI headlessly."""
from unittest.mock import patch, MagicMock
import os
from streamlit.testing.v1 import AppTest

APP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py")

from test_core import TEXT


def boot():
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    return at


def add_text(at):
    at.text_input(key="paste_title").set_value("History")
    at.text_area(key="paste_text").set_value(TEXT)
    btn(at, "add_text").click().run()
    assert not at.exception
    return at


def btn(at, key):
    return [b for b in at.button if b.key == key][0]


def test_chat_without_sources_warns_not_crashes():
    at = boot()
    at.chat_input[0].set_value("hello").run()
    assert not at.exception
    assert any("Add a source" in w.value for w in at.warning)


def test_boot_empty():
    at = boot()
    assert any("No sources" in i.value for i in at.info)


def test_add_source_chat_and_save_note():
    at = add_text(boot())
    assert len(at.session_state["sources"]) == 1
    at.chat_input[0].set_value("Who built the Taj Mahal?").run()
    assert not at.exception
    chat = at.session_state["chat"]
    assert chat[-1]["role"] == "assistant" and "Taj" in chat[-1]["content"]
    btn(at, "savechat_1").click().run()
    assert len(at.session_state["notes"]) == 1


def test_guide_and_suggested_question():
    at = add_text(boot())
    btn(at, "gen_guide").click().run()
    assert not at.exception
    btn(at, "sq_0").click().run()
    assert len(at.session_state["chat"]) == 2


def test_every_studio_tool():
    at = add_text(boot())
    for kind in ["audio", "briefing", "study_guide", "faq", "timeline", "mindmap", "flashcards", "quiz"]:
        btn(at, f"gen_{kind}").click().run()
        assert not at.exception, (kind, at.exception)
        assert at.session_state["active"] == kind
        assert at.session_state["studio"][kind]["data"]


def test_flashcards_navigation():
    at = add_text(boot())
    btn(at, "gen_flashcards").click().run()
    btn(at, "fc_flip").click().run(); assert at.session_state["flip"] is True
    btn(at, "fc_next").click().run(); assert at.session_state["flip"] is False
    assert at.session_state["flash_i"] == 1


def test_quiz_scoring():
    at = add_text(boot())
    btn(at, "gen_quiz").click().run()
    q = at.session_state["studio"]["quiz"]["data"]
    for i, item in enumerate(q):
        at.radio(key=f"quiz_{i}").set_value(item["options"][item["answer"]])
    [b for b in at.button if b.label == "Check answers"][0].click().run()
    assert not at.exception
    assert any(f"Score: {len(q)} / {len(q)}" in s.value for s in at.success)


def test_notes_flow_and_delete_source():
    at = add_text(boot())
    at.text_area(key="new_note").set_value("my note").run()
    btn(at, "add_note_btn").click().run()
    assert at.session_state["notes"][0]["text"] == "my note"
    btn(at, "ns_0").click().run()
    assert len(at.session_state["sources"]) == 2
    btn(at, f"del_{at.session_state['sources'][0].id}").click().run()
    assert len(at.session_state["sources"]) == 1


def test_groq_mode_ui_with_mock():
    ok = MagicMock(); ok.status_code = 200
    ok.json.return_value = {"choices": [{"message": {"content": "Mocked answer [1]"}}]}
    at = add_text(boot())
    at.text_input(key="api_key").set_value("gsk_test").run()
    with patch("llm.requests.post", return_value=ok):
        at.chat_input[0].set_value("hello Akbar").run()
    assert not at.exception
    assert at.session_state["chat"][-1]["content"] == "Mocked answer [1]"


def test_bad_key_falls_back_in_ui():
    bad = MagicMock(); bad.status_code = 401; bad.text = "no"
    at = add_text(boot())
    at.text_input(key="api_key").set_value("bad").run()
    with patch("llm.requests.post", return_value=bad):
        at.chat_input[0].set_value("Akbar reforms").run()
    last = at.session_state["chat"][-1]
    assert "401" in last["warning"] and last["content"]
