"""Send each submitted application to the organisation's own system, so staff need not log into Bolo.

One mechanism covers both cases:
- a webhook: any HTTPS endpoint gets a signed JSON POST (header X-Bolo-Signature: sha256=<hmac of body>);
- a Google Sheet: the organisation pastes APPS_SCRIPT into the sheet (Extensions > Apps Script) and
  deploys it as a web app; that URL is the webhook, and every application becomes a row.

Targets live in forms/.webhooks.json, not in the form file: forms are served without sign-in.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
import secrets
import socket
import time
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

import httpx

from . import schema

_FILE = schema.FORMS_DIR / ".webhooks.json"
TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests swap in a mock transport
RETRY_WAITS = (2, 10)  # seconds before the 2nd and 3rd attempt
TIMEOUT_S = 10.0


# ---------------- settings ----------------
def _load() -> dict[str, dict[str, str]]:
    try:
        return json.loads(_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(data: dict[str, dict[str, str]]) -> None:
    _FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_target(form_id: str) -> dict[str, str] | None:
    return _load().get(form_id)


def _private_host(host: str) -> bool:
    """True when the host is (or resolves to) a loopback, private, link-local or reserved address."""
    if host.lower() in ("localhost", "localhost.localdomain") or host.lower().endswith(".local"):
        return True
    try:
        addrs = {ipaddress.ip_address(host)}
    except ValueError:
        try:
            addrs = {ipaddress.ip_address(i[4][0]) for i in socket.getaddrinfo(host, 443)}
        except OSError:
            return False  # cannot resolve now; delivery will fail and say so
    return any(a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast
               or a.is_unspecified for a in addrs)


def check_url(url: str) -> str:
    url = (url or "").strip()
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Enter a full web address starting with https://")
    if os.getenv("BOLO_HOSTED") == "1":  # a public server must not be steered at its own network
        if u.scheme != "https":
            raise ValueError("Use an https:// address")
        if _private_host(u.hostname):
            raise ValueError("That address is on a private network; use a public https:// address")
    return url


def set_target(form_id: str, url: str) -> dict[str, str]:
    """Save the URL. A new secret is made for a new URL; the same URL keeps its secret."""
    url = check_url(url)
    data = _load()
    old = data.get(form_id) or {}
    secret = old["secret"] if old.get("url") == url and old.get("secret") else secrets.token_hex(24)
    data[form_id] = {"url": url, "secret": secret}
    _save(data)
    return dict(data[form_id])


def clear_target(form_id: str) -> None:
    data = _load()
    if data.pop(form_id, None) is not None:
        _save(data)


# ---------------- what is sent ----------------
def payload(snap: dict[str, Any], event: str = "application.submitted") -> dict[str, Any]:
    from .prompts import LANGUAGE_NAMES
    from .session import LOW_CONFIDENCE

    lang = snap.get("language")
    fields = [f for f in snap.get("fields") or [] if f.get("visible", True)]
    return {
        "event": event,
        "reference": snap.get("reference"),
        "form_id": snap.get("form_id"),
        "form_title": snap.get("form_title"),
        "organisation_id": snap.get("org_id"),
        "submitted_at": snap.get("ended_at") or time.time(),
        "language": LANGUAGE_NAMES.get(lang or "", lang),
        "channel": snap.get("channel"),
        "answers": {f["label"]: f.get("value") for f in fields if f.get("value") not in (None, "")},
        "fields": [{"id": f["id"], "label": f["label"], "value": f.get("value"),
                    "needs_review": f.get("value") is not None and (f.get("confidence") or 0) < LOW_CONFIDENCE}
                   for f in fields],
        "possible_duplicates": [{"reference": d.get("reference"), "match": d.get("match")}
                                for d in snap.get("duplicates") or []],
    }


def sign(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


async def deliver(form_id: str, snap: dict[str, Any], *, event: str = "application.submitted",
                  sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep) -> dict[str, Any] | None:
    """POST the application to the form's target, up to 3 tries. None when no target is set."""
    target = get_target(form_id)
    if not target:
        return None
    body = json.dumps(payload(snap, event), ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "Bolo-Webhook/1",
               "X-Bolo-Event": event, "X-Bolo-Signature": sign(target["secret"], body)}
    result: dict[str, Any] = {"ok": False, "status": None, "error": None, "attempts": 0,
                              "host": urlparse(target["url"]).hostname}
    # Google Apps Script answers a POST with a redirect to its result page: follow it.
    async with httpx.AsyncClient(transport=TRANSPORT, timeout=TIMEOUT_S, follow_redirects=True) as http:
        for attempt in range(1 + len(RETRY_WAITS)):
            if attempt:
                await sleep(RETRY_WAITS[attempt - 1])
            result["attempts"] = attempt + 1
            try:
                r = await http.post(target["url"], content=body, headers=headers)
                result["status"], result["error"] = r.status_code, None
                if r.is_success:
                    result["ok"] = True
                    break
                result["error"] = f"HTTP {r.status_code}"
            except httpx.HTTPError as exc:
                result["error"] = type(exc).__name__
    result["at"] = time.time()
    return result


# ---------------- Google Sheets ----------------
APPS_SCRIPT = """// Bolo -> Google Sheet. In your sheet: Extensions > Apps Script, paste this, Save,
// then Deploy > New deployment > Web app (Execute as: Me, Who has access: Anyone) and copy the URL
// into Bolo (Forms > Send applications to). Each application becomes one row; new questions add columns.
function doPost(e) {
  var data = JSON.parse(e.postData.contents);
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getActiveSheet();
  var fixed = ["Received", "Reference", "Form", "Language", "Channel", "Possible duplicate"];
  var answers = data.answers || {};
  if (sheet.getLastRow() === 0) sheet.appendRow(fixed);
  var cols = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
  Object.keys(answers).forEach(function (q) {
    if (cols.indexOf(q) < 0) { cols.push(q); sheet.getRange(1, cols.length).setValue(q); }
  });
  var dup = (data.possible_duplicates || []).map(function (d) { return d.reference; }).join(", ");
  var fixedValues = [new Date((data.submitted_at || 0) * 1000), data.reference, data.form_title,
                     data.language, data.channel, dup];
  sheet.appendRow(cols.map(function (c, i) { return i < fixed.length ? fixedValues[i] : (answers[c] || ""); }));
  return ContentService.createTextOutput("ok");
}
"""
