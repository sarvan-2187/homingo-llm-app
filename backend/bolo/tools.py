"""Tools the agent can call during a call, and the code that runs them against a CallSession."""

from __future__ import annotations

import json
from typing import Any

from .readback import read_back
from .schema import ValidationError
from .session import CallSession

TOOLS: list[dict[str, Any]] = [
    {
        "name": "set_field",
        "description": (
            "Save the caller's answer for one form field. Convert to the canonical format first: "
            "dates as YYYY-MM-DD, numbers as plain digits in rupees, phone as 10 digits, choices as one of the listed options, "
            "text in English/Latin script (transliterate names, keep spelling the caller gives). "
            "Set confidence below 0.6 if you had to guess at the audio or the caller sounded unsure. "
            "After saving, read the value back to the caller and ask them to confirm."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "field_id": {"type": "string"},
                "value": {"type": "string"},
                "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["field_id", "value", "confidence"],
        },
    },
    {
        "name": "confirm_field",
        "description": "Mark a saved field as confirmed. Only call this after the caller clearly said the read-back value is correct.",
        "input_schema": {
            "type": "object",
            "properties": {"field_id": {"type": "string"}},
            "required": ["field_id"],
        },
    },
    {
        "name": "clear_field",
        "description": "Remove a saved value when the caller says it is wrong and you need to ask again.",
        "input_schema": {
            "type": "object",
            "properties": {"field_id": {"type": "string"}},
            "required": ["field_id"],
        },
    },
    {
        "name": "explain_field",
        "description": "Get the official help text for a field when the caller asks what it means or seems confused. Explain it simply in their language.",
        "input_schema": {
            "type": "object",
            "properties": {"field_id": {"type": "string"}},
            "required": ["field_id"],
        },
    },
    {
        "name": "set_language",
        "description": "Record the caller's main language as a BCP-47 code (e.g. hi, ta, te, kn, mr, bn, en). Call when you first detect it or when it changes.",
        "input_schema": {
            "type": "object",
            "properties": {"language": {"type": "string"}},
            "required": ["language"],
        },
    },
    {
        "name": "submit_form",
        "description": "Submit the form. Only works when every required field is saved and confirmed. Returns a reference number to read out.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "handoff_to_human",
        "description": "Transfer to a human officer: caller asks for a person, is distressed, or the request is outside this form.",
        "input_schema": {
            "type": "object",
            "properties": {"reason": {"type": "string"}},
            "required": ["reason"],
        },
    },
    {
        "name": "end_call",
        "description": "End the call after saying goodbye.",
        "input_schema": {"type": "object", "properties": {}},
    },
]


def run_tool(session: CallSession, name: str, args: dict[str, Any]) -> str:
    """Execute a tool. Always returns a string for the model; errors come back as text, never raise."""
    try:
        if name == "set_field":
            s = session.set_field(args["field_id"], args["value"], args.get("confidence", 1.0))
            result: dict[str, Any] = {"ok": True, "saved": s.value, "now_read_back_and_confirm": True}
            spoken = read_back(session.form.field(args["field_id"]).type, s.value, session.language)
            if spoken:
                result["read_back"] = spoken  # say exactly this; never convert digits yourself
        elif name == "confirm_field":
            session.confirm_field(args["field_id"])
            result = {"ok": True}
        elif name == "clear_field":
            session.clear_field(args["field_id"])
            result = {"ok": True}
        elif name == "explain_field":
            f = session.form.field(args["field_id"])
            result = {"label": f.label, "help": f.help or "No extra help. Explain the label in simple words.",
                      "options": f.options}
        elif name == "set_language":
            session.set_language(args["language"])
            result = {"ok": True}
        elif name == "submit_form":
            ref = session.submit()
            result = {"ok": True, "reference": ref, "say": "Read the reference slowly, character by character."}
        elif name == "handoff_to_human":
            session.handoff(args.get("reason", "caller request"))
            result = {"ok": True, "say": "Tell the caller an officer will call them back on their number."}
        elif name == "end_call":
            session.end()
            result = {"ok": True}
        else:
            result = {"ok": False, "error": f"Unknown tool {name}"}
    except (ValidationError, KeyError) as exc:
        result = {"ok": False, "error": str(exc).strip("'\"")}
    result["form_state"] = session.progress_note()
    return json.dumps(result, ensure_ascii=False)
