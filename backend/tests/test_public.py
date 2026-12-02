import pytest
from fastapi.testclient import TestClient

from bolo import api, schema
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store

from .fakes import fake_router


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setenv("BOLO_PHONE", "+91 80 1234 5678")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router, api.state.translate_router = fake_router([]), fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def submitted(form_id, caller, ref):
    s = CallSession(load_form(form_id), caller=caller)
    s.status, s.reference, s.language = "submitted", ref, "en"
    api.state.store.add(s)
    return s


def me(c, phone="9000000001"):
    tok = c.post("/api/auth/applicant/login", json={"phone": phone, "code": "123456"}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def test_directory_lists_open_forms(client):
    d = client.get("/api/public/directory").json()
    assert d["phone"] == "+91 80 1234 5678" and d["line"] == schema.get_active_form_id()
    orgs = {o["org_id"]: o for o in d["orgs"]}
    assert {"swiftdrop", "nesteasy", "skillup"} <= set(orgs)
    swift = orgs["swiftdrop"]
    assert swift["name"] == "SwiftDrop"
    f = swift["forms"][0]
    assert f["form_id"] == "delivery_partner_v1" and f["questions"] and "en" in f["languages"]
    assert any("Driving licence" in k for k in f["keep_ready"])
    ids = [f["form_id"] for o in d["orgs"] for f in o["forms"]]
    assert "scholarship_v1" not in ids  # unlisted
    assert "calls" not in str(d)


def test_directory_open_on_network():
    assert api.lan_allowed("10.0.0.7", "/api/public/directory")


def test_me_needs_applicant_token(client):
    assert client.get("/api/me/applications").status_code == 401
    staff = client.post("/api/auth/staff/login", json={"email": "admin@swiftdrop.demo",
                                                       "password": "bolo-demo"}).json()["token"]
    assert client.get("/api/me/applications", headers={"Authorization": f"Bearer {staff}"}).status_code == 401


def test_me_lists_only_own_phone(client):
    mine = submitted("delivery_partner_v1", "9000000001", "BOLO-MINE")
    submitted("rental_application_v1", "9000000002", "BOLO-OTHER")
    apps = client.get("/api/me/applications", headers=me(client)).json()
    assert [a["call_id"] for a in apps] == [mine.id]
    assert apps[0]["pdf_url"] == f"/api/me/applications/{mine.id}/pdf" and apps[0]["org_name"] == "SwiftDrop"


def test_me_pdf_other_phone_404(client):
    mine = submitted("delivery_partner_v1", "9000000001", "BOLO-MINE")
    other = submitted("rental_application_v1", "9000000002", "BOLO-OTHER")
    h = me(client)
    assert client.get(f"/api/me/applications/{mine.id}/pdf", headers=h).content.startswith(b"%PDF")
    assert client.get(f"/api/me/applications/{other.id}/pdf", headers=h).status_code == 404


def test_me_delete_flow_kills_token(client):
    submitted("delivery_partner_v1", "9000000001", "BOLO-MINE")
    h = me(client)
    r = client.post("/api/me/delete", headers=h, json={})
    assert r.json() == {"sent": True, "count": 1}
    assert client.post("/api/me/delete", headers=h, json={"code": "000000"}).status_code == 422
    assert client.post("/api/me/delete", headers=h, json={"code": "123456"}).json() == {"deleted": 1}
    assert client.get("/api/me/applications", headers=h).status_code == 401


def test_deleted_call_pdf_gone_for_staff(client):
    from bolo.api import LiveCall

    s = submitted("delivery_partner_v1", "9000000001", "BOLO-MINE")
    api.state.calls[s.id] = LiveCall(session=s, agent=None)  # still in memory after the call
    h = me(client)
    client.post("/api/me/delete", headers=h, json={})
    client.post("/api/me/delete", headers=h, json={"code": "123456"})
    staff = client.post("/api/auth/staff/login", json={"email": "admin@swiftdrop.demo",
                                                       "password": "bolo-demo"}).json()["token"]
    hs = {"Authorization": f"Bearer {staff}"}
    assert client.get(f"/api/calls/{s.id}/pdf", headers=hs).status_code == 404
    assert client.get(f"/api/calls/{s.id}", headers=hs).json()["status"] == "deleted"


def test_directory_menu_digits(client):
    from bolo import menu

    schema.set_active_form_id(schema.MENU_FORM)
    d = client.get("/api/public/directory").json()
    digits = {f["form_id"]: f["menu_digit"] for o in d["orgs"] for f in o["forms"]}
    for i, f in enumerate(menu.menu_forms(), 1):
        assert digits[f.form_id] == i
    assert d["line"] == "__menu__"


def test_track_by_reference(client):
    s = submitted("delivery_partner_v1", "9000000001", "BOLO-261202-AB12")
    api.state.store.set_org_status(s.id, "needs_document", "Driving licence", "admin@swiftdrop.demo", when=1000.0)
    r = client.get("/api/public/track/bolo-261202-ab12")  # any case, from another device
    assert r.status_code == 200
    d = r.json()
    assert d["reference"] == "BOLO-261202-AB12" and d["org_name"] == "SwiftDrop"
    assert d["status"] == "needs_document" and d["reason"] == "Driving licence"
    assert d["history"][-1]["status"] == "needs_document" and d["history"][-1]["at"] == 1000.0
    assert "by" not in d["history"][-1]
    for secret in ("9000000001", "fields", "transcript", "caller"):
        assert secret not in r.text
    assert api.lan_allowed("10.0.0.5", "/api/public/track/X")


def test_track_unknown_or_deleted_is_404(client):
    assert client.get("/api/public/track/BOLO-NOPE").status_code == 404
    s = submitted("delivery_partner_v1", "9000000001", "BOLO-261202-DE11")
    api.state.store.stub_deleted(s.id)
    assert client.get("/api/public/track/BOLO-261202-DE11").status_code == 404


def test_track_new_submission_is_received(client):
    submitted("rental_application_v1", "9000000002", "BOLO-261202-NEW1")
    d = client.get("/api/public/track/BOLO-261202-NEW1").json()
    assert d["status"] == "received" and d["history"] == []
