import json

import httpx
from playwright.async_api import async_playwright

from filler.runner import Runner

from .test_fill import TALLY


async def test_runner_follows_a_call():
    posts = []
    allow = {"v": False}

    def h(req):
        if req.method == "GET" and req.url.path == "/api/forms/hack_v1":
            return httpx.Response(200, json={"form_id": "hack_v1", "target": {**TALLY, "allow_submit": allow["v"]}})
        if req.method == "GET":
            return httpx.Response(200, json={"form_id": "plain_v1", "target": None})
        posts.append((req.url.path, json.loads(req.content)))
        return httpx.Response(200, json={"ok": True})

    async with async_playwright() as p:
        b = await p.chromium.launch(channel="chrome", headless=True)
        api = httpx.AsyncClient(transport=httpx.MockTransport(h), base_url="http://bolo")
        r = Runner(api, b.new_page)
        await r.handle({"type": "call_started", "call_id": "c1", "snapshot": {"form_id": "hack_v1"}})
        await r.handle({"type": "transcript", "call_id": "c1", "line": {"role": "caller", "text": "Byte Bandits"}})
        await r.handle({"type": "field", "call_id": "c1", "field_id": "team_name",
                        "state": {"value": "Byte Bandits", "confirmed": False}})
        assert await r.page.input_value("#in-team") == ""  # unconfirmed: never typed
        await r.handle({"type": "field", "call_id": "c1", "field_id": "team_name",
                        "state": {"value": "Byte Bandits", "confirmed": True}})
        assert await r.page.input_value("#in-team") == "Byte Bandits"
        assert "Byte Bandits" in await r.page.text_content("#bolo-bar")
        await r.handle({"type": "field", "call_id": "c1", "field_id": "team_name",
                        "state": {"value": None, "confirmed": False}})  # caller took it back
        assert await r.page.input_value("#in-team") == ""
        await r.handle({"type": "field", "call_id": "c1", "field_id": "team_name",
                        "state": {"value": "Byte Bandits", "confirmed": True}})
        await r.handle({"type": "field", "call_id": "other", "field_id": "team_name",
                        "state": {"value": "X", "confirmed": True}})  # another call: ignored
        assert await r.page.input_value("#in-team") == "Byte Bandits"
        await r.handle({"type": "submitted", "call_id": "c1", "reference": "BOLO-1"})
        assert await r.page.evaluate("document.body.dataset.submitted") is None  # not allowed
        allow["v"] = True  # team turns submit on for its own form, next call
        await r.handle({"type": "call_started", "call_id": "c2", "snapshot": {"form_id": "hack_v1"}})
        await r.handle({"type": "submitted", "call_id": "c2", "reference": "BOLO-2"})
        assert await r.page.evaluate("document.body.dataset.submitted") == "1"
        await r.handle({"type": "call_started", "call_id": "c3", "snapshot": {"form_id": "plain_v1"}})
        assert r.call_id is None  # forms without a web target are not followed
        await b.close()
    statuses = [(path.split("/")[3], body["status"]) for path, body in posts]
    assert ("c1", "opened") in statuses and ("c1", "typed") in statuses and ("c1", "ready") in statuses
    assert ("c2", "submitted") in statuses


def test_sign_in_token_and_fallback():
    import asyncio

    import httpx

    from filler.runner import sign_in

    def ok(req):
        assert req.url.path == "/api/auth/staff/login"
        return httpx.Response(200, json={"token": "T"})

    async def run(handler):
        async with httpx.AsyncClient(base_url="http://x", transport=httpx.MockTransport(handler)) as api:
            return await sign_in(api)

    import os

    os.environ.pop("BOLO_SERVICE_TOKEN", None)
    os.environ.pop("BOLO_FILLER_EMAIL", None)
    assert asyncio.run(run(ok)) is None  # nothing set: a laptop, the backend trusts this machine
    os.environ.update(BOLO_FILLER_EMAIL="staff@org.example", BOLO_FILLER_PASSWORD="pw")
    try:
        assert asyncio.run(run(ok)) == "T"
        assert asyncio.run(run(lambda req: httpx.Response(401))) is None
        os.environ["BOLO_SERVICE_TOKEN"] = "S"
        assert asyncio.run(run(ok)) == "S"  # the service token wins, no login needed
    finally:
        for k in ("BOLO_FILLER_EMAIL", "BOLO_FILLER_PASSWORD", "BOLO_SERVICE_TOKEN"):
            os.environ.pop(k, None)
