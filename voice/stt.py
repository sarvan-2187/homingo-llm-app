"""Whisper STT for Bolo.

Two problems with stock Whisper on Indian callers, fixed here:
1. Hindi is often detected as Urdu (same speech, different script), and then transcribed in
   Urdu script. If Whisper picks a language we don't serve, we transcribe again with the
   caller's known language (or the closest supported one). With the right language forced,
   Hindi comes back in Devanagari and digits come back exact.
2. Stock faster-whisper reloads the model on every call. We keep one model per process.

Two engines share this logic: faster-whisper (CUDA, the RTX 3050 box) and MLX (Apple Silicon).
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, AsyncGenerator

import numpy as np
from loguru import logger

from pipecat.frames.frames import ErrorFrame, Frame, TranscriptionFrame
from pipecat.services.whisper.stt import WhisperSTTService, WhisperSTTServiceMLX
from pipecat.utils.time import time_now_iso8601

ALLOWED = {l.strip() for l in os.getenv("STT_LANGS", "hi,en,ta,te,kn,ml,mr,bn,gu,pa").split(",") if l.strip()}
# Detections we never expect from our callers -> the supported language they usually are.
NEAREST = {"ur": "hi", "ne": "hi", "sa": "hi", "si": "ta", "ms": "ta", "id": "ta"}
NO_SPEECH = 0.6          # drop segments Whisper thinks are silence/noise
MAX_COMPRESSION = 2.4    # drop repetitive hallucinations ("thank you thank you thank you ...")


def pick_language(detected: str | None, hint: str | None) -> str | None:
    """None if the detection is fine; otherwise the language to transcribe again with."""
    if detected is None or detected in ALLOWED:
        return None
    if hint and hint in ALLOWED:
        return hint
    return NEAREST.get(detected, "hi" if "hi" in ALLOWED else next(iter(ALLOWED)))


class _BoloWhisperMixin:
    """Shared run_stt: transcribe, check the language, retry once with a better one."""

    _hint: str | None = None

    def set_language_hint(self, lang: str | None) -> None:
        self._hint = (lang or "").split("-")[0] or None

    def _transcribe_sync(self, audio: np.ndarray, language: str | None) -> tuple[str, str | None]:
        raise NotImplementedError

    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame, None]:
        try:
            await self.start_processing_metrics()
            x = np.frombuffer(audio, dtype=np.int16).astype(np.float32) / 32768.0
            text, lang = await asyncio.to_thread(self._transcribe_sync, x, None)
            retry = pick_language(lang, self._hint)
            if retry:
                logger.info(f"Whisper detected '{lang}'; transcribing again as '{retry}'")
                text, lang = await asyncio.to_thread(self._transcribe_sync, x, retry)
                lang = retry
            await self.stop_processing_metrics()
            text = text.strip()
            if text:
                logger.debug(f"Transcription [{lang}]: {text}")
                yield TranscriptionFrame(text, self._user_id, time_now_iso8601(), lang)
        except Exception as e:  # noqa: BLE001
            yield ErrorFrame(error=f"STT error: {e}")


def _keep(segment: Any) -> bool:
    get = segment.get if isinstance(segment, dict) else lambda k, d=0.0: getattr(segment, k, d)
    return get("no_speech_prob", 0.0) < NO_SPEECH and get("compression_ratio", 0.0) <= MAX_COMPRESSION


# ---------------- faster-whisper (CUDA) ----------------
_MODELS: dict[tuple[str, str, str], object] = {}


class BoloWhisperSTT(_BoloWhisperMixin, WhisperSTTService):
    def _load(self):
        key = (str(self._settings.model), self._device, self._compute_type)
        if key not in _MODELS:
            super()._load()
            _MODELS[key] = self._model
        self._model = _MODELS[key]

    def _transcribe_sync(self, audio, language):
        segments, info = self._model.transcribe(audio, language=language, beam_size=1,
                                                vad_filter=False, condition_on_previous_text=False)
        text = " ".join(s.text for s in segments if _keep(s))
        return text, language or info.language


# ---------------- MLX (Apple Silicon) ----------------
class BoloMLXWhisperSTT(_BoloWhisperMixin, WhisperSTTServiceMLX):
    def _transcribe_sync(self, audio, language):
        import mlx_whisper

        r = mlx_whisper.transcribe(audio, path_or_hf_repo=str(self._settings.model), language=language,
                                   condition_on_previous_text=False)
        text = " ".join(s.get("text", "") for s in r.get("segments", []) if _keep(s))
        return text, language or r.get("language")
