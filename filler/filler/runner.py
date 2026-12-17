"""Follow Bolo's live calls and fill the real form of whichever call is newest."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

import httpx

from .caption import set_caption
from .fill import FormFiller

log = logging.getLogger("bolo.filler")


class Runner:
    def __init__(self, api: httpx.AsyncClient, new_page: Callable[[], Awaitable[Any]]) -> None:
        self.api, self.new_page = api, new_page
        self.page = None
        self.filler: FormFiller | None = None
        self.call_id: str | None = None
        self.form_id: str | None = None
        self.caption = {"caller": "", "bolo": "", "status": ""}
        self.typed: set[str] = set()

    async def _report(self, field_id, status, detail=None) -> None:
        if not self.call_id:
            return
        try:
            await self.api.post(f"/api/calls/{self.call_id}/typed",
                                json={"field_id": field_id, "status": status, "detail": detail})
        except httpx.HTTPError as exc:
            log.warning("could not report to Bolo: %s", exc)
        if status in ("typed", "failed"):
            label = (self.filler.target["inputs"].get(field_id) or {}).get("label", field_id) if self.filler else ""
            self.caption["status"] = (f"Typed into the form: {label}" if status == "typed"
                                      else f"Could not type {label}: {detail}")
        elif status == "ready":
            self.caption["status"] = "Every answer is in the form. Submit is off for this form."
        elif status == "submitted":
            self.caption["status"] = "Submitted on the real form."
        await self._show()

    async def _show(self) -> None:
        if self.page is not None:
            await set_caption(self.page, **self.caption)

    async def _target(self, form_id: str) -> dict | None:
        r = await self.api.get(f"/api/forms/{form_id}")
        return r.json().get("target") if r.status_code == 200 else None

    async def handle(self, ev: dict[str, Any]) -> None:
        kind, cid = ev.get("type"), ev.get("call_id")
        if kind == "call_started":
            form_id = (ev.get("snapshot") or {}).get("form_id")
            target = await self._target(form_id) if form_id else None
            if not target:
                self.call_id = None
                return
            if self.page is None or self.page.is_closed():
                self.page = await self.new_page()
            self.call_id, self.form_id = cid, form_id
            self.caption = {"caller": "", "bolo": "", "status": "Call connected. Answers will appear as they are confirmed."}
            self.filler = FormFiller(self.page, target, self._report)
            self.typed = set()
            await self.filler.open()
            await self._show()
            return
        if cid != self.call_id or self.filler is None:
            return
        if kind == "field":
            st = ev.get("state") or {}
            if st.get("value") is None and ev["field_id"] in self.typed:
                self.typed.discard(ev["field_id"])
                await self.filler.clear(ev["field_id"])
            elif st.get("confirmed") and st.get("value") is not None:
                self.typed.add(ev["field_id"])
                self.caption["status"] = f"Typing: {(self.filler.target['inputs'].get(ev['field_id']) or {}).get('label', ev['field_id'])}"
                await self._show()
                await self.filler.answer(ev["field_id"], st["value"])
        elif kind == "transcript":
            line = ev.get("line") or {}
            self.caption["bolo" if line.get("role") == "agent" else "caller"] = line.get("text", "")
            await self._show()
        elif kind == "submitted":
            self.filler.target = await self._target(self.form_id) or self.filler.target  # latest allow-submit switch
            await self.filler.submit()


async def sign_in(api) -> str | None:
    """Token for the live event stream: BOLO_SERVICE_TOKEN when set, else a staff login from
    BOLO_FILLER_EMAIL / BOLO_FILLER_PASSWORD. None on a laptop: the backend trusts this machine."""
    import os

    if (tok := (os.getenv("BOLO_SERVICE_TOKEN") or "").strip()):
        return tok
    email, password = os.getenv("BOLO_FILLER_EMAIL"), os.getenv("BOLO_FILLER_PASSWORD")
    if not (email and password):
        return None
    try:
        r = await api.post("/api/auth/staff/login", json={"email": email, "password": password})
        return r.json().get("token") if r.status_code == 200 else None
    except Exception:  # noqa: BLE001 - backend down: the connect loop retries
        return None
