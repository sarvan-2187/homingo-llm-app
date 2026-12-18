"""Judges' findings: no public super-admin, call endpoints need a token, nothing stored before consent."""

import json

import pytest
from fastapi.testclient import TestClient

from bolo import api
from bolo.store import Store

from .fakes import fake_router, text

SERVICE = {"Authorization": "Bearer svc-token-for-tests"}


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    """The public server: BOLO_HOSTED=1, sign-in on, a service token for the voice bot and filler."""
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setenv("BOLO_HOSTED", "1")
    monkeypatch.setenv("BOLO_SERVICE_TOKEN", "svc-token-for-tests")
    monkeypatch.setenv("BOLO_SUPERADMIN_EMAIL", "root@bolo.test")
    monkeypatch.setenv("BOLO_SUPERADMIN_PASSWORD", "test-super-password")
    for k in api.HOSTED_REQUIRED_KEYS:
        monkeypatch.setenv(k, "x")
    db = tmp_path / "t.db"
    monkeypatch.setattr(api, "Store", lambda: Store(db))
    api.state.router = fake_router([[text("Namaste!")]] * 20)
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        c.db_path = db
        yield c
    api.state.router = api.state.translate_router = None


def login(c, email, pw="bolo-demo"):
    r = c.post("/api/auth/staff/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def start(c, headers=SERVICE, **body):
    return c.post("/api/calls", json={"form_id": "delivery_partner_v1", **body}, headers=headers)


# ---- super-admin ----
def test_old_demo_superadmin_cannot_sign_in(hosted):
    r = hosted.post("/api/auth/staff/login", json={"email": "super@bolo.demo", "password": "bolo-demo"})
    assert r.status_code == 401
    assert all(s["role"] != "superadmin" for s in hosted.get("/api/auth/demo").json()["staff"])


def test_superadmin_from_settings(hosted):
    h = login(hosted, "root@bolo.test", "test-super-password")
    assert hosted.get("/api/backup", headers=h).status_code == 200


# ---- call endpoints ----
def test_call_endpoints_refuse_strangers(hosted):
    assert start(hosted, headers={}).status_code == 401
    assert start(hosted, headers={"Authorization": "Bearer wrong"}).status_code == 401
    cid = start(hosted).json()["call_id"]
    for method, path, body in [("post", "greet", None), ("post", "turn", {"text": "hi"}),
                               ("get", "brief", None), ("post", "typed", {"status": "typed"}),
                               ("post", "end", None)]:
        r = getattr(hosted, method)(f"/api/calls/{cid}/{path}", **({"json": body} if body else {}))
        assert r.status_code == 401, path
    assert hosted.post("/api/builder/calls", json={}).status_code == 401
    assert hosted.get("/api/missed-call", params={"number": "9876543210"}).status_code == 401
    assert hosted.put("/api/public-url", json={"url": "https://evil.example"}).status_code == 401


def test_service_token_runs_a_call(hosted):
    cid = start(hosted).json()["call_id"]
    assert hosted.post(f"/api/calls/{cid}/greet", headers=SERVICE).status_code == 200
    assert hosted.post(f"/api/calls/{cid}/turn", headers=SERVICE, json={"text": "haan"}).status_code == 200
    assert hosted.get(f"/api/calls/{cid}/brief", headers=SERVICE).json()["id"] == cid
    assert hosted.post(f"/api/calls/{cid}/typed", headers=SERVICE, json={"status": "typed"}).status_code == 200
    assert hosted.post(f"/api/calls/{cid}/end", headers=SERVICE).status_code == 200


def test_tunnelled_localhost_is_not_trusted(hosted, monkeypatch):
    monkeypatch.setenv("BOLO_HOSTED", "0")  # a laptop: this machine is trusted, a tunnel is not
    assert start(hosted, headers={}).status_code == 200
    assert start(hosted, headers={"X-Forwarded-For": "203.0.113.9"}).status_code in (401, 403)


def test_staff_only_their_own_calls(hosted):
    swift, nest = login(hosted, "admin@swiftdrop.demo"), login(hosted, "admin@nesteasy.demo")
    assert start(hosted, headers=nest).status_code == 403  # SwiftDrop's form
    r = start(hosted, headers=swift, caller="9876543210")
    assert r.status_code == 200
    cid = r.json()["call_id"]
    assert api.state.calls[cid].session.caller is None  # staff cannot pose as an applicant's number
    assert hosted.post(f"/api/calls/{cid}/greet", headers=nest).status_code == 404
    assert hosted.post(f"/api/calls/{cid}/greet", headers=swift).status_code == 200
    assert hosted.put("/api/public-url", headers=swift, json={"url": "https://x.example"}).status_code == 403


def test_too_many_live_calls(hosted, monkeypatch):
    monkeypatch.setenv("BOLO_MAX_LIVE_CALLS", "2")
    assert start(hosted).status_code == 200 and start(hosted).status_code == 200
    assert start(hosted).status_code == 429


# ---- consent ----
@pytest.fixture
def consent(monkeypatch):
    monkeypatch.setenv("BOLO_REQUIRE_CONSENT", "1")


def rows(c):
    import sqlite3

    db = sqlite3.connect(c.db_path)
    return [json.loads(r[0]) for r in db.execute("SELECT snapshot FROM calls")]


def test_nothing_stored_before_consent(hosted, consent):
    cid = start(hosted, caller="9876543210").json()["call_id"]
    hosted.post(f"/api/calls/{cid}/greet", headers=SERVICE)
    hosted.post(f"/api/calls/{cid}/turn", headers=SERVICE, json={"text": "mera naam Ravi hai"})
    assert rows(hosted) == []  # not in the database, so not in any backup either
    snap = hosted.get(f"/api/calls/{cid}", headers=login(hosted, "admin@swiftdrop.demo")).json()
    assert snap["awaiting_consent"] is True and snap["caller"] is None and snap["transcript"] == []


def test_consent_then_stored(hosted, consent):
    cid = start(hosted, caller="9876543210").json()["call_id"]
    s = api.state.calls[cid].session
    s.add_line("caller", "haan")
    s.give_consent()
    api.state.store.save(s)
    (row,) = rows(hosted)
    assert row["caller"] == "9876543210" and row["awaiting_consent"] is False


def test_hang_up_before_consent_keeps_only_a_stub(hosted, consent):
    cid = start(hosted, caller="9876543210").json()["call_id"]
    hosted.post(f"/api/calls/{cid}/turn", headers=SERVICE, json={"text": "mera naam Ravi hai"})
    hosted.post(f"/api/calls/{cid}/end", headers=SERVICE)
    (row,) = rows(hosted)
    assert row["status"] == "declined" and row["consent_outcome"] == "hung_up"
    assert row["caller"] is None and row["transcript"] == []


def test_transcript_not_broadcast_before_consent(consent):
    from bolo.events import EventBus
    from bolo.schema import load_form
    from bolo.session import CallSession

    bus = EventBus()
    s = CallSession(load_form("delivery_partner_v1"), caller="9876543210", bus=bus)
    q = bus.subscribe(s.id)
    s.add_line("caller", "mera naam Ravi hai")
    assert q.empty()
    s.give_consent()
    s.add_line("caller", "haan")
    kinds = []
    while not q.empty():
        kinds.append(q.get_nowait()["type"])
    assert kinds == ["consent", "transcript"]
