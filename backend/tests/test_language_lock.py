"""The call's language never changes by itself.

- A language fixed on the dashboard (or sent explicitly by the voice bot) locks the call.
- Otherwise the first choice sticks; it changes only when the caller asks for another language by name.
- Speech recognition's per-utterance guess is shown on the dashboard but never switches the call.
"""

import json

import pytest
from fastapi.testclient import TestClient

from bolo import api
from bolo.lang import requested_language
from bolo.prompts import ASK_LANGUAGE, LANGUAGE_NAMES, build_system_prompt, language_rule
from bolo.schema import LINE_LANGUAGES, load_form
from bolo.session import CallSession
from bolo.store import Store
from bolo.tools import run_tool

from .fakes import fake_router, text

LANDING_PAGE = {"hi": "Hindi", "hi-Latn": "Hinglish", "ta": "Tamil", "ta-Latn": "Tanglish", "te": "Telugu",
                "kn": "Kannada", "ml": "Malayalam", "en": "English"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router([[text("Namaste!")]] * 20)
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def _session(lang: str | None = None, locked: bool = False) -> CallSession:
    s = CallSession(load_form("delivery_partner_v1"))
    if lang and locked:
        s.lock_language(lang)
    elif lang:
        s.set_language(lang)
    return s


# ---------- every language on the landing page is a real, selectable line language ----------
def test_every_landing_page_language_can_be_fixed_on_the_line():
    for code, name in LANDING_PAGE.items():
        assert code in LINE_LANGUAGES
        assert LANGUAGE_NAMES[code] == name


def test_language_menu_offers_every_landing_page_language():
    for name in LANDING_PAGE.values():
        assert name in ASK_LANGUAGE
    for code in LANDING_PAGE:
        assert f"= {code}" in ASK_LANGUAGE


def test_fixed_hinglish_greets_in_hinglish():
    p = build_system_prompt(load_form("delivery_partner_v1"), "hi-Latn")
    assert "Default greeting language: Hinglish" in p


# ---------- a fixed language never moves ----------
def test_locked_language_ignores_speech_recognition():
    s = _session("hi-Latn", locked=True)
    assert s.set_language("en", source="stt") is False
    assert s.language == "hi-Latn" and s.heard_language == "en"


def test_locked_language_ignores_the_model_and_keypad():
    s = _session("hi-Latn", locked=True)
    s.add_line("caller", "English mein baat karo")
    out = json.loads(run_tool(s, "set_language", {"language": "en"}))
    assert out["ok"] is False and "fixed" in out["error"]
    assert s.set_language("ta", source="keypad") is False
    assert s.language == "hi-Latn"


def test_locked_rule_tells_the_model_never_to_switch():
    r = language_rule("hi-Latn", locked=True)
    assert "Hinglish" in r and "fixed" in r and "never call set_language" in r.lower()


# ---------- an unlocked call: first choice sticks, switches only on an explicit request ----------
def test_speech_recognition_sets_only_the_first_language():
    s = _session()
    assert s.set_language("hi", source="stt") is True
    assert s.set_language("en", source="stt") is False
    assert s.language == "hi" and s.heard_language == "en"


def test_model_cannot_switch_without_the_caller_asking():
    s = _session("hi-Latn")
    s.add_line("caller", "yes okay correct hai")
    out = json.loads(run_tool(s, "set_language", {"language": "en"}))
    assert out["ok"] is False
    assert s.language == "hi-Latn"


def test_model_switches_when_the_caller_asks_by_name():
    s = _session("hi-Latn")
    s.add_line("caller", "please English mein baat karo")
    out = json.loads(run_tool(s, "set_language", {"language": "en"}))
    assert out["ok"] is True and s.language == "en"


def test_request_in_native_script_counts():
    s = _session("ta")
    s.add_line("caller", "தயவுசெய்து ஆங்கிலத்தில் பேசுங்கள்")
    assert json.loads(run_tool(s, "set_language", {"language": "en"}))["ok"] is True


def test_first_language_from_model_needs_no_request():
    s = _session()
    assert json.loads(run_tool(s, "set_language", {"language": "ta"}))["ok"] is True
    assert s.language == "ta"


def test_hinglish_label_survives_model_saying_hindi():
    s = _session("hi-Latn")
    s.add_line("caller", "haan ji")
    run_tool(s, "set_language", {"language": "hi"})
    assert s.language == "hi-Latn"


def test_keypad_choice_switches_an_unlocked_call():
    s = _session("hi")
    assert s.set_language("kn", source="keypad") is True and s.language == "kn"


def test_unlocked_rule_only_allows_requests_by_name():
    r = language_rule("ta")
    assert "two turns" not in r and "asks" in r


@pytest.mark.parametrize("said,code", [
    ("English mein bolo", "en"), ("angrezi please", "en"), ("Hinglish chalega", "hi-Latn"),
    ("hindi me baat karo", "hi"), ("tamil la pesunga", "ta"), ("Tanglish ok", "ta-Latn"),
    ("telugu lo matladandi", "te"), ("kannada dalli", "kn"), ("malayalam", "ml"),
    ("हिंदी में बोलिए", "hi"), ("इंग्लिश में", "en"), ("ಕನ್ನಡ", "kn"), ("తెలుగు", "te"), ("മലയാളം", "ml"),
    ("mera naam Ravi hai", None), ("yes correct", None),
])
def test_requested_language(said, code):
    assert requested_language(said) == code


# ---------- through the API ----------
def test_dashboard_fixed_language_locks_every_call(client):
    assert client.put("/api/active-language", json={"language": "hi-Latn"}).status_code == 200
    cid = client.post("/api/calls", json={"form_id": "delivery_partner_v1"}).json()["call_id"]
    brief = client.get(f"/api/calls/{cid}/brief").json()
    assert brief["language"] == "hi-Latn" and brief["language_locked"] is True
    client.post(f"/api/calls/{cid}/turn", json={"text": "yes", "lang": "en"})
    brief = client.get(f"/api/calls/{cid}/brief").json()
    assert brief["language"] == "hi-Latn"


def test_ask_line_is_not_locked_and_keypad_choice_applies(client):
    client.put("/api/active-language", json={"language": "ask"})
    cid = client.post("/api/calls", json={"form_id": "delivery_partner_v1"}).json()["call_id"]
    assert client.get(f"/api/calls/{cid}/brief").json()["language_locked"] is False
    client.post(f"/api/calls/{cid}/turn", json={"text": "(caller pressed 6: Kannada)", "lang": "kn",
                                                 "lang_source": "keypad"})
    client.post(f"/api/calls/{cid}/turn", json={"text": "haudu", "lang": "en"})  # STT guess: ignored
    assert client.get(f"/api/calls/{cid}/brief").json()["language"] == "kn"


def test_unset_line_language_greets_hindi_without_locking(client):
    cid = client.post("/api/calls", json={"form_id": "delivery_partner_v1"}).json()["call_id"]
    assert client.get(f"/api/calls/{cid}/brief").json()["language_locked"] is False


def test_explicit_greeting_language_from_voice_bot_locks(client):
    cid = client.post("/api/calls", json={"form_id": "delivery_partner_v1",
                                          "greeting_language": "ta"}).json()["call_id"]
    brief = client.get(f"/api/calls/{cid}/brief").json()
    assert brief["language"] == "ta" and brief["language_locked"] is True


def test_menu_line_lock_carries_to_the_chosen_form(client):
    client.put("/api/active-language", json={"language": "te"})
    cid = client.post("/api/calls", json={"dialed": "9595"}).json()["call_id"]
    c = api.state.calls[cid]
    c.session.pending_form = "delivery_partner_v1"
    api._swap_to_form(c)
    assert c.session.language == "te" and c.session.language_locked is True


def test_directory_lists_every_landing_page_language(client):
    langs = {lang for o in client.get("/api/public/directory").json()["orgs"]
             for f in o["forms"] for lang in f["languages"]}
    assert set(LANDING_PAGE) <= langs
