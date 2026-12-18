"""Live sessions in memory; finished calls persisted to SQLite."""

from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

from .lang import guess_language
from .session import CallSession


def _backfill_language(snap: dict[str, Any]) -> dict[str, Any]:
    """Calls saved before language detection existed: work it out from what the caller said."""
    if not snap.get("language"):
        said = " ".join(t["text"] for t in snap.get("transcript", []) if t.get("role") == "caller")
        snap["language"] = guess_language(said) if said else None
    return snap

def _form_org(form_id: str) -> str:
    from .schema import load_form

    try:
        return load_form(form_id).org_id
    except Exception:  # noqa: BLE001 - removed or builder form
        return "bolo"


DB_PATH = Path(os.getenv("BOLO_DB", Path(__file__).resolve().parents[1] / "bolo.db"))


class Store:
    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.live: dict[str, CallSession] = {}
        self.db = sqlite3.connect(str(db_path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS calls (
                id TEXT PRIMARY KEY,
                form_id TEXT NOT NULL,
                status TEXT NOT NULL,
                reference TEXT,
                caller TEXT,
                language TEXT,
                started_at REAL,
                ended_at REAL,
                snapshot TEXT NOT NULL
            )"""
        )
        self._migrate()
        self.db.commit()
        self._close_stale()

    def _migrate(self) -> None:
        """Older databases: add organisation columns and fill them from each call's form."""
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(calls)")}
        if "org_id" not in cols:
            self.db.execute("ALTER TABLE calls ADD COLUMN org_id TEXT")
        if "org_status" not in cols:
            self.db.execute("ALTER TABLE calls ADD COLUMN org_status TEXT")
        for r in self.db.execute("SELECT DISTINCT form_id FROM calls WHERE org_id IS NULL").fetchall():
            self.db.execute("UPDATE calls SET org_id=? WHERE form_id=? AND org_id IS NULL",
                            (_form_org(r["form_id"]), r["form_id"]))

    def _close_stale(self) -> None:
        """Calls still 'active' in the DB come from a previous server run; they can't continue."""
        rows = self.db.execute("SELECT id, snapshot FROM calls WHERE status='active'").fetchall()
        for r in rows:
            snap = json.loads(r["snapshot"])
            snap["status"] = "ended"
            snap["ended_at"] = snap.get("ended_at") or time.time()
            self.db.execute("UPDATE calls SET status='ended', ended_at=?, snapshot=? WHERE id=?",
                            (snap["ended_at"], json.dumps(snap, ensure_ascii=False), r["id"]))
        self.db.commit()

    def add(self, session: CallSession) -> CallSession:
        self.live[session.id] = session
        self.save(session)
        return session

    def get(self, call_id: str) -> CallSession | None:
        return self.live.get(call_id)

    def save(self, s: CallSession) -> None:
        if s.awaiting_consent():
            return  # kept in memory only until the caller agrees (DPDP: nothing stored before consent)
        snap = s.snapshot()
        self.db.execute(
            "INSERT OR REPLACE INTO calls (id, form_id, status, reference, caller, language, started_at, ended_at,"
            " snapshot, org_id, org_status) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (s.id, s.form.form_id, s.status, s.reference, s.caller, s.language, s.started_at,
             s.ended_at, json.dumps(snap, ensure_ascii=False), s.form.org_id, snap.get("org_status")),
        )
        self.db.commit()

    def close(self, call_id: str) -> None:
        s = self.live.pop(call_id, None)
        if s:
            if s.ended_at is None:
                s.ended_at = time.time()
            self.save(s)

    def find_resumable(self, phone: str, form_id: str, max_age_s: float = 86400,
                       exclude_id: str | None = None) -> dict[str, Any] | None:
        """Newest unfinished call on the same form for this phone number, with confirmed answers."""
        digits = "".join(ch for ch in phone if ch.isdigit())[-10:]
        rows = self.db.execute(
            "SELECT snapshot FROM calls WHERE form_id=? AND status='ended' AND started_at>? ORDER BY started_at DESC",
            (form_id, time.time() - max_age_s)).fetchall()
        for r in rows:
            snap = json.loads(r["snapshot"])
            if snap["id"] == exclude_id:
                continue
            fields = {f["id"]: f for f in snap["fields"]}
            numbers = {(fields.get("phone") or {}).get("value") or "", snap.get("caller") or ""}
            if any(digits and n.endswith(digits) for n in numbers) and any(f["confirmed"] for f in snap["fields"]):
                return snap
        return None

    def mark_resumed(self, call_id: str, by: str) -> None:
        row = self.db.execute("SELECT snapshot FROM calls WHERE id=?", (call_id,)).fetchone()
        if not row:
            return
        snap = json.loads(row["snapshot"])
        snap["status"], snap["resumed_by"] = "resumed", by
        self.db.execute("UPDATE calls SET status='resumed', snapshot=? WHERE id=?",
                        (json.dumps(snap, ensure_ascii=False), call_id))
        self.db.commit()

    def delete(self, call_id: str) -> bool:
        self.live.pop(call_id, None)
        cur = self.db.execute("DELETE FROM calls WHERE id=?", (call_id,))
        self.db.commit()
        return cur.rowcount > 0

    def list_calls(self, limit: int = 100, org_id: str | None = None) -> list[dict[str, Any]]:
        """Newest first. org_id: only that organisation's calls (None = all, for the super-admin)."""
        live_ids = set(self.live)
        if org_id is None:
            rows = self.db.execute("SELECT snapshot, org_id FROM calls ORDER BY started_at DESC LIMIT ?",
                                   (limit,)).fetchall()
        else:
            rows = self.db.execute("SELECT snapshot, org_id FROM calls WHERE org_id=? ORDER BY started_at DESC "
                                   "LIMIT ?", (org_id, limit)).fetchall()
        out = []
        for r in rows:
            snap = json.loads(r["snapshot"])
            if snap["id"] in live_ids:
                snap = self.live[snap["id"]].snapshot()
            snap.setdefault("org_id", r["org_id"])
            out.append(_backfill_language(snap))
        return out

    def call_org(self, call_id: str) -> str | None:
        if call_id in self.live:
            return self.live[call_id].form.org_id
        row = self.db.execute("SELECT org_id FROM calls WHERE id=?", (call_id,)).fetchone()
        return row["org_id"] if row else None

    def load_snapshot(self, call_id: str, org_id: str | None = None) -> dict[str, Any] | None:
        """org_id given: None unless the call belongs to that organisation (so ids never leak)."""
        if org_id is not None and self.call_org(call_id) != org_id:
            return None
        if call_id in self.live:
            return self.live[call_id].snapshot()
        row = self.db.execute("SELECT snapshot, org_id FROM calls WHERE id=?", (call_id,)).fetchone()
        if not row:
            return None
        snap = json.loads(row["snapshot"])
        snap.setdefault("org_id", row["org_id"])
        return _backfill_language(snap)

    def set_org_status(self, call_id: str, status: str, reason: str | None, by: str | None,
                       when: float | None = None) -> dict[str, Any] | None:
        """Staff decision on an application; kept on the live session too so later saves keep it."""
        entry = {"status": status, "reason": reason, "at": when or time.time(), "by": by}
        s = self.live.get(call_id)
        if s is not None:
            s.org_status, s.org_status_reason = status, reason
            s.status_history.append(entry)
            self.save(s)
            return s.snapshot()
        row = self.db.execute("SELECT snapshot FROM calls WHERE id=?", (call_id,)).fetchone()
        if not row:
            return None
        snap = json.loads(row["snapshot"])
        snap["org_status"], snap["org_status_reason"] = status, reason
        snap.setdefault("status_history", []).append(entry)
        self.db.execute("UPDATE calls SET org_status=?, snapshot=? WHERE id=?",
                        (status, json.dumps(snap, ensure_ascii=False), call_id))
        self.db.commit()
        return snap

    def submitted_on_form(self, form_id: str, exclude_id: str | None = None) -> list[dict[str, Any]]:
        """Every submitted (not deleted) application on one form, newest first."""
        rows = self.db.execute("SELECT id, snapshot FROM calls WHERE form_id=? AND status='submitted' AND id!=? "
                               "ORDER BY started_at DESC", (form_id, exclude_id or "")).fetchall()
        return [self.live[r["id"]].snapshot() if r["id"] in self.live else json.loads(r["snapshot"]) for r in rows]

    def add_duplicate(self, call_id: str, entry: dict[str, Any]) -> None:
        """Note on an earlier application that a newer one looks like the same applicant (once per pair)."""
        s = self.live.get(call_id)
        if s is not None:
            if all(d["call_id"] != entry["call_id"] for d in s.duplicates):
                s.duplicates.append(entry)
                s.emit("duplicates", duplicates=s.duplicates)
                self.save(s)
            return
        row = self.db.execute("SELECT snapshot FROM calls WHERE id=?", (call_id,)).fetchone()
        if not row:
            return
        snap = json.loads(row["snapshot"])
        dups = snap.setdefault("duplicates", [])
        if all(d["call_id"] != entry["call_id"] for d in dups):
            dups.append(entry)
            self.db.execute("UPDATE calls SET snapshot=? WHERE id=?", (json.dumps(snap, ensure_ascii=False), call_id))
            self.db.commit()

    def find_by_reference(self, ref: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT id FROM calls WHERE UPPER(reference)=?",
                              ((ref or "").strip().upper(),)).fetchone()
        return self.load_snapshot(row["id"]) if row else None

    def stub_deleted(self, call_id: str) -> None:
        """Applicant asked to delete: the organisation keeps only "deleted at the applicant's request"."""
        snap = self.load_snapshot(call_id)
        if not snap:
            return
        self.live.pop(call_id, None)
        stub = {"id": call_id, "org_id": snap.get("org_id"), "form_id": snap.get("form_id"),
                "form_title": snap.get("form_title"), "status": "deleted", "deleted_at": time.time(),
                "started_at": snap.get("started_at"), "ended_at": snap.get("ended_at"), "caller": None,
                "reference": None, "language": None, "fields": [], "transcript": [], "flagged": []}
        self.db.execute("UPDATE calls SET status='deleted', reference=NULL, caller=NULL, org_status=NULL, "
                        "snapshot=? WHERE id=?", (json.dumps(stub, ensure_ascii=False), call_id))
        self.db.commit()

    def calls_for_phone(self, phone: str) -> list[dict[str, Any]]:
        """Every call (any organisation) whose caller ID or a phone answer is this number."""
        from .accounts import norm_phone

        p = norm_phone(phone)
        if not p:
            return []
        out = []
        for snap in self.list_calls(limit=100000):
            fields = snap.get("fields", [])
            own = next((f.get("value") for f in fields if f.get("id") == "phone" and f.get("value")), None) or next(
                (f.get("value") for f in fields if f.get("type") == "phone" and f.get("value")), None)
            numbers = [snap.get("caller"), own]  # the applicant's own number only, never team members' numbers
            if any(norm_phone(str(n)) == p for n in numbers if n):
                out.append(snap)
        return out
