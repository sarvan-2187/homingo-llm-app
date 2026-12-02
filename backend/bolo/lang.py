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
