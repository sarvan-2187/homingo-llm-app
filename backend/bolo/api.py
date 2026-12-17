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
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel

from .agent import Agent, translate_to_english
from .llm import AllProvidersFailed, Router, router_from_env
from .events import ALL, bus
from .notify import alert as send_alert
from .outputs import render_pdf, send_receipt
from .schema import BUILDER_FORM, MENU_FORM, DocumentSpec, FormField, FormSchema, get_active_form_id, get_active_language, set_active_language, list_forms, load_form, set_active_form_id
from .session import CallSession
from .store import Store
from . import auth
from .accounts import Principal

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
    accounts: "Accounts"  # noqa: F821 - set in lifespan
    access_log: "AccessLog"  # noqa: F821 - who opened which application (set in lifespan)
    metrics: "Metrics"  # noqa: F821 - call and turn measurements (set in lifespan)
    backup: "Backup"  # noqa: F821 - backup and restore of the data folder (set in lifespan)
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
    from . import auth
    from .accounts import Accounts

    if os.getenv("BOLO_HOSTED") == "1" and not auth.enabled():
        raise RuntimeError("BOLO_HOSTED=1 needs sign-in: remove BOLO_AUTH=0 before going public.")
    if os.getenv("BOLO_HOSTED") == "1":
        missing = [k for k in HOSTED_REQUIRED_KEYS if not (os.getenv(k) or "").strip()]
        if missing:
            raise RuntimeError("BOLO_HOSTED=1 needs these keys (comma-separated lists are fine): " + ", ".join(missing))

    from . import backup as _backup, notify as _notify, schema as _schema
    from .store import DB_PATH

    # Render's free disk is wiped on every deploy: bring the data back before anything opens it.
    state.backup = _backup.Backup(DB_PATH, _schema.FORMS_DIR, _notify._COUNT_FILE)
    try:
        state.backup.restore_on_boot()
    except Exception as exc:  # noqa: BLE001 - start empty rather than not at all
        log.error("restore from backup failed: %s", exc)
    state.store = Store()
    state.calls = {}
    state.accounts = auth.accounts = Accounts(state.store.db)
    demo_accounts = os.getenv("BOLO_DEMO_ACCOUNTS", "1") != "0"  # 0 on any real deployment
    state.accounts.demo = demo_accounts
    state.accounts.seed_demo(staff=demo_accounts)
    state.accounts.ensure_superadmin(os.getenv("BOLO_SUPERADMIN_EMAIL"), os.getenv("BOLO_SUPERADMIN_PASSWORD"))
    if os.getenv("BOLO_DEMO_DATA", "1") != "0":  # demo applications for the demo applicant numbers
        from .demo import seed_demo_calls

        seed_demo_calls(state.store)
    from .applicants import ApplicantService

    def forget_in_memory(call_id: str) -> None:
        """A call kept in memory must not save the deleted answers back: wipe it and save the stub."""
        c = state.calls.get(call_id)
        if c and c.session.status != "deleted":
            c.session.wipe_deleted()
            state.store.save(c.session)

    state.applicants = ApplicantService(state.store, state.accounts, on_deleted=forget_in_memory)
    from . import privacy

    state.access_log = privacy.AccessLog(state.store.db)
    from .metrics import Metrics

    state.metrics = Metrics(state.store.db)
    watcher = asyncio.create_task(_watch_loop())
    retention = asyncio.create_task(_retention_loop(forget_in_memory))
    backups = asyncio.create_task(_backup_loop())
    yield
    watcher.cancel()
    retention.cancel()
    backups.cancel()
    await asyncio.to_thread(state.backup.run_once)  # last changes before the server stops


async def _backup_loop() -> None:
    """Upload a backup whenever something changed (BACKUP_URL; every BACKUP_INTERVAL_S seconds)."""
    from . import backup as _backup

    if not state.backup.enabled:
        return
    while True:
        await asyncio.sleep(_backup.interval_s())
        await asyncio.to_thread(state.backup.run_once)


async def _retention_loop(forget_in_memory) -> None:
    """Once at start, then daily: wipe applications older than BOLO_RETENTION_DAYS (DPDP storage limit)."""
    from . import privacy

    while True:
        try:
            wiped = privacy.purge_expired(state.store, state.access_log, on_deleted=forget_in_memory)
            for call_id in wiped:
                state.calls.pop(call_id, None)
                bus.publish(ALL, {"type": "deleted", "call_id": call_id})
            if wiped:
                log.info("retention: wiped %d applications older than %d days", len(wiped),
                         privacy.retention_days())
        except Exception as exc:  # noqa: BLE001 - try again tomorrow
            log.warning("retention check failed: %s", exc)
        await asyncio.sleep(86400)


# Every key a hosted deployment must have. ANTHROPIC_API_KEY stays optional.
HOSTED_REQUIRED_KEYS = ("GEMINI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "OLOSTEP_API_KEY", "CRUSTDATA_API_KEY")

LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}
# Open to phones and laptops on the network: ID photo pages, the public directory, sign-in, "My applications".
PUBLIC_PREFIXES = ("/u/", "/api/public/", "/api/auth/", "/api/me/")


def lan_allowed(host: str | None, path: str, forwarded: bool = False) -> bool:
    """The backend listens on the LAN only so phones can open ID-photo pages. Everything else
    (call data, officer actions, deletes, websockets) is for this machine unless BOLO_LAN_DASHBOARD=1."""
    if os.getenv("BOLO_HOSTED") == "1":  # on a host like Render every request comes through its proxy;
        return True                         # sign-in (BOLO_AUTH, required in this mode) guards staff pages
    if forwarded:  # came through a tunnel (cloudflared): only the ID photo pages are meant for the internet
        return path.startswith("/u/")
    return ((host in LOOPBACK) or path.startswith(PUBLIC_PREFIXES)
            or os.getenv("BOLO_LAN_DASHBOARD") == "1")


class LanGuard:
    """ASGI middleware (covers HTTP and WebSocket) enforcing lan_allowed."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            host = (scope.get("client") or (None,))[0]
            names = {k.lower() for k, _ in scope.get("headers", [])}
            forwarded = bool(names & {b"cf-connecting-ip", b"x-forwarded-for", b"forwarded"})
            if not lan_allowed(host, scope.get("path", ""), forwarded):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                    return
                await send({"type": "http.response.start", "status": 403,
                            "headers": [(b"content-type", b"text/plain")]})
                await send({"type": "http.response.body", "body": b"Only ID upload pages are open on the network."})
                return
        await self.app(scope, receive, send)


def cors_origins() -> list[str]:
    """Website addresses allowed to call the API. Spaces and trailing slashes are ignored, because the
    browser sends the origin without them ("https://site.app/" would otherwise never match)."""
    raw = os.getenv("BOLO_CORS", "http://localhost:3000,http://127.0.0.1:3000")
    return [o.strip().rstrip("/") for o in raw.split(",") if o.strip().rstrip("/")]


app = FastAPI(title="Bolo", lifespan=lifespan)
app.add_middleware(LanGuard)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------- models ----------------
class StartCall(BaseModel):
    form_id: str | None = None  # None = the active form chosen on the dashboard
    caller: str | None = None
    channel: str = "web"
    greeting_language: str | None = None  # None = the line's language from the dashboard ("ask" = caller picks)
    lock_language: bool = False  # set by the backend: the greeting language is fixed for the whole call
    dialed: str | None = None  # number the caller dialled: 9595 applicants, 4444 organisations, 95xx one form


class Turn(BaseModel):
    text: str
    lang: str | None = None         # language speech-to-text heard, or the caller's keypad choice
    lang_source: str = "stt"        # "stt" (a guess: shown, never switches the call) or "keypad"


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


async def _send_to_org(c: LiveCall) -> None:
    from . import webhooks

    s = c.session
    try:
        result = await webhooks.deliver(s.form.form_id, s.snapshot())
    except Exception as exc:  # noqa: BLE001 - delivery is best effort; the application is already saved
        log.warning("webhook delivery failed: %s", exc)
        return
    if result is None:
        return
    s.delivery = result
    s.emit("delivery", **result)
    state.store.save(s)
    state.access_log.record(None, "webhook", call_id=s.id, org_id=s.form.org_id,
                            detail=f"{result['host']}: {'sent' if result['ok'] else result['error']}")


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
        if "duplicates" not in c.alerted:  # same phone / Aadhaar last 4 on this form: flag both for staff
            c.alerted.add("duplicates")
            from . import duplicates

            try:
                duplicates.check(state.store, s)
            except Exception as exc:  # noqa: BLE001 - a flag must never break a submission
                log.warning("duplicate check failed: %s", exc)
        _alert_once(c, "submitted", f"Bolo: new {s.form.title} from {_who(s)}. Ref {s.reference}.")
        if "webhook" not in c.alerted:  # send to the organisation's own system (webhook / Google Sheet)
            c.alerted.add("webhook")
            t = asyncio.create_task(_send_to_org(c))
            c.tasks.add(t)
            t.add_done_callback(c.tasks.discard)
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


async def _run_turn(c: LiveCall, gen: AsyncIterator[str], out: asyncio.Queue, kind: str = "turn") -> None:
    """Run one agent turn to completion, even if the HTTP client goes away.

    When a caller interrupts, the voice pipeline drops the stream. The turn must
    still finish so tool calls get their results and the Claude history stays valid.
    """
    import time as _time

    async with c.lock:
        start = len(c.session.transcript)
        t0, first = _time.monotonic(), None
        rounds0, fails0 = getattr(c.agent, "rounds", 0), getattr(c.agent, "failovers", 0)
        try:
            async for chunk in gen:
                if first is None and chunk.strip():
                    first = _time.monotonic()
                out.put_nowait(chunk)
            if getattr(c.session, "pending_form", None):  # menu line: the caller just picked a form
                _swap_to_form(c)
                out.put_nowait(" ")
                async for chunk in c.agent.greet():
                    out.put_nowait(chunk)
        except Exception as exc:
            log.exception("agent error")
            bus.publish(c.session.id, {"type": "error", "call_id": c.session.id, "error": str(exc)})
            out.put_nowait("Sorry, I had a problem. Please say that again.")
        finally:
            out.put_nowait(_DONE)
            _after_turn(c, start)
            _record_turn(c, kind, t0, first, _time.monotonic(), rounds0, fails0)


def _record_turn(c: LiveCall, kind: str, t0: float, first: float | None, end: float,
                 rounds0: int, fails0: int) -> None:
    """Backend timing for one turn (never breaks a call)."""
    try:
        state.metrics.record_turn(
            c.session, "backend", kind, first_text_ms=round((first - t0) * 1000, 1) if first else None,
            total_ms=round((end - t0) * 1000, 1), provider=(c.session.llm or {}).get("provider"),
            rounds=getattr(c.agent, "rounds", 0) - rounds0, failovers=getattr(c.agent, "failovers", 0) - fails0)
    except Exception as exc:  # noqa: BLE001
        log.warning("turn metrics not recorded: %s", exc)


async def _stream(c: LiveCall, gen: AsyncIterator[str], kind: str = "turn") -> AsyncIterator[bytes]:
    out: asyncio.Queue = asyncio.Queue()
    task = asyncio.create_task(_run_turn(c, gen, out, kind))
    c.tasks.add(task)
    task.add_done_callback(c.tasks.discard)
    while (chunk := await out.get()) is not _DONE:
        yield chunk.encode()


# ---------------- sign-in ----------------
class StaffLogin(BaseModel):
    email: str
    password: str


class PhoneOnly(BaseModel):
    phone: str
    lang: str | None = None


class PhoneCode(BaseModel):
    phone: str
    code: str


def _org_name(org_id: str | None) -> str | None:
    o = state.accounts.org(org_id)
    return o["name"] if o else None


@app.post("/api/auth/staff/login")
def staff_login(body: StaffLogin) -> dict:
    tok = state.accounts.login_staff(body.email, body.password)
    if not tok:
        raise HTTPException(401, "Wrong email or password")
    p = state.accounts.principal(tok)
    return {"token": tok, "role": p.kind, "org_id": p.org_id, "org_name": _org_name(p.org_id), "email": p.email}


@app.post("/api/auth/applicant/code")
def applicant_code(body: PhoneOnly) -> dict:
    out = state.accounts.send_code(body.phone, "login", body.lang)
    if out.get("error") == "too_many":
        raise HTTPException(429, "Too many codes. Try again in an hour.")
    if out.get("error") == "not_sent":
        raise HTTPException(503, "SMS is not set up on this server, so no code was sent. Use a demo number, "
                                 "or connect an SMS gateway (see docs). For testing, the code is in the backend log.")
    if out.get("error"):
        raise HTTPException(422, "Enter a 10-digit mobile number")
    return out


@app.post("/api/auth/applicant/login")
def applicant_login(body: PhoneCode) -> dict:
    from .accounts import norm_phone

    tok = state.accounts.login_applicant(body.phone, body.code)
    if not tok:
        raise HTTPException(401, "Wrong or expired code")
    return {"token": tok, "phone": norm_phone(body.phone)}


@app.get("/api/auth/me")
def auth_me(request: Request) -> dict:
    from . import auth

    p = auth.current(request)
    if p is None:
        raise HTTPException(401, "Not signed in")
    return {**p.as_dict(), "org_name": _org_name(p.org_id)}


@app.post("/api/auth/logout")
def auth_logout(request: Request) -> dict:
    from . import auth

    state.accounts.logout(auth.bearer(request))
    return {"ok": True}


@app.get("/api/auth/demo")
def auth_demo() -> dict:
    """Demo accounts shown on the sign-in page. These credentials work only for demo accounts."""
    from . import accounts as A

    if not state.accounts.demo:
        return {"staff": [], "password": None, "applicants": [], "code": None}
    return {"staff": [{"email": e, "org_id": o, "org_name": A.DEMO_ORGS[o], "role": r}
                      for e, (o, r) in A.DEMO_STAFF.items()],
            "password": A.DEMO_PASSWORD, "applicants": list(A.DEMO_APPLICANTS), "code": A.DEMO_CODE}


# ---------------- public directory and "My applications" ----------------
def _keep_ready(f: FormSchema) -> list[str]:
    def nice(x: str) -> str:
        return {"aadhaar": "Aadhaar", "voter_id": "Voter ID", "any_photo_id": "any photo ID",
                "pan": "PAN card"}.get(x, x.replace("_", " ").capitalize())

    out = [nice(d.type) + (f" (or {', '.join(nice(a) for a in d.accept)})" if d.accept else "") for d in f.documents]
    return out + ["Your mobile number"]


@app.get("/api/public/directory")
def public_directory() -> dict:
    """Organisations and their open forms, for /apply (and for helpers at a CSC). No call data."""
    from . import menu
    from .schema import LINE_LANGUAGES

    from .schema import APPLICANT_LINE, ORG_LINE, form_codes

    digits = {f.form_id: i for i, f in enumerate(menu.menu_forms(), 1)}  # keypad number on the menu line
    codes = form_codes()
    by_org: dict[str, list[dict]] = {}
    for f in list_forms():
        if f.form_id.startswith("__"):
            continue
        by_org.setdefault(f.org_id, []).append({
            "form_id": f.form_id, "title": f.title, "organisation": f.organisation, "category": f.category,
            "description": f.description, "brand": f.brand.model_dump(),
            "languages": [lang for lang in LINE_LANGUAGES if lang != "ask"],
            "questions": [x.label for x in f.fields], "keep_ready": _keep_ready(f),
            "menu_digit": digits.get(f.form_id), "code": codes.get(f.form_id)})
    orgs = [{"org_id": oid, "name": _org_name(oid) or oid, "forms": fs} for oid, fs in by_org.items()]
    return {"phone": os.getenv("BOLO_PHONE") or None, "line": get_active_form_id(),
            "applicant_line": APPLICANT_LINE, "organisation_line": ORG_LINE,
            "orgs": sorted(orgs, key=lambda o: o["name"].lower())}


@app.get("/api/public/track/{reference}")
def track_reference(reference: str) -> dict:
    """Status of an application by the reference in the SMS receipt. Status only: no answers, no numbers."""
    out = state.applicants.track(reference)
    if not out:
        raise HTTPException(404, "No application with that reference")
    return out


@app.get("/api/me/applications")
def my_applications(p: Principal = Depends(auth.applicant)) -> list[dict]:
    return [{**a, "pdf_url": f"/api/me/applications/{a['call_id']}/pdf"}
            for a in state.applicants.applications(p.phone)]


@app.get("/api/me/applications/{call_id}/pdf")
def my_application_pdf(call_id: str, p: Principal = Depends(auth.applicant)) -> Response:
    from .outputs import render_snapshot_pdf

    if call_id not in {a["call_id"] for a in state.applicants.applications(p.phone)}:
        raise HTTPException(404, f"No application {call_id}")
    c = state.calls.get(call_id)
    pdf = render_pdf(c.session) if c else render_snapshot_pdf(state.store.load_snapshot(call_id))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{call_id}.pdf"'})


class DeleteRequest(BaseModel):
    code: str | None = None
    lang: str | None = None


@app.post("/api/me/delete")
def my_delete(body: DeleteRequest, p: Principal = Depends(auth.applicant)) -> dict:
    """Delete my data: first call sends a code by SMS, second call with the code deletes everything."""
    if not body.code:
        out = state.applicants.start_delete(p.phone, body.lang)
        if out.get("error") == "too_many":
            raise HTTPException(429, "Too many codes. Try again in an hour.")
        if out.get("error") == "not_sent":
            raise HTTPException(503, "SMS is not set up on this server, so no code was sent.")
        return {"sent": out["sent"], "count": out["count"]}
    out = state.applicants.confirm_delete(p.phone, body.code, body.lang)
    if out.get("error"):
        raise HTTPException(422, "Wrong or expired code. Nothing was deleted.")
    return out


# ---------------- forms ----------------
@app.api_route("/api/ping", methods=["GET", "HEAD"])
def ping() -> dict:
    """For uptime monitors (UptimeRobot): keeps a free Render service awake. Touches nothing."""
    return {"ok": True}


@app.api_route("/api/health", methods=["GET", "HEAD"])
def health() -> dict:
    return {"ok": True, "live_calls": len(state.calls)}


@app.get("/api/llm")
def llm_status() -> dict:
    """Which providers are configured, and which are cooling down after a failure."""
    return {"conversation": get_router().status(), "translation": get_translate_router().status()}


@app.get("/api/forms")
def forms(p: Principal = Depends(auth.staff)) -> list[dict]:
    """Super-admin: every listed form. Staff: their organisation's forms, unlisted ones too (to re-list)."""
    from .schema import form_codes

    active = get_active_form_id()
    codes = form_codes()
    mine = list_forms() if p.kind == "superadmin" else [f for f in list_forms(include_hidden=True)
                                                        if f.org_id == p.org_id]
    return [{"form_id": f.form_id, "title": f.title, "organisation": f.organisation, "category": f.category,
             "brand": f.brand.model_dump(), "fields": len(f.fields), "active": f.form_id == active,
             "org_id": f.org_id, "listed": f.listed, "code": codes.get(f.form_id)}
            for f in mine]


def _own_form(form_id: str, p: Principal) -> FormSchema:
    """The form, if this staff member's organisation owns it (404 otherwise, so ids do not leak)."""
    try:
        f = load_form(form_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    if not auth.can_see(p, f.org_id):
        raise HTTPException(404, f"No form {form_id}")
    return f


class FormCode(BaseModel):
    code: str


@app.put("/api/forms/{form_id}/code")
def set_code(form_id: str, body: FormCode, p: Principal = Depends(auth.staff)) -> dict:
    """The number callers dial to reach this form directly (shown on the Apply page and posters)."""
    from .schema import set_form_code

    _own_form(form_id, p)
    try:
        code = set_form_code(form_id, body.code)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    bus.publish(ALL, {"type": "forms_changed", "call_id": "", "form_id": form_id, "org_id": load_form(form_id).org_id})
    return {"form_id": form_id, "code": code}


class Listed(BaseModel):
    listed: bool


@app.put("/api/forms/{form_id}/listed")
def set_listed(form_id: str, body: Listed, p: Principal = Depends(auth.staff)) -> dict:
    """Open or close a form on the menu line and the public /apply directory."""
    _own_form(form_id, p)
    _update_form_json(form_id, listed=body.listed)
    bus.publish(ALL, {"type": "forms_changed", "call_id": "", "form_id": form_id, "org_id": load_form(form_id).org_id})
    return {"form_id": form_id, "listed": body.listed}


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
def missed_call(number: str, p: Principal = Depends(auth.machine)) -> dict:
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
async def form_from_url(body: FromUrl, p: Principal = Depends(auth.staff)) -> dict:
    """Paste a link, get a phone line: Olostep reads the page, Bolo publishes it as the live phone form."""
    from .fromurl import form_from_url as build
    from .olostep import OlostepError

    from . import formimport

    if not body.url.startswith(("http://", "https://")):
        raise HTTPException(422, "Enter a full web address starting with https://")
    org_id = p.org_id or "bolo"
    organisation = body.organisation or (_org_name(org_id) if p.kind != "superadmin" else None)
    live_now = p.kind == "superadmin"  # only the super-admin changes the shared line
    if formimport.form_kind(body.url):  # Tally / Google Forms: read the real form and type into it live
        try:
            out = await asyncio.to_thread(formimport.import_form, body.url, organisation, org_id, live_now)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except httpx.HTTPError as exc:
            raise HTTPException(502, f"Could not open the form: {exc}") from exc
        if live_now:
            bus.publish(ALL, {"type": "active_form", "call_id": "", "form_id": out["form_id"]})
        return out
    client = _olostep_or_400()
    try:
        out = await build(body.url, organisation, client, get_router(), org_id=org_id, make_live=live_now)
    except OlostepError as exc:
        raise HTTPException(502, f"Olostep: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if live_now:
        bus.publish(ALL, {"type": "active_form", "call_id": "", "form_id": out["form_id"]})
    return out


class TargetUpdate(BaseModel):
    allow_submit: bool


@app.put("/api/forms/{form_id}/target")
def set_target(form_id: str, body: TargetUpdate, p: Principal = Depends(auth.staff)) -> dict:
    """Allow Bolo to press Submit on the real form. Only for forms the team owns."""
    f = _own_form(form_id, p)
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
async def learn(form_id: str, body: LearnRequest, p: Principal = Depends(auth.staff)) -> dict:
    """Fetch the organisation's pages with Olostep (before calls) and store them as knowledge."""
    from . import kb
    from .olostep import OlostepError

    f = _own_form(form_id, p)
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


# ---------------- paper forms (bolo-ocr on a GPU laptop) ----------------
PAPER_MAX_BYTES = 10 * 1024 * 1024


async def _read_scan(file: UploadFile, langs: str) -> dict:
    from . import ocr, paperform

    data = await file.read(PAPER_MAX_BYTES + 1)
    if len(data) > PAPER_MAX_BYTES:
        raise HTTPException(413, "The file is larger than 10 MB. Take a smaller photo or split the PDF.")
    if not data:
        raise HTTPException(422, "The file is empty.")
    try:
        return await ocr.read(data, paperform.safe_filename(file.filename), file.content_type or "", langs)
    except ocr.OcrOffline as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/ocr")
async def ocr_status(p: Principal = Depends(auth.staff)) -> dict:
    """Is the paper-form reader (bolo-ocr) reachable? The dashboard shows the paper buttons only then."""
    from . import ocr

    return await ocr.status()


@app.post("/api/forms/from-scan")
async def form_from_scan(file: UploadFile = File(...), organisation: str | None = Form(None),
                         langs: str = Form("en,hi"), p: Principal = Depends(auth.staff)) -> dict:
    """A scanned blank paper form becomes a phone form (published, not made the shared line's form)."""
    from . import paperform

    from . import ocr

    if not (await ocr.status())["online"]:
        raise HTTPException(503, ocr.OFFLINE)
    scan = await _read_scan(file, langs)
    org_id = p.org_id or "bolo"
    organisation = organisation or (_org_name(org_id) if p.kind != "superadmin" else None)
    try:
        return await paperform.blank_to_form(scan, organisation, org_id, get_router())
    except AllProvidersFailed as exc:
        raise HTTPException(503, f"The AI model that reads the questions is not available: {exc}") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/forms/{form_id}/paper/extract")
async def paper_extract(form_id: str, file: UploadFile = File(...), langs: str = Form("en,hi"),
                        p: Principal = Depends(auth.staff)) -> dict:
    """Read a filled paper form: a draft answer per question for staff to check. Nothing is stored."""
    from . import paperform

    from . import ocr

    f = _own_form(form_id, p)
    if not (await ocr.status())["online"]:
        raise HTTPException(503, ocr.OFFLINE)
    scan = await _read_scan(file, langs)
    try:
        fields = await paperform.extract_answers(f, scan, get_router())
    except AllProvidersFailed as exc:
        raise HTTPException(503, f"The AI model that matches answers to questions is not available: {exc}") from exc
    return {"form_id": form_id, "fields": fields, "lines": paperform.numbered_lines(scan)}


class PaperSubmit(BaseModel):
    values: dict[str, str | None]
    confidence: dict[str, float] = {}
    consent_signed: bool = False


@app.post("/api/forms/{form_id}/paper/submit")
async def paper_submit(form_id: str, body: PaperSubmit, p: Principal = Depends(auth.staff)) -> dict:
    """Save staff-checked answers from a paper form as an application (reference, SMS receipt, checks)."""
    from . import paperform

    f = _own_form(form_id, p)
    if not body.consent_signed:
        raise HTTPException(422, "Confirm the applicant signed the consent on the paper form.")
    try:
        s = paperform.build_application(f, body.values, body.confidence, p.email or "staff")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    s.applicants = state.applicants
    c = LiveCall(session=s, agent=Agent(s, get_router()))
    state.calls[s.id] = c
    state.store.add(s)
    bus.publish(ALL, {"type": "call_started", "call_id": s.id, "org_id": f.org_id, "snapshot": s.snapshot()})
    state.access_log.record(p, "paper_entry", call_id=s.id, org_id=f.org_id)
    _after_turn(c, 0)  # receipt, duplicate check, staff alert, webhook: same as a phone application
    state.store.close(s.id)
    return {"call_id": s.id, "reference": s.reference, "receipt": s.receipt}


class FormEdit(BaseModel):
    """What the dashboard's form editor sends. Everything else in the form file is kept as it is."""
    title: str
    intro: str = ""
    description: str = ""
    fields: list[FormField]
    documents: list[DocumentSpec] = []


@app.put("/api/forms/{form_id}")
def edit_form(form_id: str, body: FormEdit, p: Principal = Depends(auth.staff)) -> dict:
    """Save questions edited in the dashboard. Calls already running keep the questions they started with."""
    import json as _json

    from . import formedit, schema as _schema
    from .pdfdesign import render_form_pdf

    f = _own_form(form_id, p)
    if not body.title.strip():
        raise HTTPException(422, "Give the form a title.")
    try:
        formedit.check(f, body.fields, body.documents)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    path = _schema.FORMS_DIR / f"{form_id}.json"
    data = _json.loads(path.read_text(encoding="utf-8"))
    data.update(title=body.title.strip(), intro=body.intro, description=body.description,
                fields=[x.model_dump(by_alias=True, exclude_none=True, exclude_defaults=True) | {"id": x.id,
                        "label": x.label, "type": x.type} for x in body.fields],
                documents=[d.model_dump() for d in body.documents])
    form = _schema.FormSchema.model_validate(data)
    path.write_text(_json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pdf_dir = _schema.FORMS_DIR / "pdf"
    pdf_dir.mkdir(exist_ok=True)
    (pdf_dir / f"{form_id}.pdf").write_bytes(render_form_pdf(form, None))
    bus.publish(ALL, {"type": "form_updated", "call_id": "", "form_id": form_id, "org_id": form.org_id})
    return form.model_dump(by_alias=True)


class WebhookTarget(BaseModel):
    url: str


@app.get("/api/forms/{form_id}/webhook")
def get_webhook(form_id: str, p: Principal = Depends(auth.staff)) -> dict:
    from . import webhooks

    _own_form(form_id, p)
    t = webhooks.get_target(form_id) or {}
    return {"form_id": form_id, "url": t.get("url")}  # the secret is shown only when it is made


@app.put("/api/forms/{form_id}/webhook")
def put_webhook(form_id: str, body: WebhookTarget, p: Principal = Depends(auth.staff)) -> dict:
    """Send every submitted application on this form to this URL (a webhook or a Google Sheet script)."""
    from . import webhooks

    _own_form(form_id, p)
    try:
        t = webhooks.set_target(form_id, body.url)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"form_id": form_id, **t}


@app.delete("/api/forms/{form_id}/webhook")
def delete_webhook(form_id: str, p: Principal = Depends(auth.staff)) -> dict:
    from . import webhooks

    _own_form(form_id, p)
    webhooks.clear_target(form_id)
    return {"form_id": form_id, "url": None}


@app.post("/api/forms/{form_id}/webhook/test")
async def test_webhook(form_id: str, p: Principal = Depends(auth.staff)) -> dict:
    """Send a sample application (no real data) so the organisation can check its sheet or endpoint."""
    from . import webhooks

    f = _own_form(form_id, p)
    sample = {"form_id": f.form_id, "form_title": f.title, "org_id": f.org_id, "reference": "BOLO-TEST-0000",
              "language": "hi", "channel": "test", "duplicates": [],
              "fields": [{"id": x.id, "label": x.label, "value": "(sample)", "confidence": 1.0} for x in f.fields]}
    result = await webhooks.deliver(form_id, sample, event="application.test",
                                    sleep=lambda _s: asyncio.sleep(0))
    if result is None:
        raise HTTPException(404, "No address set for this form")
    return result


@app.get("/api/webhooks/google-sheets-script")
def google_sheets_script() -> Response:
    """The Apps Script an organisation pastes into its Google Sheet to receive applications as rows."""
    from . import webhooks

    return Response(webhooks.APPS_SCRIPT, media_type="text/plain; charset=utf-8")


@app.get("/api/forms/{form_id}/knowledge")
def knowledge(form_id: str, p: Principal = Depends(auth.staff)) -> dict:
    from . import kb

    _own_form(form_id, p)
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
def set_watch(form_id: str, body: WatchUrl, p: Principal = Depends(auth.staff)) -> dict:
    _own_form(form_id, p)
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
async def check_watch(form_id: str, p: Principal = Depends(auth.staff)) -> dict:
    from .olostep import OlostepError

    _own_form(form_id, p)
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
def put_active_form(body: ActiveForm, p: Principal = Depends(auth.superadmin)) -> dict:
    try:
        set_active_form_id(body.form_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    bus.publish(ALL, {"type": "active_form", "call_id": "", "form_id": body.form_id})
    return {"form_id": body.form_id}


@app.get("/api/forms/{form_id}")
def form(form_id: str) -> dict:
    try:
        return load_form(form_id).model_dump(by_alias=True)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


# ---------------- calls ----------------
def _start_builder(body: StartCall) -> dict:
    from . import builder

    form = FormSchema(form_id=BUILDER_FORM, title="New form by voice", organisation="Bolo", listed=False)
    s = CallSession(form, caller=body.caller, channel=body.channel)
    s.draft = builder.FormDraft()
    if body.lock_language:
        s.lock_language(body.greeting_language)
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
def start_builder_call(body: StartCall, p: Principal = Depends(auth.service_or_staff)) -> dict:
    if p is not auth.SERVICE:
        body.caller = None
    return _start_builder(body)


class LineLanguage(BaseModel):
    language: str


@app.get("/api/active-language")
def active_language() -> dict:
    return {"language": get_active_language()}


@app.put("/api/active-language")
def put_active_language(body: LineLanguage, p: Principal = Depends(auth.superadmin)) -> dict:
    try:
        set_active_language(body.language)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"language": body.language}


def _staff_test_call(body: StartCall, p: Principal) -> None:
    """Staff start typed test calls from the dashboard: only on their own organisation's forms, and
    never as a caller number (that would let anyone pick up a stranger's unfinished application)."""
    body.caller, body.dialed = None, None
    if p.kind == "superadmin":
        return
    fid = body.form_id or get_active_form_id()
    if fid in (BUILDER_FORM, MENU_FORM):
        raise HTTPException(403, "Pick one of your own forms for a test call")
    try:
        org = load_form(fid).org_id
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    if org != p.org_id:
        raise HTTPException(403, "Pick one of your own forms for a test call")
    body.form_id = fid


def _call_access(call_id: str, p: Principal) -> None:
    """The voice bot and filler may run any call; staff only their organisation's."""
    if p is not auth.SERVICE:
        _check_call_org(call_id, p)


@app.post("/api/calls")
def start_call(body: StartCall, p: Principal = Depends(auth.service_or_staff)) -> dict:
    from .schema import APPLICANT_LINE, ORG_LINE, form_for_code

    from .schema import line_language_fixed

    if p is not auth.SERVICE:
        _staff_test_call(body, p)
    import time as _time

    live_now = sum(1 for c in state.calls.values()  # a call stuck "active" for an hour no longer counts
                   if c.session.status == "active" and _time.time() - c.session.started_at < 3600)
    if live_now >= int(os.getenv("BOLO_MAX_LIVE_CALLS", "20")):  # each call spends AI credit
        raise HTTPException(429, "Too many calls at once. Try again in a minute.")

    # A language sent by the voice bot or fixed on the dashboard locks the call; "ask" and the unset
    # default (Hindi greeting) let the caller choose.
    if body.greeting_language or line_language_fixed():
        body.greeting_language = body.greeting_language or get_active_language()
        body.lock_language = body.greeting_language != "ask"
    body.greeting_language = body.greeting_language or get_active_language()
    dialed = (body.dialed or "").strip()
    if dialed == ORG_LINE:
        return _start_builder(body)
    if dialed == APPLICANT_LINE:
        return _start_menu(body)
    if dialed and not body.form_id:
        body.form_id = form_for_code(dialed)  # a form's direct code; unknown codes fall back to the line
    if (body.form_id or get_active_form_id()) == BUILDER_FORM:
        return _start_builder(body)
    if (body.form_id or get_active_form_id()) == MENU_FORM:
        return _start_menu(body)
    try:
        f = load_form(body.form_id or get_active_form_id())
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    s = CallSession(f, caller=body.caller, channel=body.channel)
    if body.lock_language:
        s.lock_language(body.greeting_language)
    _wire_resume(s)
    s.applicants = state.applicants  # status and delete-my-data by phone
    _resume_on_start(s)
    c = LiveCall(session=s, agent=Agent(s, get_router(), greeting_language=body.greeting_language))
    state.calls[s.id] = c
    state.store.add(s)
    bus.publish(ALL, {"type": "call_started", "call_id": s.id, "org_id": f.org_id, "snapshot": s.snapshot()})
    return {"call_id": s.id, "snapshot": s.snapshot()}


def _resume_on_start(s: CallSession) -> None:
    """Known number (SIP caller ID): pick up an unfinished application right away."""
    from .tools import consent_required

    if not s.caller:
        return
    snap = state.store.find_resumable(s.caller, s.form.form_id, exclude_id=s.id)
    if not snap:
        return

    def resume() -> None:
        s.import_confirmed(snap)
        s.on_resumed(snap["id"])
        name = next((x["value"] for x in snap["fields"] if x["id"] == "full_name" and x["confirmed"]), None)
        nxt = s.next_field()
        s.add_note("Welcome back the caller" + (f" by name ({name})" if name else "") + ": tell them you "
                   "kept their earlier answers" + (f" and continue with {s.form.field(nxt).label}." if nxt else "."))

    if consent_required():
        s.after_consent = resume  # nothing is copied before the caller agrees; a no leaves it resumable
    else:
        resume()


MENU_EXTRA_TOOLS = ("check_status", "delete_my_data", "set_language", "handoff_to_human", "end_call")


def _start_menu(body: StartCall) -> dict:
    """The shared Bolo number: the caller picks a form; the call then continues on that form."""
    import json as _json

    from . import menu
    from .tools import TOOLS, run_tool

    form = FormSchema(form_id=MENU_FORM, title="Bolo", organisation="Bolo", listed=False, org_id="bolo")
    s = CallSession(form, caller=body.caller, channel=body.channel)
    s.applicants = state.applicants
    s.line_language = body.greeting_language
    if body.lock_language:
        s.lock_language(body.greeting_language)

    def runner(sess: CallSession, name: str, args: dict) -> str:
        if name == "pick_form":
            fs = menu.menu_forms()
            said = str(args.get("choice", ""))
            f = menu.match_choice(said, fs)
            if f is not None:
                sess.pending_form = f.form_id
            return _json.dumps(menu.pick_result(f, fs, said=said), ensure_ascii=False)
        return run_tool(sess, name, args)

    tools = menu.MENU_TOOLS + [t for t in TOOLS if t["name"] in MENU_EXTRA_TOOLS]
    agent = Agent(s, get_router(), greeting_language=body.greeting_language, tools=tools,
                  system=menu.menu_system(body.greeting_language), tool_runner=runner,
                  state_fn=lambda: "Menu: the caller has not chosen a form yet.")
    if body.caller:  # an unfinished application from this number: offer it before asking anything else
        unfinished = [(snap["started_at"], f) for f in menu.menu_forms()
                      if (snap := state.store.find_resumable(body.caller, f.form_id))]
        if unfinished:
            f = max(unfinished, key=lambda x: x[0])[1]
            s.add_note(f"This caller has an unfinished {f.title} application ({f.organisation}). After the greeting, "
                       f"ask if they want to continue it; if yes, call pick_form with \"{f.title}\".")
    state.calls[s.id] = LiveCall(session=s, agent=agent)
    state.store.add(s)
    bus.publish(ALL, {"type": "call_started", "call_id": s.id, "org_id": "bolo", "snapshot": s.snapshot()})
    return {"call_id": s.id, "snapshot": s.snapshot()}


def _swap_to_form(c: LiveCall) -> None:
    """Menu choice made: same call id, caller and transcript; a fresh session and agent on the chosen form."""
    old = c.session
    f = load_form(old.pending_form)
    s = CallSession(f, caller=old.caller, channel=old.channel)
    # The menu talk (which may include other organisations' statuses) is not kept on this organisation's call.
    s.id, s.started_at = old.id, old.started_at
    if old.language_locked:
        s.lock_language(old.language)
    else:
        s.language = old.language
    _wire_resume(s)
    s.applicants = state.applicants
    _resume_on_start(s)
    c.session = s
    c.agent = Agent(s, get_router(), greeting_language=old.language or getattr(old, "line_language", None)
                    or get_active_language())
    state.store.live[s.id] = s
    state.store.save(s)
    bus.publish(ALL, {"type": "call_started", "call_id": s.id, "org_id": f.org_id, "snapshot": s.snapshot()})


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
def calls(p: Principal = Depends(auth.staff)) -> list[dict]:
    out = state.store.list_calls(org_id=auth.scope(p))
    state.access_log.record_list(p, auth.scope(p), len(out))
    return out


@app.get("/api/calls/{call_id}")
def call(call_id: str, p: Principal = Depends(auth.staff)) -> dict:
    snap = state.store.load_snapshot(call_id, org_id=auth.scope(p))
    if not snap:
        raise HTTPException(404, f"No call {call_id}")
    state.access_log.record(p, "view", call_id=call_id, org_id=snap.get("org_id"))
    return snap


@app.post("/api/calls/{call_id}/opened")
def call_opened(call_id: str, p: Principal = Depends(auth.staff)) -> list[dict]:
    """The dashboard opened this application: log the view and return who has looked at it."""
    _check_call_org(call_id, p)
    state.access_log.record(p, "view", call_id=call_id, org_id=state.store.call_org(call_id))
    return state.access_log.for_call(call_id)


@app.get("/api/calls/{call_id}/access")
def call_access(call_id: str, p: Principal = Depends(auth.staff)) -> list[dict]:
    """Who opened, downloaded, decided on or deleted this application, newest first."""
    _check_call_org(call_id, p)
    return state.access_log.for_call(call_id)


@app.get("/api/access-log")
def access_log(limit: int = 500, p: Principal = Depends(auth.staff)) -> list[dict]:
    """The organisation's access log (the super-admin sees every organisation)."""
    return state.access_log.recent(org_id=auth.scope(p), limit=min(max(limit, 1), 5000))


@app.get("/api/backup")
def backup_status(p: Principal = Depends(auth.superadmin)) -> dict:
    """When the data was last backed up (BACKUP_URL), and whether this server restored at boot."""
    return state.backup.status()


@app.get("/api/privacy")
def privacy_status(p: Principal = Depends(auth.staff)) -> dict:
    from . import privacy

    return {"retention_days": privacy.retention_days(), "access_log": True}


class OrgStatus(BaseModel):
    status: Literal["received", "under_review", "approved", "needs_document", "rejected"]
    reason: str | None = None


def _snapshot_phone(snap: dict) -> str | None:
    """Applicant's number on a saved call: the phone answer, else the first phone question, else caller ID."""
    fields = snap.get("fields", [])
    for f in fields:
        if f.get("id") == "phone" and f.get("value"):
            return f["value"]
    for f in fields:
        if f.get("type") == "phone" and f.get("value"):
            return f["value"]
    return snap.get("caller")


@app.put("/api/calls/{call_id}/status")
def set_status(call_id: str, body: OrgStatus, p: Principal = Depends(auth.staff)) -> dict:
    """Staff decision on a submitted application; the applicant gets an SMS in their language."""
    from . import notify, sms

    snap = state.store.load_snapshot(call_id, org_id=auth.scope(p))
    if not snap:
        raise HTTPException(404, f"No call {call_id}")
    if snap.get("status") != "submitted":
        raise HTTPException(409, "Only submitted applications get a status")
    reason = (body.reason or "").strip() or None
    if body.status == "needs_document" and not reason:
        raise HTTPException(422, "Say which document is needed")
    snap = state.store.set_org_status(call_id, body.status, reason, p.email)
    state.access_log.record(p, f"status:{body.status}", call_id=call_id, org_id=snap.get("org_id"))
    to = _snapshot_phone(snap)
    org = _org_name(snap.get("org_id")) or "Bolo"
    from .accounts import DEMO_APPLICANTS, norm_phone

    text = sms.status_text(snap.get("language"), org, snap.get("reference"), body.status, reason)
    if not to:
        out = {"sent": False, "reason": "no phone number", "body": text}
    elif norm_phone(to) in DEMO_APPLICANTS:  # demo numbers never get a real SMS
        out = {"sent": False, "reason": "demo number: not sent, shown here", "body": text}
    else:
        out = notify.deliver(to, text, snap.get("reference"))
    bus.publish(call_id, {"type": "status", "call_id": call_id, "org_id": snap.get("org_id"),
                          "status": body.status, "reason": reason, "history": snap.get("status_history", [])})
    return {"status": body.status, "sms": out}


@app.get("/api/calls/{call_id}/brief")
def call_brief(call_id: str, p: Principal = Depends(auth.service_or_staff)) -> dict:
    """What the voice bot needs between turns (no answers)."""
    _call_access(call_id, p)
    snap = state.store.load_snapshot(call_id)
    if not snap:
        raise HTTPException(404, f"No call {call_id}")
    return {k: snap.get(k) for k in ("id", "form_id", "status", "language", "language_locked", "pace")}


def _check_call_org(call_id: str, p: Principal) -> None:
    if p.kind != "superadmin" and state.store.call_org(call_id) != p.org_id:
        raise HTTPException(404, f"No call {call_id}")


@app.post("/api/calls/{call_id}/greet")
async def greet(call_id: str, p: Principal = Depends(auth.service_or_staff)) -> StreamingResponse:
    _call_access(call_id, p)
    c = live(call_id)
    return StreamingResponse(_stream(c, c.agent.greet(), "greet"), media_type="text/plain; charset=utf-8")


@app.post("/api/calls/{call_id}/turn")
async def turn(call_id: str, body: Turn, p: Principal = Depends(auth.service_or_staff)) -> StreamingResponse:
    _call_access(call_id, p)
    c = live(call_id)
    if body.lang:
        c.session.set_language(body.lang, source="keypad" if body.lang_source == "keypad" else "stt")
    return StreamingResponse(_stream(c, c.agent.respond(body.text)), media_type="text/plain; charset=utf-8")


@app.post("/api/calls/{call_id}/end")
def end_call(call_id: str, p: Principal = Depends(auth.service_or_staff)) -> dict:
    _call_access(call_id, p)
    c = live(call_id)
    if c.session.awaiting_consent():  # hung up before agreeing: keep only an anonymous stub
        c.session.decline("no_form" if c.session.form.form_id == MENU_FORM else "hung_up")
    c.session.end()
    state.store.save(c.session)  # keep in memory so the PDF stays downloadable (MVP)
    return c.session.snapshot()


class Typed(BaseModel):
    status: Literal["typed", "failed", "skipped", "page", "submitted", "ready", "opened", "cleared"]
    field_id: str | None = None
    detail: str | None = None


@app.post("/api/calls/{call_id}/typed")
def typed(call_id: str, body: Typed, p: Principal = Depends(auth.machine)) -> dict:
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


class VoiceTiming(BaseModel):
    """The voice bot's timing of one turn, in milliseconds from the end of the caller's speech."""
    stt_ms: float | None = None          # to the final transcript
    first_text_ms: float | None = None   # to the backend's first words
    first_audio_ms: float | None = None  # to the first audio of the reply
    kind: Literal["turn", "greet"] = "turn"


@app.post("/api/calls/{call_id}/timing")
def call_timing(call_id: str, body: VoiceTiming, p: Principal = Depends(auth.machine)) -> dict:
    c = live(call_id)
    clean = {k: (v if v is not None and 0 <= v < 120_000 else None)
             for k, v in body.model_dump(exclude={"kind"}).items()}
    state.metrics.record_turn(c.session, "voice", body.kind, total_ms=clean["first_audio_ms"], **clean)
    return {"ok": True}


@app.get("/api/metrics")
def metrics(days: int = 30, org_id: str | None = None, p: Principal = Depends(auth.staff)) -> dict:
    """Measured call outcomes and latency for the organisation (the super-admin: all, or one org_id)."""
    scope = auth.scope(p) if p.kind != "superadmin" else org_id
    return state.metrics.summary(scope, days=min(max(days, 1), 365))


class OfficerAction(BaseModel):
    action: str  # "reverify" | "say"
    field_id: str | None = None
    text: str | None = None


@app.post("/api/calls/{call_id}/officer")
def officer_action(call_id: str, body: OfficerAction, p: Principal = Depends(auth.staff)) -> dict:
    """A human officer steers a live call: re-check a field, or pass a message through the agent."""
    _check_call_org(call_id, p)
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
def delete_call(call_id: str, p: Principal = Depends(auth.staff)) -> dict:
    """Remove a call record (test calls, mistakes). A live call is ended first."""
    _check_call_org(call_id, p)
    org_id = state.store.call_org(call_id)
    c = state.calls.pop(call_id, None)
    if c and c.session.status == "active":
        c.session.end()
    if not state.store.delete(call_id) and not c:
        raise HTTPException(404, f"No call {call_id}")
    state.access_log.record(p, "delete", call_id=call_id, org_id=org_id)
    bus.publish(ALL, {"type": "deleted", "call_id": call_id, "org_id": org_id})
    return {"deleted": call_id}


@app.get("/api/calls/{call_id}/pdf")
def call_pdf(call_id: str, p: Principal = Depends(auth.staff)) -> Response:
    from .outputs import render_snapshot_pdf

    _check_call_org(call_id, p)
    if (state.store.load_snapshot(call_id) or {}).get("status") in ("deleted", "declined"):
        raise HTTPException(404, "Nothing kept for this call")
    state.access_log.record(p, "pdf", call_id=call_id, org_id=state.store.call_org(call_id))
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
def put_public_url(body: PublicUrl, p: Principal = Depends(auth.service_or_staff)) -> dict:
    if p is not auth.SERVICE and p.kind != "superadmin":  # ID-photo links point here: never a stranger's site
        raise HTTPException(403, "Only the tunnel script or the super-admin sets the public address")
    from . import docs

    docs.set_public_url(body.url)
    bus.publish(ALL, {"type": "public_url", "call_id": "", "url": docs.public_base_url()})
    return {"url": docs.public_base_url()}


# ---------------- live events ----------------
def _event_org(ev: dict) -> str | None:
    if ev.get("org_id"):
        return ev["org_id"]
    if ev.get("call_id"):
        return state.store.call_org(ev["call_id"])
    if ev.get("form_id"):
        try:
            return load_form(ev["form_id"]).org_id
        except KeyError:
            return None
    return None


def _event_visible(p: Principal, ev: dict) -> bool:
    if p.kind == "superadmin" or ev.get("type") == "active_form":
        return True
    return _event_org(ev) == p.org_id


async def _pump(ws: WebSocket, topic: str) -> None:
    p = auth.ws_principal(ws.query_params.get("token"), ws)
    if p is None:
        await ws.close(code=1008)
        return
    if topic != ALL and not _event_visible(p, {"call_id": topic}):
        await ws.close(code=1008)
        return
    await ws.accept()
    q = bus.subscribe(topic)
    try:
        while True:
            ev = await q.get()
            if _event_visible(p, ev):
                await ws.send_json(ev)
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
