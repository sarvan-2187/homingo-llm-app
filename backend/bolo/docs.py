"""ID check during the call: one-time upload links, the upload page, and (Task 4) checking the photo.

Images are never written to disk or the database. Only extracted fields and the result are kept.
"""

from __future__ import annotations

import html
import os
import re
import secrets
import socket
import time
from dataclasses import dataclass, field
from typing import Literal

DOC_TYPES = {
    "driving_licence": "driving licence",
    "aadhaar": "Aadhaar card",
    "pan": "PAN card",
    "voter_id": "voter ID",
    "any_photo_id": "photo ID",
}
MAX_BYTES = 8 * 1024 * 1024

# Keep uploaded photos in memory (never a temp file on disk): Starlette spools parts over 1 MB to disk.
from starlette.formparsers import MultiPartParser  # noqa: E402

MultiPartParser.spool_max_size = MAX_BYTES + 1
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}


@dataclass
class DocRequest:
    token: str
    call_id: str
    doc_type: str
    expires_at: float
    status: Literal["sent", "uploaded", "checked", "expired"] = "sent"
    created_at: float = field(default_factory=time.time)

    @property
    def expired(self) -> bool:
        return time.time() > self.expires_at


_REQUESTS: dict[str, DocRequest] = {}
_PUBLIC_URL: str | None = None  # set at runtime by scripts/tunnel.sh


def create_request(call_id: str, doc_type: str, ttl: float = 900) -> DocRequest:
    r = DocRequest(token=secrets.token_urlsafe(9), call_id=call_id, doc_type=doc_type,
                   expires_at=time.time() + ttl)
    _REQUESTS[r.token] = r
    return r


def get_request(token: str) -> DocRequest | None:
    return _REQUESTS.get(token)


def set_public_url(url: str | None) -> None:
    global _PUBLIC_URL
    _PUBLIC_URL = url.rstrip("/") if url else None


def _lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))  # no packet is sent; picks the outward interface
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def public_base_url() -> str:
    """Address phones use for the upload page: runtime tunnel > BOLO_PUBLIC_URL > laptop Wi-Fi IP."""
    if _PUBLIC_URL:
        return _PUBLIC_URL
    env = os.getenv("BOLO_PUBLIC_URL")
    if env:
        return env.rstrip("/")
    return f"http://{_lan_ip()}:{os.getenv('BOLO_PORT', '8000')}"


def link_for(r: DocRequest) -> str:
    return f"{public_base_url()}/u/{r.token}"


# ---------------- upload page ----------------
PAGE_TEXT = {
    "hi": ("अपना {doc} की फ़ोटो भेजें", "फ़ोटो लें", "धन्यवाद! अब कॉल पर वापस जाइए।", "यह लिंक अब काम नहीं करता।"),
    "ta": ("உங்கள் {doc} புகைப்படத்தை அனுப்புங்கள்", "புகைப்படம் எடுக்கவும்", "நன்றி! அழைப்பிற்கு திரும்புங்கள்.",
           "இந்த இணைப்பு காலாவதியானது."),
    "en": ("Send a photo of your {doc}", "Take photo", "Thank you! Go back to the call.", "This link has expired."),
}


def message_html(msg: str, brand: str, color: str) -> str:
    return _page(f"<p class='msg'>{html.escape(msg)}</p>", brand, color)


def page_html(r: DocRequest | None, lang: str | None, brand: str, color: str, done: bool = False) -> str:
    title, button, thanks, expired = PAGE_TEXT.get((lang or "en").split("-")[0], PAGE_TEXT["en"])
    if r is None or r.expired:
        body = f"<p class='msg'>{expired}</p>"
    elif done:
        body = f"<p class='msg'>{thanks}</p>"
    else:
        doc = DOC_TYPES.get(r.doc_type, "ID")
        body = f"""<h1>{title.format(doc=doc)}</h1>
<form method="post" enctype="multipart/form-data" id="f">
  <label class="btn">{button}
    <input type="file" name="photo" accept="image/*" capture="environment"
           onchange="document.getElementById('f').submit()" hidden>
  </label>
</form>
<p class="small">Only your name and date of birth are read. The photo is deleted right away.</p>"""
    return _page(body, brand, color)


def _page(body: str, brand: str, color: str) -> str:
    brand = html.escape(brand)
    color = color if re.fullmatch(r"#[0-9a-fA-F]{6}", color or "") else "#ea580c"
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{brand}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;background:#fafaf9;color:#1c1917;text-align:center}}
header{{background:{color};color:#fff;padding:18px;font-weight:700;font-size:20px}}
h1{{font-size:22px;margin:32px 20px 24px}}
.btn{{display:inline-block;background:{color};color:#fff;font-size:22px;font-weight:700;
padding:22px 40px;border-radius:16px;cursor:pointer}}
.msg{{font-size:22px;margin:48px 20px}}
.small{{color:#78716c;font-size:13px;margin:28px 24px}}
</style></head><body><header>{brand}</header>{body}</body></html>"""


# ---------------- reading and checking the ID ----------------
EXTRACT_PROMPT = (
    "This is a photo of an Indian ID card. Reply with JSON only, no other text: "
    '{"doc_type": "driving_licence|aadhaar|pan|voter_id|other", "name": "<full name in English letters as printed, or null>", '
    '"dob": "<date of birth as printed or null>", "number": "<the ID number exactly as printed, or null>"}. '
    "If the photo is not an ID or is unreadable, use null values."
)


def _first_json(text: str) -> dict:
    import json
    import re

    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}


async def extract_id(router, image: bytes, mime: str) -> dict:
    """Ask a vision model for name, DOB and last 4 of the number. Empty values on failure."""
    from .schema import FormField, ValidationError, normalise

    raw = _first_json(await router.vision(EXTRACT_PROMPT, image, mime))
    dob = raw.get("dob")
    if dob:
        try:
            dob = normalise(FormField(id="dob", label="Date of birth", type="date"), dob)
        except ValidationError:
            dob = None
    # Only the last 4 characters are kept; the full number is dropped here.
    number = raw.get("number") or raw.get("number_last4") or ""
    last4 = "".join(ch for ch in str(number) if ch.isalnum())[-4:] or None
    return {"doc_type": raw.get("doc_type"), "name": raw.get("name") or None, "dob": dob, "number_last4": last4}


def _tokens(name: str) -> list[str]:
    import re

    return [t for t in re.split(r"[^a-z]+", name.lower()) if t]


def name_match(spoken: str, printed: str) -> bool:
    """Tolerant match: case, spacing, order, initials, and an extra name on the card."""
    a, b = _tokens(spoken), _tokens(printed)
    if not a or not b:
        return False

    def hit(t: str, others: list[str]) -> bool:
        return any(t == o or (len(t) == 1 and o.startswith(t)) or (len(o) == 1 and t.startswith(o)) for o in others)

    a_in_b = sum(hit(t, b) for t in a)
    b_in_a = sum(hit(t, a) for t in b)
    if a_in_b == len(a) or b_in_a == len(b):
        return True  # one name is contained in the other
    return max(a_in_b / len(a), b_in_a / len(b)) >= 2 / 3


def compare(extracted: dict, session, verify: list[str]) -> dict[str, str]:
    result: dict[str, str] = {}
    for fid in verify:
        spoken = session.fields[fid].value if fid in session.fields else None
        printed = extracted.get("name") if fid == "full_name" else extracted.get(fid)
        if not printed or not spoken or (fid == "full_name" and not _tokens(printed)):
            result[fid] = "unreadable"  # e.g. name printed only in Hindi script: cannot compare fairly
        elif fid == "full_name":
            result[fid] = "match" if name_match(spoken, printed) else "mismatch"
        else:
            result[fid] = "match" if str(spoken) == str(printed) else "mismatch"
    return result


def _note(doc: str, result: dict[str, str], extracted: dict, session) -> str:
    labels = {f.id: f.label.lower() for f in session.form.fields}
    if set(result.values()) == {"unreadable"}:
        return (f"Document check ({doc}): the photo could not be read. Offer once to try again with a clearer "
                "photo, or let them say skip and continue the form.")
    parts, ask = [], False
    for fid, r in result.items():
        name = labels.get(fid, fid)
        if r == "match":
            parts.append(f"{name} matches")
        elif r == "mismatch":
            printed = extracted.get("name") if fid == "full_name" else extracted.get(fid)
            parts.append(f"{name} DOES NOT match (document says {printed}, caller said {session.fields[fid].value})")
            ask = True
        else:
            parts.append(f"{name} could not be read")
    tail = (" Ask the caller which is right and correct the field." if ask
            else " Tell the caller the ID matched, then continue.")
    return f"Document check ({doc}): " + ", ".join(parts) + "." + tail


async def process_upload(r: DocRequest, session, image: bytes, mime: str, router) -> dict:
    """Read the ID, compare with spoken answers, tell the agent and the dashboard. Image is not kept."""
    verify = session.form.documents[0].verify if session.form.documents else ["full_name", "dob"]
    try:
        extracted = await extract_id(router, image, mime)
    except Exception:  # noqa: BLE001 - provider down or bad reply: treat as unreadable
        extracted = {"doc_type": None, "name": None, "dob": None, "number_last4": None}
    result = compare(extracted, session, verify)
    session.doc_check = {"doc_type": r.doc_type, "result": result,
                         "extracted": {k: extracted.get(k) for k in ("name", "dob", "number_last4")}}
    r.status = "checked"
    session.drop_notes("You have just sent the caller an SMS link")  # stale once the photo arrived
    session.add_note(_note(DOC_TYPES.get(r.doc_type, "ID"), result, extracted, session))
    session.emit("doc_check", **session.doc_check)
    return session.doc_check
