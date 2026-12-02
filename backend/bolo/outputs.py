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


def render_snapshot_pdf(snap: dict) -> bytes:
    """Filled form from a saved call record (calls from before a server restart)."""
    from .pdfdesign import render_form_pdf
    from .schema import load_form

    flagged = set(snap.get("flagged") or [])
    values = {f["id"]: {"value": f["value"], "confirmed": f.get("confirmed", False), "flagged": f["id"] in flagged}
              for f in snap["fields"] if f.get("value") is not None}
    return render_form_pdf(load_form(snap["form_id"]), values, reference=snap.get("reference"), call_id=snap["id"],
                           language=snap.get("language"), when=snap.get("started_at"),
                           phone_line=os.getenv("BOLO_PHONE") or None,
                           hidden={f["id"] for f in snap["fields"] if f.get("visible") is False},
                           doc_check=snap.get("doc_check"), web_checks=snap.get("web_checks"))


def render_pdf(s: CallSession) -> bytes:
    """Filled copy of the branded application form."""
    from .pdfdesign import render_form_pdf

    flagged = set(s.flagged())
    values = {fid: {"value": st.value, "confirmed": st.confirmed, "flagged": fid in flagged}
              for fid, st in s.fields.items() if st.value is not None}
    return render_form_pdf(s.form, values, reference=s.reference, call_id=s.id, language=s.language,
                           when=s.started_at, phone_line=os.getenv("BOLO_PHONE") or None,
                           hidden={f.id for f in s.form.fields if not s.is_visible(f.id)},
                           doc_check=s.doc_check, web_checks=s.web_checks)


RECEIPT_TEMPLATES = {
    "hi": "Bolo: आपका {title} फॉर्म जमा हो गया। संदर्भ संख्या: {ref}",
    "ta": "Bolo: உங்கள் {title} படிவம் சமர்ப்பிக்கப்பட்டது. குறிப்பு எண்: {ref}",
    "te": "Bolo: మీ {title} ఫారం సమర్పించబడింది. రిఫరెన్స్ నంబర్: {ref}",
    "kn": "Bolo: ನಿಮ್ಮ {title} ಅರ್ಜಿ ಸಲ್ಲಿಕೆಯಾಗಿದೆ. ಉಲ್ಲೇಖ ಸಂಖ್ಯೆ: {ref}",
    "ml": "Bolo: നിങ്ങളുടെ {title} ഫോം സമർപ്പിച്ചു. റഫറൻസ് നമ്പർ: {ref}",
    "en": "Bolo: Your {title} form was submitted. Reference: {ref}",
    # Callers who spoke Hinglish / Tanglish get Latin script: readable on every feature phone.
    "hi-Latn": "Bolo: Aapka {title} form jama ho gaya. Reference number: {ref}",
    "ta-Latn": "Bolo: Ungal {title} form submit aagivittadhu. Reference number: {ref}",
}
TITLE_MAX = 40  # receipts must stay short: Unicode SMS parts are 70 characters


def receipt_text(s: CallSession) -> str:
    """Receipt in the caller's language and script, short enough for a feature phone SMS."""
    code = s.language or "en"
    tpl = RECEIPT_TEMPLATES.get(code) or RECEIPT_TEMPLATES.get(code.split("-")[0]) or RECEIPT_TEMPLATES["en"]
    title = s.form.title if len(s.form.title) <= TITLE_MAX else s.form.title[: TITLE_MAX - 1].rstrip() + "…"
    from .sms import with_fraud_line

    return with_fraud_line(tpl.format(title=title, ref=s.reference), code)


def _receipt_phone(s: CallSession) -> str | None:
    """The applicant's number: the "phone" question, else the first answered phone question, else caller ID."""
    if "phone" in s.fields and s.fields["phone"].value:
        return s.fields["phone"].value
    for f in s.form.fields:
        if f.type == "phone" and s.fields[f.id].value:
            return s.fields[f.id].value
    return s.caller


def send_receipt(s: CallSession) -> dict:
    """Send the receipt through the first working channel (see notify.py). Never raises."""
    from . import notify

    to = _receipt_phone(s)
    body = receipt_text(s)
    if not to:
        return {"sent": False, "channel": None, "reason": "no phone number", "body": body}
    out = notify.deliver(to, body, s.reference)
    if os.getenv("RECEIPT_PDF", "1") != "0":  # the filled form as a PDF, on WhatsApp when it is set up
        wa = next((c for c in notify.channels_from_env() if c.name == "whatsapp" and c.configured()
                   and hasattr(c, "send_document")), None)
        if wa:
            try:
                mid = wa.send_document(notify.e164(to), render_pdf(s), f"{s.reference}.pdf", body)
                out["pdf"] = {"sent": True, "channel": "whatsapp", "id": mid}
            except Exception as exc:  # noqa: BLE001 - the text receipt already went out
                out["pdf"] = {"sent": False, "channel": "whatsapp", "error": str(exc)[:200]}
    return out
