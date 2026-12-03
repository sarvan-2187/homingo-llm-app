"""DPDP basics: applications are deleted after BOLO_RETENTION_DAYS, and every staff access is logged."""

import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from bolo import api, privacy
from bolo.accounts import ANON_SUPER, Principal
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store

from .fakes import fake_router

DAY = 86400


def _call(store: Store, *, ended_days_ago: float | None, status: str = "submitted",
          history_days_ago: float | None = None) -> CallSession:
    s = CallSession(load_form("scholarship_v1"), caller="9876543210")
    s.consent_at = 1.0
    s.set_field("full_name", "Priya Kumari", confidence=0.9)
    s.status, s.reference = status, f"BOLO-T-{s.id}"
    now = time.time()
    if ended_days_ago is not None:
        s.started_at = now - ended_days_ago * DAY - 300
        s.ended_at = now - ended_days_ago * DAY
    if history_days_ago is not None:
        s.status_history.append({"status": "approved", "reason": None, "at": now - history_days_ago * DAY,
                                 "by": "staff@x"})
    store.add(s)
    if status != "active":
        store.close(s.id)
    return s


# ---------- auto-delete ----------
def test_old_applications_are_wiped_and_recent_ones_kept(tmp_path):
    store = Store(tmp_path / "p.db")
    log = privacy.AccessLog(store.db)
    old = _call(store, ended_days_ago=200)
    recent = _call(store, ended_days_ago=10)
    live = _call(store, ended_days_ago=None, status="active")
    deleted = privacy.purge_expired(store, log, days=180)
    assert deleted == [old.id]
    gone = store.load_snapshot(old.id)
    assert gone["status"] == "deleted" and gone["fields"] == [] and gone["caller"] is None
    assert store.load_snapshot(recent.id)["fields"][0]["value"] == "Priya Kumari"
    assert store.load_snapshot(live.id)["status"] == "active"
    entry = log.for_call(old.id)[0]
    assert entry["action"] == "auto_delete" and entry["actor"] == "system"


def test_a_recent_staff_decision_keeps_an_old_call(tmp_path):
    store = Store(tmp_path / "p.db")
    s = _call(store, ended_days_ago=200, history_days_ago=5)
    assert privacy.purge_expired(store, privacy.AccessLog(store.db), days=180) == []
    assert store.load_snapshot(s.id)["status"] == "submitted"


def test_retention_zero_turns_auto_delete_off(tmp_path):
    store = Store(tmp_path / "p.db")
    _call(store, ended_days_ago=1000)
    assert privacy.purge_expired(store, privacy.AccessLog(store.db), days=0) == []


def test_already_deleted_calls_are_not_deleted_again(tmp_path):
    store = Store(tmp_path / "p.db")
    log = privacy.AccessLog(store.db)
    s = _call(store, ended_days_ago=200)
    privacy.purge_expired(store, log, days=180)
    assert privacy.purge_expired(store, log, days=180) == []
    assert len(log.for_call(s.id)) == 1


def test_retention_days_from_env(monkeypatch):
    monkeypatch.delenv("BOLO_RETENTION_DAYS", raising=False)
    assert privacy.retention_days() == 180
    monkeypatch.setenv("BOLO_RETENTION_DAYS", "30")
    assert privacy.retention_days() == 30
    monkeypatch.setenv("BOLO_RETENTION_DAYS", "nonsense")
    assert privacy.retention_days() == 180


# ---------- access log ----------
def test_log_records_who_did_what():
    log = privacy.AccessLog(sqlite3.connect(":memory:"))
    staff = Principal("staff", "org1", "asha@org1.in", None)
    log.record(staff, "view", call_id="c1", org_id="org1")
    log.record(ANON_SUPER, "pdf", call_id="c1", org_id="org1")
    entries = log.for_call("c1")
    assert [(e["actor"], e["action"]) for e in entries] == [("local", "pdf"), ("asha@org1.in", "view")]  # newest first
    assert log.recent(org_id="org1")[0]["call_id"] == "c1"
    assert log.recent(org_id="other") == []


def test_listing_is_logged_at_most_once_per_ten_minutes():
    clock = [1000.0]
    log = privacy.AccessLog(sqlite3.connect(":memory:"), clock=lambda: clock[0])
    staff = Principal("staff", "org1", "asha@org1.in", None)
    log.record_list(staff, "org1", 5)
    log.record_list(staff, "org1", 5)
    clock[0] += 601
    log.record_list(staff, "org1", 5)
    assert [e["action"] for e in log.recent(org_id="org1")] == ["list", "list"]


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router()
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def test_viewing_downloading_and_deciding_are_logged(client):
    s = _call(api.state.store, ended_days_ago=1)
    assert client.get(f"/api/calls/{s.id}").status_code == 200
    assert client.get(f"/api/calls/{s.id}/pdf").status_code == 200
    assert client.put(f"/api/calls/{s.id}/status", json={"status": "approved"}).status_code == 200
    actions = [e["action"] for e in client.get(f"/api/calls/{s.id}/access").json()]
    assert actions == ["status:approved", "pdf", "view"]


def test_opening_in_the_dashboard_logs_a_view_and_returns_the_log(client):
    s = _call(api.state.store, ended_days_ago=1)
    out = client.post(f"/api/calls/{s.id}/opened").json()
    assert out[0]["action"] == "view" and out[0]["actor"] == "local"


def test_staff_delete_is_logged(client):
    s = _call(api.state.store, ended_days_ago=1)
    client.delete(f"/api/calls/{s.id}")
    assert api.state.access_log.for_call(s.id)[0]["action"] == "delete"


def test_privacy_status_and_full_log(client):
    s = _call(api.state.store, ended_days_ago=1)
    client.get(f"/api/calls/{s.id}")
    status = client.get("/api/privacy").json()
    assert status["retention_days"] == 180
    assert client.get("/api/access-log").json()[0]["call_id"] == s.id


def test_access_log_is_scoped_to_the_staff_member_org(client, monkeypatch):
    from bolo import auth

    s = _call(api.state.store, ended_days_ago=1)
    other = Principal("staff", "someone-else", "x@else.in", None)
    api.app.dependency_overrides[auth.staff] = lambda: other
    try:
        assert client.get(f"/api/calls/{s.id}/access").status_code == 404
        assert client.post(f"/api/calls/{s.id}/opened").status_code == 404
        assert client.get("/api/access-log").json() == []  # only their own organisation
    finally:
        api.app.dependency_overrides.clear()
