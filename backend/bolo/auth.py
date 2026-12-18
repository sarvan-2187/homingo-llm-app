"""Who is calling the API: staff of an organisation, the Bolo super-admin, or an applicant.

BOLO_AUTH=0 (tests, local hacking) treats every staff request as the super-admin.

Machine clients (voice bot, form filler, Asterisk hooks) send BOLO_SERVICE_TOKEN as a bearer token.
On a laptop (not BOLO_HOSTED) a request from this machine that did not come through a tunnel is
trusted as a machine client too, so the local Linphone demo needs no token."""

from __future__ import annotations

import hmac
import os

from fastapi import HTTPException, Request

from .accounts import ANON_SUPER, Accounts, Principal

accounts: Accounts | None = None  # set by api.lifespan


def enabled() -> bool:
    return os.getenv("BOLO_AUTH", "1") != "0"


def bearer(request: Request) -> str | None:
    h = request.headers.get("authorization") or ""
    return h[7:].strip() if h.lower().startswith("bearer ") else None


def lookup(token: str | None) -> Principal | None:
    return accounts.principal(token) if (accounts and token) else None


def current(request: Request) -> Principal | None:
    return lookup(bearer(request))


def staff(request: Request) -> Principal:
    if not enabled():
        return ANON_SUPER
    p = current(request)
    if p is None:
        raise HTTPException(401, "Sign in as organisation staff")
    if p.kind == "applicant":
        raise HTTPException(403, "Staff only")
    return p


def superadmin(request: Request) -> Principal:
    p = staff(request)
    if p.kind != "superadmin":
        raise HTTPException(403, "Only the Bolo super-admin can change the shared line")
    return p


def applicant(request: Request) -> Principal:
    p = current(request)
    if p is None or p.kind != "applicant":
        raise HTTPException(401, "Sign in with your mobile number")
    return p


def scope(p: Principal) -> str | None:
    """Organisation filter for store queries: None = everything (super-admin)."""
    return None if p.kind == "superadmin" else p.org_id


def can_see(p: Principal, org_id: str | None) -> bool:
    return p.kind == "superadmin" or (p.org_id is not None and p.org_id == org_id)


def ws_principal(token: str | None, conn=None) -> Principal | None:
    """WebSocket sign-in (token as a query parameter). Applicants never get staff events.
    The service token (or, on a laptop, this machine) gets every event: the filler listens this way."""
    if not enabled():
        return ANON_SUPER
    tok = service_token()
    if tok and token and hmac.compare_digest(token.encode(), tok.encode()):
        return SERVICE
    p = lookup(token)
    if p is None and token is None and conn is not None and is_service(conn):
        return SERVICE
    return p if p and p.kind != "applicant" else None


LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}
FORWARD_HEADERS = {"cf-connecting-ip", "x-forwarded-for", "forwarded", "x-real-ip"}
SERVICE = Principal("superadmin", None, "service", None)


def hosted() -> bool:
    return os.getenv("BOLO_HOSTED") == "1"


def service_token() -> str:
    return (os.getenv("BOLO_SERVICE_TOKEN") or "").strip()


def is_service(request: Request) -> bool:
    """The voice bot, the filler or Asterisk: the shared service token, or (laptop only) this machine."""
    tok, sent = service_token(), bearer(request)
    if tok and sent and hmac.compare_digest(sent.encode(), tok.encode()):
        return True
    if hosted():
        return False
    host = request.client.host if request.client else None
    forwarded = any(h in request.headers for h in FORWARD_HEADERS)
    return host in LOOPBACK and not forwarded


def machine(request: Request) -> Principal:
    """Machine-only endpoints (Asterisk hooks, public URL): the service token or this machine."""
    if not enabled() or is_service(request):
        return SERVICE
    raise HTTPException(401, "Machine clients only: send BOLO_SERVICE_TOKEN")


def service_or_staff(request: Request) -> Principal:
    """Running a call: the voice bot / filler (service), or signed-in staff (the dashboard's test call).
    Staff may only touch calls of their own organisation; callers check that with can_see."""
    if not enabled() or is_service(request):
        return SERVICE
    return staff(request)
