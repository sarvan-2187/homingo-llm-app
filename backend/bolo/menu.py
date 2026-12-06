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
GENERIC = {"form", "application", "apply", "the", "and", "for", "bolo", "demo", "karna", "chahiye", "chahta",
           "chahti", "mujhe", "hai", "hain", "karna", "wala", "wali", "ke", "liye"}

# What callers say -> words found in form titles, organisations and categories.
SYNONYMS = {
    "ghar": "rental home housing", "kiraya": "rental", "kiraye": "rental", "makaan": "rental home", "flat": "rental",
    "room": "rental", "rent": "rental", "house": "rental home",
    "naukri": "job jobs partner", "job": "jobs partner", "kaam": "jobs partner", "delivery": "delivery partner",
    "rider": "delivery partner", "bike": "delivery partner",
    "padhai": "course education admission", "course": "course education admission", "admission": "admission course",
    "college": "admission education", "class": "course", "skill": "skill course",
    "scholarship": "scholarship", "clinic": "clinic health", "doctor": "clinic health",
    # farmers, often on a basic phone: Whisper may write Hindi in Devanagari or in Latin letters
    "beej": "beej seed sahayata subsidy", "bij": "beej seed", "seed": "beej seed", "seeds": "beej seed",
    "sahayata": "sahayata subsidy", "subsidy": "sahayata subsidy", "anudan": "sahayata subsidy",
    "kisan": "kisan seed farmer", "farmer": "kisan seed farmer", "kheti": "kisan seed farmer",
    "fasal": "kisan seed kharif", "kharif": "kharif seed", "yojana": "yojana scheme", "scheme": "yojana scheme",
    "बीज": "beej seed sahayata subsidy", "सहायता": "sahayata subsidy", "सब्सिडी": "sahayata subsidy",
    "अनुदान": "sahayata subsidy", "किसान": "kisan seed farmer", "खेती": "kisan seed farmer",
    "फसल": "kisan seed kharif", "खरीफ": "kharif seed", "योजना": "yojana scheme",
    # Whisper writes Hinglish in Devanagari too ("हैकाथौन रजिस्ट्रेशन")
    "हैकाथॉन": "hackathon", "हैकाथौन": "hackathon", "हैकथॉन": "hackathon", "रजिस्ट्रेशन": "registration",
}


def menu_forms() -> list[FormSchema]:
    """Listed forms, stable order (organisation, then title), at most nine (one keypad digit each)."""
    fs = [f for f in list_forms() if not f.form_id.startswith("__")]
    return sorted(fs, key=lambda f: ((f.organisation or "").lower(), f.title.lower()))[:MAX_ITEMS]


def _words(text: str) -> set[str]:
    # Latin words and Devanagari words (a farmer's "बीज सहायता" must match as well as "beej sahayata")
    return {w for w in re.findall(r"[a-z]+|[ऀ-ॿ]+", (text or "").lower()) if len(w) >= 3 and w not in GENERIC}


def _form_words(f: FormSchema) -> set[str]:
    return _words(" ".join((f.title, f.organisation, f.brand.name, f.category, f.description)))


def rank_choices(text: str, forms: list[FormSchema]) -> list[FormSchema]:
    """Forms that match what the caller said, best first (synonyms: "ghar kiraye" -> rental)."""
    said = _words(text)
    said |= {w for s in said for w in SYNONYMS.get(s, "").split()}
    scored = [(len(said & _form_words(f)), i, f) for i, f in enumerate(forms)]
    return [f for score, _, f in sorted(scored, key=lambda x: (-x[0], x[1])) if score > 0]


def match_choice(text: str, forms: list[FormSchema]) -> FormSchema | None:
    """A digit ("2", "caller pressed 2"), a number word ("do", "rendu"), or words from the form's name."""
    low = (text or "").lower()
    m = re.search(r"\b([1-9])\b", low)
    if m:
        i = int(m.group(1))
        return forms[i - 1] if i <= len(forms) else None
    ranked = rank_choices(low, forms)
    if ranked:
        said = _words(low) | {w for s in _words(low) for w in SYNONYMS.get(s, "").split()}
        scores = [len(said & _form_words(f)) for f in ranked[:2]]
        if len(ranked) == 1 or scores[0] > scores[1]:
            return ranked[0]
        return None  # a tie: ask between the closest ones
    tokens = re.findall(r"[a-z]+", low)
    if len(tokens) <= 2:  # a number word counts only as the whole reply ("do", "number ek"), not inside a sentence
        for i, words in NUMBER_WORDS.items():
            if set(tokens) & set(words) and i <= len(forms):
                return forms[i - 1]
    return None


def _numbered(forms: list[FormSchema]) -> str:
    return "\n".join(f"{i}. {f.title} ({f.organisation or 'Bolo'})" for i, f in enumerate(forms, 1))


def pick_result(form: FormSchema | None, forms: list[FormSchema], said: str = "") -> dict[str, Any]:
    if form is None:
        close = rank_choices(said, forms)[:3]
        if close:
            names = " or ".join(f"{f.organisation or 'Bolo'} {f.title}" for f in close)
            return {"ok": False, "say": f"Ask one short question: did they mean {names}? Never read a longer list."}
        return {"ok": False, "say": "Ask again in one short question what they want to apply for: a job, a house "
                                    "to rent, a course, seeds for their farm, or something else. Never read a list."}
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

1. Greet in one short line and ask one open question: "Aap kis cheez ke liye apply karna chahte hain?"
(in the caller's language: a job, a house to rent, a course, seeds for the farm...). NEVER read out a list of
organisations or forms.
2. When they answer, call pick_form with exactly what they said. If it is unclear, pick_form tells you the two or
three closest matches to ask about. If a note says they have an unfinished application, offer to continue it first.
Open forms (for your matching only, do not read them out): {items}
3. If they ask about an earlier application's status, call check_status. If they ask to delete their data,
call delete_my_data and follow its "say". The only code you may ask for is Bolo's own delete code.
4. Never ask for money, OTPs, Aadhaar numbers or passwords.
"""


def menu_system(lang: str | None) -> str:
    from .prompts import LANGUAGE_NAMES

    name = "the language the caller chooses" if lang == "ask" else LANGUAGE_NAMES.get(lang or "hi", lang or "Hindi")
    items = "; ".join(f"{f.title} ({f.organisation or 'Bolo'})" for f in menu_forms())
    return MENU_SYSTEM.format(lang=name, items=items)
