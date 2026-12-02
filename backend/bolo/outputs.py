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
    """Filled copy of the branded application form."""
    from .pdfdesign import render_form_pdf

    flagged = set(s.flagged())
    values = {fid: {"value": st.value, "confirmed": st.confirmed, "flagged": fid in flagged}
              for fid, st in s.fields.items() if st.value is not None}
    return render_form_pdf(s.form, values, reference=s.reference, call_id=s.id, language=s.language,
                           when=s.started_at, phone_line=os.getenv("BOLO_PHONE") or None)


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
    """Send the receipt through the first working channel (see notify.py). Never raises."""
    from .notify import deliver

    phone = s.fields["phone"].value if "phone" in s.fields else None
    to = phone or s.caller
    body = receipt_text(s)
    if not to:
        return {"sent": False, "channel": None, "reason": "no phone number", "body": body}
    return deliver(to, body, s.reference)
