"""Who is calling the API: staff of an organisation, the Bolo super-admin, or an applicant.

BOLO_AUTH=0 (tests, local hacking) treats every staff request as the super-admin."""

from __future__ import annotations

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


def ws_principal(token: str | None) -> Principal | None:
    """WebSocket sign-in (token as a query parameter). Applicants never get staff events."""
    if not enabled():
        return ANON_SUPER
    p = lookup(token)
    return p if p and p.kind != "applicant" else None
