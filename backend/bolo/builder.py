"""Build a form by talking: the agent interviews an organisation owner and publishes a phone form.

Forms are saved in English (the agent translates on applicant calls, as with every form) and never
overwrite an existing file: a clash gets the next version (_v2, _v3...).
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from . import schema

FIELD_TYPES = ("text", "date", "phone", "number", "choice", "digits", "email")


@dataclass
class FormDraft:
    title: str = ""
    organisation: str = ""
    category: str = "general"
    brand_color: str = "#ea580c"
    description: str = ""
    fields: list[dict[str, Any]] = field(default_factory=list)
    published_form_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def slugify(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")
    return slug[:40] or "form"


def next_version_path(slug: str) -> Path:
    v = 1
    while (schema.FORMS_DIR / f"{slug}_v{v}.json").exists():
        v += 1
    return schema.FORMS_DIR / f"{slug}_v{v}.json"


STANDARD_IDS = {"phone": "phone", "name": "full_name", "dob": "dob"}


def _standard_id(draft: FormDraft, label: str, ftype: str) -> str | None:
    """Receipts, resume and ID checks look for these ids, so builder forms use them too."""
    taken = {f["id"] for f in draft.fields}
    low = label.lower()
    if ftype == "phone" and "phone" not in taken:
        return "phone"
    if ftype == "text" and "name" in low and "full_name" not in taken and not any(
            w in low for w in ("college", "school", "company", "shop", "father", "mother")):
        return "full_name"
    if ftype == "date" and "birth" in low and "dob" not in taken:
        return "dob"
    return None


def _unique_id(draft: FormDraft, label: str) -> str:
    base = slugify(label) or "field"
    taken = {f["id"] for f in draft.fields}
    fid, n = base, 2
    while fid in taken:
        fid, n = f"{base}_{n}", n + 1
    return fid


BUILDER_TOOLS: list[dict[str, Any]] = [
    {
        "name": "set_form_info",
        "description": "Set the form's title, organisation, category (Jobs, Housing, Education, Health, Services...) "
                       "and optional brand colour (#rrggbb). Write them in English.",
        "input_schema": {"type": "object", "properties": {
            "title": {"type": "string"}, "organisation": {"type": "string"},
            "category": {"type": "string"}, "brand_color": {"type": "string"},
            "description": {"type": "string"}}, "required": ["title", "organisation"]},
    },
    {
        "name": "add_field",
        "description": "Add one question. label in English. type: text, date, phone, number, choice, digits. "
                       "For choice give options (English). help: one plain sentence explaining the question. "
                       "when: for dates, past (birth dates) or future (bookings).",
        "input_schema": {"type": "object", "properties": {
            "label": {"type": "string"}, "type": {"type": "string"},
            "options": {"type": "array", "items": {"type": "string"}},
            "help": {"type": "string"}, "required": {"type": "boolean"},
            "when": {"type": "string"}}, "required": ["label", "type"]},
    },
    {
        "name": "remove_field",
        "description": "Remove a question by its id.",
        "input_schema": {"type": "object", "properties": {"field_id": {"type": "string"}}, "required": ["field_id"]},
    },
    {
        "name": "publish_form",
        "description": "Publish the form after reading the question list back to the owner and they agreed. "
                       "It becomes the live phone line.",
        "input_schema": {"type": "object", "properties": {}},
    },
]

def builder_system(greeting_language: str = "Hindi") -> str:
    return BUILDER_SYSTEM + f"\nDefault greeting language: {greeting_language}.\n"


BUILDER_SYSTEM = """You are Bolo's form builder. On this PHONE CALL you help an organisation owner create a new
application form that people will later fill by calling. Your words are spoken aloud.

- Reply in the owner's language (mix languages the way they do). Keep each reply to 1-2 short sentences.
- No markdown, lists, emojis or brackets.
- Store everything you save in English: titles, labels, options and help text.

Steps:
1. Greet briefly and ask what the form is for and the organisation's name. Then call set_form_info.
2. Ask what information they need from applicants, one question at a time. For each, pick the right type
   (name -> text, mobile -> phone, birth date -> date past, start or visit date -> date future, money or
   counts -> number, a fixed list of answers -> choice with options) and call add_field. Write a short
   plain help sentence for anything a caller might not understand.
3. When they have no more questions, read the question list back in their language and ask if it is right.
4. If they agree, call publish_form, then tell them the phone line is ready and people can call now.
"""


def run_builder_tool(draft: FormDraft, session, name: str, args: dict[str, Any]) -> str:
    """Execute a builder tool. Always returns JSON text for the model."""
    try:
        if name == "set_form_info":
            draft.title = args["title"].strip()
            draft.organisation = args.get("organisation", "").strip()
            draft.category = args.get("category") or draft.category
            draft.description = args.get("description") or draft.description
            color = args.get("brand_color") or ""
            if re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                draft.brand_color = color
            result: dict[str, Any] = {"ok": True}
        elif name == "add_field":
            ftype = args.get("type", "text")
            if ftype not in FIELD_TYPES:
                raise ValueError(f"type must be one of {', '.join(FIELD_TYPES)}")
            if ftype == "choice" and not args.get("options"):
                raise ValueError("a choice question needs options")
            fid = _standard_id(draft, args["label"], ftype) or _unique_id(draft, args["label"])
            f: dict[str, Any] = {"id": fid, "label": args["label"].strip(),
                                 "type": ftype, "required": args.get("required", True)}
            for k in ("options", "help"):
                if args.get(k):
                    f[k] = args[k]
            if ftype == "date" and args.get("when") in ("past", "future", "any"):
                f["when"] = args["when"]
            schema.FormField.model_validate(f)
            draft.fields.append(f)
            result = {"ok": True, "field_id": f["id"], "count": len(draft.fields)}
        elif name == "remove_field":
            before = len(draft.fields)
            draft.fields = [f for f in draft.fields if f["id"] != args["field_id"]]
            result = {"ok": len(draft.fields) < before}
        elif name == "publish_form":
            form_id = publish(draft)
            if session is not None:
                session.emit("form_built", form_id=form_id, title=draft.title)
            result = {"ok": True, "form_id": form_id, "say": "Tell them the phone line is ready for applicants."}
        else:
            result = {"ok": False, "error": f"Unknown tool {name}"}
    except (KeyError, ValueError) as exc:
        result = {"ok": False, "error": str(exc).strip("'\"")}
    except Exception as exc:  # noqa: BLE001 - pydantic validation etc. go back to the model as text
        result = {"ok": False, "error": str(exc)[:300]}
    if session is not None:
        session.emit("form_draft", draft=draft.as_dict())
    result["draft"] = f"title={draft.title or 'not set'}; questions={[f['label'] for f in draft.fields]}"
    return json.dumps(result, ensure_ascii=False)


def publish(draft: FormDraft, extra: dict[str, Any] | None = None, make_live: bool = True) -> str:
    """Validate, write forms/<slug>_vN.json, make it the live form, render its blank PDF."""
    from .pdfdesign import render_form_pdf

    if not draft.fields:
        raise ValueError("Add at least one question before publishing.")
    if not draft.title:
        raise ValueError("Set the form title first (set_form_info).")
    if draft.published_form_id and (schema.FORMS_DIR / f"{draft.published_form_id}.json").exists():
        path = schema.FORMS_DIR / f"{draft.published_form_id}.json"  # same call, corrected again: update it
    else:
        path = next_version_path(slugify(draft.title))
    data = {
        "form_id": path.stem,
        "title": draft.title,
        "organisation": draft.organisation,
        "category": draft.category,
        "brand": {"name": draft.organisation or draft.title, "color": draft.brand_color,
                  "tagline": draft.description[:60] if draft.description else ""},
        "description": draft.description or f"Apply to {draft.organisation or draft.title} by phone.",
        "intro": f"This call takes an application for {draft.title} at {draft.organisation or 'the organisation'}.",
        "fields": draft.fields,
        **(extra or {}),
    }
    form = schema.FormSchema.model_validate(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    if make_live:
        schema.set_active_form_id(form.form_id)
    pdf_dir = schema.FORMS_DIR / "pdf"
    pdf_dir.mkdir(exist_ok=True)
    (pdf_dir / f"{form.form_id}.pdf").write_bytes(render_form_pdf(form, None))
    draft.published_form_id = form.form_id
    return form.form_id
