"""Small Olostep client (https://docs.olostep.com). Used only before and after calls, never mid-turn.

Endpoints: POST /v1/scrapes, POST /v1/crawls (+ GET /v1/crawls/{id}, /v1/crawls/{id}/pages),
GET /v1/retrieve, POST /v1/searches. Auth: Authorization: Bearer <OLOSTEP_API_KEY>.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from typing import Any

import httpx

log = logging.getLogger("bolo.olostep")
BASE_URL = "https://api.olostep.com/v1"


class OlostepError(RuntimeError):
    pass


class Olostep:
    def __init__(self, api_key: str | None = None, client: httpx.AsyncClient | None = None,
                 clock=time.monotonic) -> None:
        raw = api_key if api_key is not None else os.getenv("OLOSTEP_API_KEY", "")
        self.keys = [k.strip() for k in raw.split(",") if k.strip()]  # several keys, comma separated
        self._client = client
        self._clock = clock
        self._active = 0
        self._resting: dict[int, float] = {}  # key index -> time it may be used again (inf = spent)
        self.credits_used = 0.0
        self.requests_made = 0  # free trial counts requests; credits_consumed may be missing

    @property
    def configured(self) -> bool:
        return bool(self.keys)

    def _usable(self) -> list[int]:
        now = self._clock()
        return [i for i in range(len(self.keys)) if self._resting.get(i, 0) <= now]

    def status(self) -> dict[str, Any]:
        """Counts only: key text is never shown."""
        usable = self._usable()
        return {"configured": self.configured, "credits_used": self.credits_used,
                "requests_made": self.requests_made, "keys": len(self.keys), "keys_usable": len(usable),
                "active_key": (self._active + 1) if self.keys else 0}

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(base_url=BASE_URL, timeout=httpx.Timeout(60.0, connect=10.0))
        return self._client

    async def _req(self, method: str, path: str, **kw) -> dict[str, Any]:
        if not self.configured:
            raise OlostepError("OLOSTEP_API_KEY missing")
        while True:
            usable = self._usable()
            if not usable:
                raise OlostepError(f"All {len(self.keys)} Olostep keys are out of credits, rejected or rate limited")
            if self._active not in usable:
                self._active = usable[0]
            self.requests_made += 1
            try:
                r = await self._http().request(method, path, headers={
                    "Authorization": f"Bearer {self.keys[self._active]}"}, **kw)
            except httpx.TimeoutException as exc:
                raise OlostepError(f"Olostep timed out on {path}") from exc
            except httpx.HTTPError as exc:
                raise OlostepError(f"Olostep request failed: {exc}") from exc
            if r.status_code in (401, 402, 403):  # key wrong or credits spent: never use it again this run
                log.warning("Olostep key %d of %d unusable (%s), moving to the next", self._active + 1,
                            len(self.keys), r.status_code)
                self._resting[self._active] = float("inf")
                continue
            if r.status_code == 429:  # rate limit: rest this key for a minute
                self._resting[self._active] = self._clock() + 60
                continue
            break
        if r.status_code >= 400:
            raise OlostepError(f"Olostep {path} returned {r.status_code}: {r.text[:200]}")
        try:
            data = r.json()
        except ValueError as exc:
            raise OlostepError(f"Olostep {path} returned non-JSON") from exc
        if not isinstance(data, dict):
            raise OlostepError(f"Olostep {path} returned an unexpected reply")
        self.credits_used += float(data.get("credits_consumed") or 0)
        return data

    async def scrape(self, url: str, formats: tuple[str, ...] = ("markdown",),
                     llm_schema: dict | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {"url_to_scrape": url, "formats": list(formats)}
        if llm_schema:
            body["llm_extract"] = {"schema": llm_schema}
            if "json" not in body["formats"]:
                body["formats"].append("json")  # checked live: without it json_content is always null
        data = await self._req("POST", "/scrapes", json=body)
        result = data.get("result")
        if not isinstance(result, dict):
            result = {}
        jc = result.get("json_content")
        if isinstance(jc, str):  # documented as JSON text in some responses
            try:
                result["json_content"] = json.loads(jc)
            except ValueError:
                result["json_content"] = None
        return result

    async def crawl(self, start_url: str, max_pages: int = 15, timeout_s: float = 90) -> list[dict[str, str]]:
        """Crawl a site and return [{url, markdown_content}]. Waits up to timeout_s."""
        job = await self._req("POST", "/crawls", json={"start_url": start_url, "max_pages": max_pages,
                                                        "include_urls": ["/**"]})
        cid = job.get("id")
        if not cid:
            raise OlostepError("Olostep crawl did not return a job id")
        deadline = time.monotonic() + timeout_s
        while True:
            status = (await self._req("GET", f"/crawls/{cid}")).get("status")
            if status == "completed":
                break
            if status in ("failed", "error", "cancelled"):
                raise OlostepError(f"Olostep crawl {status}")
            if time.monotonic() > deadline:
                break  # keep what the paid crawl has so far instead of throwing it away
            await asyncio.sleep(6)
        pages, cursor = [], None
        while len(pages) < max_pages:
            params = {"formats": "markdown", **({"cursor": cursor} if cursor else {})}
            got = await self._req("GET", f"/crawls/{cid}/pages", params=params)
            batch = [p for p in (got.get("pages") or []) if isinstance(p, dict)]
            pages.extend(batch)
            cursor = got.get("cursor")
            if not cursor or not batch:
                break
        if not pages and status != "completed":
            raise OlostepError("Olostep crawl did not finish in time")
        out = []
        for p in pages[:max_pages]:
            md = p.get("markdown_content")
            if not md and p.get("retrieve_id"):
                got = await self._req("GET", "/retrieve", params={"retrieve_id": p["retrieve_id"], "formats": "markdown"})
                res = got.get("result") if isinstance(got.get("result"), dict) else {}
                md = got.get("markdown_content") or res.get("markdown_content")
            if md:
                out.append({"url": p.get("url", start_url), "markdown_content": md})
        return out

    async def search(self, query: str) -> list[dict[str, str]]:
        data = await self._req("POST", "/searches", json={"query": query})
        res = data.get("result") if isinstance(data.get("result"), dict) else {}
        links = data.get("links") or res.get("links") or data.get("results") or []
        return [{"title": x.get("title", ""), "url": x.get("url", ""), "description": x.get("description", "")}
                for x in links if isinstance(x, dict)]


_CLIENT: Olostep | None = None


def get_client() -> Olostep:
    global _CLIENT
    if _CLIENT is None or (not _CLIENT.configured and os.getenv("OLOSTEP_API_KEY")):
        _CLIENT = Olostep()  # picks up a key added after startup
    return _CLIENT


def set_client(client: Olostep | None) -> None:
    """Tests inject a fake client."""
    global _CLIENT
    _CLIENT = client
