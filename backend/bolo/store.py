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
        self.db.commit()
        self._close_stale()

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
        self.db.execute(
            "INSERT OR REPLACE INTO calls VALUES (?,?,?,?,?,?,?,?,?)",
            (s.id, s.form.form_id, s.status, s.reference, s.caller, s.language, s.started_at,
             s.ended_at, json.dumps(s.snapshot(), ensure_ascii=False)),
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

    def list_calls(self, limit: int = 100) -> list[dict[str, Any]]:
        live_ids = set(self.live)
        rows = self.db.execute("SELECT snapshot FROM calls ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            snap = json.loads(r["snapshot"])
            if snap["id"] in live_ids:
                snap = self.live[snap["id"]].snapshot()
            out.append(_backfill_language(snap))
        return out

    def load_snapshot(self, call_id: str) -> dict[str, Any] | None:
        if call_id in self.live:
            return self.live[call_id].snapshot()
        row = self.db.execute("SELECT snapshot FROM calls WHERE id=?", (call_id,)).fetchone()
        return _backfill_language(json.loads(row["snapshot"])) if row else None
