import pytest
from fastapi.testclient import TestClient

from bolo import api, sms
from bolo.outputs import receipt_text
from bolo.schema import load_form
from bolo.session import CallSession
from bolo.store import Store

from .fakes import fake_router, text


@pytest.mark.parametrize("lang", sms.LANGS)
def test_every_template_has_fraud_line_and_fits(lang):
    texts = [sms.code_text(lang, "482913"), sms.delete_code_text(lang, "482913"), sms.deleted_text(lang)]
    texts += [sms.status_text(lang, "SwiftDrop", "BOLO-7K2Q", st, "Aadhaar photo" if st == "needs_document" else None)
              for st in sms.STATUSES]
    for t in texts:
        assert t.endswith(sms.FRAUD_LINE[lang]), t
        assert len(t) <= 140, (len(t), t)
    assert "482913" in texts[0] and "Do not share this code" in texts[0]
    assert "482913" in texts[1] and "Do not share this code" in texts[1]


def test_status_text_has_org_ref_reason():
    t = sms.status_text("en", "SwiftDrop", "BOLO-7K2Q", "needs_document", "Aadhaar photo")
    assert "SwiftDrop" in t and "BOLO-7K2Q" in t and "Aadhaar photo" in t


def test_unknown_lang_is_english():
    assert sms.status_text("fr", "X", "R", "approved").endswith(sms.FRAUD_LINE["en"])


def test_receipt_has_fraud_line():
    s = CallSession(load_form("scholarship_v1"))
    s.language, s.reference = "hi", "BOLO-ABCD"
    assert receipt_text(s).endswith(sms.FRAUD_LINE["hi"])


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_AUTH", "1")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router([[text("ok")]] * 5)
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def _submitted(lang="hi", form_id="delivery_partner_v1"):
    s = CallSession(load_form(form_id), caller="9876543210")
    s.language = lang
    s.status, s.reference = "submitted", "BOLO-TEST"
    api.state.store.add(s)
    api.state.store.close(s.id)
    return s.id


def _h(c, email="admin@swiftdrop.demo"):
    tok = c.post("/api/auth/staff/login", json={"email": email, "password": "bolo-demo"}).json()["token"]
    return {"Authorization": f"Bearer {tok}"}


def test_status_route_sets_and_sends(client, monkeypatch):
    from bolo import notify

    sent = []
    monkeypatch.setattr(notify, "deliver", lambda to, body, ref, *a, **k: sent.append((to, body)) or {"sent": True})
    cid = _submitted()
    r = client.put(f"/api/calls/{cid}/status", headers=_h(client), json={"status": "approved"})
    assert r.status_code == 200 and r.json()["status"] == "approved"
    snap = client.get(f"/api/calls/{cid}", headers=_h(client)).json()
    assert snap["org_status"] == "approved" and snap["status_history"][-1]["by"] == "admin@swiftdrop.demo"
    assert sent and sent[0][0] == "9876543210" and sent[0][1].endswith(sms.FRAUD_LINE["hi"])


def test_status_route_errors(client, monkeypatch):
    from bolo import notify

    monkeypatch.setattr(notify, "deliver", lambda *a, **k: {"sent": True})
    cid = _submitted()
    h = _h(client)
    assert client.put(f"/api/calls/{cid}/status", headers=h, json={"status": "needs_document"}).status_code == 422
    assert client.put(f"/api/calls/{cid}/status", headers=h, json={"status": "maybe"}).status_code == 422
    other = _submitted(form_id="rental_application_v1")
    assert client.put(f"/api/calls/{other}/status", headers=h, json={"status": "approved"}).status_code == 404
    live = CallSession(load_form("delivery_partner_v1"))
    api.state.store.add(live)
    assert client.put(f"/api/calls/{live.id}/status", headers=h, json={"status": "approved"}).status_code == 409


@pytest.mark.parametrize("lang", sms.LANGS)
def test_receipt_with_long_title_fits_two_parts(lang):
    s = CallSession(load_form("scholarship_v1"))
    s.form = s.form.model_copy(update={"title": "Post Matric Scholarship for Minority Students 2026"})
    s.language, s.reference = lang, "BOLO-ABCD"
    t = receipt_text(s)
    assert len(t) <= 140 and t.endswith(sms.FRAUD_LINE[lang]) and "BOLO-ABCD" in t


def test_status_sms_never_to_demo_number(client, monkeypatch):
    from bolo import notify

    sent = []
    monkeypatch.setattr(notify, "deliver", lambda *a, **k: sent.append(a) or {"sent": True})
    s = CallSession(load_form("delivery_partner_v1"), caller="9000000001")
    s.status, s.reference = "submitted", "BOLO-D"
    api.state.store.add(s)
    r = client.put(f"/api/calls/{s.id}/status", headers=_h(client), json={"status": "approved"})
    assert r.status_code == 200 and sent == [] and r.json()["sms"]["reason"].startswith("demo number")
