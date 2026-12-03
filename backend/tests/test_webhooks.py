"""Send each submitted application to the organisation's own system: a webhook, or a Google Sheet."""

import hashlib
import hmac
import json
import time

import httpx
import pytest

from bolo import api, webhooks
from bolo.schema import load_form
from bolo.session import CallSession

from .test_api import FIELDS, client  # noqa: F401 - pytest fixture

FORM = "scholarship_v1"


@pytest.fixture(autouse=True)
def _webhook_file(tmp_path, monkeypatch):
    monkeypatch.setattr(webhooks, "_FILE", tmp_path / ".webhooks.json")
    monkeypatch.delenv("BOLO_HOSTED", raising=False)
    yield
    webhooks.TRANSPORT = None


def _capture(status=200):
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(status, text="ok")
    webhooks.TRANSPORT = httpx.MockTransport(handler)
    return seen


def _snapshot() -> dict:
    s = CallSession(load_form(FORM), caller="9876543210")
    s.consent_at = 1.0
    s.language = "hi-Latn"
    s.set_field("full_name", "Priya Kumari", confidence=0.9)
    s.confirm_field("full_name")
    s.set_field("district", "Madurai", confidence=0.4)
    s.status, s.reference = "submitted", "BOLO-TEST-0001"
    return s.snapshot()


# ---------- settings ----------
def test_set_get_and_clear():
    out = webhooks.set_target(FORM, "https://example.org/hook")
    assert out["url"] == "https://example.org/hook" and len(out["secret"]) >= 32
    assert webhooks.get_target(FORM)["url"] == "https://example.org/hook"
    webhooks.clear_target(FORM)
    assert webhooks.get_target(FORM) is None


def test_bad_urls_are_refused(monkeypatch):
    with pytest.raises(ValueError):
        webhooks.set_target(FORM, "ftp://example.org/x")
    monkeypatch.setenv("BOLO_HOSTED", "1")
    for url in ("http://example.org/hook", "https://127.0.0.1/hook", "https://localhost/x", "https://10.0.0.5/x",
                "https://169.254.169.254/latest/meta-data"):
        with pytest.raises(ValueError):
            webhooks.set_target(FORM, url)


# ---------- payload and delivery ----------
def test_payload_has_answers_by_question():
    p = webhooks.payload(_snapshot())
    assert p["event"] == "application.submitted" and p["reference"] == "BOLO-TEST-0001"
    assert p["answers"]["Student's full name"] == "Priya Kumari"
    assert p["language"] == "Hinglish" and p["channel"] == "web"
    district = next(f for f in p["fields"] if f["id"] == "district")
    assert district["needs_review"] is True


async def test_delivery_is_signed():
    seen = _capture()
    target = webhooks.set_target(FORM, "https://example.org/hook")
    result = await webhooks.deliver(FORM, _snapshot())
    assert result["ok"] is True and result["status"] == 200 and result["attempts"] == 1
    body = seen[0].content
    expected = "sha256=" + hmac.new(target["secret"].encode(), body, hashlib.sha256).hexdigest()
    assert seen[0].headers["x-bolo-signature"] == expected
    assert json.loads(body)["reference"] == "BOLO-TEST-0001"


async def test_delivery_retries_then_reports_failure():
    seen = _capture(status=500)
    webhooks.set_target(FORM, "https://example.org/hook")
    waits = []

    async def no_sleep(s):
        waits.append(s)
    result = await webhooks.deliver(FORM, _snapshot(), sleep=no_sleep)
    assert result["ok"] is False and result["attempts"] == 3 and len(seen) == 3
    assert waits == [2, 10]


async def test_no_target_no_delivery():
    assert await webhooks.deliver(FORM, _snapshot()) is None


def test_google_sheet_script_is_available():
    assert "doPost" in webhooks.APPS_SCRIPT and "appendRow" in webhooks.APPS_SCRIPT


# ---------- through the API ----------
def test_staff_configure_and_test_the_webhook(client):  # noqa: F811
    seen = _capture()
    r = client.put(f"/api/forms/{FORM}/webhook", json={"url": "https://example.org/hook"}).json()
    assert r["url"] == "https://example.org/hook" and r["secret"]
    got = client.get(f"/api/forms/{FORM}/webhook").json()
    assert got["url"] == "https://example.org/hook" and "secret" not in got
    assert client.post(f"/api/forms/{FORM}/webhook/test").json()["ok"] is True
    assert json.loads(seen[0].content)["event"] == "application.test"
    assert client.put(f"/api/forms/{FORM}/webhook", json={"url": "ftp://x"}).status_code == 422
    assert client.delete(f"/api/forms/{FORM}/webhook").status_code == 200
    assert client.get(f"/api/forms/{FORM}/webhook").json()["url"] is None
    assert "doPost" in client.get("/api/webhooks/google-sheets-script").text


def test_secret_never_appears_in_the_public_form(client):  # noqa: F811
    webhooks.set_target(FORM, "https://example.org/hook")
    assert "example.org" not in json.dumps(client.get(f"/api/forms/{FORM}").json())


def test_submitted_call_is_sent_and_logged(client):  # noqa: F811
    seen = _capture()
    webhooks.set_target(FORM, "https://example.org/hook")
    cid = client.post("/api/calls", json={"form_id": FORM}).json()["call_id"]
    client.post(f"/api/calls/{cid}/greet")
    client.post(f"/api/calls/{cid}/turn", json={
        "text": "Priya Kumari, Govt Arts College, BA first year, district Madurai, sab details le lo"})
    for _ in range(50):
        snap = client.get(f"/api/calls/{cid}").json()
        if snap.get("delivery"):
            break
        time.sleep(0.05)
    assert snap["delivery"]["ok"] is True and snap["delivery"]["host"] == "example.org"
    sent = json.loads(seen[0].content)
    assert sent["reference"] == snap["reference"] and sent["answers"]["Student's full name"] == FIELDS["full_name"]
    assert any(e["action"] == "webhook" for e in api.state.access_log.for_call(cid))
