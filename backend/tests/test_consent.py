import json

import pytest

from bolo.prompts import build_system_prompt
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store
from bolo.tools import run_tool


@pytest.fixture(autouse=True)
def consent_on(monkeypatch):
    monkeypatch.setenv("BOLO_REQUIRE_CONSENT", "1")


def sess():
    return CallSession(load_form("delivery_partner_v1"), caller="9876543210")


def call(s, name, **args):
    return json.loads(run_tool(s, name, args))


def test_set_field_blocked_before_consent():
    s = sess()
    r = call(s, "set_field", field_id="full_name", value="Ravi Kumar")
    assert r["ok"] is False and r["error"] == "consent_needed"
    assert s.fields["full_name"].value is None
    assert call(s, "submit_form")["error"] == "consent_needed"


def test_consent_then_save():
    s = sess()
    assert call(s, "record_consent", agreed=True)["ok"]
    assert s.consent_at is not None and s.snapshot()["consent_at"] == s.consent_at
    assert call(s, "set_field", field_id="full_name", value="Ravi Kumar")["ok"]


def test_decline_saves_nothing(tmp_path):
    st = Store(tmp_path / "t.db")
    s = sess()
    st.add(s)
    s.add_line("agent", "Namaste, SwiftDrop ko aapke jawab milenge. Kya aap sehmat hain?")
    s.add_line("caller", "nahi")
    r = call(s, "record_consent", agreed=False)
    assert r["ok"] and "say" in r
    s.add_line("agent", "Theek hai, dhanyavaad.")  # goodbye after declining is not kept either
    st.save(s)
    snap = st.load_snapshot(s.id)
    assert snap["status"] == "declined" and snap["transcript"] == []
    assert all(f["value"] is None for f in snap["fields"])


def test_decline_after_set_field_same_round():
    s = sess()
    call(s, "set_field", field_id="full_name", value="Ravi Kumar")
    call(s, "record_consent", agreed=False)
    assert s.status == "declined" and all(v is None for v in s.values().values())


def test_prompt_asks_consent_first():
    p = build_system_prompt(load_form("delivery_partner_v1"), "hi")
    assert "record_consent" in p and "SwiftDrop" in p


def test_prompt_without_consent_rule(monkeypatch):
    monkeypatch.setenv("BOLO_REQUIRE_CONSENT", "0")
    assert "record_consent" not in build_system_prompt(load_form("delivery_partner_v1"), "hi")


def test_welcome_back_after_consent():
    s = sess()
    s.after_consent_note = "Welcome back the caller by name (Ravi)."
    assert not any("Welcome back" in n for n in s.take_notes())
    call(s, "record_consent", agreed=True)
    assert any("Welcome back" in n for n in s.take_notes())
