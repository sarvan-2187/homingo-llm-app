"""One call = one CallSession. Holds form progress and the transcript, and emits events."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from .events import EventBus, bus as default_bus
from .lang import normalise_language_code
from .schema import FormSchema, ValidationError, normalise

Status = Literal["active", "submitted", "handoff", "ended", "resumed"]


_PRIVATE_EVENTS = {"transcript", "translation", "heard_language"}


@dataclass
class FieldState:
    value: str | None = None
    raw: str | None = None
    confidence: float = 0.0
    confirmed: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {"value": self.value, "raw": self.raw, "confidence": self.confidence, "confirmed": self.confirmed}


@dataclass
class TranscriptLine:
    role: Literal["caller", "agent", "officer"]
    text: str
    lang: str | None = None
    english: str | None = None
    ts: float = field(default_factory=time.time)

    def as_dict(self) -> dict[str, Any]:
        return {"role": self.role, "text": self.text, "lang": self.lang, "english": self.english, "ts": self.ts}


LOW_CONFIDENCE = 0.6


class CallSession:
    def __init__(self, form: FormSchema, caller: str | None = None, channel: str = "web",
                 bus: EventBus = default_bus) -> None:
        self.id = secrets.token_hex(4)
        self.form = form
        self.caller = caller
        self.channel = channel
        self.language: str | None = None
        self.language_locked = False              # fixed by the organisation: never changes in this call
        self.heard_language: str | None = None    # speech recognition's latest guess, shown only
        self.status: Status = "active"
        self.reference: str | None = None
        self.handoff_reason: str | None = None
        self.llm: dict[str, Any] | None = None  # provider answering now, for the dashboard
        self.receipt: dict[str, Any] | None = None  # how the receipt was delivered
        self.doc_link: dict[str, Any] | None = None   # pending ID photo request
        self.doc_check: dict[str, Any] | None = None  # result of the ID check (no image)
        self._notes: list[str] = []
        self.resumed_from: str | None = None
        # Set by the API layer: look up an unfinished earlier call, and mark one as resumed.
        self.resume_lookup = None   # Callable[[str], dict | None]
        self.on_resumed = None      # Callable[[str], None]
        self.pending_resume: dict[str, Any] | None = None
        self.draft = None  # FormDraft on form-builder calls
        self.pace: Literal["normal", "simple"] = "normal"
        self.typed: dict[str, str] = {}  # field_id -> typed/failed/skipped (live fill of a real web form)
        self.web_checks: dict[str, Any] | None = None  # after-call web verification (Olostep)  # system notes for the agent's next turn (documents, officer, resume...)
        self.started_at = time.time()
        self.ended_at: float | None = None
        self.fields: dict[str, FieldState] = {f.id: FieldState() for f in form.fields}
        self.transcript: list[TranscriptLine] = []
        self.corrections: dict[str, int] = {}     # field_id -> times the answer was changed (metrics)
        self.consent_outcome: str | None = None   # why a call was declined (refused, hung_up, no_form)
        self.consent_at: float | None = None      # when the caller agreed to share answers (spoken consent)
        self.after_consent_note: str | None = None  # e.g. "welcome back": said only after consent
        self.after_consent = None  # e.g. resume an unfinished application: done only after consent
        self.org_status: str | None = None        # set by organisation staff after submission
        self.org_status_reason: str | None = None
        self.status_history: list[dict[str, Any]] = []
        self.delivery: dict[str, Any] | None = None  # result of sending this application to the org's webhook/sheet
        self.duplicates: list[dict[str, Any]] = []  # possible duplicate applications on this form (staff review)
        self._bus = bus

    # ---------- events ----------
    def emit(self, kind: str, **data: Any) -> None:
        if kind in _PRIVATE_EVENTS and self.awaiting_consent():
            return  # staff see what the caller says only after the caller agrees
        self._bus.publish(self.id, {"type": kind, "call_id": self.id, **data})

    _emit = emit

    def set_pace(self, pace: Literal["normal", "simple"]) -> None:
        if pace != self.pace:
            self.pace = pace
            self._emit("pace", pace=pace)

    # ---------- notes for the agent ----------
    def add_note(self, text: str) -> None:
        self._notes.append(text)

    def drop_notes(self, prefix: str) -> None:
        self._notes = [n for n in self._notes if not n.startswith(prefix)]

    def take_notes(self) -> list[str]:
        notes, self._notes = self._notes, []
        return notes

    # ---------- transcript ----------
    def add_line(self, role: Literal["caller", "agent", "officer"], text: str, lang: str | None = None) -> TranscriptLine:
        line = TranscriptLine(role=role, text=text, lang=lang)
        if self.status in ("declined", "deleted"):
            return line  # the caller said no: nothing from this call is kept
        self.transcript.append(line)
        self._emit("transcript", index=len(self.transcript) - 1, line=line.as_dict())
        return line

    def set_translation(self, index: int, english: str) -> None:
        self.transcript[index].english = english
        self._emit("translation", index=index, english=english)

    def lock_language(self, lang: str) -> None:
        """The organisation fixed this line's language: the call stays in it, whatever anyone says."""
        self.language_locked = False
        self.set_language(lang, source="system")
        self.language_locked = True
        self._emit("language", language=self.language, locked=True)

    def set_language(self, lang: str, source: str = "system") -> bool:
        """Change the call's language. Returns False when the change is not allowed.

        source: "system" (backend), "model" (agent tool, already checked against the caller's words),
        "keypad" (caller pressed a language key) or "stt" (speech recognition's guess for one utterance).
        A speech recognition guess only ever sets the first language; afterwards it is just shown.
        """
        lang = normalise_language_code(lang)
        if not lang:
            return False
        if source == "stt":
            if lang != self.heard_language:
                self.heard_language = lang
                self._emit("heard_language", language=lang)
            if self.language is not None:
                return False
        if self.language_locked:
            return lang == self.language
        if self.language and "-" in self.language and lang == self.language.split("-")[0]:
            return True  # keep the finer label (hi-Latn = Hinglish) when the model just says "hi"
        if lang != self.language:
            self.language = lang
            self._emit("language", language=lang)
        return True

    # ---------- form tools ----------
    def _require_active(self) -> None:
        if self.status != "active":
            raise ValidationError(f"Call is {self.status}; the form can no longer change.")

    def is_visible(self, field_id: str) -> bool:
        cond = self.form.field(field_id).show_if
        if cond is None:
            return True
        value = self.fields[cond.field].value
        return value is not None and value.lower() in {v.lower() for v in cond.in_}

    def _clear_hidden(self) -> None:
        for f in self.form.fields:
            if f.show_if and self.fields[f.id].value is not None and not self.is_visible(f.id):
                self.fields[f.id] = FieldState()
                self._emit("field", field_id=f.id, state=self.fields[f.id].as_dict())

    def set_field(self, field_id: str, value: object, confidence: float = 1.0) -> FieldState:
        self._require_active()
        f = self.form.field(field_id)
        if not self.is_visible(field_id):
            raise ValidationError(f"{field_id} does not apply to this caller (it depends on {f.show_if.field}).")
        state = self.fields[field_id]
        new = normalise(f, value)
        if state.value is not None and new != state.value:  # the caller corrected an earlier answer
            self.corrections[field_id] = self.corrections.get(field_id, 0) + 1
        state.value = new
        state.raw = str(value)
        state.confidence = max(0.0, min(1.0, float(confidence)))
        state.confirmed = False
        self._emit("field", field_id=field_id, state=state.as_dict())
        self._clear_hidden()
        return state

    def confirm_field(self, field_id: str) -> FieldState:
        self._require_active()
        self.form.field(field_id)
        state = self.fields[field_id]
        if state.value is None:
            raise ValidationError(f"{field_id} has no value yet. Call set_field first.")
        state.confirmed = True
        self._emit("field", field_id=field_id, state=state.as_dict())
        return state

    def unconfirm_field(self, field_id: str) -> None:
        """Officer asks for a re-check: keep the value, require a fresh confirmation."""
        self._require_active()
        self.form.field(field_id)
        self.fields[field_id].confirmed = False
        self._emit("field", field_id=field_id, state=self.fields[field_id].as_dict())

    def clear_field(self, field_id: str) -> None:
        self._require_active()
        self.form.field(field_id)
        self.fields[field_id] = FieldState()
        self._emit("field", field_id=field_id, state=self.fields[field_id].as_dict())

    def import_confirmed(self, snapshot: dict[str, Any]) -> list[str]:
        """Copy confirmed answers from an earlier call's snapshot. Unconfirmed values are never carried."""
        copied = []
        for f in snapshot.get("fields", []):
            if f.get("confirmed") and f.get("value") is not None and f["id"] in self.fields \
                    and self.fields[f["id"]].value is None:
                st = self.fields[f["id"]]
                st.value, st.raw, st.confidence, st.confirmed = f["value"], f.get("raw"), f.get("confidence", 1.0), True
                copied.append(f["id"])
                self._emit("field", field_id=f["id"], state=st.as_dict())
        self.resumed_from = snapshot["id"]
        self._emit("resumed", from_call=snapshot["id"], fields=copied)
        return copied

    def missing(self) -> list[str]:
        return [f.id for f in self.form.fields
                if f.required and self.fields[f.id].value is None and self.is_visible(f.id)]

    def unconfirmed(self) -> list[str]:
        return [fid for fid, s in self.fields.items()
                if s.value is not None and not s.confirmed and self.is_visible(fid)]

    def next_field(self) -> str | None:
        m = self.missing()
        return m[0] if m else None

    def submit(self) -> str:
        self._require_active()
        if self.missing():
            raise ValidationError(f"Cannot submit. Missing fields: {', '.join(self.missing())}.")
        if self.unconfirmed():
            raise ValidationError(f"Cannot submit. Read back and confirm: {', '.join(self.unconfirmed())}.")
        self.status = "submitted"
        self.reference = f"BOLO-{time.strftime('%y%m%d')}-{secrets.token_hex(2).upper()}"
        self._emit("submitted", reference=self.reference, values=self.values())
        return self.reference

    def awaiting_consent(self) -> bool:
        """True while the caller has not yet agreed: nothing about them is stored or shown to staff.
        Form-builder calls (staff describing a new form) never ask for consent."""
        from .schema import BUILDER_FORM
        from .tools import consent_required

        return (consent_required() and self.consent_at is None and self.status == "active"
                and self.form.form_id != BUILDER_FORM)

    def give_consent(self) -> None:
        self.consent_at = time.time()
        if self.after_consent:
            hook, self.after_consent = self.after_consent, None
            hook()
        if self.after_consent_note:
            self.add_note(self.after_consent_note)
            self.after_consent_note = None
        self._emit("consent", agreed=True, caller=self.caller)

    def decline(self, reason: str = "refused") -> None:
        """The caller did not agree: keep only a "declined" stub (no answers, no transcript).
        reason: refused (said no), hung_up (ended before answering), no_form (menu only)."""
        for st in self.fields.values():
            st.value, st.raw, st.confirmed, st.confidence = None, None, False, 0.0
        self.transcript = []
        self.typed = {}
        self.caller, self.consent_at, self.after_consent, self.after_consent_note = None, None, None, None
        self.reference, self.receipt, self.handoff_reason = None, None, None
        self.doc_check, self.doc_link, self.web_checks = None, None, None
        self.org_status, self.org_status_reason, self.status_history = None, None, []
        self.status = "declined"
        self.consent_outcome = reason
        self.ended_at = time.time()
        self._emit("consent", agreed=False)

    def wipe_deleted(self) -> None:
        """This caller just deleted their data on the call: forget this call's answers too."""
        self.decline()
        self.status, self.caller = "deleted", None

    def handoff(self, reason: str) -> None:
        self.status = "handoff"
        self.handoff_reason = reason
        self._emit("handoff", reason=reason)

    def end(self) -> None:
        if self.status == "active":
            self.status = "ended"
        self.ended_at = time.time()
        self._emit("ended", status=self.status)

    # ---------- views ----------
    def values(self) -> dict[str, str | None]:
        return {fid: s.value for fid, s in self.fields.items()}

    def flagged(self) -> list[str]:
        return [fid for fid, s in self.fields.items() if s.value is not None and s.confidence < LOW_CONFIDENCE]

    def progress_note(self) -> str:
        """Short state summary that the agent sees after every tool call."""
        nxt = self.next_field()
        parts = [f"missing={self.missing() or 'none'}", f"unconfirmed={self.unconfirmed() or 'none'}"]
        if nxt:
            f = self.form.field(nxt)
            parts.append(f"next_to_ask={nxt} ({f.label})")
        else:
            parts.append("all required fields filled")
        return "; ".join(parts)

    def state_summary(self) -> str:
        """Compact form state for the model, so old turns can be dropped from the prompt."""
        lines = []
        for f in self.form.fields:
            st = self.fields[f.id]
            if not self.is_visible(f.id):
                status = "not applicable, do not ask"
            elif st.value is None:
                status = "empty"
            elif st.confirmed:
                status = f"{st.value} (confirmed)"
            else:
                status = f"{st.value} (saved, NOT confirmed yet: read it back and ask)"
            lines.append(f"- {f.id}: {status}")
        if self.doc_check:
            res = ", ".join(f"{k} {v}" for k, v in self.doc_check.get("result", {}).items())
            lines.append(f"ID photo: checked ({res}).")
        elif self.doc_link:
            lines.append("ID photo: link sent, photo NOT received yet. If the caller says done, tell them it has "
                         "not arrived; they can try again or say skip.")
        from .tools import consent_required

        if consent_required() and self.consent_at is None:
            lines.append("Consent: NOT given yet. Ask it first (who receives the answers), then record_consent.")
        nxt = self.next_field()
        lines.append(f"Next to ask: {nxt}" if nxt else "All fields filled.")
        return "\n".join(lines)

    def snapshot(self) -> dict[str, Any]:
        snap = self._snapshot()
        if self.awaiting_consent():  # no number or words of the caller before they agree
            snap.update(caller=None, transcript=[], awaiting_consent=True)
        return snap

    def _snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "form_id": self.form.form_id,
            "form_title": self.form.title,
            "org_id": self.form.org_id,
            "caller": self.caller,
            "channel": self.channel,
            "language": self.language,
            "language_locked": self.language_locked,
            "heard_language": self.heard_language,
            "status": self.status,
            "reference": self.reference,
            "handoff_reason": self.handoff_reason,
            "llm": self.llm,
            "receipt": self.receipt,
            "doc_link": self.doc_link,
            "doc_check": self.doc_check,
            "resumed_from": self.resumed_from,
            "draft": self.draft.as_dict() if self.draft is not None else None,
            "pace": self.pace,
            "web_checks": self.web_checks,
            "typed": self.typed,
            "consent_at": self.consent_at,
            "consent_outcome": self.consent_outcome,
            "corrections": self.corrections,
            "awaiting_consent": False,
            "org_status": self.org_status,
            "org_status_reason": self.org_status_reason,
            "status_history": self.status_history,
            "duplicates": self.duplicates,
            "delivery": self.delivery,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "fields": [
                {"id": f.id, "label": f.label, "type": f.type, "required": f.required,
                 "visible": self.is_visible(f.id), **self.fields[f.id].as_dict()}
                for f in self.form.fields
            ],
            "flagged": self.flagged(),
            "transcript": [t.as_dict() for t in self.transcript],
        }
