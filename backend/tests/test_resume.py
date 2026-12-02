import json

import pytest
from fastapi.testclient import TestClient

from bolo import api
from bolo.store import Store
from bolo.tools import run_tool

from .fakes import fake_router


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router()
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def new_call(client, form="delivery_partner_v1", **kw):
    cid = client.post("/api/calls", json={"form_id": form, **kw}).json()["call_id"]
    return cid, api.state.calls[cid].session


def fill(s, **values):
    for k, v in values.items():
        s.set_field(k, v); s.confirm_field(k)


def test_resume_after_phone_confirmed(client):
    old_id, old = new_call(client)
    fill(old, full_name="Priya Kumari", city="Chennai")
    old.set_field("area", "Adyar")  # saved but never confirmed
    fill(old, phone="9876543210")
    client.post(f"/api/calls/{old_id}/end")

    new_id, s = new_call(client)
    s.set_field("phone", "98765 43210")
    out = json.loads(run_tool(s, "confirm_field", {"field_id": "phone"}))
    assert out["ok"] and "earlier unfinished application" in " ".join(s.take_notes())
    out = json.loads(run_tool(s, "resume_application", {}))
    assert out["ok"] and s.fields["full_name"].value == "Priya Kumari" and s.fields["full_name"].confirmed
    assert s.resumed_from == old_id
    assert client.get(f"/api/calls/{old_id}").json()["status"] == "resumed"


def test_only_confirmed_values_carried(client):
    old_id, old = new_call(client)
    fill(old, full_name="Priya Kumari", phone="9876543210")
    old.set_field("area", "Adyar")
    client.post(f"/api/calls/{old_id}/end")
    _, s = new_call(client)
    fill(s, phone="9876543210")
    run_tool(s, "resume_application", {})
    assert s.fields["area"].value is None


def test_resume_ignores_submitted_and_other_forms(client):
    # other form
    oid, other = new_call(client, form="rental_application_v1")
    fill(other, full_name="Arjun", phone="9876543210")
    client.post(f"/api/calls/{oid}/end")
    _, s = new_call(client)
    fill(s, phone="9876543210")
    assert not any("earlier" in n for n in s.take_notes())
    out = json.loads(run_tool(s, "resume_application", {}))
    assert out["ok"] is False


def test_no_resume_without_earlier_call(client):
    _, s = new_call(client)
    fill(s, phone="9123456780")
    assert s.take_notes() == []


def test_start_call_with_known_caller_resumes(client):
    old_id, old = new_call(client, caller="9876543210", channel="sip")
    fill(old, full_name="Priya Kumari", city="Chennai")
    client.post(f"/api/calls/{old_id}/end")
    new_id, s = new_call(client, caller="+919876543210", channel="sip")
    assert s.resumed_from == old_id and s.fields["city"].confirmed
    note = " ".join(s.take_notes())
    assert "Welcome back" in note and "Priya Kumari" in note


def test_resume_never_offers_submitted_or_stale(client):
    import time as _t

    sid, sub = new_call(client)
    fill(sub, full_name="Done Person", phone="9876543210")
    sub.status = "submitted"; api.state.store.save(sub)
    oid, old = new_call(client)
    fill(old, full_name="Old Person", phone="9876543210")
    client.post(f"/api/calls/{oid}/end")
    old.started_at = _t.time() - 2 * 86400; api.state.store.save(old)
    _, s = new_call(client)
    s.set_field("phone", "9876543210")
    run_tool(s, "confirm_field", {"field_id": "phone"})       # through the tool, so the offer logic runs
    assert not any("earlier unfinished" in n for n in s.take_notes())


def test_missed_call_event_reports_refusal(client, monkeypatch):
    from bolo import events

    seen = []
    monkeypatch.setattr(events.bus, "publish", lambda topic, ev: seen.append(ev))
    monkeypatch.delenv("BOLO_CALLBACK_TRUNK", raising=False)
    client.get("/api/missed-call", params={"number": "9000000000"})
    ev = [e for e in seen if e["type"] == "missed_call"][-1]
    assert ev["scheduled"] is False and "trunk" in ev["reason"]
