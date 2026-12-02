"""TTS_ENGINE=edge: Microsoft's Indian neural voices through Edge's read-aloud service (edge-tts).

Free and needs no key, but it is an unofficial endpoint: Microsoft can rate-limit or change it.
Like the Piper voice, each sentence is spoken by the voice for the script it is written in, so a
caller who switches language is answered in the right voice. Latin-script text (English or
Hinglish) uses the caller's language when one is known.
"""

from __future__ import annotations

import io
from typing import AsyncGenerator, AsyncIterator

from loguru import logger
from pipecat.frames.frames import ErrorFrame, Frame
from pipecat.services.settings import TTSSettings
from pipecat.services.tts_service import TTSService

from tts import script_language

SAMPLE_RATE = 24000


def voice_for(text: str, hint: str | None, voices: dict[str, str]) -> str:
    """Voice for this sentence: its script's language; Latin text uses the caller's language if known."""
    lang = script_language(text)
    if lang == "en" and hint in voices:
        lang = hint
    return voices.get(lang) or voices["en"]


def decode_mp3(data: bytes, rate: int = SAMPLE_RATE) -> bytes:
    """MP3 from Edge -> 16-bit mono PCM at `rate`."""
    import av

    out = bytearray()
    resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)
    with av.open(io.BytesIO(data), format="mp3") as c:
        for frame in c.decode(audio=0):
            for f in resampler.resample(frame):
                out += f.to_ndarray().tobytes()
    for f in resampler.resample(None):
        out += f.to_ndarray().tobytes()
    return bytes(out)


class Mp3Stream:
    """Decode MP3 as it arrives, so speech starts playing before the whole sentence is downloaded."""

    def __init__(self, rate: int = SAMPLE_RATE) -> None:
        import av

        self._codec = av.CodecContext.create("mp3", "r")
        self._resampler = av.AudioResampler(format="s16", layout="mono", rate=rate)

    def _frames(self, frames) -> bytes:
        out = bytearray()
        for frame in frames:
            for f in self._resampler.resample(frame):
                out += f.to_ndarray().tobytes()
        return bytes(out)

    def _decode(self, packet) -> bytes:
        import av

        try:
            return self._frames(self._codec.decode(packet))
        except av.error.InvalidDataError:  # tag/header packet or a damaged frame: skip it
            return b""

    def feed(self, data: bytes) -> bytes:
        out = bytearray()
        for packet in self._codec.parse(data):
            out += self._decode(packet)
        return bytes(out)

    def flush(self) -> bytes:
        out = bytearray()
        for packet in self._codec.parse(b""):
            out += self._decode(packet)
        out += self._frames(self._codec.decode(None))
        for f in self._resampler.resample(None):
            out += f.to_ndarray().tobytes()
        return bytes(out)


class EdgeTTS(TTSService):
    def __init__(self, *, voices: dict[str, str], default_language: str = "hi", rate: str = "+0%", **kwargs):
        super().__init__(settings=TTSSettings(model=None, voice=voices.get(default_language) or voices["en"], language=None),
                         **kwargs)
        self._voices = voices
        self._hint: str | None = default_language.split("-")[0]
        self.rate = rate  # "+0%" normal, "-15%" slower for confused callers

    def can_generate_metrics(self) -> bool:
        return True

    def set_language_hint(self, lang: str | None) -> None:
        self._hint = (lang or "").split("-")[0] or None

    def voice_for(self, text: str) -> str:
        return voice_for(text, self._hint, self._voices)

    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame, None]:
        import edge_tts

        voice = self.voice_for(text)
        try:
            await self.start_tts_usage_metrics(text)
            async def pcm_chunks() -> AsyncIterator[bytes]:
                dec = Mp3Stream(SAMPLE_RATE)
                async for chunk in edge_tts.Communicate(text, voice, rate=self.rate).stream():
                    if chunk.get("type") == "audio":
                        pcm = dec.feed(chunk["data"])
                        if pcm:
                            yield pcm
                tail = dec.flush()
                if tail:
                    yield tail

            async for frame in self._stream_audio_frames_from_iterator(
                    pcm_chunks(), in_sample_rate=SAMPLE_RATE, context_id=context_id):
                await self.stop_ttfb_metrics()
                yield frame
        except Exception as e:  # noqa: BLE001 - network hiccup: say so in the log, keep the call alive
            logger.error(f"{self} edge-tts failed ({voice}): {e}")
            yield ErrorFrame(error=f"edge-tts failed: {e}")
