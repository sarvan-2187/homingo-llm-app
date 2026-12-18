"""Measured numbers: turn latency from both sides, failovers, outcomes and corrections."""

import pytest
from fastapi.testclient import TestClient

from bolo import api
from bolo.metrics import Metrics, percentile
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store

from .fakes import fake_router, text


def test_percentile():
    assert percentile([], 50) is None
    assert percentile([1, 2, 3, 4], 50) == 2 and percentile([1, 2, 3, 4], 95) == 4
    assert percentile(range(1, 101), 95) == 95


def test_corrections_counted():
    s = CallSession(load_form("delivery_partner_v1"))
    s.set_field("full_name", "Ravi Kumar")
    s.set_field("full_name", "Ravi Kumar")  # same answer again is not a correction
    s.set_field("full_name", "Ravi Kumaran")
    assert s.snapshot()["corrections"] == {"full_name": 1}


def _call(store, status, consent=True, outcome=None, lang="hi", started=1000.0, ended=1100.0):
    s = CallSession(load_form("delivery_partner_v1"))
    s.language, s.started_at = lang, started
    if consent:
        s.consent_at = started + 5
    if status == "declined":
        s.decline(outcome or "refused")
    else:
        s.status = status
    s.ended_at = ended
    store.add(s)
    return s


def test_summary_outcomes_and_rates(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_REQUIRE_CONSENT", "1")
    store = Store(tmp_path / "t.db")
    m = Metrics(store.db, clock=lambda: 2000.0)
    _call(store, "submitted", ended=1100)
    _call(store, "submitted", ended=1200)
    _call(store, "ended")                                     # consented, never submitted
    _call(store, "declined", consent=False)                   # said no
    _call(store, "declined", consent=False, outcome="hung_up")
    sm = m.summary(None)["calls"]
    assert sm["total"] == 5 and sm["consented"] == 3
    assert sm["outcomes"] == {"submitted": 2, "abandoned": 1, "declined_consent": 1, "hung_up_before_consent": 1}
    assert sm["completion_rate"] == round(2 / 3, 3) and sm["consent_rate"] == 0.6
    assert sm["submitted_duration_s"] == {"n": 2, "p50": 100.0, "p95": 200.0}
    assert m.summary("someone_else")["calls"]["total"] == 0  # scoped to the organisation


def test_turn_metrics_summary(tmp_path):
    store = Store(tmp_path / "t.db")
    m = Metrics(store.db, clock=lambda: 2000.0)
    s = _call(store, "submitted")
    for ms in (800, 900, 1000, 3000):
        m.record_turn(s, "voice", stt_ms=200, first_text_ms=ms - 300, first_audio_ms=ms, total_ms=ms)
    m.record_turn(s, "backend", first_text_ms=400, total_ms=900, provider="gemini", rounds=1, failovers=0)
    m.record_turn(s, "backend", first_text_ms=1400, total_ms=2000, provider="groq", rounds=2, failovers=1)
    t = m.summary(None)["turns"]
    assert t["voice"]["end_of_speech_to_first_audio_ms"] == {"n": 4, "p50": 900.0, "p95": 3000.0}
    assert t["backend"]["failover_rate"] == 0.5 and t["backend"]["providers"] == {"gemini": 1, "groq": 1}
    assert t["backend"]["ai_rounds_per_turn"] == 1.5
    assert m.summary(None)["by_language"]["hi"]["end_of_speech_to_first_audio_ms"]["n"] == 4


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router([[text("Namaste!")]] * 10)
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def test_api_records_and_reports(client):
    cid = client.post("/api/calls", json={"form_id": "delivery_partner_v1"}).json()["call_id"]
    client.post(f"/api/calls/{cid}/greet")
    client.post(f"/api/calls/{cid}/turn", json={"text": "haan"})
    assert client.post(f"/api/calls/{cid}/timing", json={"stt_ms": 250, "first_text_ms": 700,
                                                         "first_audio_ms": 1100}).status_code == 200
    assert client.post(f"/api/calls/{cid}/timing", json={"first_audio_ms": -5}).status_code == 200  # dropped
    assert client.get("/api/metrics").status_code == 401
    r = client.post("/api/auth/staff/login", json={"email": "admin@swiftdrop.demo", "password": "bolo-demo"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    t = client.get("/api/metrics", headers=h).json()["turns"]
    assert t["backend"]["turns"] == 2 and t["backend"]["first_text_ms"]["n"] == 2
    assert t["voice"]["end_of_speech_to_first_audio_ms"] == {"n": 1, "p50": 1100.0, "p95": 1100.0}
    r = client.post("/api/auth/staff/login", json={"email": "admin@nesteasy.demo", "password": "bolo-demo"})
    other = client.get("/api/metrics", headers={"Authorization": f"Bearer {r.json()['token']}"}).json()
    assert other["turns"]["backend"]["turns"] == 0  # another organisation sees none of it
