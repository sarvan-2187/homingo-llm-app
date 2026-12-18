"""Measured numbers for each call and turn: latency, provider failovers, outcomes, corrections.

Two sources write turn rows:
- "backend": the time from the turn request to the first and last words of the reply, the AI
  provider that answered, AI rounds (tool calls) and failovers.
- "voice": the voice bot's view of the same turn: end of speech to transcript (STT), to the
  backend's first words, and to the first audio played (what the caller actually waits for).

Rows hold call ids and timings only: no caller number, words or answers.
"""

from __future__ import annotations

import json
import math
import sqlite3
import time
from collections import Counter, defaultdict
from typing import Any, Iterable

TURN_COLUMNS = ("stt_ms", "first_text_ms", "first_audio_ms", "total_ms")


def percentile(values: Iterable[float], p: float) -> float | None:
    """Nearest-rank percentile; None for no data."""
    xs = sorted(v for v in values if v is not None)
    if not xs:
        return None
    k = max(0, min(len(xs) - 1, math.ceil(p / 100 * len(xs)) - 1))
    return round(xs[k], 1)


def _dist(values: list[float]) -> dict[str, Any]:
    return {"n": len(values), "p50": percentile(values, 50), "p95": percentile(values, 95)}


class Metrics:
    def __init__(self, db: sqlite3.Connection, clock=time.time) -> None:
        self.db, self.clock = db, clock
        self.db.execute(
            """CREATE TABLE IF NOT EXISTS turn_metrics (
                call_id TEXT, form_id TEXT, org_id TEXT, language TEXT, channel TEXT, at REAL,
                source TEXT, kind TEXT, stt_ms REAL, first_text_ms REAL, first_audio_ms REAL, total_ms REAL,
                provider TEXT, rounds INTEGER, failovers INTEGER)""")
        self.db.execute("CREATE INDEX IF NOT EXISTS turn_metrics_at ON turn_metrics(org_id, at)")
        self.db.commit()

    def record_turn(self, session, source: str, kind: str = "turn", **values: Any) -> None:
        row = {k: values.get(k) for k in TURN_COLUMNS + ("provider", "rounds", "failovers")}
        self.db.execute(
            "INSERT INTO turn_metrics VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (session.id, session.form.form_id, session.form.org_id, session.language, session.channel,
             self.clock(), source, kind, row["stt_ms"], row["first_text_ms"], row["first_audio_ms"],
             row["total_ms"], row["provider"], row["rounds"], row["failovers"]))
        self.db.commit()

    # ---------------------------------------------------------------- summary
    def summary(self, org_id: str | None, days: int = 30) -> dict[str, Any]:
        since = self.clock() - days * 86400
        where, args = "started_at >= ?", [since]
        if org_id is not None:
            where += " AND org_id = ?"
            args.append(org_id)
        calls = [json.loads(r[0]) for r in self.db.execute(f"SELECT snapshot FROM calls WHERE {where}", args)]
        # The shared menu line hands over to a form on the same call id; count each call once.
        # Form-builder calls are staff, not applicants.
        calls = [c for c in calls if c.get("form_id") != "__builder__"
                 and (c.get("form_id") != "__menu__" or c.get("status") == "declined")]
        return {"days": days, "since": since, "calls": self._calls(calls), "turns": self._turns(org_id, since),
                "fields": self._fields(calls), "by_language": self._by_language(calls, org_id, since)}

    @staticmethod
    def _outcome(c: dict) -> str:
        st = c.get("status")
        if st == "declined":
            return {"hung_up": "hung_up_before_consent", "no_form": "menu_only"}.get(
                c.get("consent_outcome") or "", "declined_consent")
        if st in ("submitted", "handoff", "deleted", "resumed", "active"):
            return st
        return "abandoned"  # ended after consent without submitting

    def _calls(self, calls: list[dict]) -> dict[str, Any]:
        outcomes = Counter(self._outcome(c) for c in calls)
        consented = sum(1 for c in calls if c.get("consent_at"))
        decided = consented - outcomes.get("active", 0)  # calls still running have no outcome yet
        submitted = [c for c in calls if c.get("status") == "submitted"]
        durations = [(c["ended_at"] - c["started_at"]) for c in submitted if c.get("ended_at") and c.get("started_at")]
        asked_consent = consented + outcomes.get("declined_consent", 0) + outcomes.get("hung_up_before_consent", 0)
        return {
            "total": len(calls),
            "outcomes": dict(outcomes),
            "consented": consented,
            "consent_rate": round(consented / asked_consent, 3) if asked_consent else None,
            "completion_rate": round(len(submitted) / decided, 3) if decided > 0 else None,
            "submitted_duration_s": {"n": len(durations), "p50": percentile(durations, 50),
                                     "p95": percentile(durations, 95)},
        }

    def _turn_rows(self, org_id: str | None, since: float, language: str | None = None) -> list[sqlite3.Row]:
        sql, args = "SELECT * FROM turn_metrics WHERE at >= ?", [since]
        if org_id is not None:
            sql += " AND org_id = ?"
            args.append(org_id)
        if language is not None:
            sql += " AND language = ?"
            args.append(language)
        return self.db.execute(sql, args).fetchall()

    def _turns(self, org_id: str | None, since: float) -> dict[str, Any]:
        rows = self._turn_rows(org_id, since)
        voice = [r for r in rows if r["source"] == "voice" and r["kind"] == "turn"]
        backend = [r for r in rows if r["source"] == "backend"]
        providers = Counter(r["provider"] for r in backend if r["provider"])
        failed_turns = sum(1 for r in backend if (r["failovers"] or 0) > 0)
        return {
            # What the caller waits for: end of their speech to the first audio of Bolo's reply.
            "voice": {
                "end_of_speech_to_first_audio_ms": _dist([r["total_ms"] for r in voice if r["total_ms"] is not None]),
                "stt_ms": _dist([r["stt_ms"] for r in voice if r["stt_ms"] is not None]),
                "to_first_text_ms": _dist([r["first_text_ms"] for r in voice if r["first_text_ms"] is not None]),
            },
            "backend": {
                "first_text_ms": _dist([r["first_text_ms"] for r in backend if r["first_text_ms"] is not None]),
                "reply_ms": _dist([r["total_ms"] for r in backend if r["total_ms"] is not None]),
                "turns": len(backend),
                "turns_with_failover": failed_turns,
                "failover_rate": round(failed_turns / len(backend), 3) if backend else None,
                "providers": dict(providers),
                "ai_rounds_per_turn": round(sum(r["rounds"] or 0 for r in backend) / len(backend), 2) if backend else None,
            },
        }

    @staticmethod
    def _fields(calls: list[dict]) -> dict[str, Any]:
        corrected: Counter = Counter()
        for c in calls:
            for fid, n in (c.get("corrections") or {}).items():
                corrected[fid] += n
        return {"most_corrected": [{"field_id": f, "corrections": n} for f, n in corrected.most_common(8)]}

    def _by_language(self, calls: list[dict], org_id: str | None, since: float) -> dict[str, Any]:
        groups: dict[str, list[dict]] = defaultdict(list)
        for c in calls:
            groups[c.get("language") or "unknown"].append(c)
        out = {}
        for lang, cs in sorted(groups.items()):
            voice = [r["total_ms"] for r in self._turn_rows(org_id, since, lang if lang != "unknown" else None)
                     if r["source"] == "voice" and r["kind"] == "turn" and r["total_ms"] is not None] \
                if lang != "unknown" else []
            out[lang] = {**self._calls(cs), "end_of_speech_to_first_audio_ms": _dist(voice)}
        return out
