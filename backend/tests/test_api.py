import pytest
from fastapi.testclient import TestClient

from bolo import api
from bolo.store import Store

from .fakes import fake_router, text, tool

FIELDS = {
    "full_name": "Priya Kumari", "dob": "2005-03-14", "gender": "female", "phone": "9876543210",
    "aadhaar_last4": "4321", "category": "OBC", "annual_income": "120000",
    "institution": "Govt Arts College", "course": "BA first year", "district": "Madurai",
}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    script = [[text("Namaste! Aapka naam kya hai?")]]
    # one model call that saves + confirms everything, one that submits, one that speaks
    script.append([tool("set_language", language="hi")]
                  + [tool("set_field", field_id=k, value=v, confidence=0.9) for k, v in FIELDS.items()]
                  + [tool("confirm_field", field_id=k) for k in FIELDS])
    script.append([tool("submit_form")])
    script.append([text("Aapka form jama ho gaya.")])
    api.state.router = fake_router(script)
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def test_full_call(client):
    assert len(client.get("/api/forms").json()) >= 2
    call_id = client.post("/api/calls", json={"form_id": "scholarship_v1"}).json()["call_id"]

    with client.websocket_connect(f"/ws/calls/{call_id}") as ws:
        r = client.post(f"/api/calls/{call_id}/greet")
        assert "Namaste" in r.text

        r = client.post(f"/api/calls/{call_id}/turn", json={"text": "Priya Kumari, sab details le lo"})
        assert "jama ho gaya" in r.text

        kinds = set()
        for _ in range(60):
            ev = ws.receive_json()
            kinds.add(ev["type"])
            if ev["type"] == "receipt":
                assert "BOLO-" in ev["body"] and ev["to"] == "+919876543210"
                break
        assert {"field", "submitted", "receipt", "transcript"} <= kinds

    snap = client.get(f"/api/calls/{call_id}").json()
    assert snap["status"] == "submitted" and snap["reference"].startswith("BOLO-")
    assert all(f["confirmed"] for f in snap["fields"])

    assert client.get(f"/api/calls/{call_id}/pdf").content.startswith(b"%PDF")
    assert client.post(f"/api/calls/{call_id}/end").json()["status"] == "submitted"
    assert any(c["id"] == call_id for c in client.get("/api/calls").json())


def test_unknown_form_404(client):
    assert client.post("/api/calls", json={"form_id": "nope"}).status_code == 404


def test_stale_active_calls_closed_on_startup(tmp_path):
    import json as _json

    from bolo.schema import load_form
    from bolo.session import CallSession

    s1 = Store(tmp_path / "s.db")
    call = CallSession(load_form("scholarship_v1"))
    s1.add(call)                        # saved as active, then the "server dies"
    s2 = Store(tmp_path / "s.db")       # restart
    snap = s2.load_snapshot(call.id)
    assert snap["status"] == "ended" and snap["ended_at"]


def test_active_form_drives_new_calls(client, tmp_path, monkeypatch):
    from bolo import schema

    monkeypatch.setattr(schema, "_ACTIVE_FILE", tmp_path / ".active")
    listed = {f["form_id"] for f in client.get("/api/forms").json()}
    assert "delivery_partner_v1" in listed and "scholarship_v1" not in listed   # government form hidden
    assert client.get("/api/active-form").json()["form_id"] == "delivery_partner_v1"
    assert client.put("/api/active-form", json={"form_id": "rental_application_v1"}).status_code == 200
    snap = client.post("/api/calls", json={}).json()["snapshot"]
    assert snap["form_id"] == "rental_application_v1"
    assert client.put("/api/active-form", json={"form_id": "nope"}).status_code == 404


def test_delete_call(client):
    cid = client.post("/api/calls", json={}).json()["call_id"]
    assert client.delete(f"/api/calls/{cid}").json() == {"deleted": cid}
    assert client.get(f"/api/calls/{cid}").status_code == 404
    assert all(c["id"] != cid for c in client.get("/api/calls").json())
    assert client.delete(f"/api/calls/{cid}").status_code == 404


def test_blank_form_pdf(client):
    r = client.get("/api/forms/delivery_partner_v1/pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
