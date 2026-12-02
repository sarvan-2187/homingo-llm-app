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
