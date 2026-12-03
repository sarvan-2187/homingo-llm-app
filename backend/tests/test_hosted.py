import pytest
from fastapi.testclient import TestClient

from bolo import api
from bolo.store import Store

from .fakes import fake_router


def test_tunnel_still_limited_without_hosted_mode(monkeypatch):
    monkeypatch.delenv("BOLO_HOSTED", raising=False)
    assert not api.lan_allowed("10.0.0.9", "/api/calls", forwarded=True)


def test_hosted_mode_allows_site_requests_through_the_proxy(monkeypatch):
    monkeypatch.setenv("BOLO_HOSTED", "1")
    for path in ("/api/calls", "/api/forms", "/ws", "/api/auth/staff/login", "/u/abc"):
        assert api.lan_allowed("10.0.0.9", path, forwarded=True)


def test_hosted_mode_refuses_to_start_without_sign_in(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_HOSTED", "1")
    monkeypatch.setenv("BOLO_AUTH", "0")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router, api.state.translate_router = fake_router([]), fake_router()
    with pytest.raises(RuntimeError, match="BOLO_AUTH"):
        with TestClient(api.app):
            pass
    api.state.router = api.state.translate_router = None


def test_hosted_staff_pages_still_need_sign_in(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_HOSTED", "1")
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router, api.state.translate_router = fake_router([]), fake_router()
    with TestClient(api.app) as c:
        assert c.get("/api/calls", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 401
        assert c.get("/api/public/directory", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 200
    api.state.router = api.state.translate_router = None
