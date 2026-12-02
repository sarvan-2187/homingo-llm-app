"""What an applicant can do about their own applications, across every organisation: list them,
hear a status, and delete everything (after a one-time code). Works from a feature phone."""

from __future__ import annotations

from typing import Any, Callable

from . import sms
from .accounts import Accounts, norm_phone

GONE = ("deleted", "declined", "active")  # active = a call still in progress, not an application yet


class ApplicantService:
    def __init__(self, store, accounts: Accounts, deliver: Callable[[str, str, str | None], dict] | None = None,
                 on_deleted: Callable[[str], None] | None = None):
        self.store, self.accounts = store, accounts
        self.on_deleted = on_deleted  # drop in-memory copies (the API keeps finished calls in memory)
        self.deliver = deliver or accounts.deliver

    def _org_name(self, org_id: str | None) -> str:
        o = self.accounts.org(org_id)
        return o["name"] if o else "Bolo"

    def _summary(self, snap: dict[str, Any]) -> dict[str, Any]:
        return {"call_id": snap["id"], "org_id": snap.get("org_id"), "org_name": self._org_name(snap.get("org_id")),
                "form_id": snap.get("form_id"), "form_title": snap.get("form_title"),
                "reference": snap.get("reference"), "status": snap.get("status"),
                "org_status": snap.get("org_status"), "org_status_reason": snap.get("org_status_reason"),
                "language": snap.get("language"), "started_at": snap.get("started_at"),
                "receipt": snap.get("receipt")}

    def applications(self, phone: str) -> list[dict[str, Any]]:
        return [self._summary(s) for s in self.store.calls_for_phone(phone) if s.get("status") not in GONE]

    def status_by_reference(self, ref: str) -> dict[str, Any] | None:
        """Only the organisation, form and status word: someone who knows a reference hears no answers."""
        snap = self.store.find_by_reference(ref)
        if not snap or snap.get("status") in GONE:
            return None
        return {"org_name": self._org_name(snap.get("org_id")),
                "status": snap.get("org_status") or snap.get("status"), "form_title": snap.get("form_title")}

    def track(self, ref: str) -> dict[str, Any] | None:
        """Public reference tracking: organisation, form, status and when it changed. Never answers or numbers."""
        snap = self.store.find_by_reference(ref)
        if not snap or snap.get("status") in GONE:
            return None
        status = snap.get("org_status") or ("received" if snap.get("status") == "submitted" else snap.get("status"))
        return {"reference": snap.get("reference"), "org_name": self._org_name(snap.get("org_id")),
                "form_title": snap.get("form_title"), "status": status,
                "reason": snap.get("org_status_reason") if status == "needs_document" else None,
                "submitted_at": snap.get("ended_at") or snap.get("started_at"),
                "history": [{"status": h["status"], "at": h["at"]} for h in snap.get("status_history") or []]}

    def start_delete(self, phone: str, lang: str | None) -> dict[str, Any]:
        n = len(self.applications(phone))
        if not norm_phone(phone) or n == 0:
            return {"sent": False, "count": 0}
        out = self.accounts.send_code(phone, "delete", lang)
        return {"sent": bool(out.get("sent")), "count": n, **({"error": out["error"]} if out.get("error") else {})}

    def confirm_delete(self, phone: str, code: str, lang: str | None) -> dict[str, Any]:
        from . import callback

        if not self.accounts.verify_code(phone, code, "delete"):
            return {"error": "bad_code"}
        calls = [s for s in self.store.calls_for_phone(phone) if s.get("status") != "deleted"]
        for snap in calls:
            self.store.stub_deleted(snap["id"])
            if self.on_deleted:
                self.on_deleted(snap["id"])
        self.accounts.delete_applicant(phone)
        callback.forget(phone)
        from .accounts import DEMO_APPLICANTS

        if not (self.accounts.demo and norm_phone(phone) in DEMO_APPLICANTS):  # demo numbers never get an SMS
            self.deliver(norm_phone(phone), sms.deleted_text(lang), None)
        return {"deleted": len(calls)}
