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


REQUIRED = ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "OLOSTEP_API_KEY", "CRUSTDATA_API_KEY")


def _all_keys(monkeypatch):
    for k in REQUIRED:
        monkeypatch.setenv(k, "test-key")


def test_hosted_mode_needs_every_key_except_anthropic(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_HOSTED", "1")
    monkeypatch.setenv("BOLO_AUTH", "1")
    _all_keys(monkeypatch)
    monkeypatch.delenv("CRUSTDATA_API_KEY")
    monkeypatch.setenv("OLOSTEP_API_KEY", "  ")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router, api.state.translate_router = fake_router([]), fake_router()
    with pytest.raises(RuntimeError) as err:
        with TestClient(api.app):
            pass
    assert "CRUSTDATA_API_KEY" in str(err.value) and "OLOSTEP_API_KEY" in str(err.value)
    assert "ANTHROPIC" not in str(err.value) and "GEMINI_API_KEY" not in str(err.value)
    api.state.router = api.state.translate_router = None


def test_hosted_staff_pages_still_need_sign_in(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_HOSTED", "1")
    _all_keys(monkeypatch)
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router, api.state.translate_router = fake_router([]), fake_router()
    with TestClient(api.app) as c:
        assert c.get("/api/calls", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 401
        assert c.get("/api/public/directory", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 200
    api.state.router = api.state.translate_router = None


def test_cors_origins_tolerate_slashes_and_spaces(monkeypatch):
    monkeypatch.setenv("BOLO_CORS", " https://bolo-agent.vercel.app/ , http://localhost:3000/")
    assert api.cors_origins() == ["https://bolo-agent.vercel.app", "http://localhost:3000"]
    monkeypatch.delenv("BOLO_CORS")
    assert api.cors_origins() == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_ping_for_uptime_monitors(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router, api.state.translate_router = fake_router([]), fake_router()
    with TestClient(api.app) as c:
        r = c.get("/api/ping")
        assert r.status_code == 200 and r.json() == {"ok": True}
        assert c.head("/api/ping").status_code == 200  # UptimeRobot's HEAD checks
        assert c.head("/api/health").status_code == 200
    api.state.router = api.state.translate_router = None
