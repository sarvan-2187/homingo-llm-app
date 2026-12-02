"""Receipt delivery with failover: Android phone SMS gateway, WhatsApp Cloud API, Twilio, log.

Channels are tried in the order of SMS_PROVIDERS (default "android,whatsapp,twilio,log").
Channels without config are skipped. "log" always "succeeds" so the demo never breaks: the
receipt is printed and shown on the dashboard.

Android: SMS Gateway for Android (github.com/capcom6/android-sms-gateway), "Local server" mode.
  Sends a real SMS from the phone's own SIM. No DLT registration needed for a personal SIM.
"""

from __future__ import annotations

import logging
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


class LogOnly:
    """Demo fallback: no message leaves the server; the dashboard shows the receipt."""

    name = "log"

    def configured(self) -> bool:
        return True

    def send(self, to_e164, body, reference):
        log.info("RECEIPT (log only) to %s: %s", to_e164, body)
        return None


CHANNELS = {"android": AndroidGateway, "whatsapp": WhatsAppCloud, "twilio": Twilio, "log": LogOnly}


def channels_from_env(env=os.environ) -> list[Channel]:
    names = [n.strip() for n in (env.get("SMS_PROVIDERS") or "android,whatsapp,twilio,log").split(",") if n.strip()]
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


def deliver(to: str, body: str, reference: str | None, channels: list[Channel] | None = None) -> dict:
    """Try channels in order. Never raises. Returns what happened, for the dashboard."""
    channels = channels_from_env() if channels is None else channels
    to_e164 = e164(to)
    attempts = []
    for ch in channels:
        try:
            mid = ch.send(to_e164, body, reference)
            sent = ch.name != "log"
            attempts.append({"channel": ch.name, "ok": True})
            return {"sent": sent, "channel": ch.name, "to": to_e164, "body": body, "id": mid,
                    "attempts": attempts, **({} if sent else {"reason": "demo mode: not sent, shown here"})}
        except Exception as exc:  # noqa: BLE001 - try the next channel
            log.warning("receipt via %s failed: %s", ch.name, exc)
            attempts.append({"channel": ch.name, "ok": False, "error": str(exc)[:200]})
    return {"sent": False, "channel": None, "to": to_e164, "body": body, "attempts": attempts,
            "reason": "all channels failed"}
