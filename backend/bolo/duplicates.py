"""Possible duplicate applications: the same phone number or the same last 4 Aadhaar digits on one form.

Checked when an application is submitted. Both applications get a flag naming the other one's
reference, for staff to review. Nothing is blocked: last-4 digits can match by chance, and a
helper may call for several people from one phone.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from .accounts import norm_phone

if TYPE_CHECKING:
    from .session import CallSession
    from .store import Store


def _last4(value: Any) -> str | None:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    return digits[-4:] if len(digits) >= 4 else None


def keys(snap: dict[str, Any]) -> dict[str, set[str]]:
    """What identifies the applicant: phone numbers (caller ID and phone answers) and Aadhaar last 4."""
    fields = snap.get("fields") or []
    phones = {norm_phone(snap.get("caller"))}
    phones |= {norm_phone(f.get("value")) for f in fields if f.get("type") == "phone" or f.get("id") == "phone"}
    aadhaar = {_last4(f.get("value")) for f in fields if "aadhaar" in (f.get("id") or "").lower()}
    check = snap.get("doc_check") or {}
    if check.get("doc_type") == "aadhaar":
        aadhaar.add(_last4((check.get("extracted") or {}).get("number_last4")))
    return {"phone": {p for p in phones if p}, "aadhaar_last4": {a for a in aadhaar if a}}


def _entry(other: dict[str, Any], match: list[str], value: str) -> dict[str, Any]:
    return {"call_id": other["id"], "reference": other.get("reference"), "match": "+".join(match),
            "value": value, "at": time.time()}


def check(store: Store, session: CallSession) -> list[dict[str, Any]]:
    """Flag earlier submitted applications on the same form that share a phone or Aadhaar last 4.

    Returns the new matches for this application. Safe to call more than once.
    """
    mine = keys(session.snapshot())
    if not mine["phone"] and not mine["aadhaar_last4"]:
        return []
    known = {d["call_id"] for d in session.duplicates}
    found = []
    for other in store.submitted_on_form(session.form.form_id, exclude_id=session.id):
        theirs = keys(other)
        match, values = [], []
        for kind in ("phone", "aadhaar_last4"):
            common = mine[kind] & theirs[kind]
            if common:
                match.append(kind)
                values.append(sorted(common)[0])
        if not match or other["id"] in known:
            continue
        here = _entry(other, match, ", ".join(values))
        session.duplicates.append(here)
        found.append(here)
        store.add_duplicate(other["id"], _entry(session.snapshot(), match, ", ".join(values)))
    if found:
        session.emit("duplicates", duplicates=session.duplicates)
        store.save(session)
    return found
