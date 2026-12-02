"""After the call: check named answers on the web with Olostep search (never blocks or contacts the caller)."""

from __future__ import annotations

import re
from typing import Any


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2}


async def verify_call(session, olostep) -> dict[str, dict[str, Any]]:
    """For fields marked verify_web, search value (+ city) and record found / not_found / error."""
    fields = [f for f in session.form.fields if f.verify_web and session.fields[f.id].value]
    if not fields or not getattr(olostep, "configured", False):
        return {}
    city = session.fields["city"].value if "city" in session.fields else None
    out: dict[str, dict[str, Any]] = {}
    for f in fields:
        value = session.fields[f.id].value
        query = f"{value} {city}" if city and city.lower() not in value.lower() else value
        try:
            results = await olostep.search(query)
        except Exception as exc:  # noqa: BLE001 - verification is best effort
            out[f.id] = {"status": "error", "reason": str(exc)[:120]}
            continue
        want = _words(value)
        hit = next((r for r in results if want and want <= _words(r.get("title", "") + " " + r.get("description", ""))),
                   None)
        out[f.id] = ({"status": "found", "title": hit.get("title", ""), "url": hit.get("url", "")} if hit
                     else {"status": "not_found"})
    session.web_checks = out
    session.emit("web_checks", checks=out)
    return out
