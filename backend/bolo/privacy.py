"""Data protection basics (India's DPDP Act): keep applications only as long as needed, log who saw them.

- Auto-delete: applications whose last activity (end of call, or the latest staff decision) is older
  than BOLO_RETENTION_DAYS (default 180; 0 = never) are wiped to the same stub an applicant's own
  "delete my data" leaves: the organisation keeps only "deleted on <date>", no answers or numbers.
- Access log: every time staff open, download, decide on or delete an application, one row records
  who, when and what. The log holds staff emails and call ids, never the applicant's answers.
"""

from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import TYPE_CHECKING, Any, Callable

if TYPE_CHECKING:
    from .accounts import Principal
    from .store import Store

DEFAULT_RETENTION_DAYS = 180
LIST_LOG_GAP_S = 600  # the dashboard re-reads the call list often: log it once per 10 minutes per person


def retention_days() -> int:
    try:
        return max(0, int(os.getenv("BOLO_RETENTION_DAYS", DEFAULT_RETENTION_DAYS)))
    except ValueError:
        return DEFAULT_RETENTION_DAYS


class AccessLog:
    def __init__(self, db: sqlite3.Connection, clock: Callable[[], float] = time.time) -> None:
        self.db, self.clock = db, clock
        self.db.execute("""CREATE TABLE IF NOT EXISTS access_log (
            at REAL NOT NULL, actor TEXT NOT NULL, actor_kind TEXT NOT NULL, org_id TEXT,
            call_id TEXT, action TEXT NOT NULL, detail TEXT)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS access_log_call ON access_log(call_id)")
        self.db.commit()
        self._last_list: dict[str, float] = {}

    def record(self, p: Principal | None, action: str, *, call_id: str | None = None, org_id: str | None = None,
               detail: str | None = None) -> None:
        actor = (p.email or p.phone or p.kind) if p else "system"
        self.db.execute("INSERT INTO access_log VALUES (?,?,?,?,?,?,?)",
                        (self.clock(), actor, p.kind if p else "system", org_id, call_id, action, detail))
        self.db.commit()

    def record_list(self, p: Principal, org_id: str | None, count: int) -> None:
        key = f"{p.kind}:{p.email}:{org_id}"
        if self.clock() - self._last_list.get(key, float("-inf")) < LIST_LOG_GAP_S:
            return
        self._last_list[key] = self.clock()
        self.record(p, "list", org_id=org_id, detail=f"{count} applications")

    def _rows(self, where: str, args: tuple, limit: int) -> list[dict[str, Any]]:
        rows = self.db.execute(f"SELECT at, actor, actor_kind, org_id, call_id, action, detail FROM access_log "
                               f"{where} ORDER BY at DESC, rowid DESC LIMIT ?", (*args, limit)).fetchall()
        keys = ("at", "actor", "actor_kind", "org_id", "call_id", "action", "detail")
        return [dict(zip(keys, r)) for r in rows]

    def for_call(self, call_id: str, limit: int = 200) -> list[dict[str, Any]]:
        return self._rows("WHERE call_id=?", (call_id,), limit)

    def recent(self, org_id: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        """Newest first. org_id None = every organisation (super-admin)."""
        if org_id is None:
            return self._rows("", (), limit)
        return self._rows("WHERE org_id=?", (org_id,), limit)


def _last_activity(snap: dict[str, Any]) -> float:
    times = [snap.get("ended_at") or 0, snap.get("started_at") or 0]
    times += [h.get("at") or 0 for h in snap.get("status_history") or []]
    return max(times)


def purge_expired(store: Store, log: AccessLog, days: int | None = None,
                  on_deleted: Callable[[str], None] | None = None) -> list[str]:
    """Wipe applications older than the retention period. Returns the ids wiped (oldest first)."""
    days = retention_days() if days is None else days
    if days <= 0:
        return []
    cutoff = time.time() - days * 86400
    rows = store.db.execute("SELECT id, snapshot, org_id FROM calls WHERE status NOT IN ('active', 'deleted') "
                            "ORDER BY started_at").fetchall()
    wiped = []
    for r in rows:
        if r["id"] in store.live:
            continue  # still in a call
        if _last_activity(json.loads(r["snapshot"])) >= cutoff:
            continue
        store.stub_deleted(r["id"])
        if on_deleted:
            on_deleted(r["id"])
        log.record(None, "auto_delete", call_id=r["id"], org_id=r["org_id"], detail=f"older than {days} days")
        wiped.append(r["id"])
    return wiped
