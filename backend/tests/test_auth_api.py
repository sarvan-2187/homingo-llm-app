import pytest
from fastapi.testclient import TestClient

from bolo import api
from bolo.store import Store

from .fakes import fake_router


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router([])
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def login(c, email="admin@swiftdrop.demo"):
    r = c.post("/api/auth/staff/login", json={"email": email, "password": "bolo-demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_staff_login_and_me(client):
    r = client.post("/api/auth/staff/login", json={"email": "admin@swiftdrop.demo", "password": "bolo-demo"})
    body = r.json()
    assert body["role"] == "staff" and body["org_id"] == "swiftdrop" and body["org_name"] == "SwiftDrop"
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"}).json()
    assert me["kind"] == "staff" and me["org_id"] == "swiftdrop" and me["org_name"] == "SwiftDrop"


def test_bad_login_401(client):
    assert client.post("/api/auth/staff/login", json={"email": "admin@swiftdrop.demo",
                                                      "password": "x"}).status_code == 401


def test_applicant_code_login_demo(client):
    assert client.post("/api/auth/applicant/code", json={"phone": "9000000001"}).json() == {"sent": True,
                                                                                            "demo": True}
    r = client.post("/api/auth/applicant/login", json={"phone": "+91 90000 00001", "code": "123456"})
    assert r.status_code == 200 and r.json()["phone"] == "9000000001"
    assert client.post("/api/auth/applicant/login", json={"phone": "9000000001",
                                                          "code": "999999"}).status_code == 401


def test_code_rate_limit_429(client, monkeypatch):
    from bolo import notify

    monkeypatch.setattr(notify, "deliver", lambda *a, **k: {"sent": True})
    for _ in range(5):
        client.post("/api/auth/applicant/code", json={"phone": "9876543210"})
    assert client.post("/api/auth/applicant/code", json={"phone": "9876543210"}).status_code == 429


def test_me_without_token_401(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer nope"}).status_code == 401


def test_logout(client):
    h = login(client)
    assert client.post("/api/auth/logout", headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_demo_endpoint_lists_accounts(client):
    d = client.get("/api/auth/demo").json()
    assert {s["email"] for s in d["staff"]} >= {"admin@swiftdrop.demo"}
    assert all(s["role"] != "superadmin" for s in d["staff"])
    assert d["password"] == "bolo-demo" and d["code"] == "123456" and "9000000001" in d["applicants"]


def test_lan_rule():
    assert api.lan_allowed("192.168.1.5", "/api/auth/staff/login")
    assert api.lan_allowed("192.168.1.5", "/api/me/applications")
    assert api.lan_allowed("192.168.1.5", "/api/public/directory")
    assert not api.lan_allowed("192.168.1.5", "/api/calls")


def test_code_without_sms_channel_503(client, monkeypatch):
    from bolo import notify

    monkeypatch.setattr(notify, "deliver", lambda *a, **k: {"sent": False, "reason": "demo mode: not sent"})
    r = client.post("/api/auth/applicant/code", json={"phone": "9876543210"})
    assert r.status_code == 503 and "SMS" in r.json()["detail"]
