"""Piper TTS that picks the voice for each sentence from the script the sentence is written in.

The agent writes Hindi in Devanagari, Tamil in Tamil script, and so on, so the script tells us
which voice to use. No language bookkeeping is needed, and a caller who switches language
mid-call is answered in the right voice from the first word.

Stock PiperTTSService loads one voice at start and ignores later voice changes.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from typing import AsyncGenerator

from loguru import logger

from pipecat.frames.frames import Frame
from pipecat.services.piper.tts import PIPER_CACHE_DIR, PiperTTSService

try:
    from piper import PiperVoice
    from piper.download_voices import download_voice
except ModuleNotFoundError:  # pragma: no cover - piper extra missing
    PiperVoice = download_voice = None

# Unicode blocks -> language code
SCRIPTS: list[tuple[int, int, str]] = [
    (0x0900, 0x097F, "hi"),  # Devanagari (Hindi, Marathi)
    (0x0980, 0x09FF, "bn"),  # Bengali
    (0x0A80, 0x0AFF, "gu"),  # Gujarati
    (0x0B80, 0x0BFF, "ta"),  # Tamil
    (0x0C00, 0x0C7F, "te"),  # Telugu
    (0x0C80, 0x0CFF, "kn"),  # Kannada
    (0x0D00, 0x0D7F, "ml"),  # Malayalam
    (0x0600, 0x06FF, "ur"),  # Arabic script (Urdu)
]
_WARNED: set[str] = set()  # languages already warned about (no Piper voice)
SAME_SCRIPT = {"mr": "hi"}  # languages that share a script with another

_VOICE_CACHE: dict[tuple[str, bool], object] = {}  # shared by all calls in this process


def script_language(text: str) -> str:
    """Language of the dominant non-Latin script in text; 'en' if there is none.

    Any Indian script beats Latin: a Hindi voice can say "mobile number", but an English
    voice cannot read Devanagari at all.
    """
    counts: Counter[str] = Counter()
    for ch in text:
        cp = ord(ch)
        for lo, hi, lang in SCRIPTS:
            if lo <= cp <= hi:
                counts[lang] += 1
                break
        else:
            if ch.isascii() and ch.isalpha():
                counts["en"] += 1
    indic = Counter({k: v for k, v in counts.items() if k != "en"})
    return indic.most_common(1)[0][0] if indic else "en"


class ScriptAwarePiperTTS(PiperTTSService):
    def __init__(self, *, voices: dict[str, str], default_language: str = "en",
                 use_cuda: bool = False, **kwargs) -> None:
        self._voices_by_lang = voices
        default_voice = self.parse_voice(voices.get(default_language) or voices["en"])[0]
        super().__init__(use_cuda=use_cuda, settings=PiperTTSService.Settings(voice=default_voice), **kwargs)
        self._use_cuda = use_cuda
        _VOICE_CACHE.setdefault((default_voice, use_cuda), self._voice)
        self._hint: str | None = None  # caller language from the backend, to split hi/mr

    def set_language_hint(self, lang: str | None) -> None:
        self._hint = (lang or "").split("-")[0] or None

    @staticmethod
    def parse_voice(spec: str) -> tuple[str, str | None]:
        """'kn_IN-google-medium#knm_02894' -> (voice, speaker name); plain names have no speaker."""
        voice, _, speaker = spec.partition("#")
        return voice, speaker or None

    def voice_for(self, text: str) -> str:
        lang = script_language(text)
        if self._hint and SAME_SCRIPT.get(self._hint) == lang:
            lang = self._hint
        if lang not in self._voices_by_lang and lang not in _WARNED:
            _WARNED.add(lang)
            logger.warning(f"Piper has no voice for '{lang}': it will sound wrong. Use TTS_ENGINE=edge for this "
                           "language (or set PIPER_VOICES).")
        return self._voices_by_lang.get(lang) or self._voices_by_lang["en"]

    def _load(self, voice: str):
        key = (voice, self._use_cuda)
        if key not in _VOICE_CACHE:
            path = PIPER_CACHE_DIR / f"{voice}.onnx"
            if not path.exists():
                logger.info(f"Downloading Piper voice {voice}")
                PIPER_CACHE_DIR.mkdir(parents=True, exist_ok=True)
                download_voice(voice, PIPER_CACHE_DIR)
            _VOICE_CACHE[key] = PiperVoice.load(path, use_cuda=self._use_cuda)
            logger.info(f"Loaded Piper voice {voice}")
        return _VOICE_CACHE[key]

    async def preload(self, langs: list[str]) -> None:
        """Load voices before the call so the first switch has no delay."""
        for lang in langs:
            if lang in self._voices_by_lang:
                await asyncio.to_thread(self._load, self.parse_voice(self._voices_by_lang[lang])[0])

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        voice, speaker = self.parse_voice(self.voice_for(text))
        self._voice = await asyncio.to_thread(self._load, voice)
        # Multi-speaker voices: pick the speaker by name (male speakers only, see bot.PIPER_VOICES).
        speaker_map = getattr(self._voice.config, "speaker_id_map", None) or {}
        self._settings.speaker_id = speaker_map.get(speaker) if speaker else None
        async for frame in super().run_tts(text, context_id):
            yield frame
