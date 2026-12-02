"""HTTP + WebSocket API. The voice pipeline and the dashboard both talk to this."""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import AsyncIterator, Literal

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel

from .agent import Agent, translate_to_english
from .llm import Router, router_from_env
from .events import ALL, bus
from .notify import alert as send_alert
from .outputs import render_pdf, send_receipt
from .schema import BUILDER_FORM, FormSchema, get_active_form_id, get_active_language, set_active_language, list_forms, load_form, set_active_form_id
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
    alerted: set = field(default_factory=set)  # staff alerts already sent for this call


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
    watcher = asyncio.create_task(_watch_loop())
    yield
    watcher.cancel()


LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}


def lan_allowed(host: str | None, path: str) -> bool:
    """The backend listens on the LAN only so phones can open ID-photo pages. Everything else
    (call data, officer actions, deletes, websockets) is for this machine unless BOLO_LAN_DASHBOARD=1."""
    return (host in LOOPBACK) or path.startswith("/u/") or os.getenv("BOLO_LAN_DASHBOARD") == "1"


class LanGuard:
    """ASGI middleware (covers HTTP and WebSocket) enforcing lan_allowed."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            host = (scope.get("client") or (None,))[0]
            if not lan_allowed(host, scope.get("path", "")):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                    return
                await send({"type": "http.response.start", "status": 403,
                            "headers": [(b"content-type", b"text/plain")]})
                await send({"type": "http.response.body", "body": b"Only ID upload pages are open on the network."})
                return
        await self.app(scope, receive, send)


app = FastAPI(title="Bolo", lifespan=lifespan)
app.add_middleware(LanGuard)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("BOLO_CORS", "http://localhost:3000,http://127.0.0.1:3000").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------- models ----------------
class StartCall(BaseModel):
    form_id: str | None = None  # None = the active form chosen on the dashboard
    caller: str | None = None
    channel: str = "web"
    greeting_language: str | None = None  # None = the line's language from the dashboard ("ask" = caller picks)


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


def _alert_once(c: LiveCall, kind: str, text: str) -> None:
    if kind in c.alerted:
        return
    c.alerted.add(kind)
    results = send_alert(kind, text)
    if results:
        bus.publish(c.session.id, {"type": "alert", "call_id": c.session.id, "kind": kind,
                                   "sent": any(r.get("sent") for r in results)})


async def _verify_after_call(c: LiveCall) -> None:
    from . import olostep, verify

    try:
        if await verify.verify_call(c.session, olostep.get_client()):
            state.store.save(c.session)
    except Exception as exc:  # noqa: BLE001 - best effort
        log.warning("web verification failed: %s", exc)


def _who(s: CallSession) -> str:
    name = s.fields["full_name"].value if "full_name" in s.fields else None
    phone = s.fields["phone"].value if "phone" in s.fields else s.caller
    return ", ".join(x for x in (name, phone) if x) or "unknown caller"


def _after_turn(c: LiveCall, first_new_line: int) -> None:
    s = c.session
    if s.status == "submitted" and c.receipt is None:
        c.receipt = s.receipt = send_receipt(s)
        bus.publish(s.id, {"type": "receipt", "call_id": s.id, **c.receipt})
    if s.status == "submitted" and s.form.form_id != BUILDER_FORM:
        _alert_once(c, "submitted", f"Bolo: new {s.form.title} from {_who(s)}. Ref {s.reference}.")
        if "web_check" not in c.alerted:  # after-call web verification, never blocks the call
            c.alerted.add("web_check")
            t = asyncio.create_task(_verify_after_call(c))
            c.tasks.add(t)
            t.add_done_callback(c.tasks.discard)
    if s.status == "handoff":
        _alert_once(c, "handoff", f"Bolo: {_who(s)} asked for a person ({s.handoff_reason}). Please call back.")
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
    active = get_active_form_id()
    return [{"form_id": f.form_id, "title": f.title, "organisation": f.organisation, "category": f.category,
             "brand": f.brand.model_dump(), "fields": len(f.fields), "active": f.form_id == active}
            for f in list_forms()]


@app.get("/api/forms/{form_id}/pdf")
def form_pdf(form_id: str) -> Response:
    """Blank, printable template of the form."""
    from .pdfdesign import render_form_pdf

    try:
        f = load_form(form_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    return Response(render_form_pdf(f, None, phone_line=os.getenv("BOLO_PHONE") or None),
                    media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{form_id}.pdf"'})


@app.get("/api/forms/{form_id}/hints")
def form_hints(form_id: str) -> dict:
    """Words the speech recogniser should expect on this form's calls (brand, labels, options)."""
    try:
        f = load_form(form_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    words: list[str] = [f.brand.name, f.organisation, f.title]
    for fld in f.fields:
        words.append(fld.label)
        words.extend(fld.options or [])
    seen, out = set(), []
    for w in words:
        if w and w.lower() not in seen:
            seen.add(w.lower())
            out.append(w)
    text = ", ".join(out)
    return {"text": " ".join(text.split()[:200])}


@app.api_route("/api/missed-call", methods=["GET", "POST"])
def missed_call(number: str) -> dict:
    """Asterisk reports a missed call; schedule a free callback that connects the caller to Bolo."""
    from . import callback

    try:
        path = callback.schedule(number)
    except callback.CallbackRefused as exc:
        log.info("callback refused for %s: %s", number, exc)
        bus.publish(ALL, {"type": "missed_call", "call_id": "", "number": number, "scheduled": False,
                          "reason": str(exc)})
        return {"scheduled": False, "reason": str(exc)}
    log.info("callback scheduled for %s: %s", number, path.name)
    bus.publish(ALL, {"type": "missed_call", "call_id": "", "number": number, "scheduled": True})
    return {"scheduled": True, "file": path.name}


@app.get("/api/olostep")
def olostep_status() -> dict:
    """Is Olostep set up, and how many credits this server has used (free trial: 500 requests)."""
    from . import olostep

    return olostep.get_client().status()


@app.get("/api/crustdata")
def crustdata_status() -> dict:
    """Crustdata keys and usage (counts only)."""
    from . import crustdata

    return crustdata.get_client().status()


class FromUrl(BaseModel):
    url: str
    organisation: str | None = None


@app.post("/api/forms/from-url")
async def form_from_url(body: FromUrl) -> dict:
    """Paste a link, get a phone line: Olostep reads the page, Bolo publishes it as the live phone form."""
    from .fromurl import form_from_url as build
    from .olostep import OlostepError

    from . import formimport

    if not body.url.startswith(("http://", "https://")):
        raise HTTPException(422, "Enter a full web address starting with https://")
    if formimport.form_kind(body.url):  # Tally / Google Forms: read the real form and type into it live
        try:
            out = await asyncio.to_thread(formimport.import_form, body.url, body.organisation)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(502, f"Could not open the form: {exc}") from exc
        bus.publish(ALL, {"type": "active_form", "call_id": "", "form_id": out["form_id"]})
        return out
    client = _olostep_or_400()
    try:
        out = await build(body.url, body.organisation, client, get_router())
    except OlostepError as exc:
        raise HTTPException(502, f"Olostep: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    bus.publish(ALL, {"type": "active_form", "call_id": "", "form_id": out["form_id"]})
    return out


class TargetUpdate(BaseModel):
    allow_submit: bool


@app.put("/api/forms/{form_id}/target")
def set_target(form_id: str, body: TargetUpdate) -> dict:
    """Allow Bolo to press Submit on the real form. Only for forms the team owns."""
    try:
        f = load_form(form_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    if not f.target:
        raise HTTPException(422, "This form was not imported from a real web form.")
    _update_form_json(form_id, target={**f.target, "allow_submit": body.allow_submit})
    return {"form_id": form_id, "allow_submit": body.allow_submit}


class LearnRequest(BaseModel):
    urls: list[str] | None = None


def _olostep_or_400():
    from . import olostep

    client = olostep.get_client()
    if not client.configured:
        raise HTTPException(400, "OLOSTEP_API_KEY missing: add it to backend/.env and restart")
    return client


@app.post("/api/forms/{form_id}/learn")
async def learn(form_id: str, body: LearnRequest) -> dict:
    """Fetch the organisation's pages with Olostep (before calls) and store them as knowledge."""
    from . import kb
    from .olostep import OlostepError

    try:
        f = load_form(form_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    urls = body.urls or f.knowledge_urls or ([f.source_url] if f.source_url else [])
    if not urls:
        raise HTTPException(422, "No website known for this form: send urls")
    client = _olostep_or_400()
    pages = []
    try:
        for u in urls[:3]:
            got = await client.crawl(u, max_pages=15)
            if not got:  # crawl gave nothing: fall back to the single page
                res = await client.scrape(u)
                got = [{"url": u, "markdown_content": res.get("markdown_content", "")}]
            pages.extend(got)
    except OlostepError as exc:
        raise HTTPException(502, f"Olostep: {exc}") from exc
    n = kb.add_pages(form_id, pages)
    bus.publish(ALL, {"type": "knowledge", "call_id": "", "form_id": form_id, **kb.status(form_id)})
    return {"form_id": form_id, "passages": n, **kb.status(form_id)}


@app.get("/api/forms/{form_id}/knowledge")
def knowledge(form_id: str) -> dict:
    from . import kb

    return kb.status(form_id)


class WatchUrl(BaseModel):
    url: str


def _update_form_json(form_id: str, **changes) -> None:
    import json as _json

    from . import schema as _schema

    path = _schema.FORMS_DIR / f"{form_id}.json"
    if not path.exists():
        raise HTTPException(404, f"No form {form_id}")
    data = _json.loads(path.read_text())
    data.update(changes)
    _schema.FormSchema.model_validate(data)
    path.write_text(_json.dumps(data, ensure_ascii=False, indent=2) + "\n")


@app.put("/api/forms/{form_id}/watch")
def set_watch(form_id: str, body: WatchUrl) -> dict:
    if not body.url.startswith(("http://", "https://")):
        raise HTTPException(422, "Enter a full web address starting with https://")
    _update_form_json(form_id, watch_url=body.url)
    return {"form_id": form_id, "watch_url": body.url}


async def _run_watch(form_id: str) -> dict:
    from . import notify, watch

    out = await watch.check_openings(form_id, _olostep_or_400(), state.store, deliver=notify.deliver)
    bus.publish(ALL, {"type": "opening_alerts", "call_id": "", "form_id": form_id, **out})
    return out


@app.post("/api/forms/{form_id}/watch/check")
async def check_watch(form_id: str) -> dict:
    from .olostep import OlostepError

    try:
        return await _run_watch(form_id)
    except HTTPException:
        raise
    except OlostepError as exc:
        raise HTTPException(502, f"Olostep: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 - odd page data must not become a 500
        log.warning("openings check failed for %s: %s", form_id, exc)
        raise HTTPException(502, f"Openings check failed: {exc}") from exc


async def _watch_loop() -> None:
    """Background openings check, opt-in with BOLO_WATCH_MINUTES (each check costs Olostep requests)."""
    from . import olostep

    raw = os.getenv("BOLO_WATCH_MINUTES")
    if not raw:
        return
    try:
        minutes = max(float(raw), 30.0)
    except ValueError:
        log.warning("BOLO_WATCH_MINUTES=%r is not a number: background openings check is off", raw)
        return
    while True:
        await asyncio.sleep(minutes * 60)
        if not olostep.get_client().configured:
            continue
        checked: set[str] = set()  # one scrape per URL per round, even if old form versions share it
        for f in list_forms():
            if f.watch_url and f.watch_url not in checked:
                checked.add(f.watch_url)
                try:
                    await _run_watch(f.form_id)
                except Exception as exc:  # noqa: BLE001 - keep the loop alive
                    log.warning("openings check failed for %s: %s", f.form_id, exc)


class ActiveForm(BaseModel):
    form_id: str


@app.get("/api/active-form")
def active_form() -> dict:
    return {"form_id": get_active_form_id()}


@app.put("/api/active-form")
def put_active_form(body: ActiveForm) -> dict:
    try:
        set_active_form_id(body.form_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    bus.publish(ALL, {"type": "active_form", "call_id": "", "form_id": body.form_id})
    return {"form_id": body.form_id}


@app.get("/api/forms/{form_id}")
def form(form_id: str) -> dict:
    try:
        return load_form(form_id).model_dump()
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---------------- calls ----------------
def _start_builder(body: StartCall) -> dict:
    from . import builder

    form = FormSchema(form_id=BUILDER_FORM, title="New form by voice", organisation="Bolo", listed=False)
    s = CallSession(form, caller=body.caller, channel=body.channel)
    s.draft = builder.FormDraft()
    agent = Agent(s, get_router(), greeting_language=body.greeting_language,
                  tools=builder.BUILDER_TOOLS, system=builder.builder_system(body.greeting_language),
                  tool_runner=lambda sess, name, args: builder.run_builder_tool(sess.draft, sess, name, args),
                  state_fn=lambda: f"Draft so far: title={s.draft.title or 'not set'}; "
                                   f"questions={[f['label'] for f in s.draft.fields] or 'none'}")
    state.calls[s.id] = LiveCall(session=s, agent=agent)
    state.store.add(s)
    bus.publish(ALL, {"type": "call_started", "call_id": s.id, "snapshot": s.snapshot()})
    return {"call_id": s.id, "snapshot": s.snapshot()}


@app.post("/api/builder/calls")
def start_builder_call(body: StartCall) -> dict:
    return _start_builder(body)


class LineLanguage(BaseModel):
    language: str


@app.get("/api/active-language")
def active_language() -> dict:
    return {"language": get_active_language()}


@app.put("/api/active-language")
def put_active_language(body: LineLanguage) -> dict:
    try:
        set_active_language(body.language)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"language": body.language}


@app.post("/api/calls")
def start_call(body: StartCall) -> dict:
    body.greeting_language = body.greeting_language or get_active_language()
    if (body.form_id or get_active_form_id()) == BUILDER_FORM:
        return _start_builder(body)
    try:
        f = load_form(body.form_id or get_active_form_id())
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    s = CallSession(f, caller=body.caller, channel=body.channel)
    _wire_resume(s)
    if body.caller:  # known number (SIP caller ID): pick up an unfinished application right away
        snap = state.store.find_resumable(body.caller, f.form_id)
        if snap:
            s.import_confirmed(snap)
            s.on_resumed(snap["id"])
            name = next((x["value"] for x in snap["fields"] if x["id"] == "full_name" and x["confirmed"]), None)
            nxt = s.next_field()
            s.add_note("Welcome back the caller" + (f" by name ({name})" if name else "") + ": tell them you "
                       "kept their earlier answers" + (f" and continue with {f.field(nxt).label}." if nxt else "."))
    c = LiveCall(session=s, agent=Agent(s, get_router(), greeting_language=body.greeting_language))
    state.calls[s.id] = c
    state.store.add(s)
    bus.publish(ALL, {"type": "call_started", "call_id": s.id, "snapshot": s.snapshot()})
    return {"call_id": s.id, "snapshot": s.snapshot()}


def _wire_resume(s: CallSession) -> None:
    s.resume_lookup = lambda phone: state.store.find_resumable(phone, s.form.form_id, exclude_id=s.id)

    def on_resumed(old_id: str) -> None:
        old = state.calls.get(old_id)
        if old:  # still in memory: update it too, so snapshots agree with the database
            old.session.status = "resumed"
            state.store.save(old.session)
        state.store.mark_resumed(old_id, by=s.id)
        bus.publish(ALL, {"type": "ended", "call_id": old_id, "status": "resumed"})

    s.on_resumed = on_resumed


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


class Typed(BaseModel):
    status: Literal["typed", "failed", "skipped", "page", "submitted", "ready", "opened", "cleared"]
    field_id: str | None = None
    detail: str | None = None


@app.post("/api/calls/{call_id}/typed")
def typed(call_id: str, body: Typed) -> dict:
    """The filler reports what it typed into the real web form (for backstage and the dashboard)."""
    c = state.calls.get(call_id)
    snap = None if c else state.store.load_snapshot(call_id)
    if not c and not snap:
        raise HTTPException(404, f"No call {call_id}")
    if c and body.field_id:
        c.session.typed[body.field_id] = body.status
        state.store.save(c.session)
    bus.publish(call_id, {"type": "typed", "call_id": call_id, **body.model_dump()})
    return {"ok": True}


class OfficerAction(BaseModel):
    action: str  # "reverify" | "say"
    field_id: str | None = None
    text: str | None = None


@app.post("/api/calls/{call_id}/officer")
def officer_action(call_id: str, body: OfficerAction) -> dict:
    """A human officer steers a live call: re-check a field, or pass a message through the agent."""
    c = state.calls.get(call_id)
    if not c:
        raise HTTPException(404, f"No live call {call_id}")
    s = c.session
    if s.status != "active":
        raise HTTPException(409, f"Call is {s.status}")
    if body.action == "reverify":
        try:
            label = s.form.field(body.field_id or "").label
        except KeyError as exc:
            raise HTTPException(422, str(exc)) from exc
        s.unconfirm_field(body.field_id)
        s.add_note(f"The officer asks you to re-check {label}. Ask the caller again and read it back.")
        s.add_line("officer", f"Asked to re-check: {label}")
    elif body.action == "say" and body.text:
        s.add_note(f"Officer message to relay naturally to the caller now: {body.text}")
        s.add_line("officer", body.text)
    else:
        raise HTTPException(422, "action must be reverify (with field_id) or say (with text)")
    state.store.save(s)
    return {"ok": True}


@app.delete("/api/calls/{call_id}")
def delete_call(call_id: str) -> dict:
    """Remove a call record (test calls, mistakes). A live call is ended first."""
    c = state.calls.pop(call_id, None)
    if c and c.session.status == "active":
        c.session.end()
    if not state.store.delete(call_id) and not c:
        raise HTTPException(404, f"No call {call_id}")
    bus.publish(ALL, {"type": "deleted", "call_id": call_id})
    return {"deleted": call_id}


@app.get("/api/calls/{call_id}/pdf")
def call_pdf(call_id: str) -> Response:
    from .outputs import render_snapshot_pdf

    c = state.calls.get(call_id)
    if c:
        pdf = render_pdf(c.session)
    else:  # an older call (server restarted): rebuild from the saved record
        snap = state.store.load_snapshot(call_id)
        if not snap:
            raise HTTPException(404, f"No call {call_id}")
        try:
            pdf = render_snapshot_pdf(snap)
        except KeyError as exc:  # its form file was removed
            raise HTTPException(404, str(exc)) from exc
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{call_id}.pdf"'})


# ---------------- ID photo upload ----------------
def _doc_context(token: str):
    from . import docs

    r = docs.get_request(token)
    c = state.calls.get(r.call_id) if r else None
    return r, c


@app.get("/u/{token}", response_class=HTMLResponse)
def upload_page(token: str) -> HTMLResponse:
    from . import docs

    r, c = _doc_context(token)
    if r is None:
        raise HTTPException(404, "Unknown link")
    live = c is not None and c.session.status == "active" and not r.expired
    form = c.session.form if c else None
    return HTMLResponse(docs.page_html(r if live else None, c.session.language if c else None,
                                       form.brand.name if form else "Bolo", form.brand.color if form else "#ea580c"),
                        status_code=200 if live else 410)


@app.post("/u/{token}", response_class=HTMLResponse)
async def upload_photo(token: str, photo: UploadFile = File(...)) -> HTMLResponse:
    from . import docs

    r, c = _doc_context(token)
    if r is None:
        raise HTTPException(404, "Unknown link")
    lang = c.session.language if c else None
    brand = (c.session.form.brand.name, c.session.form.brand.color) if c else ("Bolo", "#ea580c")

    def page(msg: str, code: int) -> HTMLResponse:  # friendly page on the caller's phone, never raw JSON
        return HTMLResponse(docs.message_html(msg, brand[0], brand[1]), status_code=code)

    if r.expired or c is None or c.session.status != "active":
        return HTMLResponse(docs.page_html(None, lang, *brand), status_code=410)
    if (photo.content_type or "") not in docs.IMAGE_TYPES:
        return page("Please send a photo (camera picture).", 415)
    data = await photo.read(docs.MAX_BYTES + 1)
    if len(data) > docs.MAX_BYTES:
        return page("The photo is too large. Please try again.", 413)
    c.session.emit("doc_uploaded", doc_type=r.doc_type)
    r.status = "uploaded"
    await docs.process_upload(r, c.session, data, photo.content_type or "image/jpeg", get_router())
    if "mismatch" in (c.session.doc_check or {}).get("result", {}).values():
        _alert_once(c, "doc_mismatch", f"Bolo: ID details do not match for {_who(c.session)} "
                                       f"(call {c.session.id}). Please review.")
    del data  # never stored
    state.store.save(c.session)
    form = c.session.form
    return HTMLResponse(docs.page_html(r, c.session.language, form.brand.name, form.brand.color, done=True))


class PublicUrl(BaseModel):
    url: str | None


@app.get("/api/public-url")
def get_public_url() -> dict:
    from . import docs

    return {"url": docs.public_base_url()}


@app.put("/api/public-url")
def put_public_url(body: PublicUrl) -> dict:
    from . import docs

    docs.set_public_url(body.url)
    bus.publish(ALL, {"type": "public_url", "call_id": "", "url": docs.public_base_url()})
    return {"url": docs.public_base_url()}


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
