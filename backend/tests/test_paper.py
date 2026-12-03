"""Paper forms: a scanned blank form becomes a phone form; a filled one becomes an application after staff review."""

import json
import shutil

import httpx
import pytest
from fastapi.testclient import TestClient

from bolo import api, ocr, schema, webhooks
from bolo.store import Store

from .fakes import fake_router, text

FORM = "scholarship_v1"


def page(*lines):
    return {"pages": [{"w": 1000, "h": 1400, "lines": [
        {"text": t, "score": s, "box": [0, i * 40, 900, i * 40 + 30], "lang": "en", "engine": "pp-ocr"}
        for i, (t, s) in enumerate(lines)]}], "langs": ["en", "hi"]}


FILLED = page(("SCHOLARSHIP APPLICATION", 0.99), ("Student's full name: Priya Kumari", 0.96),
              ("Date of birth: 14/03/2005", 0.93), ("Mobile: 98765 43210", 0.95), ("District: Madurai", 0.41))


@pytest.fixture
def ocr_service(monkeypatch):
    """A fake bolo-ocr on the network."""
    seen = []
    reply = {"body": FILLED}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        assert req.headers["authorization"] == "Bearer tok"
        if req.url.path == "/health":
            return httpx.Response(200, json={"ok": True, "gpu": "NVIDIA GeForce RTX 3050 Laptop GPU",
                                             "languages": ["en", "hi"], "vl": False})
        return httpx.Response(200, json=reply["body"])
    monkeypatch.setenv("OCR_URL", "http://ocr-laptop:8090")
    monkeypatch.setenv("OCR_TOKEN", "tok")
    monkeypatch.setattr(ocr, "TRANSPORT", httpx.MockTransport(handler))
    ocr.reset_cache()
    return {"seen": seen, "reply": reply}


@pytest.fixture
def client(tmp_path, monkeypatch):
    copy = tmp_path / "forms"
    shutil.copytree(schema.FORMS_DIR, copy, ignore=shutil.ignore_patterns(".*", "kb"))
    monkeypatch.setattr(schema, "FORMS_DIR", copy)
    monkeypatch.setattr(webhooks, "_FILE", tmp_path / ".webhooks.json")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router()
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def _script(*replies):
    api.state.router = fake_router([[text(r)] for r in replies])


def upload(client, path, name="form.jpg", data=b"\xff\xd8fakejpeg", **form):
    return client.post(path, files={"file": (name, data, "image/jpeg")}, data=form)


# ---------- reader status ----------
def test_offline_when_not_configured(client, monkeypatch):
    monkeypatch.delenv("OCR_URL", raising=False)
    ocr.reset_cache()
    assert client.get("/api/ocr").json()["online"] is False
    r = upload(client, f"/api/forms/{FORM}/paper/extract")
    assert r.status_code == 503 and "offline" in r.json()["detail"]


def test_status_shows_the_gpu(client, ocr_service):
    st = client.get("/api/ocr").json()
    assert st["online"] is True and "3050" in st["gpu"]


def test_unreachable_laptop_is_offline(client, monkeypatch):
    def down(req):
        raise httpx.ConnectError("no route")
    monkeypatch.setenv("OCR_URL", "http://ocr-laptop:8090")
    monkeypatch.setattr(ocr, "TRANSPORT", httpx.MockTransport(down))
    ocr.reset_cache()
    assert client.get("/api/ocr").json()["online"] is False
    assert upload(client, f"/api/forms/{FORM}/paper/extract").status_code == 503


# ---------- blank form -> phone form ----------
def test_blank_scan_becomes_a_phone_form(client, ocr_service):
    ocr_service["reply"]["body"] = page(("GRAM PANCHAYAT WATER CONNECTION FORM", 0.98), ("Name of applicant", 0.97),
                                        ("Village", 0.95), ("Number of family members", 0.9),
                                        ("Connection type: Domestic / Commercial", 0.92))
    _script(json.dumps({"title": "Water connection", "category": "Services", "fields": [
        {"label": "Name of applicant", "type": "text"}, {"label": "Village", "type": "text"},
        {"label": "Number of family members", "type": "number"},
        {"label": "Connection type", "type": "choice", "options": ["Domestic", "Commercial"]}]}))
    r = upload(client, "/api/forms/from-scan", organisation="Gram Panchayat")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["title"] == "Water connection" and "Village" in out["fields"]
    assert "Mobile number" in out["fields"]  # every phone form gets the caller's number
    saved = json.loads((schema.FORMS_DIR / f"{out['form_id']}.json").read_text(encoding="utf-8"))
    assert saved["source"] == "paper_scan" and saved["organisation"] == "Gram Panchayat"


def test_blank_scan_with_no_questions_is_refused(client, ocr_service):
    ocr_service["reply"]["body"] = page(("blurry", 0.2))
    _script("{}")
    assert upload(client, "/api/forms/from-scan").status_code == 422


# ---------- filled form -> application ----------
def test_extract_reads_answers_and_flags_unsure_ones(client, ocr_service):
    _script(json.dumps({"answers": {
        "full_name": {"value": "Priya Kumari", "lines": [2]},
        "dob": {"value": "14/03/2005", "lines": [3]},
        "phone": {"value": "98765 43210", "lines": [4]},
        "district": {"value": "Madurai", "lines": [5]},
        "gender": {"value": None, "lines": []},
    }}))
    r = upload(client, f"/api/forms/{FORM}/paper/extract", langs="en,hi")
    assert r.status_code == 200, r.text
    fields = {f["id"]: f for f in r.json()["fields"]}
    assert fields["full_name"]["value"] == "Priya Kumari" and fields["full_name"]["confidence"] == 0.96
    assert fields["dob"]["value"] == "2005-03-14"  # normalised like a spoken answer
    assert fields["phone"]["value"] == "9876543210"
    assert fields["district"]["confidence"] == 0.41 and fields["district"]["needs_review"] is True
    assert fields["gender"]["value"] is None and fields["gender"]["needs_review"] is True
    assert fields["full_name"]["source_text"] == "Student's full name: Priya Kumari"
    assert b"langs" in ocr_service["seen"][-1].content and b"en,hi" in ocr_service["seen"][-1].content
    assert api.state.store.list_calls() == []  # nothing is stored before staff save


def test_a_value_that_does_not_fit_is_flagged_not_dropped(client, ocr_service):
    _script(json.dumps({"answers": {"phone": {"value": "98765", "lines": [4]}}}))
    fields = {f["id"]: f for f in upload(client, f"/api/forms/{FORM}/paper/extract").json()["fields"]}
    assert fields["phone"]["value"] == "98765" and fields["phone"]["needs_review"] is True
    assert fields["phone"]["error"]


def test_model_cannot_cite_lines_that_do_not_exist(client, ocr_service):
    _script(json.dumps({"answers": {"full_name": {"value": "Invented Person", "lines": [99]}}}))
    f = {x["id"]: x for x in upload(client, f"/api/forms/{FORM}/paper/extract").json()["fields"]}["full_name"]
    assert f["needs_review"] is True and f["confidence"] <= 0.5


VALUES = {"full_name": "Priya Kumari", "dob": "2005-03-14", "gender": "female", "phone": "9876543210",
          "aadhaar_last4": "4321", "category": "OBC", "annual_income": "120000", "institution": "Govt Arts College",
          "course": "BA first year", "district": "Madurai"}


def test_submit_needs_the_signed_consent(client):
    r = client.post(f"/api/forms/{FORM}/paper/submit", json={"values": VALUES, "consent_signed": False})
    assert r.status_code == 422 and "consent" in r.json()["detail"].lower()


def test_submit_creates_a_paper_application(client):
    r = client.post(f"/api/forms/{FORM}/paper/submit", json={
        "values": VALUES, "confidence": {"district": 0.41}, "consent_signed": True})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["reference"].startswith("BOLO-")
    snap = api.state.store.load_snapshot(out["call_id"])
    assert snap["channel"] == "paper" and snap["status"] == "submitted" and snap["consent_at"]
    assert "district" in snap["flagged"]
    assert any(t["role"] == "officer" and "paper form" in t["text"] for t in snap["transcript"])
    assert snap["receipt"]["body"] and out["reference"] in snap["receipt"]["body"]
    assert any(e["action"] == "paper_entry" for e in api.state.access_log.for_call(out["call_id"]))


def test_submit_reports_missing_required_answers(client):
    values = dict(VALUES)
    values.pop("district")
    r = client.post(f"/api/forms/{FORM}/paper/submit", json={"values": values, "consent_signed": True})
    assert r.status_code == 422 and "Home district" in r.json()["detail"]


def test_submit_reports_a_bad_value_by_question(client):
    r = client.post(f"/api/forms/{FORM}/paper/submit", json={"values": {**VALUES, "phone": "123"},
                                                              "consent_signed": True})
    assert r.status_code == 422 and "Mobile number" in r.json()["detail"]


def test_paper_duplicate_of_a_phone_application_is_flagged(client):
    first = client.post(f"/api/forms/{FORM}/paper/submit", json={"values": VALUES, "consent_signed": True}).json()
    second = client.post(f"/api/forms/{FORM}/paper/submit", json={"values": VALUES, "consent_signed": True}).json()
    snap = api.state.store.load_snapshot(second["call_id"])
    assert snap["duplicates"][0]["reference"] == first["reference"]


def test_other_organisations_cannot_use_the_form(client, ocr_service):
    from bolo import auth
    from bolo.accounts import Principal

    api.app.dependency_overrides[auth.staff] = lambda: Principal("staff", "someone-else", "x@else.in", None)
    try:
        assert upload(client, f"/api/forms/{FORM}/paper/extract").status_code == 404
        assert client.post(f"/api/forms/{FORM}/paper/submit",
                           json={"values": VALUES, "consent_signed": True}).status_code == 404
    finally:
        api.app.dependency_overrides.clear()


def test_large_upload_is_refused(client, ocr_service):
    r = upload(client, f"/api/forms/{FORM}/paper/extract", data=b"x" * (10 * 1024 * 1024 + 1))
    assert r.status_code == 413


def test_no_ai_model_gives_a_clear_503_not_a_crash(client, ocr_service):
    from bolo.llm import AllProvidersFailed

    def no_model():
        raise AllProvidersFailed("No LLM provider configured.")
    api.state.router = None
    original = api.router_from_env
    api.router_from_env = no_model
    try:
        r = upload(client, f"/api/forms/{FORM}/paper/extract")
        assert r.status_code == 503 and "AI model" in r.json()["detail"]
        assert upload(client, "/api/forms/from-scan").status_code == 503
    finally:
        api.router_from_env = original
