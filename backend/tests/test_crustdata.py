import asyncio
import json

import httpx
import pytest

from bolo import crustdata
from bolo.agent import Agent
from bolo.events import EventBus
from bolo.schema import FormField, FormSchema
from bolo.session import CallSession

from .fakes import fake_router, text, tool


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://api.crustdata.com")


def match(name, conf=1.0, industries=("Higher Education",), domain="iitm.ac.in"):
    return [{"matched_on": "x", "match_type": "name", "matches": [{"confidence_score": conf, "company_data": {
        "crustdata_company_id": 1, "basic_info": {"name": name, "primary_domain": domain,
                                                  "website": f"https://{domain}", "industries": list(industries)}}}]}]


async def test_identify_sends_headers_and_parses():
    seen = {}

    def h(req):
        seen.update(auth=req.headers["authorization"], ver=req.headers["x-api-version"], path=req.url.path,
                    body=json.loads(req.content))
        return httpx.Response(200, json=match("Indian Institute of Technology Madras"))

    got = await crustdata.Crustdata("k1", client(h)).identify("IIT Madras")
    assert seen == {"auth": "Bearer k1", "ver": "2025-11-01", "path": "/company/identify", "body": {"names": ["IIT Madras"]}}
    assert got["name"] == "Indian Institute of Technology Madras" and got["domain"] == "iitm.ac.in"
    assert got["confidence"] == 1.0


async def test_keys_rotate():
    used = []

    def h(req):
        used.append(req.headers["authorization"])
        if req.headers["authorization"] == "Bearer a":
            return httpx.Response(402, json={"error": {"type": "insufficient_credits"}})
        return httpx.Response(200, json=match("Acme"))

    c = crustdata.Crustdata("a, b", client(h))
    assert (await c.identify("Acme"))["name"] == "Acme"
    await c.identify("Acme2")
    assert used == ["Bearer a", "Bearer b", "Bearer b"] and c.status()["keys_usable"] == 1


def form(label="College / Institute Name"):
    return FormSchema.model_validate({"form_id": "t_v1", "title": "T", "fields": [
        {"id": "college", "label": label, "type": "text", "lookup": "organisation"},
        {"id": "full_name", "label": "Full name", "type": "text"}]})


@pytest.fixture(autouse=True)
def clean():
    crustdata._CACHE.clear()
    yield
    crustdata.set_client(None)


async def test_suggest_found_emits_event():
    bus = EventBus()
    q = bus.subscribe()
    s = CallSession(form(), bus=bus)
    crustdata.set_client(crustdata.Crustdata("k", client(lambda r: httpx.Response(
        200, json=match("Indian Institute of Technology Madras")))))
    note = await crustdata.suggest(s, "college", "IIT Madras")
    assert "Indian Institute of Technology Madras" in note
    ev = [q.get_nowait() for _ in range(q.qsize())]
    assert any(e["type"] == "lookup" and e["status"] == "found" for e in ev)


async def test_lookup_skips_low_confidence_and_errors(monkeypatch):
    s = CallSession(form(), bus=EventBus())
    crustdata.set_client(crustdata.Crustdata("k", client(lambda r: httpx.Response(200, json=match("IIT M", conf=0.5)))))
    assert await crustdata.suggest(s, "college", "IIT M") is None
    # a company match for a college question is wrong
    crustdata.set_client(crustdata.Crustdata("k", client(lambda r: httpx.Response(
        200, json=match("Madras Trading Co", industries=("Retail",), domain="mtc.com")))))
    assert await crustdata.suggest(s, "college", "Madras") is None
    crustdata.set_client(crustdata.Crustdata("k", client(lambda r: httpx.Response(500))))
    assert await crustdata.suggest(s, "college", "IIT Bombay") is None
    crustdata.set_client(crustdata.Crustdata(""))
    assert await crustdata.suggest(s, "college", "IIT Delhi") is None

    async def slow(self, name):
        await asyncio.sleep(10)

    monkeypatch.setattr(crustdata.Crustdata, "candidates", slow)
    monkeypatch.setattr(crustdata, "TIMEOUT_S", 0.05)
    crustdata.set_client(crustdata.Crustdata("k"))
    assert await crustdata.suggest(s, "college", "IIT Kanpur") is None


async def test_agent_appends_suggestion_to_tool_result():
    s = CallSession(form(), bus=EventBus())
    crustdata.set_client(crustdata.Crustdata("k", client(lambda r: httpx.Response(
        200, json=match("Indian Institute of Technology Madras")))))
    router = fake_router([[tool("set_field", field_id="college", value="IIT Madras", confidence=0.9)],
                          [text("Indian Institute of Technology Madras, sahi hai?")]])
    agent = Agent(s, router)
    [c async for c in agent.respond("IIT Madras")]
    tool_msg = [m for m in agent.history if m["role"] == "tool"][0]
    assert "Indian Institute of Technology Madras" in str(tool_msg["results"][0]["content"])
    assert s.fields["college"].value == "IIT Madras"  # saved as spoken until the caller agrees


def test_status_endpoint_never_shows_keys():
    from fastapi.testclient import TestClient

    from bolo import api

    crustdata.set_client(crustdata.Crustdata("secretkey1,secretkey2"))
    with TestClient(api.app) as c:
        r = c.get("/api/crustdata").json()
    assert r["configured"] is True and r["keys"] == 2 and "secretkey" not in str(r)


def many(*rows):
    return [{"matched_on": "x", "match_type": "name", "matches": [
        {"confidence_score": c, "company_data": {"crustdata_company_id": i, "basic_info": {
            "name": n, "primary_domain": d, "industries": list(ind)}}} for i, (n, c, d, ind) in enumerate(rows)]}]


async def test_tied_matches_give_no_suggestion():
    """Live: "IIT Madras" returns its fest, foundation and centres, all at 0.8: never guess between them."""
    s = CallSession(form(), bus=EventBus())
    crustdata.set_client(crustdata.Crustdata("k", client(lambda r: httpx.Response(200, json=many(
        ("Shaastra, IIT Madras", 0.8, "shaastra.org", ("Non-profit Organizations",)),
        ("CODE IIT Madras", 0.8, "iitm.ac.in", ("Education",)),
        ("IIT Madras Foundation", 0.8, "iitmfoundation.org", ("Non-profit Organization Management",)))))))
    assert await crustdata.suggest(s, "college", "IIT Madras") is None


async def test_education_checked_by_industry_not_name():
    s = CallSession(form(), bus=EventBus())
    crustdata.set_client(crustdata.Crustdata("k", client(lambda r: httpx.Response(200, json=many(
        ("Shaastra, IIT Madras", 1.0, "shaastra.org", ("Non-profit Organizations",)))))))
    assert await crustdata.suggest(s, "college", "Shaastra IIT") is None
    crustdata._CACHE.clear()
    crustdata.set_client(crustdata.Crustdata("k", client(lambda r: httpx.Response(200, json=many(
        ("Anna University", 1.0, "annauniv.edu", ("Higher Education",)),
        ("Anna University Alumni", 0.8, None, ("Non-profit Organizations",)))))))
    assert "Anna University" in await crustdata.suggest(s, "college", "anna univ")
