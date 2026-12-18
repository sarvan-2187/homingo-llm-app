import pytest
from fastapi.testclient import TestClient

from bolo import api, schema
from bolo.store import Store

from .fakes import fake_router, text

SWIFT, NEST, SUPER = "admin@swiftdrop.demo", "admin@nesteasy.demo", "root@bolo.test"
SUPER_PASSWORD = "test-super-password"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setenv("BOLO_SUPERADMIN_EMAIL", SUPER)
    monkeypatch.setenv("BOLO_SUPERADMIN_PASSWORD", SUPER_PASSWORD)
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router([[text("Namaste!")]] * 10)
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def login(c, email):
    pw = SUPER_PASSWORD if email == SUPER else "bolo-demo"
    r = c.post("/api/auth/staff/login", json={"email": email, "password": pw})
    return {"Authorization": f"Bearer {r.json()['token']}"}




def start(c, form_id):
    return c.post("/api/calls", json={"form_id": form_id}).json()["call_id"]


def test_telephony_needs_no_login(client):
    cid = start(client, "delivery_partner_v1")
    assert client.post(f"/api/calls/{cid}/greet").status_code == 200
    assert client.post(f"/api/calls/{cid}/end").status_code == 200
    assert client.get("/api/forms/delivery_partner_v1/hints").status_code == 200


def test_staff_endpoints_need_login(client):
    assert client.get("/api/calls").status_code == 401
    assert client.get("/api/forms").status_code == 401


def test_swiftdrop_sees_only_own_calls_and_forms(client):
    a, b = start(client, "delivery_partner_v1"), start(client, "rental_application_v1")
    h = login(client, SWIFT)
    assert [c["id"] for c in client.get("/api/calls", headers=h).json()] == [a]
    forms = client.get("/api/forms", headers=h).json()
    assert {f["org_id"] for f in forms} == {"swiftdrop"} and all("listed" in f for f in forms)
    hs = login(client, SUPER)
    assert {c["id"] for c in client.get("/api/calls", headers=hs).json()} == {a, b}


def test_other_org_call_is_404(client):
    b = start(client, "rental_application_v1")
    h = login(client, SWIFT)
    assert client.get(f"/api/calls/{b}", headers=h).status_code == 404
    assert client.get(f"/api/calls/{b}/pdf", headers=h).status_code == 404
    assert client.post(f"/api/calls/{b}/officer", headers=h, json={"action": "say", "text": "hi"}).status_code == 404
    assert client.delete(f"/api/calls/{b}", headers=h).status_code == 404
    assert client.get(f"/api/calls/{b}", headers=login(client, NEST)).status_code == 200


def test_staff_cannot_change_line(client):
    h = login(client, SWIFT)
    assert client.put("/api/active-form", headers=h, json={"form_id": "delivery_partner_v1"}).status_code == 403
    assert client.put("/api/active-language", headers=h, json={"language": "ta"}).status_code == 403
    hs = login(client, SUPER)
    assert client.put("/api/active-form", headers=hs, json={"form_id": "delivery_partner_v1"}).status_code == 200
    assert client.get("/api/active-form").status_code == 200


def test_listed_toggle_owner_only(client, tmp_path, monkeypatch):
    import shutil

    monkeypatch.setattr(schema, "FORMS_DIR", tmp_path)
    shutil.copy(schema.Path(api.__file__).resolve().parents[2] / "forms" / "delivery_partner_v1.json", tmp_path)
    assert client.put("/api/forms/delivery_partner_v1/listed", headers=login(client, NEST),
                      json={"listed": False}).status_code == 404
    r = client.put("/api/forms/delivery_partner_v1/listed", headers=login(client, SWIFT), json={"listed": False})
    assert r.status_code == 200 and schema.load_form("delivery_partner_v1").listed is False


def test_form_settings_scoped(client):
    h = login(client, SWIFT)
    assert client.put("/api/forms/rental_application_v1/watch", headers=h,
                      json={"url": "https://x.in"}).status_code == 404
    assert client.get("/api/forms/rental_application_v1/knowledge", headers=h).status_code == 404


def test_import_owned_by_importer_and_line_unchanged(client, monkeypatch):
    from bolo import formimport

    seen = {}

    def fake_import(url, organisation=None, org_id="bolo", make_live=True):
        seen.update(org_id=org_id, make_live=make_live, organisation=organisation)
        return {"form_id": "x_v1", "title": "X", "organisation": organisation, "fields": [], "typing": True,
                "skipped": []}

    monkeypatch.setattr(formimport, "import_form", fake_import)
    r = client.post("/api/forms/from-url", headers=login(client, SWIFT), json={"url": "https://tally.so/r/abc"})
    assert r.status_code == 200
    assert seen == {"org_id": "swiftdrop", "make_live": False, "organisation": "SwiftDrop"}


def test_ws_filters_other_org(client):
    h = login(client, SWIFT)
    tok = h["Authorization"][7:]
    with client.websocket_connect(f"/ws?token={tok}") as ws:
        start(client, "rental_application_v1")
        a = start(client, "delivery_partner_v1")
        ev = ws.receive_json()
        assert ev["type"] == "call_started" and ev["call_id"] == a


def test_ws_bad_token_closed(client):
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws?token=nope") as ws:
            ws.receive_json()
