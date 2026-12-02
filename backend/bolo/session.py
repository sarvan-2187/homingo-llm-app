"""One call = one CallSession. Holds form progress and the transcript, and emits events."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from typing import Any, Literal

from .events import EventBus, bus as default_bus
from .schema import FormSchema, ValidationError, normalise

Status = Literal["active", "submitted", "handoff", "ended"]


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
    role: Literal["caller", "agent"]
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
        self.status: Status = "active"
        self.reference: str | None = None
        self.handoff_reason: str | None = None
        self.llm: dict[str, Any] | None = None  # provider answering now, for the dashboard
        self.receipt: dict[str, Any] | None = None  # how the receipt was delivered
        self.started_at = time.time()
        self.ended_at: float | None = None
        self.fields: dict[str, FieldState] = {f.id: FieldState() for f in form.fields}
        self.transcript: list[TranscriptLine] = []
        self._bus = bus

    # ---------- events ----------
    def emit(self, kind: str, **data: Any) -> None:
        self._bus.publish(self.id, {"type": kind, "call_id": self.id, **data})

    _emit = emit

    # ---------- transcript ----------
    def add_line(self, role: Literal["caller", "agent"], text: str, lang: str | None = None) -> TranscriptLine:
        line = TranscriptLine(role=role, text=text, lang=lang)
        self.transcript.append(line)
        self._emit("transcript", index=len(self.transcript) - 1, line=line.as_dict())
        return line

    def set_translation(self, index: int, english: str) -> None:
        self.transcript[index].english = english
        self._emit("translation", index=index, english=english)

    def set_language(self, lang: str) -> None:
        if lang != self.language:
            self.language = lang
            self._emit("language", language=lang)

    # ---------- form tools ----------
    def _require_active(self) -> None:
        if self.status != "active":
            raise ValidationError(f"Call is {self.status}; the form can no longer change.")

    def set_field(self, field_id: str, value: object, confidence: float = 1.0) -> FieldState:
        self._require_active()
        f = self.form.field(field_id)
        state = self.fields[field_id]
        state.value = normalise(f, value)
        state.raw = str(value)
        state.confidence = max(0.0, min(1.0, float(confidence)))
        state.confirmed = False
        self._emit("field", field_id=field_id, state=state.as_dict())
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

    def clear_field(self, field_id: str) -> None:
        self._require_active()
        self.form.field(field_id)
        self.fields[field_id] = FieldState()
        self._emit("field", field_id=field_id, state=self.fields[field_id].as_dict())

    def missing(self) -> list[str]:
        return [f.id for f in self.form.fields if f.required and self.fields[f.id].value is None]

    def unconfirmed(self) -> list[str]:
        return [fid for fid, s in self.fields.items() if s.value is not None and not s.confirmed]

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
            if st.value is None:
                status = "empty"
            elif st.confirmed:
                status = f"{st.value} (confirmed)"
            else:
                status = f"{st.value} (saved, NOT confirmed yet: read it back and ask)"
            lines.append(f"- {f.id}: {status}")
        nxt = self.next_field()
        lines.append(f"Next to ask: {nxt}" if nxt else "All fields filled.")
        return "\n".join(lines)

    def snapshot(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "form_id": self.form.form_id,
            "form_title": self.form.title,
            "caller": self.caller,
            "channel": self.channel,
            "language": self.language,
            "status": self.status,
            "reference": self.reference,
            "handoff_reason": self.handoff_reason,
            "llm": self.llm,
            "receipt": self.receipt,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "fields": [
                {"id": f.id, "label": f.label, "type": f.type, "required": f.required, **self.fields[f.id].as_dict()}
                for f in self.form.fields
            ],
            "flagged": self.flagged(),
            "transcript": [t.as_dict() for t in self.transcript],
        }
