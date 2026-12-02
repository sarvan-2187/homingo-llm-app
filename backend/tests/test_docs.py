import json

import pytest
from fastapi.testclient import TestClient

from bolo import api, docs
from bolo.store import Store
from bolo.tools import run_tool

from .fakes import fake_router

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    monkeypatch.setenv("BOLO_PUBLIC_URL", "http://10.0.0.5:8000")
    api.state.router = fake_router()
    api.state.translate_router = fake_router()
    with TestClient(api.app) as c:
        yield c
    api.state.router = api.state.translate_router = None


def start(client, form="delivery_partner_v1"):
    cid = client.post("/api/calls", json={"form_id": form}).json()["call_id"]
    return cid, api.state.calls[cid].session


def test_request_document_creates_link_and_event(client):
    cid, s = start(client)
    s.set_field("phone", "9876543210"); s.confirm_field("phone")
    out = json.loads(run_tool(s, "request_document", {"doc_type": "driving_licence"}))
    assert out["ok"] and s.doc_link["url"].startswith("http://10.0.0.5:8000/u/")
    assert s.snapshot()["doc_link"]["doc_type"] == "driving_licence"


def test_unknown_doc_type_is_error(client):
    _, s = start(client)
    out = json.loads(run_tool(s, "request_document", {"doc_type": "passport_selfie"}))
    assert out["ok"] is False


def test_upload_page_and_expiry(client):
    cid, _ = start(client)
    live = docs.create_request(cid, "aadhaar")
    assert "photo" in client.get(f"/u/{live.token}").text.lower()
    old = docs.create_request(cid, "aadhaar", ttl=-1)
    assert "expired" in client.get(f"/u/{old.token}").text.lower()
    assert client.get("/u/nope").status_code == 404


def test_upload_after_call_ended(client):
    cid, s = start(client)
    r = docs.create_request(cid, "aadhaar")
    client.post(f"/api/calls/{cid}/end")
    resp = client.post(f"/u/{r.token}", files={"photo": ("id.png", PNG, "image/png")})
    assert resp.status_code == 410 and s.doc_check is None


def test_upload_rejects_non_image_and_big_files(client):
    cid, _ = start(client)
    r = docs.create_request(cid, "aadhaar")
    assert client.post(f"/u/{r.token}", files={"photo": ("a.txt", b"hello", "text/plain")}).status_code == 415
    big = b"\x89PNG" + b"0" * (8 * 1024 * 1024 + 1)
    assert client.post(f"/u/{r.token}", files={"photo": ("a.png", big, "image/png")}).status_code == 413


def test_public_url_runtime_override(client, monkeypatch):
    monkeypatch.delenv("BOLO_PUBLIC_URL")
    assert client.put("/api/public-url", json={"url": "https://abc.trycloudflare.com/"}).status_code == 200
    assert client.get("/api/public-url").json()["url"] == "https://abc.trycloudflare.com"
    docs.set_public_url(None)


def test_forms_declare_documents_and_prompt_mentions_them():
    from bolo.prompts import build_system_prompt
    from bolo.schema import load_form

    f = load_form("delivery_partner_v1")
    assert f.documents[0].type == "driving_licence" and "any_photo_id" in f.documents[0].accept
    p = build_system_prompt(f)
    assert "request_document" in p and "skip" in p
    assert "request_document" not in build_system_prompt(load_form("course_admission_v1"))


# ---------- Task 4: vision extraction and comparison ----------
from bolo.llm import Router  # noqa: E402


class FakeVision:
    """Provider that answers vision prompts with a fixed reply (or raises)."""

    def __init__(self, reply=None, error=None):
        self.name, self.model, self.vision = "fakevision", "v", True
        self.reply, self.error, self.calls = reply, error, 0

    async def stream(self, *a, **k):
        raise RuntimeError("not used")
        yield

    async def see(self, prompt, image, mime):
        self.calls += 1
        if self.error:
            raise self.error
        return self.reply


@pytest.mark.parametrize("a,b,ok", [("Priya Kumari", "PRIYA KUMARI", True), ("Priya Kumari", "P. Kumari", True),
                                    ("Priya Kumari", "Rahul Sharma", False), ("Arjun Menon", "Menon Arjun", True),
                                    ("Sarwan Kumar", "SARWAN KUMAR SINGH", True)])
def test_name_match(a, b, ok):
    assert docs.name_match(a, b) is ok


def _confirmed(client, name="Priya Kumari", dob="2005-03-14"):
    cid, s = start(client)
    for k, v in (("full_name", name), ("dob", dob)):
        s.set_field(k, v); s.confirm_field(k)
    return cid, s


def test_compare_flags_dob_mismatch(client):
    _, s = _confirmed(client)
    res = docs.compare({"name": "PRIYA KUMARI", "dob": "2005-03-15"}, s, ["full_name", "dob"])
    assert res == {"full_name": "match", "dob": "mismatch"}
    assert docs.compare({"name": None, "dob": None}, s, ["full_name", "dob"]) == \
        {"full_name": "unreadable", "dob": "unreadable"}


def test_upload_checks_and_notes_agent(client):
    cid, s = _confirmed(client)
    api.state.router = Router([FakeVision('ok {"doc_type": "driving_licence", "name": "PRIYA KUMARI", '
                                          '"dob": "15/03/2005", "number_last4": "7781"}')])
    r = docs.create_request(cid, "driving_licence")
    assert client.post(f"/u/{r.token}", files={"photo": ("id.jpg", PNG, "image/jpeg")}).status_code == 200
    assert s.doc_check["result"] == {"full_name": "match", "dob": "mismatch"}
    assert s.doc_check["extracted"]["number_last4"] == "7781"
    note = " ".join(s.take_notes())
    assert "DOES NOT match" in note and "2005-03-15" in note


def test_vision_failure_is_unreadable(client):
    cid, s = _confirmed(client)
    api.state.router = Router([FakeVision(error=RuntimeError("503"))], max_wait=0)
    r = docs.create_request(cid, "aadhaar")
    assert client.post(f"/u/{r.token}", files={"photo": ("id.jpg", PNG, "image/jpeg")}).status_code == 200
    assert set(s.doc_check["result"].values()) == {"unreadable"}
    assert "skip" in " ".join(s.take_notes()).lower()


def test_image_not_persisted(client, tmp_path):
    cid, s = _confirmed(client)
    api.state.router = Router([FakeVision('{"name": "Priya Kumari", "dob": "2005-03-14", "number_last4": "1234"}')])
    r = docs.create_request(cid, "aadhaar")
    client.post(f"/u/{r.token}", files={"photo": ("id.png", PNG, "image/png")})
    blob = json.dumps(s.snapshot()) + (tmp_path / "t.db").read_bytes().decode("latin-1")
    assert "0000000000" not in blob and "PNG" not in blob


def test_pdf_shows_document_check():
    from bolo.pdfdesign import render_form_pdf
    from bolo.schema import load_form

    pdf = render_form_pdf(load_form("delivery_partner_v1"), {}, doc_check={
        "doc_type": "driving_licence", "result": {"full_name": "match", "dob": "mismatch"},
        "extracted": {"number_last4": "7781"}}, compress=False)
    assert b"Document checked" in pdf and b"7781" in pdf


def test_state_summary_shows_id_step(client):
    cid, s = start(client)
    assert "ID photo" not in s.state_summary()
    s.doc_link = {"url": "u", "doc_type": "driving_licence", "expires_at": 0}
    assert "ID photo: link sent, photo NOT received yet" in s.state_summary()
    s.doc_check = {"doc_type": "driving_licence", "result": {"dob": "mismatch"}, "extracted": {}}
    assert "ID photo: checked" in s.state_summary()


def test_note_prompts_id_step_once_verify_fields_confirmed(client):
    _, s = start(client)
    s.set_field("full_name", "Priya Kumari"); run_tool(s, "confirm_field", {"field_id": "full_name"})
    assert not any("request_document" in n for n in s.take_notes())
    s.set_field("dob", "2005-03-14"); run_tool(s, "confirm_field", {"field_id": "dob"})
    assert s.doc_link and s.doc_link["doc_type"] == "any_photo_id"          # backend sent it; licence not confirmed yet
    assert any("SMS link" in n for n in s.take_notes())
    link = s.doc_link["url"]
    s.set_field("city", "Chennai"); run_tool(s, "confirm_field", {"field_id": "city"})
    assert s.doc_link["url"] == link and not s.take_notes()                 # only once


def test_check_result_replaces_pending_link_note(client):
    cid, s = _confirmed(client)          # verify fields confirmed via set/confirm (no tool), so add note manually
    s.add_note("You have just sent the caller an SMS link (also on screen) to take a photo.")
    api.state.router = Router([FakeVision('{"name": "Priya Kumari", "dob": "2005-03-14", "number": "TN1234"}')])
    r = docs.create_request(cid, "driving_licence")
    client.post(f"/u/{r.token}", files={"photo": ("id.png", PNG, "image/png")})
    notes = s.take_notes()
    assert len(notes) == 1 and notes[0].startswith("Document check")


# ---------- final review fixes ----------
def test_link_after_call_end_shows_expired_page(client):
    cid, _ = start(client)
    r = docs.create_request(cid, "aadhaar")
    client.post(f"/api/calls/{cid}/end")
    page = client.get(f"/u/{r.token}")
    assert "expired" in page.text.lower() and "Take photo" not in page.text
    post = client.post(f"/u/{r.token}", files={"photo": ("id.png", PNG, "image/png")})
    assert post.status_code == 410 and post.headers["content-type"].startswith("text/html")


def test_uploads_stay_in_memory():
    from starlette.formparsers import MultiPartParser

    assert MultiPartParser.spool_max_size >= docs.MAX_BYTES


def test_request_document_twice_reuses_link(client, monkeypatch):
    from bolo import notify

    sent = []
    monkeypatch.setattr(notify, "deliver", lambda *a, **k: sent.append(a) or {"sent": True})
    _, s = start(client)
    s.set_field("phone", "9876543210"); s.confirm_field("phone")
    run_tool(s, "request_document", {"doc_type": "driving_licence"})
    url = s.doc_link["url"]
    out = json.loads(run_tool(s, "request_document", {"doc_type": "driving_licence"}))
    assert out["ok"] and s.doc_link["url"] == url and len(sent) == 1


def test_auto_link_asks_any_photo_id_when_licence_unknown(client):
    _, s = start(client)
    for k, v in (("full_name", "Priya Kumari"), ("dob", "2005-03-14")):
        s.set_field(k, v); run_tool(s, "confirm_field", {"field_id": k})
    assert s.doc_link["doc_type"] == "any_photo_id"   # vehicle not answered yet: licence not certain


def test_devanagari_name_on_card_is_unreadable_not_mismatch(client):
    _, s = _confirmed(client)
    res = docs.compare({"name": "प्रिया कुमारी", "dob": "2005-03-14"}, s, ["full_name", "dob"])
    assert res == {"full_name": "unreadable", "dob": "match"}
    assert "English letters" in docs.EXTRACT_PROMPT


def test_lan_guard_only_exposes_upload_pages():
    from bolo.api import lan_allowed

    assert lan_allowed("127.0.0.1", "/api/calls") and lan_allowed("::1", "/ws")
    assert lan_allowed("10.0.0.9", "/u/abc") and not lan_allowed("10.0.0.9", "/api/calls")
    assert not lan_allowed("10.0.0.9", "/ws")
