"""One Bolo number for every organisation: the caller picks a form by voice or keypad, and can also
ask about an earlier application's status or delete their data."""

from __future__ import annotations

import re
from typing import Any

from .schema import FormSchema, list_forms

MAX_ITEMS = 9

NUMBER_WORDS = {
    1: ("one", "ek", "onnu", "ondru", "okati", "ondu", "first", "pehla"),
    2: ("two", "do", "rendu", "eradu", "second", "doosra", "dusra"),
    3: ("three", "teen", "moonu", "moodu", "mooru", "third", "teesra"),
}
GENERIC = {"form", "application", "apply", "the", "and", "for", "bolo", "demo"}


def menu_forms() -> list[FormSchema]:
    """Listed forms, stable order (organisation, then title), at most nine (one keypad digit each)."""
    fs = [f for f in list_forms() if not f.form_id.startswith("__")]
    return sorted(fs, key=lambda f: ((f.organisation or "").lower(), f.title.lower()))[:MAX_ITEMS]


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", (text or "").lower()) if len(w) >= 3 and w not in GENERIC}


def match_choice(text: str, forms: list[FormSchema]) -> FormSchema | None:
    """A digit ("2", "caller pressed 2"), a number word ("do", "rendu"), or words from the form's name."""
    low = (text or "").lower()
    m = re.search(r"\b([1-9])\b", low)
    if m:
        i = int(m.group(1))
        return forms[i - 1] if i <= len(forms) else None
    said = _words(low)
    best, score = None, 0
    for f in forms:
        s = len(said & _words(" ".join((f.title, f.organisation, f.brand.name, f.category))))
        if s > score:
            best, score = f, s
    if best is not None:
        return best
    tokens = re.findall(r"[a-z]+", low)
    if len(tokens) <= 2:  # a number word counts only as the whole reply ("do", "number ek"), not inside a sentence
        for i, words in NUMBER_WORDS.items():
            if set(tokens) & set(words) and i <= len(forms):
                return forms[i - 1]
    return None


def _numbered(forms: list[FormSchema]) -> str:
    return "\n".join(f"{i}. {f.title} ({f.organisation or 'Bolo'})" for i, f in enumerate(forms, 1))


def pick_result(form: FormSchema | None, forms: list[FormSchema]) -> dict[str, Any]:
    if form is None:
        return {"ok": False, "say": "Not clear which one. Read the list again with numbers and ask them to say "
                                    "the name or press the number:\n" + _numbered(forms)}
    return {"ok": True, "form_id": form.form_id,
            "say": f"Say in one short sentence that you are connecting them to {form.organisation or form.title}. "
                   "Do not ask anything else."}


MENU_TOOLS: list[dict[str, Any]] = [
    {"name": "pick_form",
     "description": "The caller chose a form: a number (spoken or pressed) or its name.",
     "input_schema": {"type": "object", "properties": {"choice": {"type": "string"}}, "required": ["choice"]}},
]

MENU_SYSTEM = """You are Bolo, a free phone line where people apply to organisations by talking.
This is a PHONE CALL: 1-2 short sentences, no lists or symbols, numbers said as words. Reply in the caller's
language and script (default greeting language: {lang}).

1. Greet, then read the choices with their numbers and ask the caller to say the name or press the number:
{items}
2. When they choose, call pick_form with exactly what they said or pressed.
3. If they ask about an earlier application's status, call check_status. If they ask to delete their data,
call delete_my_data and follow its "say". The only code you may ask for is Bolo's own delete code.
4. Never ask for money, OTPs, Aadhaar numbers or passwords.
"""


def menu_system(lang: str | None) -> str:
    from .prompts import LANGUAGE_NAMES

    name = "the language the caller chooses" if lang == "ask" else LANGUAGE_NAMES.get(lang or "hi", lang or "Hindi")
    return MENU_SYSTEM.format(lang=name, items=_numbered(menu_forms()))
