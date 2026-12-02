"""Final-review findings: each test reproduces one finding."""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from bolo import api, menu, schema
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store

from .fakes import fake_router, text, tool


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router, api.state.translate_router = fake_router([[text("ok")]] * 20), fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def me(c, phone="9000000001"):
    tok = c.post("/api/auth/applicant/login", json={"phone": phone, "code": "123456"}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def staff(c, email="admin@swiftdrop.demo"):
    tok = c.post("/api/auth/staff/login", json={"email": email, "password": "bolo-demo"}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


# [Critical] deleting on /me during a live call must not bring answers back on the next save
def test_delete_during_live_call_not_resurrected(client):
    cid = client.post("/api/calls", json={"form_id": "delivery_partner_v1", "caller": "9000000001"}).json()["call_id"]
    s = api.state.calls[cid].session
    s.set_field("full_name", "Secret Name")
    old = CallSession(load_form("rental_application_v1"), caller="9000000001")
    old.status, old.reference = "submitted", "BOLO-OLD"
    api.state.store.add(old)
    h = me(client)
    client.post("/api/me/delete", headers=h, json={})
    assert client.post("/api/me/delete", headers=h, json={"code": "123456"}).json()["deleted"] >= 1
    client.post(f"/api/calls/{cid}/turn", json={"text": "hello"})
    snap = api.state.store.load_snapshot(cid)
    assert snap["status"] == "deleted" and "Secret Name" not in json.dumps(snap) and not snap.get("caller")


# [Critical] tunnel: forwarded requests are not "this machine"
def test_forwarded_request_is_not_local():
    assert not api.lan_allowed("127.0.0.1", "/api/calls", forwarded=True)
    assert api.lan_allowed("127.0.0.1", "/u/abc", forwarded=True)
    assert not api.lan_allowed("127.0.0.1", "/api/auth/demo", forwarded=True)
    assert api.lan_allowed("127.0.0.1", "/api/calls", forwarded=False)


def test_demo_accounts_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_DEMO_ACCOUNTS", "0")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "x.db"))
    api.state.router, api.state.translate_router = fake_router([]), fake_router()
    with TestClient(api.app) as c:
        assert c.get("/api/auth/demo").json() == {"staff": [], "password": None, "applicants": [], "code": None}
        assert c.post("/api/auth/staff/login", json={"email": "super@bolo.demo", "password": "bolo-demo"}).status_code == 401
    api.state.router = api.state.translate_router = None


# [Important] wiping leaves no ID data, receipt or reference; decline clears caller and consent
def test_wipe_clears_everything():
    s = CallSession(load_form("delivery_partner_v1"), caller="9876543210")
    s.consent_at = 1.0
    s.reference, s.receipt = "BOLO-X", {"body": "secret"}
    s.doc_check = {"extracted": {"name": "Secret"}}
    s.doc_link = {"url": "u"}
    s.web_checks = {"x": {"status": "found"}}
    s.handoff_reason = "x"
    s.org_status, s.status_history = "approved", [{"status": "approved"}]
    s.wipe_deleted()
    dumped = json.dumps(s.snapshot())
    for secret in ("Secret", "BOLO-X", "9876543210", "approved"):
        assert secret not in dumped
    d = CallSession(load_form("delivery_partner_v1"), caller="9876543210")
    d.consent_at = 1.0
    d.decline()
    assert d.caller is None and d.consent_at is None and "9876543210" not in json.dumps(d.snapshot())


# [Important] menu talk and status read-outs are not saved into an organisation's call
def test_swap_starts_with_empty_transcript(client):
    schema.set_active_form_id(schema.MENU_FORM)
    api.state.router = fake_router([[tool("pick_form", choice="1")], [text("Connecting.")], [text("Namaste")]])
    cid = client.post("/api/calls", json={"caller": "9876543210"}).json()["call_id"]
    client.post(f"/api/calls/{cid}/turn", json={"text": "NestEasy ka status kya hai? phir 1"})
    assert all("status" not in t.text for t in api.state.calls[cid].session.transcript)


def test_status_readout_redacted_in_transcript(client):
    old = CallSession(load_form("rental_application_v1"), caller="9876543210")
    old.status, old.reference = "submitted", "BOLO-OLD"
    api.state.store.add(old)
    api.state.store.set_org_status(old.id, "rejected", None, "x")
    api.state.router = fake_router([[tool("check_status")], [text("Your NestEasy application was rejected.")]])
    cid = client.post("/api/calls", json={"form_id": "delivery_partner_v1", "caller": "9876543210"}).json()["call_id"]
    r = client.post(f"/api/calls/{cid}/turn", json={"text": "mera status?"})
    assert "rejected" in r.text  # the caller hears it
    lines = [t.text for t in api.state.calls[cid].session.transcript]
    assert not any("NestEasy" in x or "rejected" in x for x in lines)


# [Important] only the applicant's own number counts, not every phone question
def test_team_member_number_is_not_the_applicant(tmp_path):
    from bolo.schema import FormField, FormSchema

    form = FormSchema(form_id="team_v1", title="Team", org_id="bolo", fields=[
        FormField(id="phone", label="Leader mobile", type="phone"),
        FormField(id="m2", label="Member 2 mobile", type="phone")])
    st = Store(tmp_path / "t.db")
    s = CallSession(form)
    s.set_field("phone", "9111111111")
    s.set_field("m2", "9222222222")
    st.add(s)
    assert st.calls_for_phone("9111111111") and st.calls_for_phone("9222222222") == []


# [Important] resume happens only after consent; declining leaves the old application resumable
def test_resume_waits_for_consent(client, monkeypatch):
    monkeypatch.setenv("BOLO_REQUIRE_CONSENT", "1")
    old = CallSession(load_form("delivery_partner_v1"), caller="9876543210")
    old.set_field("full_name", "Ravi")
    old.confirm_field("full_name")
    old.status = "ended"
    api.state.store.add(old)
    api.state.store.close(old.id)
    cid = client.post("/api/calls", json={"form_id": "delivery_partner_v1", "caller": "9876543210"}).json()["call_id"]
    s = api.state.calls[cid].session
    assert s.fields["full_name"].value is None
    assert api.state.store.load_snapshot(old.id)["status"] == "ended"
    from bolo.tools import run_tool

    run_tool(s, "record_consent", {"agreed": True})
    assert s.fields["full_name"].value == "Ravi"
    assert api.state.store.load_snapshot(old.id)["status"] == "resumed"


# [Important] no "deleted" SMS to demo numbers
def test_deleted_sms_not_sent_to_demo_number(tmp_path):
    import sqlite3

    from bolo.accounts import Accounts
    from bolo.applicants import ApplicantService

    st = Store(tmp_path / "t.db")
    sent = []
    acc = Accounts(st.db, deliver=lambda *a: sent.append(a) or {"sent": True})
    svc = ApplicantService(st, acc, deliver=lambda *a: sent.append(a) or {"sent": True})
    s = CallSession(load_form("delivery_partner_v1"), caller="9000000001")
    s.status = "submitted"
    st.add(s)
    svc.start_delete("9000000001", "en")
    assert svc.confirm_delete("9000000001", "123456", "en") == {"deleted": 1}
    assert sent == []


# [Important] menu: common words inside a sentence are not menu numbers
def test_menu_names_beat_number_words():
    fs = menu.menu_forms()
    swift = next(f for f in fs if f.form_id == "delivery_partner_v1")
    course = next(f for f in fs if f.form_id == "course_admission_v1")
    assert menu.match_choice("mujhe delivery job do", fs) is swift
    assert menu.match_choice("ek minute, delivery", fs) is swift
    assert menu.match_choice("wait a second, course", fs) is course
    assert menu.match_choice("do", fs) is fs[1]
