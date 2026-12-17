"""The call evaluation harness (evals/calls/run.py): scoring, one scripted call, the report."""

import asyncio
import importlib.util
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from bolo import api
from bolo.schema import load_form
from bolo.store import Store

from .fakes import fake_router, text, tool

RUN = Path(__file__).resolve().parents[2] / "evals" / "calls" / "run.py"


@pytest.fixture(scope="module")
def run():
    spec = importlib.util.spec_from_file_location("eval_run", RUN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_score_uses_the_forms_own_normalisation(run):
    form = load_form("delivery_partner_v1")
    fields = [{"id": "full_name", "value": "Ramesh Yadav", "confirmed": True},
              {"id": "phone", "value": "9811122233", "confirmed": True},
              {"id": "city", "value": "Lucknow", "confirmed": False}]  # not confirmed: does not count
    s = run.score(form, {"full_name": "ramesh  yadav", "phone": "+91 98111 22233", "city": "Lucknow"}, fields)
    assert s["right"] == 2 and s["fields"] == 3 and list(s["wrong"]) == ["city"]


def test_personas_match_their_forms(run):
    import json

    for p in json.loads((RUN.parent / "personas.json").read_text()):
        form = load_form(p["form_id"])
        assert set(p["facts"]) <= {f.id for f in form.fields}, p["id"]


@pytest.fixture
def backend(tmp_path, monkeypatch):
    monkeypatch.setenv("BOLO_REQUIRE_CONSENT", "1")
    monkeypatch.setattr(api, "Store", lambda: Store(tmp_path / "t.db"))
    api.state.translate_router = fake_router()
    with TestClient(api.app):
        yield
    api.state.router = api.state.translate_router = None


def test_a_declining_caller(run, backend):
    api.state.router = fake_router([
        [text("Namaste! SwiftDrop ko aapke jawab milenge. Kya aap sehmat hain?")],
        [tool("record_consent", agreed=False)],
        [text("Theek hai, dhanyavaad.")],
    ])
    lines = iter(["nahi"])

    async def caller(agent_line, history):
        return next(lines, "bye")

    async def go():
        transport = httpx.ASGITransport(app=api.app, client=("127.0.0.1", 9))
        async with httpx.AsyncClient(transport=transport, base_url="http://bolo") as client:
            persona = {"id": "t", "form_id": "delivery_partner_v1", "phone": "9855566677", "facts": {},
                       "consent": False, "language": "Hindi"}
            return await run.run_call(client, persona, caller)

    r = asyncio.run(go())
    assert r["status"] == "declined" and r["passed_outcome"] and r["stored_caller_after_decline"] is None
    md = run.report([r], {"n": 2, "p50": 10.0, "p95": 20.0, "failovers": 0}, audio=False)
    assert "Expected outcome reached: 1/1" in md and "| t | declined (wanted declined) |" in md
