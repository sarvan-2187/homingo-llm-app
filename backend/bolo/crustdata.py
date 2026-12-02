"""Crustdata (sponsor): official organisation names for college / company answers.

Only the organisation name the caller said is sent, never personal data. The lookup proposes the official
name; the agent reads it back and saves it only if the caller agrees.
API: POST https://api.crustdata.com/company/identify, Bearer key, x-api-version 2025-11-01.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any

import httpx

log = logging.getLogger("bolo.crustdata")
BASE_URL = "https://api.crustdata.com"
API_VERSION = "2025-11-01"
MIN_CONFIDENCE = 0.8
TIMEOUT_S = 2.5
EDU_LABEL = re.compile(r"college|institute|institution|university|school", re.I)
EDU_INDUSTRY = re.compile(r"educat|e-?learning|research", re.I)
EDU_DOMAIN = re.compile(r"\.(edu|ac\.[a-z]{2}|edu\.[a-z]{2})$", re.I)


class CrustdataError(RuntimeError):
    pass


class Crustdata:
    def __init__(self, api_key: str | None = None, client: httpx.AsyncClient | None = None,
                 clock=time.monotonic) -> None:
        raw = api_key if api_key is not None else os.getenv("CRUSTDATA_API_KEY", "")
        self.keys = [k.strip() for k in raw.split(",") if k.strip()]
        self._client, self._clock = client, clock
        self._active = 0
        self._resting: dict[int, float] = {}
        self.requests_made = 0
        self.credits_used = 0.0

    @property
    def configured(self) -> bool:
        return bool(self.keys)

    def _usable(self) -> list[int]:
        now = self._clock()
        return [i for i in range(len(self.keys)) if self._resting.get(i, 0) <= now]

    def status(self) -> dict[str, Any]:
        usable = self._usable()
        return {"configured": self.configured, "requests_made": self.requests_made, "credits_used": round(self.credits_used, 2),
                "keys": len(self.keys), "keys_usable": len(usable), "active_key": (self._active + 1) if self.keys else 0}

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(base_url=BASE_URL, timeout=httpx.Timeout(10.0, connect=5.0))
        return self._client

    async def _post(self, path: str, body: dict) -> Any:
        if not self.configured:
            raise CrustdataError("CRUSTDATA_API_KEY missing")
        while True:
            usable = self._usable()
            if not usable:
                raise CrustdataError("All Crustdata keys are out of credits, rejected or rate limited")
            if self._active not in usable:
                self._active = usable[0]
            self.requests_made += 1
            try:
                r = await self._http().post(path, json=body, headers={
                    "authorization": f"Bearer {self.keys[self._active]}", "x-api-version": API_VERSION})
            except httpx.HTTPError as exc:
                raise CrustdataError(f"Crustdata request failed: {exc}") from exc
            if r.status_code in (401, 402, 403) or "insufficient_credits" in r.text[:300]:
                log.warning("Crustdata key %d of %d unusable (%s)", self._active + 1, len(self.keys), r.status_code)
                self._resting[self._active] = float("inf")
                continue
            if r.status_code == 429:
                self._resting[self._active] = self._clock() + 60
                continue
            if r.status_code >= 400:
                raise CrustdataError(f"Crustdata {path} returned {r.status_code}")
            try:
                self.credits_used += float(r.headers.get("x-credits-used") or 0)
            except ValueError:
                pass
            try:
                return r.json()
            except ValueError as exc:
                raise CrustdataError("Crustdata returned non-JSON") from exc

    async def candidates(self, name: str) -> list[dict[str, Any]]:
        """All matches for an organisation name, best first."""
        data = await self._post("/company/identify", {"names": [name]})
        rows = data if isinstance(data, list) else (data or {}).get("results") or []
        out = []
        for row in rows:
            for m in (row or {}).get("matches") or []:
                info = ((m.get("company_data") or {}).get("basic_info")) or {}
                if info.get("name"):
                    out.append({"name": info["name"], "domain": info.get("primary_domain"),
                                "website": info.get("website"), "industries": info.get("industries") or [],
                                "confidence": float(m.get("confidence_score") or 0)})
        return sorted(out, key=lambda c: -c["confidence"])

    async def identify(self, name: str) -> dict[str, Any] | None:
        """Best match for an organisation name, or None."""
        found = await self.candidates(name)
        return found[0] if found else None


_CLIENT: Crustdata | None = None
_CACHE: dict[str, dict[str, Any] | None] = {}


def get_client() -> Crustdata:
    global _CLIENT
    if _CLIENT is None or (not _CLIENT.configured and os.getenv("CRUSTDATA_API_KEY")):
        _CLIENT = Crustdata()
    return _CLIENT


def set_client(client: Crustdata | None) -> None:
    global _CLIENT
    _CLIENT = client


def _educational(c: dict[str, Any]) -> bool:
    """Judged by industry or an academic domain, never by words in the name ("Shaastra, IIT Madras" is a fest)."""
    return bool(EDU_INDUSTRY.search(" ".join(c["industries"]))) or bool(EDU_DOMAIN.search(c.get("domain") or ""))


def _pick(label: str, found: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The one clear match, or None. Several different matches at the top score means we would be guessing."""
    found = [c for c in found if c["confidence"] >= MIN_CONFIDENCE]
    if not found:
        return None
    top = found[0]["confidence"]
    if len({c["name"].lower() for c in found if c["confidence"] == top}) > 1:
        return None  # several organisations fit equally well
    best = found[0]
    if EDU_LABEL.search(label) and not _educational(best):
        return None
    return best


async def suggest(session, field_id: str, spoken: str) -> str | None:
    """Look the organisation up (cached, short timeout). Returns a note for the agent, or None."""
    client = get_client()
    if not client.configured or not spoken or len(spoken.split()) > 8:  # a sentence, not a name: never send it
        return None
    label = session.form.field(field_id).label
    key = spoken.strip().lower()
    try:
        if key not in _CACHE:
            _CACHE[key] = await asyncio.wait_for(client.candidates(spoken.strip()), TIMEOUT_S)
        hit = _pick(label, _CACHE[key])
    except (CrustdataError, asyncio.TimeoutError) as exc:
        session.emit("lookup", field_id=field_id, spoken=spoken, status="error", error=str(exc)[:120] or "timeout")
        return None
    if not hit:
        session.emit("lookup", field_id=field_id, spoken=spoken, status="none")
        return None
    session.emit("lookup", field_id=field_id, spoken=spoken, status="found", official=hit["name"],
                 domain=hit["domain"])
    if hit["name"].strip().lower() == key:
        return None
    return (f"Crustdata official name: {hit['name']}" + (f" ({hit['domain']})" if hit["domain"] else "")
            + ". Read this official name back. If the caller agrees, call set_field again with the official name"
              " and confirm it; if not, keep what they said.")
