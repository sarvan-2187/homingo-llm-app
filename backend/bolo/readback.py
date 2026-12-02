"""Exact read-back text for values, built by code so the model cannot misspeak digits."""

from __future__ import annotations

from datetime import date

DIGITS = {
    "hi": "शून्य एक दो तीन चार पाँच छह सात आठ नौ".split(),
    "mr": "शून्य एक दोन तीन चार पाच सहा सात आठ नऊ".split(),
    "ta": "பூஜ்யம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது".split(),
    "te": "సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది".split(),
    "kn": "ಸೊನ್ನೆ ಒಂದು ಎರಡು ಮೂರು ನಾಲ್ಕು ಐದು ಆರು ಏಳು ಎಂಟು ಒಂಬತ್ತು".split(),
    "en": "zero one two three four five six seven eight nine".split(),
}
MONTHS = {
    "hi": "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split(),
    "ta": "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்".split(),
    "te": "జనవరి ఫిబ్రవరి మార్చి ఏప్రిల్ మే జూన్ జూలై ఆగస్టు సెప్టెంబర్ అక్టోబర్ నవంబర్ డిసెంబర్".split(),
    "kn": "ಜನವರಿ ಫೆಬ್ರವರಿ ಮಾರ್ಚ್ ಏಪ್ರಿಲ್ ಮೇ ಜೂನ್ ಜುಲೈ ಆಗಸ್ಟ್ ಸೆಪ್ಟೆಂಬರ್ ಅಕ್ಟೋಬರ್ ನವೆಂಬರ್ ಡಿಸೆಂಬರ್".split(),
    "en": "January February March April May June July August September October November December".split(),
}


def _lang(code: str | None) -> str:
    return (code or "en").split("-")[0].lower()


def read_back(field_type: str, value: str, lang: str | None) -> str | None:
    """Spoken form of a value, or None when the model can say it freely (names, text)."""
    l = _lang(lang)
    if field_type in ("phone", "digits"):
        words = DIGITS.get(l, DIGITS["en"])
        return " ".join(words[int(c)] for c in value if c.isdigit())
    if field_type == "email":
        return _spell_email(value)
    if field_type == "date":
        d = date.fromisoformat(value)
        month = MONTHS.get(l, MONTHS["en"])[d.month - 1]
        return f"{d.day} {month} {d.year}"
    return None


_EMAIL_SAY = {".": "dot", "_": "underscore", "-": "dash", "+": "plus"}
_WORD_DOMAINS = {"gmail", "yahoo", "outlook", "hotmail", "icloud", "rediffmail", "proton", "com", "org", "net"}


def _spell_email(value: str) -> str:
    """Name part letter by letter; well-known domain words said whole ("gmail dot com")."""
    local, _, domain = value.partition("@")
    spoken = [_EMAIL_SAY.get(c, c) for c in local]
    parts = []
    for i, label in enumerate(domain.split(".")):
        if i:
            parts.append("dot")
        parts.append(label if label in _WORD_DOMAINS else " ".join(label))
    return " ".join(spoken + ["at"] + parts)
