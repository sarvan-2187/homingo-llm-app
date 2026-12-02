"""What a submitted call produces: a filled PDF for the organisation and an SMS receipt for the caller."""

from __future__ import annotations

import io
import logging
import os
from datetime import datetime

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

from .session import CallSession

log = logging.getLogger("bolo.outputs")


def render_pdf(s: CallSession) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    y = h - 20 * mm
    c.setFont("Helvetica-Bold", 15)
    c.drawString(20 * mm, y, s.form.title)
    y -= 7 * mm
    c.setFont("Helvetica", 9)
    c.drawString(20 * mm, y, f"{s.form.organisation}  ·  Filled by phone with Bolo")
    y -= 5 * mm
    c.drawString(20 * mm, y, f"Reference: {s.reference or '—'}   Call: {s.id}   Language: {s.language or '—'}   "
                             f"Date: {datetime.fromtimestamp(s.started_at):%d %b %Y %H:%M}")
    y -= 10 * mm
    flagged = set(s.flagged())
    for f in s.form.fields:
        st = s.fields[f.id]
        c.setFont("Helvetica", 9)
        c.drawString(20 * mm, y, f.label)
        c.setFont("Helvetica-Bold", 11)
        marks = []
        if not st.confirmed:
            marks.append("not confirmed")
        if f.id in flagged:
            marks.append("low confidence: review")
        c.drawString(80 * mm, y, (st.value or "—") + (f"   [{', '.join(marks)}]" if marks else ""))
        y -= 8 * mm
        if y < 25 * mm:
            c.showPage()
            y = h - 20 * mm
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(20 * mm, 15 * mm, "Values were read back to the caller and confirmed on the call unless marked.")
    c.save()
    return buf.getvalue()


RECEIPT_TEMPLATES = {
    "hi": "Bolo: आपका {title} फॉर्म जमा हो गया। संदर्भ संख्या: {ref}",
    "ta": "Bolo: உங்கள் {title} படிவம் சமர்ப்பிக்கப்பட்டது. குறிப்பு எண்: {ref}",
    "te": "Bolo: మీ {title} ఫారం సమర్పించబడింది. రిఫరెన్స్ నంబర్: {ref}",
    "kn": "Bolo: ನಿಮ್ಮ {title} ಅರ್ಜಿ ಸಲ್ಲಿಕೆಯಾಗಿದೆ. ಉಲ್ಲೇಖ ಸಂಖ್ಯೆ: {ref}",
    "en": "Bolo: Your {title} form was submitted. Reference: {ref}",
}


def receipt_text(s: CallSession) -> str:
    lang = (s.language or "en").split("-")[0]
    tpl = RECEIPT_TEMPLATES.get(lang, RECEIPT_TEMPLATES["en"])
    return tpl.format(title=s.form.title, ref=s.reference)


def send_receipt(s: CallSession) -> dict:
    """Send SMS via Twilio if configured; otherwise log it (demo mode). Never raises."""
    phone = s.fields.get("phone").value if "phone" in s.fields else None
    to = phone or s.caller
    body = receipt_text(s)
    if not to:
        return {"sent": False, "reason": "no phone number", "body": body}
    to_e164 = to if to.startswith("+") else f"+91{to}"
    sid, token, sender = (os.getenv(k) for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM"))
    if not (sid and token and sender):
        log.info("SMS (demo mode, not sent) to %s: %s", to_e164, body)
        return {"sent": False, "reason": "demo mode: Twilio not configured", "to": to_e164, "body": body}
    try:
        import httpx

        r = httpx.post(
            f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
            auth=(sid, token),
            data={"To": to_e164, "From": sender, "Body": body},
            timeout=10,
        )
        r.raise_for_status()
        return {"sent": True, "to": to_e164, "body": body, "sid": r.json().get("sid")}
    except Exception as exc:  # receipt failure must not break the call
        log.warning("SMS failed: %s", exc)
        return {"sent": False, "reason": str(exc), "to": to_e164, "body": body}
