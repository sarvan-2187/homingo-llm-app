import json

import httpx
import pytest

from bolo.olostep import Olostep, OlostepError


def client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="https://api.olostep.com/v1")


async def test_scrape_sends_auth_and_schema():
    seen = {}

    def h(req):
        seen["auth"], seen["body"], seen["path"] = req.headers["authorization"], json.loads(req.content), req.url.path
        return httpx.Response(200, json={"id": "s1", "credits_consumed": 1,
                                         "result": {"markdown_content": "# Hi", "json_content": "{\"a\": 1}"}})

    o = Olostep("k", client(h))
    res = await o.scrape("https://example.com/jobs", llm_schema={"type": "object"})
    assert seen["auth"] == "Bearer k" and seen["path"] == "/v1/scrapes"
    assert seen["body"]["url_to_scrape"] == "https://example.com/jobs"
    assert seen["body"]["llm_extract"] == {"schema": {"type": "object"}}
    assert seen["body"]["formats"] == ["markdown", "json"]  # live API: json_content stays null without "json"
    assert res["markdown_content"] == "# Hi" and o.credits_used == 1


async def test_crawl_polls_until_done(monkeypatch):
    calls = {"status": 0}

    def h(req):
        p = req.url.path
        if req.method == "POST" and p == "/v1/crawls":
            return httpx.Response(200, json={"id": "c1", "status": "in_progress"})
        if p == "/v1/crawls/c1":
            calls["status"] += 1
            return httpx.Response(200, json={"id": "c1", "status": "completed" if calls["status"] >= 2 else "in_progress"})
        if p == "/v1/crawls/c1/pages":
            return httpx.Response(200, json={"pages": [{"url": "https://e.com/a", "retrieve_id": "r1"}]})
        if p == "/v1/retrieve":
            return httpx.Response(200, json={"markdown_content": "Salary 18000"})
        return httpx.Response(404)

    async def no_sleep(_):
        return None

    monkeypatch.setattr("bolo.olostep.asyncio.sleep", no_sleep)
    pages = await Olostep("k", client(h)).crawl("https://e.com", max_pages=5)
    assert pages == [{"url": "https://e.com/a", "markdown_content": "Salary 18000"}]


@pytest.mark.parametrize("resp", [httpx.Response(500, text="boom"), httpx.Response(200, text="not json")])
async def test_client_errors_are_clean(resp):
    o = Olostep("k", client(lambda req: resp))
    with pytest.raises(OlostepError):
        await o.scrape("https://e.com")


async def test_timeout_is_clean():
    def h(req):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(OlostepError, match="timed out"):
        await Olostep("k", client(h)).search("x")


def test_missing_key_not_configured(monkeypatch):
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    assert Olostep().configured is False


@pytest.mark.parametrize("payload", [[1, 2], "text", {"result": "oops"}])
async def test_odd_json_shapes_are_clean(payload):
    o = Olostep("k", client(lambda req: httpx.Response(200, json=payload)))
    try:
        res = await o.scrape("https://e.com")
    except OlostepError:
        return
    assert isinstance(res, dict)


async def test_crawl_without_id_is_clean():
    with pytest.raises(OlostepError):
        await Olostep("k", client(lambda req: httpx.Response(200, json={"status": "x"}))).crawl("https://e.com")


async def test_crawl_stops_on_failed(monkeypatch):
    polls = []

    def h(req):
        if req.method == "POST":
            return httpx.Response(200, json={"id": "c1"})
        polls.append(1)
        return httpx.Response(200, json={"id": "c1", "status": "failed"})

    async def no_sleep(_):
        return None

    monkeypatch.setattr("bolo.olostep.asyncio.sleep", no_sleep)
    with pytest.raises(OlostepError, match="failed"):
        await Olostep("k", client(h)).crawl("https://e.com")
    assert len(polls) == 1


async def test_crawl_follows_cursor_and_counts_requests(monkeypatch):
    def h(req):
        p = req.url.path
        if req.method == "POST":
            return httpx.Response(200, json={"id": "c1"})
        if p == "/v1/crawls/c1":
            return httpx.Response(200, json={"status": "completed"})
        if req.url.params.get("cursor") == "2":
            return httpx.Response(200, json={"pages": [{"url": "https://e/b", "markdown_content": "B"}]})
        return httpx.Response(200, json={"pages": [{"url": "https://e/a", "markdown_content": "A"}], "cursor": "2"})

    o = Olostep("k", client(h))
    pages = await o.crawl("https://e.com", max_pages=5)
    assert [p["url"] for p in pages] == ["https://e/a", "https://e/b"]
    assert o.requests_made == 4


async def test_keys_rotate_when_one_runs_out():
    used = []

    def h(req):
        used.append(req.headers["authorization"])
        if req.headers["authorization"] == "Bearer k1":
            return httpx.Response(402, json={"error": "Insufficient credits"})
        return httpx.Response(200, json={"result": {"markdown_content": "ok"}})

    o = Olostep("k1, k2,k3", client(h))
    assert o.configured and len(o.keys) == 3
    assert (await o.scrape("https://e.com"))["markdown_content"] == "ok"
    await o.scrape("https://e.com")
    assert used == ["Bearer k1", "Bearer k2", "Bearer k2"]  # the spent key is not retried
    st = o.status()
    assert st["keys"] == 3 and st["keys_usable"] == 2 and st["active_key"] == 2
    assert "k2" not in str(st)  # never expose key text


@pytest.mark.parametrize("code", [401, 403, 429])
async def test_rejected_or_limited_key_moves_on(code):
    def h(req):
        if req.headers["authorization"] == "Bearer a":
            return httpx.Response(code, text="no")
        return httpx.Response(200, json={"links": []})

    assert await Olostep("a,b", client(h)).search("x") == []


async def test_all_keys_spent_is_clean():
    o = Olostep("a,b", client(lambda req: httpx.Response(402, text="Insufficient credits")))
    with pytest.raises(OlostepError, match="keys"):
        await o.scrape("https://e.com")


async def test_server_error_does_not_burn_keys():
    used = []

    def h(req):
        used.append(req.headers["authorization"])
        return httpx.Response(500, text="boom")

    with pytest.raises(OlostepError):
        await Olostep("a,b", client(h)).scrape("https://e.com")
    assert used == ["Bearer a"]


# ---------- Task 2: paste a link -> phone form ----------
import shutil  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from bolo import api, olostep, schema  # noqa: E402
from bolo.store import Store  # noqa: E402

from .fakes import FakeOlostep, fake_router, text  # noqa: E402

EXTRACTED = {
    "title": "Barista Application", "organisation": "Brew Lab Cafe", "category": "Jobs",
    "description": "Join our cafe team.",
    "fields": [{"label": "Full name", "type": "text"}, {"label": "Mobile number", "type": "phone"},
               {"label": "Experience", "type": "choice", "options": ["none", "1 year", "2+ years"]},
               {"label": "Can start from", "type": "date", "when": "future"}],
}


@pytest.fixture
def api_env(tmp_path, monkeypatch):
    d = tmp_path / "forms"
    shutil.copytree(schema.FORMS_DIR, d)
    monkeypatch.setattr(schema, "FORMS_DIR", d)
    monkeypatch.setattr(schema, "_ACTIVE_FILE", d / ".active")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.router = fake_router()
    yield d
    olostep.set_client(None)
    api.state.router = None


def test_from_url_publishes_form(api_env):
    olostep.set_client(FakeOlostep(json_content=EXTRACTED, markdown="# Brew Lab\nWe pay Rs 15000 per month."))
    with TestClient(api.app) as c:
        r = c.post("/api/forms/from-url", json={"url": "https://brewlab.example/jobs"})
        assert r.status_code == 200, r.text
        fid = r.json()["form_id"]
        f = schema.load_form(fid)
        assert f.source_url == "https://brewlab.example/jobs" and [x.id for x in f.fields][:2] == ["full_name", "phone"]
        assert schema.get_active_form_id() == fid
        assert c.get(f"/api/forms/{fid}/knowledge").json()["pages"] == 1   # page kept as knowledge


def test_from_url_uses_router_fallback(api_env):
    import json as _json

    olostep.set_client(FakeOlostep(json_content=None, markdown="# Brew Lab jobs\nApply as barista."))
    api.state.router = fake_router([[text(_json.dumps(EXTRACTED))]])
    with TestClient(api.app) as c:
        r = c.post("/api/forms/from-url", json={"url": "https://brewlab.example/jobs"})
        assert r.status_code == 200 and r.json()["title"] == "Barista Application"


def test_from_url_enriches_thin_extraction(api_env):
    """Live Swiggy page: Olostep found only the sign-up box ("Enter your name"). Our LLM fills the rest."""
    import json as _json

    thin = {"title": "Swiggy Delivery Partner", "fields": [{"label": "Enter your name", "type": "text"}]}
    olostep.set_client(FakeOlostep(json_content=thin, markdown="Register: Enter your name, Select a city, Mobile"))
    api.state.router = fake_router([[text(_json.dumps(EXTRACTED))]])
    with TestClient(api.app) as c:
        r = c.post("/api/forms/from-url", json={"url": "https://ride.example"})
        assert r.status_code == 200, r.text
        f = schema.load_form(r.json()["form_id"])
        assert len(f.fields) >= 4 and {"full_name", "phone"} <= {x.id for x in f.fields}


def test_from_url_counts_questions_that_survive_checks(api_env):
    """Live: Olostep gave 4+ fields but the builder rejected some (a choice with no options)."""
    import json as _json

    raw = {"title": "Riders", "fields": [
        {"label": "Full name", "type": "text"}, {"label": "Mobile", "type": "phone"},
        {"label": "Documents", "type": "choice"}, {"label": "Vehicle", "type": "choice"}]}
    olostep.set_client(FakeOlostep(json_content=raw, markdown="Ride with us. Earn up to Rs 30,000."))
    api.state.router = fake_router([[text(_json.dumps(EXTRACTED))]])
    with TestClient(api.app) as c:
        f = schema.load_form(c.post("/api/forms/from-url", json={"url": "https://ride.example"}).json()["form_id"])
    assert len(f.fields) >= 4


def test_from_url_adds_name_and_mobile_and_cleans_labels(api_env):
    few = {"title": "Tutor Application", "fields": [
        {"label": "Enter your name", "type": "text"}, {"label": "Select a city", "type": "text"},
        {"label": "Subject you teach", "type": "text"}, {"label": "Years of experience", "type": "number"}]}
    olostep.set_client(FakeOlostep(json_content=few, markdown=""))
    with TestClient(api.app) as c:
        f = schema.load_form(c.post("/api/forms/from-url", json={"url": "https://t.example"}).json()["form_id"])
    labels = [x.label for x in f.fields]
    assert "Name" in labels and "City" in labels and not any(l.lower().startswith(("enter", "select")) for l in labels)
    assert [x.id for x in f.fields][:2] == ["full_name", "phone"]


def test_from_url_failure_publishes_nothing(api_env):
    before = set(p.name for p in api_env.glob("*.json"))
    olostep.set_client(FakeOlostep(error="503 upstream"))
    with TestClient(api.app) as c:
        assert c.post("/api/forms/from-url", json={"url": "https://x.example"}).status_code == 502
        olostep.set_client(FakeOlostep(json_content={"title": "Empty", "fields": []}, markdown="nothing"))
        api.state.router = fake_router([[text("{}")]])
        assert c.post("/api/forms/from-url", json={"url": "https://x.example"}).status_code == 422
    assert set(p.name for p in api_env.glob("*.json")) == before


def test_from_url_without_key_400(api_env, monkeypatch):
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    olostep.set_client(olostep.Olostep(api_key=""))
    with TestClient(api.app) as c:
        assert c.post("/api/forms/from-url", json={"url": "https://x.example"}).status_code == 400


def test_olostep_status_endpoint(api_env):
    fake = FakeOlostep()
    fake.credits_used = 7
    olostep.set_client(fake)
    with TestClient(api.app) as c:
        assert c.get("/api/olostep").json() == {"configured": True, "credits_used": 7, "requests_made": 0, "keys": 1, "keys_usable": 1, "active_key": 1}
