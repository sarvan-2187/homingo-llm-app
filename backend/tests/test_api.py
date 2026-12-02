import pytest
from fastapi.testclient import TestClient

from bolo import api
from bolo.store import Store

from .fakes import fake_router, text, tool

FIELDS = {
    "full_name": "Priya Kumari", "dob": "2005-03-14", "gender": "female", "phone": "9876543210",
    "aadhaar_last4": "4321", "category": "OBC", "annual_income": "120000",
    "institution": "Govt Arts College", "course": "BA first year", "district": "Madurai",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    script = [[text("Namaste! Aapka naam kya hai?")]]
    # one model call that saves + confirms everything, one that submits, one that speaks
    script.append([tool("set_language", language="hi")]
                  + [tool("set_field", field_id=k, value=v, confidence=0.9) for k, v in FIELDS.items()]
                  + [tool("confirm_field", field_id=k) for k in FIELDS])
    script.append([tool("submit_form")])
    script.append([text("Aapka form jama ho gaya.")])
    api.state.router = fake_router(script)
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def test_full_call(client):
    assert len(client.get("/api/forms").json()) >= 2
    call_id = client.post("/api/calls", json={"form_id": "scholarship_v1"}).json()["call_id"]

    with client.websocket_connect(f"/ws/calls/{call_id}") as ws:
        r = client.post(f"/api/calls/{call_id}/greet")
        assert "Namaste" in r.text

        r = client.post(f"/api/calls/{call_id}/turn", json={
            "text": "Priya Kumari, Govt Arts College, BA first year, district Madurai, sab details le lo"})
        assert "jama ho gaya" in r.text
        ref = client.get(f"/api/calls/{call_id}").json()["reference"]
        assert ref in r.text  # the caller must hear the reference even if the model forgets it

        kinds = set()
        for _ in range(60):
            ev = ws.receive_json()
            kinds.add(ev["type"])
            if ev["type"] == "receipt":
                assert "BOLO-" in ev["body"] and ev["to"] == "+919876543210"
                break
        assert {"field", "submitted", "receipt", "transcript"} <= kinds

    snap = client.get(f"/api/calls/{call_id}").json()
    assert snap["status"] == "submitted" and snap["reference"].startswith("BOLO-")
    assert all(f["confirmed"] for f in snap["fields"])

    assert client.get(f"/api/calls/{call_id}/pdf").content.startswith(b"%PDF")
    assert client.post(f"/api/calls/{call_id}/end").json()["status"] == "submitted"
    assert any(c["id"] == call_id for c in client.get("/api/calls").json())


def test_unknown_form_404(client):
    assert client.post("/api/calls", json={"form_id": "nope"}).status_code == 404


def test_stale_active_calls_closed_on_startup(tmp_path):
    import json as _json

    from bolo.schema import load_form
    from bolo.session import CallSession

    s1 = Store(tmp_path / "s.db")
    call = CallSession(load_form("scholarship_v1"))
    s1.add(call)                        # saved as active, then the "server dies"
    s2 = Store(tmp_path / "s.db")       # restart
    snap = s2.load_snapshot(call.id)
    assert snap["status"] == "ended" and snap["ended_at"]


def test_active_form_drives_new_calls(client, tmp_path, monkeypatch):
    from bolo import schema

    monkeypatch.setattr(schema, "_ACTIVE_FILE", tmp_path / ".active")
    listed = {f["form_id"] for f in client.get("/api/forms").json()}
    assert "delivery_partner_v1" in listed and "scholarship_v1" not in listed   # government form hidden
    assert client.get("/api/active-form").json()["form_id"] == "delivery_partner_v1"
    assert client.put("/api/active-form", json={"form_id": "rental_application_v1"}).status_code == 200
    snap = client.post("/api/calls", json={}).json()["snapshot"]
    assert snap["form_id"] == "rental_application_v1"
    assert client.put("/api/active-form", json={"form_id": "nope"}).status_code == 404


def test_delete_call(client):
    cid = client.post("/api/calls", json={}).json()["call_id"]
    assert client.delete(f"/api/calls/{cid}").json() == {"deleted": cid}
    assert client.get(f"/api/calls/{cid}").status_code == 404
    assert all(c["id"] != cid for c in client.get("/api/calls").json())
    assert client.delete(f"/api/calls/{cid}").status_code == 404


def test_blank_form_pdf(client):
    r = client.get("/api/forms/delivery_partner_v1/pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


# ---------- Task 9: officer actions ----------
def test_officer_reverify_unconfirms_and_notes(client):
    cid = client.post("/api/calls", json={"form_id": "delivery_partner_v1"}).json()["call_id"]
    s = api.state.calls[cid].session
    s.set_field("city", "Chennai"); s.confirm_field("city")
    r = client.post(f"/api/calls/{cid}/officer", json={"action": "reverify", "field_id": "city"})
    assert r.status_code == 200 and not s.fields["city"].confirmed
    assert "re-check City" in " ".join(s.take_notes())
    assert s.transcript[-1].role == "officer"


def test_officer_say_relays_message(client):
    cid = client.post("/api/calls", json={}).json()["call_id"]
    s = api.state.calls[cid].session
    client.post(f"/api/calls/{cid}/officer", json={"action": "say", "text": "Interview is at 10 tomorrow"})
    assert "Interview is at 10 tomorrow" in " ".join(s.take_notes())


def test_officer_errors(client):
    cid = client.post("/api/calls", json={}).json()["call_id"]
    assert client.post(f"/api/calls/{cid}/officer", json={"action": "reverify", "field_id": "nope"}).status_code == 422
    client.post(f"/api/calls/{cid}/end")
    assert client.post(f"/api/calls/{cid}/officer", json={"action": "say", "text": "x"}).status_code == 409
    assert client.post("/api/calls/zzz/officer", json={"action": "say", "text": "x"}).status_code == 404


# ---------- Task 10: STT hints ----------
def test_hints_include_options(client):
    r = client.get("/api/forms/delivery_partner_v1/hints").json()["text"]
    assert "SwiftDrop" in r and "motorcycle" in r and "electric scooter" in r
    assert len(r.split()) <= 200
    assert client.get("/api/forms/nope/hints").status_code == 404


# ---------- Tasks 14-15: choosing the language ----------
def test_greeting_asks_language_when_line_is_ask():
    from bolo.prompts import build_system_prompt
    from bolo.schema import load_form

    p = build_system_prompt(load_form("delivery_partner_v1"), "ask")
    assert "Hindi, Hinglish, Tamil ya English" in p and "1, 2, 3" in p


def test_active_language_drives_greeting(client, tmp_path, monkeypatch):
    from bolo import schema

    monkeypatch.setattr(schema, "_LANGUAGE_FILE", tmp_path / ".language")
    assert client.get("/api/active-language").json()["language"] == "hi"
    assert client.put("/api/active-language", json={"language": "ta"}).status_code == 200
    cid = client.post("/api/calls", json={}).json()["call_id"]
    assert "Default greeting language: Tamil" in api.state.calls[cid].agent.system
    client.put("/api/active-language", json={"language": "ask"})
    cid = client.post("/api/calls", json={}).json()["call_id"]
    assert "Hindi, Hinglish, Tamil ya English" in api.state.calls[cid].agent.system


def test_bad_language_422(client):
    assert client.put("/api/active-language", json={"language": "fr"}).status_code == 422


def test_alert_on_submit_and_handoff(client, monkeypatch):
    from bolo import api as api_mod

    sent = []
    monkeypatch.setattr(api_mod, "send_alert", lambda kind, text: sent.append((kind, text)) or [])
    cid = client.post("/api/calls", json={"form_id": "scholarship_v1"}).json()["call_id"]
    client.post(f"/api/calls/{cid}/greet")
    client.post(f"/api/calls/{cid}/turn", json={
        "text": "Priya Kumari, Govt Arts College, BA first year, district Madurai, sab details le lo"})
    assert [k for k, _ in sent] == ["submitted"] and "BOLO-" in sent[0][1]
    client.post(f"/api/calls/{cid}/turn", json={"text": "thanks"})
    assert len(sent) == 1  # once per call


def test_cors_allows_only_dashboard_by_default():
    from fastapi.testclient import TestClient

    from bolo import api

    pre = {"Access-Control-Request-Method": "POST"}
    with TestClient(api.app) as c:
        evil = c.options("/api/forms/from-url", headers={"Origin": "https://evil.example", **pre})
        ok = c.options("/api/forms/from-url", headers={"Origin": "http://localhost:3000", **pre})
    assert "access-control-allow-origin" not in evil.headers
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"


async def test_watch_loop_is_opt_in(monkeypatch, caplog):
    import asyncio

    from bolo import api

    monkeypatch.delenv("BOLO_WATCH_MINUTES", raising=False)
    await asyncio.wait_for(api._watch_loop(), 1)  # returns at once: no background Olostep use
    monkeypatch.setenv("BOLO_WATCH_MINUTES", "abc")
    await asyncio.wait_for(api._watch_loop(), 1)
    assert "BOLO_WATCH_MINUTES" in caplog.text


def test_pdf_for_past_call_after_restart(tmp_path, monkeypatch):
    from bolo.schema import load_form
    from bolo.session import CallSession

    st = Store(tmp_path / "p.db")
    s = CallSession(load_form("scholarship_v1"))
    s.set_field("full_name", "Priya Kumari"); s.confirm_field("full_name")
    s.status, s.reference = "submitted", "BOLO-PAST"
    st.add(s)
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "p.db"))  # a fresh server: no live calls
    with TestClient(api.app) as c:
        r = c.get(f"/api/calls/{s.id}/pdf")
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
        assert c.get("/api/calls/nope/pdf").status_code == 404


def test_typed_event_recorded(client):
    call_id = client.post("/api/calls", json={"form_id": "scholarship_v1"}).json()["call_id"]
    with client.websocket_connect(f"/ws/calls/{call_id}") as ws:
        r = client.post(f"/api/calls/{call_id}/typed", json={"field_id": "full_name", "status": "typed"})
        assert r.status_code == 200
        for _ in range(20):
            ev = ws.receive_json()
            if ev["type"] == "typed":
                assert ev["field_id"] == "full_name" and ev["status"] == "typed"
                break
    snap = client.get(f"/api/calls/{call_id}").json()
    assert snap["typed"] == {"full_name": "typed"}
    assert client.post(f"/api/calls/{call_id}/typed", json={"status": "bogus"}).status_code == 422


def test_typed_unknown_call_404(client):
    assert client.post("/api/calls/nope/typed", json={"status": "typed"}).status_code == 404
