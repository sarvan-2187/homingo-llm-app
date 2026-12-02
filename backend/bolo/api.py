"""HTTP + WebSocket API. The voice pipeline and the dashboard both talk to this."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import AsyncIterator

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel

from .agent import Agent, translate_to_english
from .llm import Router, router_from_env
from .events import ALL, bus
from .outputs import render_pdf, send_receipt
from .schema import list_forms, load_form
from .session import CallSession
from .store import Store

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bolo.api")


@dataclass
class LiveCall:
    session: CallSession
    agent: Agent
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    receipt: dict | None = None
    tasks: set = field(default_factory=set)  # keep refs so running turns are not garbage-collected


class State:
    store: Store
    calls: dict[str, LiveCall]
    router: Router | None = None            # conversation (strongest models first)
    translate_router: Router | None = None  # dashboard translation (can be cheaper/faster providers)


state = State()


def get_router() -> Router:
    if state.router is None:
        state.router = router_from_env()
    return state.router


def get_translate_router() -> Router:
    if state.translate_router is None:
        state.translate_router = router_from_env("LLM_TRANSLATE_PROVIDERS")
    return state.translate_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    state.store = Store()
    state.calls = {}
    yield


app = FastAPI(title="Bolo", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("BOLO_CORS", "*").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------- models ----------------
class StartCall(BaseModel):
    form_id: str = "scholarship_v1"
    caller: str | None = None
    channel: str = "web"
    greeting_language: str = "Hindi"


class Turn(BaseModel):
    text: str
    lang: str | None = None


# ---------------- helpers ----------------
def live(call_id: str) -> LiveCall:
    c = state.calls.get(call_id)
    if not c:
        raise HTTPException(404, f"No live call {call_id}")
    return c


async def _translate_new_lines(c: LiveCall, start: int) -> None:
    s = c.session
    if (s.language or "").startswith("en") or os.getenv("BOLO_TRANSLATE", "1") == "0":
        return
    for i in range(start, len(s.transcript)):
        line = s.transcript[i]
        if line.english:
            continue
        try:
            s.set_translation(i, await translate_to_english(get_translate_router(), line.text))
        except Exception as exc:  # translation is cosmetic; never fail the call
            log.warning("translate failed: %s", exc)


def _after_turn(c: LiveCall, first_new_line: int) -> None:
    s = c.session
    if s.status == "submitted" and c.receipt is None:
        c.receipt = send_receipt(s)
        bus.publish(s.id, {"type": "receipt", "call_id": s.id, **c.receipt})
    state.store.save(s)
    asyncio.create_task(_translate_new_lines(c, first_new_line))


_DONE = object()


async def _run_turn(c: LiveCall, gen: AsyncIterator[str], out: asyncio.Queue) -> None:
    """Run one agent turn to completion, even if the HTTP client goes away.

    When a caller interrupts, the voice pipeline drops the stream. The turn must
    still finish so tool calls get their results and the Claude history stays valid.
    """
    async with c.lock:
        start = len(c.session.transcript)
        try:
            async for chunk in gen:
                out.put_nowait(chunk)
        except Exception as exc:
            log.exception("agent error")
            bus.publish(c.session.id, {"type": "error", "call_id": c.session.id, "error": str(exc)})
            out.put_nowait("Sorry, I had a problem. Please say that again.")
        finally:
            out.put_nowait(_DONE)
            _after_turn(c, start)


async def _stream(c: LiveCall, gen: AsyncIterator[str]) -> AsyncIterator[bytes]:
    out: asyncio.Queue = asyncio.Queue()
    task = asyncio.create_task(_run_turn(c, gen, out))
    c.tasks.add(task)
    task.add_done_callback(c.tasks.discard)
    while (chunk := await out.get()) is not _DONE:
        yield chunk.encode()


# ---------------- forms ----------------
@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "live_calls": len(state.calls)}


@app.get("/api/llm")
def llm_status() -> dict:
    """Which providers are configured, and which are cooling down after a failure."""
    return {"conversation": get_router().status(), "translation": get_translate_router().status()}


@app.get("/api/forms")
def forms() -> list[dict]:
    return [{"form_id": f.form_id, "title": f.title, "organisation": f.organisation, "fields": len(f.fields)}
            for f in list_forms()]


@app.get("/api/forms/{form_id}")
def form(form_id: str) -> dict:
    try:
        return load_form(form_id).model_dump()
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---------------- calls ----------------
@app.post("/api/calls")
def start_call(body: StartCall) -> dict:
    try:
        f = load_form(body.form_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    s = CallSession(f, caller=body.caller, channel=body.channel)
    c = LiveCall(session=s, agent=Agent(s, get_router(), greeting_language=body.greeting_language))
    state.calls[s.id] = c
    state.store.add(s)
    bus.publish(ALL, {"type": "call_started", "call_id": s.id, "snapshot": s.snapshot()})
    return {"call_id": s.id, "snapshot": s.snapshot()}


@app.get("/api/calls")
def calls() -> list[dict]:
    return state.store.list_calls()


@app.get("/api/calls/{call_id}")
def call(call_id: str) -> dict:
    snap = state.store.load_snapshot(call_id)
    if not snap:
        raise HTTPException(404, f"No call {call_id}")
    return snap


@app.post("/api/calls/{call_id}/greet")
async def greet(call_id: str) -> StreamingResponse:
    c = live(call_id)
    return StreamingResponse(_stream(c, c.agent.greet()), media_type="text/plain; charset=utf-8")


@app.post("/api/calls/{call_id}/turn")
async def turn(call_id: str, body: Turn) -> StreamingResponse:
    c = live(call_id)
    if body.lang:
        c.session.set_language(body.lang)
    return StreamingResponse(_stream(c, c.agent.respond(body.text)), media_type="text/plain; charset=utf-8")


@app.post("/api/calls/{call_id}/end")
def end_call(call_id: str) -> dict:
    c = live(call_id)
    c.session.end()
    state.store.save(c.session)  # keep in memory so the PDF stays downloadable (MVP)
    return c.session.snapshot()


@app.get("/api/calls/{call_id}/pdf")
def call_pdf(call_id: str) -> Response:
    c = state.calls.get(call_id)
    if not c:
        raise HTTPException(404, "PDF is only available for calls since the server started (MVP).")
    return Response(render_pdf(c.session), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{call_id}.pdf"'})


# ---------------- live events ----------------
async def _pump(ws: WebSocket, topic: str) -> None:
    await ws.accept()
    q = bus.subscribe(topic)
    try:
        while True:
            await ws.send_json(await q.get())
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bus.unsubscribe(q, topic)


@app.websocket("/ws")
async def ws_all(ws: WebSocket) -> None:
    await _pump(ws, ALL)


@app.websocket("/ws/calls/{call_id}")
async def ws_call(ws: WebSocket, call_id: str) -> None:
    await _pump(ws, call_id)
