"""Cheap language guess from text, used when the agent forgets to call set_language."""

from __future__ import annotations

import re
from collections import Counter

SCRIPTS = [
    (0x0900, 0x097F, "hi"), (0x0980, 0x09FF, "bn"), (0x0A00, 0x0A7F, "pa"), (0x0A80, 0x0AFF, "gu"),
    (0x0B00, 0x0B7F, "or"), (0x0B80, 0x0BFF, "ta"), (0x0C00, 0x0C7F, "te"), (0x0C80, 0x0CFF, "kn"),
    (0x0D00, 0x0D7F, "ml"), (0x0600, 0x06FF, "ur"),
]
# Frequent romanised words: Hinglish and Tanglish written in Latin letters.
ROMAN = {
    "hi": {"hai", "hain", "kya", "mera", "meri", "mujhe", "nahi", "nahin", "haan", "aap", "aapka", "hum", "kar",
           "karna", "kaise", "kab", "abhi", "theek", "thik", "accha", "acha", "naam", "ji", "sahi", "bhai", "ho"},
    "ta": {"enna", "naan", "en", "peyar", "illa", "aama", "sari", "romba", "vanakkam", "ungal", "seri", "venum"},
    "te": {"nenu", "naa", "peru", "ledu", "avunu", "meeru", "cheppandi", "unnadi"},
    "kn": {"nanna", "hesaru", "illa", "houdu", "neevu", "beku"},
}


# Language names a caller may say when asking to switch, in Latin letters and in their own scripts.
# Order matters: "hinglish" must be found before "hindi"/"english" can match inside a longer word.
LANGUAGE_WORDS: list[tuple[str, tuple[str, ...]]] = [
    ("hi-Latn", ("hinglish", "हिंग्लिश")),
    ("ta-Latn", ("tanglish", "டங்கிலிஷ்")),
    ("en", ("english", "angrezi", "angreji", "inglish", "इंग्लिश", "अंग्रेजी", "अंग्रेज़ी", "ஆங்கில", "இங்கிலீஷ்",
            "ఇంగ్లీష్", "ఆంగ్ల", "ಇಂಗ್ಲಿಷ್", "ಆಂಗ್ಲ", "ഇംഗ്ലീഷ്")),
    ("hi", ("hindi", "हिंदी", "हिन्दी")),
    ("ta", ("tamil", "தமிழ்", "तमिल")),
    ("te", ("telugu", "తెలుగు", "तेलुगु")),
    ("kn", ("kannada", "ಕನ್ನಡ", "कन्नड़", "कन्नड")),
    ("ml", ("malayalam", "മലയാളം", "मलयालम")),
]


_ALIASES = {"hinglish": "hi-Latn", "tanglish": "ta-Latn", "hindi": "hi", "tamil": "ta", "telugu": "te",
            "kannada": "kn", "malayalam": "ml", "english": "en", "marathi": "mr", "bengali": "bn"}


def normalise_language_code(code: str | None) -> str | None:
    """'HI-latn' -> 'hi-Latn', 'hinglish' -> 'hi-Latn', 'ta-IN' -> 'ta'. None for empty input."""
    c = (code or "").strip()
    if not c:
        return None
    if c.lower() in _ALIASES:
        return _ALIASES[c.lower()]
    base, _, rest = c.partition("-")
    return f"{base.lower()}-Latn" if rest.lower() == "latn" else base.lower()


def requested_language(text: str) -> str | None:
    """The language a caller names in this line ("English mein bolo" -> en), or None.

    Used to allow a language switch only when the caller actually asked for one.
    """
    low = (text or "").lower()
    for code, words in LANGUAGE_WORDS:
        for w in words:
            if w.isascii():
                if re.search(rf"\b{w}\b", low):
                    return code
            elif w in low:
                return code
    return None


def guess_language(text: str) -> str | None:
    """Language code, or None when there is too little to tell.

    Romanised Indian languages come back as "<code>-Latn" (hi-Latn = Hinglish); code that only
    needs the language uses the part before "-".
    """
    counts: Counter[str] = Counter()
    latin = 0
    for ch in text:
        cp = ord(ch)
        for lo, hi, lang in SCRIPTS:
            if lo <= cp <= hi:
                counts[lang] += 1
                break
        else:
            if ch.isascii() and ch.isalpha():
                latin += 1
    if counts:
        return counts.most_common(1)[0][0]
    words = re.findall(r"[a-z]+", text.lower())
    if not words:
        return None
    hits = {lang: sum(w in vocab for w in words) for lang, vocab in ROMAN.items()}
    best = max(hits, key=hits.get)
    if hits[best] >= 1 and hits[best] / len(words) >= 0.15:
        return f"{best}-Latn"  # romanised: Hinglish, Tanglish...
    return "en" if latin >= 6 else None
