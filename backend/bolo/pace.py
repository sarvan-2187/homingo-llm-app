"""Simple mode: notice a confused caller and slow down."""

from __future__ import annotations

import re

# Whole utterances that mean "I didn't get that".
SHORT = {"kya", "kya?", "what", "what?", "huh", "huh?", "haan?", "ji?", "sorry?", "pardon", "enna", "enna?",
         "emi", "emiti", "kya bola", "kya kaha", "what did you say"}
# Phrases that signal confusion anywhere in the utterance.
PHRASES = ("samjha nahi", "samjhi nahi", "samajh nahi", "samjh nahi", "phir se", "fir se", "dobara",
           "repeat", "say again", "say that again", "didn't understand", "did not understand", "not clear",
           "puriyala", "puriyavillai", "puriyalai", "artham kaledu", "arthamkaledu", "samajla nahi",
           "समझ नहीं", "फिर से", "दोबारा", "क्या?", "புரியல", "புரியவில்லை")


def is_confused(text: str) -> bool:
    t = re.sub(r"\s+", " ", text.lower()).strip()
    if t.rstrip(".!") in SHORT:
        return True
    return any(p in t for p in PHRASES)
