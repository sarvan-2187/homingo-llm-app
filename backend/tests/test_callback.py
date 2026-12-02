import pytest
from fastapi.testclient import TestClient

from bolo import api, callback
from bolo.store import Store

from .fakes import fake_router


def test_call_file_for_softphone():
    text = callback.call_file("9876543210", {"9876543210": "6001"})
    assert "Channel: PJSIP/6001" in text and "Context: internal" in text and "Extension: 9595" in text
    assert "MaxRetries: 1" in text


def test_unknown_number_without_trunk_is_refused(monkeypatch):
    monkeypatch.delenv("BOLO_CALLBACK_TRUNK", raising=False)
    with pytest.raises(callback.CallbackRefused):
        callback.call_file("9000000000", {})
    monkeypatch.setenv("BOLO_CALLBACK_TRUNK", "1")
    assert "Channel: PJSIP/+919000000000@trunk" in callback.call_file("9000000000", {})


def test_schedule_writes_atomically(tmp_path, monkeypatch):
    monkeypatch.setenv("ASTERISK_SPOOL_DIR", str(tmp_path))
    monkeypatch.setenv("BOLO_CALLBACK_MAP", '{"9876543210": "6001"}')
    path = callback.schedule("+91 98765 43210")
    assert path.parent == tmp_path and path.suffix == ".call" and path.read_text().startswith("Channel:")
    assert not list(tmp_path.glob("*.tmp"))


def test_missed_call_endpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    monkeypatch.setenv("ASTERISK_SPOOL_DIR", str(tmp_path / "spool"))
    monkeypatch.setenv("BOLO_CALLBACK_MAP", '{"9876543210": "6001"}')
    api.state.router = fake_router()
    with TestClient(api.app) as c:
        assert c.get("/api/missed-call", params={"number": "9876543210"}).json()["scheduled"] is True
        r = c.get("/api/missed-call", params={"number": "9000000000"}).json()
        assert r["scheduled"] is False and "trunk" in r["reason"]
    api.state.router = None
