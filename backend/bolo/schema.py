"""Form schemas: load JSON form definitions and validate/normalise field values."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field as PField

FieldType = Literal["text", "date", "phone", "number", "choice", "digits", "email"]

FORMS_DIR = Path(__file__).resolve().parents[2] / "forms"


class ShowIf(BaseModel):
    """Ask this field only when another field's answer is one of `in`."""
    model_config = {"populate_by_name": True}
    field: str
    in_: list[str] = PField(alias="in")


class FormField(BaseModel):
    id: str
    label: str
    type: FieldType = "text"
    required: bool = True
    help: str | None = None
    options: list[str] | None = None
    length: int | None = None
    min: float | None = None
    max: float | None = None
    when: Literal["past", "future", "any"] = "past"  # dates: birth dates are past, bookings future
    show_if: ShowIf | None = None
    verify_web: bool = False  # after the call, check this answer exists on the web (Olostep search)
    lookup: str | None = None  # "organisation": Crustdata gives the official name before read-back


class DocumentSpec(BaseModel):
    """An ID the agent may ask for mid-call, to check spoken answers against."""
    type: str
    verify: list[str] = PField(default_factory=lambda: ["full_name", "dob"])
    accept: list[str] = PField(default_factory=list)  # fallbacks if the caller lacks `type`


class Brand(BaseModel):
    name: str = "Bolo"
    color: str = "#ea580c"          # accent colour for the PDF and dashboard
    tagline: str = ""


class FormSchema(BaseModel):
    form_id: str
    title: str
    organisation: str = ""
    org_id: str = "bolo"           # owning organisation (accounts.DEMO_ORGS); staff see only their own
    intro: str = ""                 # what the agent says this call is for
    description: str = ""           # what the printed form says
    category: str = "general"
    listed: bool = True  # False = kept for tests/archive, hidden from the dashboard
    documents: list[DocumentSpec] = PField(default_factory=list)
    source_url: str | None = None            # page the form was built from (Olostep)
    knowledge_urls: list[str] = PField(default_factory=list)  # pages the agent learns facts from
    watch_url: str | None = None             # careers/openings page watched for new openings
    target: dict | None = None               # real web form (Tally/Google) the filler types into, see formimport
    brand: Brand = PField(default_factory=Brand)
    fields: list[FormField] = PField(default_factory=list)

    def field(self, field_id: str) -> FormField:
        for f in self.fields:
            if f.id == field_id:
                return f
        raise KeyError(f"Unknown field '{field_id}'. Valid ids: {[f.id for f in self.fields]}")


class ValidationError(ValueError):
    """Raised when a value does not fit the field. The message is shown to the agent."""


_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %B %Y", "%d %b %Y", "%B %d %Y")


def _digits(value: str) -> str:
    return re.sub(r"\D", "", value)


_NOT_A_NAME = re.compile(
    r"\d|\b(rupees?|rs|inr|lakhs?|thousand|hundred|crore|twenty|thirty|forty|fifty|hazaar|hazar|lakh)\b", re.I)


_EMAIL_WORDS = [(r"\s+at\s+|\s+at the rate( of)?\s+", "@"), (r"\s*\bdot\b\s*", "."),
                (r"\s*\bunderscore\b\s*", "_"), (r"\s*\b(dash|hyphen)\b\s*", "-")]
_EMAIL_RE = re.compile(r"^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$")


def _email(field: FormField, value: str) -> str:
    """Spoken email -> address: "ravi dot kumar at gmail dot com" -> ravi.kumar@gmail.com."""
    v = " " + value.lower().strip(" .") + " "
    if "@" not in v:
        for pat, rep in _EMAIL_WORDS:
            v = re.sub(pat, rep, v)
    else:
        v = re.sub(r"\s*\bdot\b\s*", ".", v)
    v = re.sub(r"\s+", "", v)
    if not _EMAIL_RE.match(v):
        raise ValidationError(f"'{value}' is not a full email address. Ask the caller to spell it, "
                              "for example: ravi dot kumar at gmail dot com.")
    return v


_ACK = re.compile(r"(haan|haa|han|ha|ji|haan ji|ji haan|yes|yeah|yep|no|nope|nahi|nahin|ok|okay|theek hai|sahi|"
                  r"correct|right|please continue|continue|हाँ|हां|जी|हाँ जी|नहीं|ठीक है|सही)")


def normalise(field: FormField, raw: object) -> str:
    """Return the canonical string for a value, or raise ValidationError."""
    value = str(raw).strip()
    if not value:
        raise ValidationError(f"{field.label} is empty.")

    if field.type == "email":
        return _email(field, value)

    if field.type == "text":
        value = re.sub(r"\s+", " ", value)
        if _ACK.fullmatch(value.lower().strip(" .,!?।")):
            raise ValidationError(f"'{value}' is a yes/no reply, not a {field.label}. Ask for the {field.label} again.")
        if field.id.endswith("name") and _NOT_A_NAME.search(value):
            raise ValidationError(f"{field.label} looks like a number or amount, not a name. Ask for the name again.")
        return value

    if field.type == "date":
        cleaned = value.replace(",", " ")
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        for fmt in _DATE_FORMATS:
            try:
                d = datetime.strptime(cleaned, fmt).date()
            except ValueError:
                continue
            today = date.today()
            if field.when == "past" and not (date(1900, 1, 1) <= d <= today):
                raise ValidationError(f"{field.label} {d.isoformat()} is not a real past date.")
            if field.when == "future" and not (today <= d <= today + timedelta(days=365)):
                raise ValidationError(f"{field.label} must be between today ({today.isoformat()}) and one year ahead.")
            return d.isoformat()
        raise ValidationError(f"Could not read '{value}' as a date. Send it as YYYY-MM-DD.")

    if field.type == "phone":
        d = _digits(value)
        if len(d) == 12 and d.startswith("91"):
            d = d[2:]
        if len(d) == 11 and d.startswith("0"):
            d = d[1:]
        if len(d) != 10 or d[0] not in "6789":
            raise ValidationError(f"'{value}' is not a valid 10-digit Indian mobile number.")
        return d

    if field.type == "digits":
        d = _digits(value)
        if field.length and len(d) != field.length:
            raise ValidationError(f"{field.label} needs exactly {field.length} digits, got {len(d)}.")
        return d

    if field.type == "number":
        cleaned = value.lower().replace(",", "").replace("rs", "").replace("₹", "").strip()
        try:
            n = float(cleaned)
        except ValueError as exc:
            raise ValidationError(f"'{value}' is not a number. Send digits only, e.g. 120000.") from exc
        if field.min is not None and n < field.min:
            raise ValidationError(f"{field.label} cannot be below {field.min:g}.")
        if field.max is not None and n > field.max:
            raise ValidationError(f"{field.label} cannot be above {field.max:g}.")
        return str(int(n)) if n.is_integer() else str(n)

    if field.type == "choice":
        options = field.options or []
        for opt in options:
            if value.lower() == opt.lower():
                return opt
        raise ValidationError(f"'{value}' is not an option. Choose one of: {', '.join(options)}.")

    raise ValidationError(f"Unsupported field type {field.type}.")


def load_form(form_id: str, forms_dir: Path | None = None) -> FormSchema:
    forms_dir = forms_dir or FORMS_DIR
    path = forms_dir / f"{form_id}.json"
    if not path.exists():
        raise KeyError(f"No form '{form_id}' in {forms_dir}")
    return FormSchema.model_validate(json.loads(path.read_text()))


def list_forms(forms_dir: Path | None = None, include_hidden: bool = False) -> list[FormSchema]:
    forms_dir = forms_dir or FORMS_DIR
    forms = [FormSchema.model_validate(json.loads(p.read_text())) for p in sorted(forms_dir.glob("*.json"))]
    return forms if include_hidden else [f for f in forms if f.listed]


DEFAULT_FORM = "delivery_partner_v1"
BUILDER_FORM = "__builder__"  # active-form value: the phone line builds a new form by voice
MENU_FORM = "__menu__"  # active-form value: one number, the caller picks a form (see menu.py)
_ACTIVE_FILE = FORMS_DIR / ".active"


def get_active_form_id() -> str:
    """Form the phone line uses for new calls (set from the dashboard)."""
    try:
        fid = _ACTIVE_FILE.read_text().strip()
        if fid in (BUILDER_FORM, MENU_FORM) or (FORMS_DIR / f"{fid}.json").exists():
            return fid
    except OSError:
        pass
    return DEFAULT_FORM


def set_active_form_id(form_id: str) -> None:
    if form_id not in (BUILDER_FORM, MENU_FORM):
        load_form(form_id)  # raises KeyError if missing
    _ACTIVE_FILE.write_text(form_id)


LINE_LANGUAGES = ("ask", "hi", "ta", "te", "ml", "en")
DEFAULT_LANGUAGE = "hi"
_LANGUAGE_FILE = FORMS_DIR / ".language"


def get_active_language() -> str:
    """Greeting language for new calls on the phone line: a code, or "ask" to let the caller pick."""
    try:
        lang = _LANGUAGE_FILE.read_text().strip()
        if lang in LINE_LANGUAGES:
            return lang
    except OSError:
        pass
    return DEFAULT_LANGUAGE


def set_active_language(lang: str) -> None:
    if lang not in LINE_LANGUAGES:
        raise ValueError(f"language must be one of {', '.join(LINE_LANGUAGES)}")
    _LANGUAGE_FILE.write_text(lang)
