"""Openings watch: Olostep reads the organisation's openings page after calls; new openings that fit a
submitted applicant's city or area go to them by SMS/WhatsApp, once per applicant per opening."""

from __future__ import annotations

import json
import re
from typing import Any, Callable

from . import schema

OPENINGS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"openings": {"type": "array", "items": {"type": "object", "properties": {
        "title": {"type": "string"}, "location": {"type": "string"}, "link": {"type": "string"}},
        "required": ["title"]}}},
    "required": ["openings"],
}


def _state_path(form_id: str):
    d = schema.FORMS_DIR / "kb"
    d.mkdir(exist_ok=True)
    return d / f"{form_id}.watch.json"


def _load(form_id: str) -> dict[str, Any]:
    p = _state_path(form_id)
    return json.loads(p.read_text()) if p.exists() else {"seen": [], "sent": []}


def _words(text) -> set[str]:
    return {w for w in re.findall(r"\w+", str(text or "").lower()) if len(w) > 2}


def _text(o: dict, k: str) -> str:
    v = o.get(k)
    return v.strip() if isinstance(v, str) else ""


def _key(o: dict) -> str:
    """Stable id for an opening: its link when there is one (titles are re-worded between scrapes)."""
    link = _text(o, "link").lower().split("#")[0].rstrip("/")
    return link or f"{_text(o, 'title').lower()}|{_text(o, 'location').lower()}"


def _matches(opening: dict, snap: dict) -> bool:
    loc = _words(_text(opening, "location"))
    if not loc:
        return True  # opening anywhere: everyone on the form fits
    vals = {f["id"]: f.get("value") for f in snap["fields"] if f.get("confirmed")}
    return bool(loc & (_words(vals.get("city")) | _words(vals.get("area")) | _words(vals.get("preferred_area"))))


def _describe(o: dict) -> str:
    loc, link = _text(o, "location"), _text(o, "link")
    return _text(o, "title") + (f" in {loc}" if loc else "") + (f" ({link})" if link else "")


async def check_openings(form_id: str, olostep, store, deliver: Callable, url: str | None = None) -> dict:
    """Read the openings page, alert matching submitted applicants about new openings.

    The first check of a page is a baseline: it records what is already listed and sends nothing.
    Each applicant gets at most one message per check, listing up to three new openings."""
    url = url or schema.load_form(form_id).watch_url
    if not url:
        return {"new": 0, "alerts": 0, "skipped": "no watch URL"}
    res = await olostep.scrape(url, ("markdown",), OPENINGS_SCHEMA)
    jc = res.get("json_content") if isinstance(res, dict) else None
    raw = jc.get("openings") if isinstance(jc, dict) else None
    openings = [o for o in (raw if isinstance(raw, list) else []) if isinstance(o, dict) and _text(o, "title")]
    first = not _state_path(form_id).exists()
    state = _load(form_id)
    seen, sent = set(state["seen"]), set(state["sent"])
    new = [] if first else [o for o in openings if _key(o) not in seen]
    applicants = [c for c in store.list_calls(limit=1000) if c["form_id"] == form_id and c["status"] == "submitted"]
    alerts = 0
    brand = schema.load_form(form_id).brand.name
    for snap in applicants:
        phone = next((f["value"] for f in snap["fields"] if f["id"] == "phone" and f.get("value")), None)
        fits = [o for o in new if f"{_key(o)}|{snap['id']}" not in sent and _matches(o, snap)]
        if not phone or not fits:
            continue
        body = (f"{brand}: new opening{'s' if len(fits) > 1 else ''} for you: "
                + "; ".join(_describe(o) for o in fits[:3])
                + (f" and {len(fits) - 3} more" if len(fits) > 3 else "") + ". Call us to apply.")
        deliver(phone, body, None)
        sent.update(f"{_key(o)}|{snap['id']}" for o in fits)
        alerts += 1
    state["seen"] = sorted(seen | {_key(o) for o in openings})
    state["sent"] = sorted(sent)
    _state_path(form_id).write_text(json.dumps(state, ensure_ascii=False))
    out = {"new": len(new), "alerts": alerts, "openings": len(openings)}
    if first:
        out["baseline"] = len(openings)
    return out
