"""Client for bolo-ocr, the PaddleOCR service on a GPU laptop on the local network (see ocr/README.md).

OCR_URL=http://<laptop-ip>:8090 and OCR_TOKEN=<shared secret>. Unset or unreachable = paper forms are
offline; the dashboard hides the upload buttons and the API answers 503.
"""

from __future__ import annotations

import os
import time
from typing import Any

import httpx

TRANSPORT: httpx.AsyncBaseTransport | None = None  # tests swap in a mock transport
STATUS_TTL_S = 30
OFFLINE = "Paper-form reader is offline: start bolo-ocr on the GPU laptop and set OCR_URL (see ocr/README.md)."

_cache: dict[str, Any] = {"at": 0.0, "status": None}


class OcrOffline(Exception):
    pass


def reset_cache() -> None:
    _cache.update(at=0.0, status=None)


def _config() -> tuple[str, str]:
    return (os.getenv("OCR_URL") or "").rstrip("/"), os.getenv("OCR_TOKEN") or ""


def _client(timeout: float) -> httpx.AsyncClient:
    _, token = _config()
    return httpx.AsyncClient(transport=TRANSPORT, timeout=timeout, headers={"Authorization": f"Bearer {token}"})


async def status() -> dict[str, Any]:
    """Whether the reader is reachable, and its GPU and languages. Cached for 30 seconds."""
    url, _ = _config()
    if not url:
        return {"configured": False, "online": False, "reason": OFFLINE}
    if _cache["status"] is not None and time.monotonic() - _cache["at"] < STATUS_TTL_S:
        return _cache["status"]
    try:
        async with _client(5.0) as http:
            r = await http.get(f"{url}/health")
            r.raise_for_status()
            h = r.json()
        out = {"configured": True, "online": True, "gpu": h.get("gpu"), "languages": h.get("languages", []),
               "vl": h.get("vl", False)}
    except (httpx.HTTPError, ValueError) as exc:
        out = {"configured": True, "online": False, "reason": f"{OFFLINE} ({type(exc).__name__})"}
    _cache.update(at=time.monotonic(), status=out)
    return out


async def read(data: bytes, filename: str, mime: str, langs: str = "en,hi") -> dict[str, Any]:
    """Text lines of every page: {"pages": [{"w", "h", "lines": [{"text", "score", "box", ...}]}]}."""
    url, _ = _config()
    if not url:
        raise OcrOffline(OFFLINE)
    try:
        async with _client(120.0) as http:  # first use of a language downloads its model
            r = await http.post(f"{url}/ocr", files={"file": (filename or "form", data, mime or "image/jpeg")},
                                data={"langs": langs})
    except httpx.HTTPError as exc:
        reset_cache()
        raise OcrOffline(f"{OFFLINE} ({type(exc).__name__})") from exc
    if r.status_code in (413, 422):
        raise ValueError(r.json().get("detail", "The reader could not use that file."))
    if not r.is_success:
        raise OcrOffline(f"The paper-form reader answered HTTP {r.status_code}.")
    return r.json()
