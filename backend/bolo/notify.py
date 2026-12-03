"""Receipt delivery with failover: Android phone SMS gateway, WhatsApp Cloud API, Twilio, log.

Channels are tried in the order of SMS_PROVIDERS (default "android,whatsapp,twilio,log").
Channels without config are skipped. "log" always "succeeds" so the demo never breaks: the
receipt is printed and shown on the dashboard.

Android: SMS Gateway for Android (github.com/capcom6/android-sms-gateway), "Local server" mode.
  Sends a real SMS from the phone's own SIM. No DLT registration needed for a personal SIM.
"""

from __future__ import annotations

import logging
import json
from pathlib import Path
import os
from typing import Protocol

import httpx

log = logging.getLogger("bolo.notify")


class Channel(Protocol):
    name: str

    def configured(self) -> bool: ...
    def send(self, to_e164: str, body: str, reference: str | None) -> str | None: ...  # returns message id


class AndroidGateway:
    """SMS Gateway for Android, local server: POST {url}/message with basic auth."""

    name = "android"

    def __init__(self, env=os.environ, client: httpx.Client | None = None) -> None:
        self.url = (env.get("ANDROID_SMS_URL") or "").rstrip("/")   # e.g. http://192.168.1.20:8080
        self.user = env.get("ANDROID_SMS_USER") or ""
        self.password = env.get("ANDROID_SMS_PASS") or ""
        self.client = client or httpx.Client(timeout=10)

    def configured(self) -> bool:
        return bool(self.url and self.user and self.password)

    def send(self, to_e164, body, reference):
        payload = {"textMessage": {"text": body}, "phoneNumbers": [to_e164]}
        r = self.client.post(f"{self.url}/message", json=payload, auth=(self.user, self.password))
        if r.status_code == 400:  # older app versions take {"message": ...}
            r = self.client.post(f"{self.url}/message", json={"message": body, "phoneNumbers": [to_e164]},
                                 auth=(self.user, self.password))
        r.raise_for_status()
        return (r.json() or {}).get("id")


class WhatsAppCloud:
    """Meta WhatsApp Cloud API. Free-form text only reaches people who messaged you in the last
    24 hours; otherwise set WHATSAPP_TEMPLATE to an approved template whose one body
    parameter is the reference number."""

    name = "whatsapp"

    def __init__(self, env=os.environ, client: httpx.Client | None = None) -> None:
        self.token = env.get("WHATSAPP_TOKEN") or ""
        self.phone_id = env.get("WHATSAPP_PHONE_NUMBER_ID") or ""
        self.template = env.get("WHATSAPP_TEMPLATE") or ""
        self.lang = env.get("WHATSAPP_TEMPLATE_LANG") or "en"
        self.version = env.get("WHATSAPP_API_VERSION") or "v21.0"
        self.client = client or httpx.Client(timeout=10)

    def configured(self) -> bool:
        return bool(self.token and self.phone_id)

    def send(self, to_e164, body, reference):
        msg: dict = {"messaging_product": "whatsapp", "to": to_e164.lstrip("+")}
        if self.template:
            msg |= {"type": "template", "template": {
                "name": self.template, "language": {"code": self.lang},
                "components": [{"type": "body", "parameters": [{"type": "text", "text": reference or ""}]}]}}
        else:
            msg |= {"type": "text", "text": {"body": body}}
        r = self.client.post(f"https://graph.facebook.com/{self.version}/{self.phone_id}/messages",
                             json=msg, headers={"Authorization": f"Bearer {self.token}"})
        r.raise_for_status()
        return ((r.json() or {}).get("messages") or [{}])[0].get("id")

    def send_document(self, to_e164: str, pdf: bytes, filename: str, caption: str) -> str | None:
        """Upload the PDF, then send it as a document. Same 24-hour rule as text messages."""
        base = f"https://graph.facebook.com/{self.version}/{self.phone_id}"
        auth = {"Authorization": f"Bearer {self.token}"}
        up = self.client.post(f"{base}/media", headers=auth, data={"messaging_product": "whatsapp"},
                              files={"file": (filename, pdf, "application/pdf")})
        up.raise_for_status()
        msg = {"messaging_product": "whatsapp", "to": to_e164.lstrip("+"), "type": "document",
               "document": {"id": up.json()["id"], "filename": filename, "caption": caption}}
        r = self.client.post(f"{base}/messages", json=msg, headers=auth)
        r.raise_for_status()
        return ((r.json() or {}).get("messages") or [{}])[0].get("id")


class Twilio:
    name = "twilio"

    def __init__(self, env=os.environ, client: httpx.Client | None = None) -> None:
        self.sid = env.get("TWILIO_ACCOUNT_SID") or ""
        self.token = env.get("TWILIO_AUTH_TOKEN") or ""
        self.sender = env.get("TWILIO_FROM") or ""
        self.client = client or httpx.Client(timeout=10)

    def configured(self) -> bool:
        return bool(self.sid and self.token and self.sender)

    def send(self, to_e164, body, reference):
        r = self.client.post(f"https://api.twilio.com/2010-04-01/Accounts/{self.sid}/Messages.json",
                             auth=(self.sid, self.token), data={"To": to_e164, "From": self.sender, "Body": body})
        r.raise_for_status()
        return r.json().get("sid")


class TraccarGateway:
    """Traccar SMS Gateway (Android, free, open source), local HTTP API: POST {url} with the API key."""

    name = "traccar"

    def __init__(self, env=os.environ, client: httpx.Client | None = None) -> None:
        self.url = (env.get("TRACCAR_SMS_URL") or "").strip()   # e.g. http://192.168.1.20:8082/
        self.key = env.get("TRACCAR_SMS_KEY") or ""
        self.client = client or httpx.Client(timeout=10)

    def configured(self) -> bool:
        return bool(self.url and self.key)

    def send(self, to_e164, body, reference):
        r = self.client.post(self.url, json={"to": to_e164, "message": body},
                             headers={"Authorization": self.key})
        r.raise_for_status()
        return None


class LogOnly:
    """Demo fallback: no message leaves the server; the dashboard shows the receipt."""

    name = "log"

    def configured(self) -> bool:
        return True

    def send(self, to_e164, body, reference):
        log.info("RECEIPT (log only) to %s: %s", to_e164, body)
        return None


CHANNELS = {"android": AndroidGateway, "traccar": TraccarGateway, "whatsapp": WhatsAppCloud, "twilio": Twilio, "log": LogOnly}


def channels_from_env(env=os.environ) -> list[Channel]:
    names = [n.strip() for n in (env.get("SMS_PROVIDERS") or "android,traccar,whatsapp,twilio,log").split(",") if n.strip()]
    out = []
    for n in names:
        cls = CHANNELS.get(n)
        if cls is None:
            log.warning("unknown SMS provider %s", n)
            continue
        ch = cls() if cls is LogOnly else cls(env)
        if ch.configured():
            out.append(ch)
    return out


def e164(number: str, default_cc: str = "91") -> str:
    digits = "".join(c for c in number if c.isdigit())
    if number.strip().startswith("+"):
        return "+" + digits
    if len(digits) == 10:
        return f"+{default_cc}{digits}"
    return "+" + digits


# Site-wide cap on real messages per day (SMS_DAILY_LIMIT; unset = no cap). For public deployments:
# sign-in codes can be requested for any number, and every SMS uses the owner's SIM.
_COUNT_FILE = Path(os.getenv("SMS_COUNT_FILE") or Path(__file__).resolve().parents[1] / "sms_count.json")


def _today() -> str:
    from datetime import datetime, timedelta, timezone

    return datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()  # India's day


def sms_sent_today() -> int:
    try:
        data = json.loads(_COUNT_FILE.read_text())
    except (OSError, ValueError):
        return 0
    return int(data.get("count", 0)) if data.get("day") == _today() else 0


def _limit_reached() -> bool:
    raw = os.getenv("SMS_DAILY_LIMIT")
    return bool(raw and raw.strip().isdigit() and sms_sent_today() >= int(raw))


def _count_one() -> None:
    try:
        _COUNT_FILE.write_text(json.dumps({"day": _today(), "count": sms_sent_today() + 1}))
    except OSError as exc:  # never block a message over bookkeeping
        log.warning("could not record SMS count: %s", exc)


def deliver(to: str, body: str, reference: str | None, channels: list[Channel] | None = None,
            mode: str | None = None) -> dict:
    """Send a message. Never raises. Returns what happened, for the dashboard.

    mode "first" (default, RECEIPT_MODE): stop at the first channel that works.
    mode "all": send on every working channel (SMS and WhatsApp); log only if none worked.
    """
    channels = channels_from_env() if channels is None else channels
    mode = mode or os.getenv("RECEIPT_MODE", "first")
    to_e164 = e164(to)
    attempts: list[dict] = []
    delivered: list[str] = []
    ids: dict[str, str | None] = {}
    if _limit_reached():  # today's cap is used up: show it on screen instead
        return {"sent": False, "channel": "log", "channels": [], "to": to_e164, "body": body, "attempts": [],
                "reason": f"daily SMS limit reached ({os.getenv('SMS_DAILY_LIMIT')}): shown here, not sent"}
    for ch in channels:
        if ch.name == "log" and delivered:
            break  # a real channel already delivered; skip the demo fallback
        try:
            mid = ch.send(to_e164, body, reference)
            attempts.append({"channel": ch.name, "ok": True})
            if ch.name == "log":
                return {"sent": False, "channel": "log", "channels": [], "to": to_e164, "body": body,
                        "attempts": attempts, "reason": "demo mode: not sent, shown here"}
            delivered.append(ch.name)
            ids[ch.name] = mid
            _count_one()
            if mode != "all":
                break
        except Exception as exc:  # noqa: BLE001 - try the next channel
            log.warning("message via %s failed: %s", ch.name, exc)
            attempts.append({"channel": ch.name, "ok": False, "error": str(exc)[:200]})
    if delivered:
        return {"sent": True, "channel": delivered[0], "channels": delivered, "to": to_e164, "body": body,
                "id": ids[delivered[0]], "attempts": attempts}
    return {"sent": False, "channel": None, "channels": [], "to": to_e164, "body": body, "attempts": attempts,
            "reason": "all channels failed"}


def alert(kind: str, text: str, channels: list[Channel] | None = None) -> list[dict]:
    """Staff alert (new application, handoff, ID mismatch) to every ALERT_TO number. Never raises."""
    numbers = [n.strip() for n in (os.getenv("ALERT_TO") or "").split(",") if n.strip()]
    if not numbers:
        return []
    if channels is None:
        names = os.getenv("ALERT_CHANNELS") or os.getenv("SMS_PROVIDERS") or "android,traccar,whatsapp,twilio,log"
        channels = channels_from_env({**os.environ, "SMS_PROVIDERS": names})
    out = []
    for n in numbers:
        try:
            out.append({"kind": kind, **deliver(n, text, None, channels, mode="all")})
        except Exception as exc:  # noqa: BLE001
            out.append({"kind": kind, "sent": False, "to": n, "reason": str(exc)[:200]})
    return out
