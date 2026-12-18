"""Turn timing on the voice side: what the caller actually waits for.

Taps placed at several points in the pipeline feed one TurnClock. For each reply it measures, from
the moment voice activity detection decided the caller stopped speaking:
- stt_ms: to the final transcript,
- first_text_ms: to the backend's first words,
- first_audio_ms: to the first audio of Bolo's reply.
The VAD silence window (BOLO_VAD_STOP_SECS) comes before that moment, so the caller waits that
much longer than first_audio_ms; the README reports both.
"""

from __future__ import annotations

import time
from typing import Callable

from pipecat.frames.frames import (
    Frame,
    InterruptionFrame,
    LLMContextFrame,
    LLMTextFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    UserStoppedSpeakingFrame,
    VADUserStoppedSpeakingFrame,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

Report = Callable[[dict], None]


class TurnClock:
    def __init__(self, report: Report, now: Callable[[], float] = time.monotonic) -> None:
        self.report, self.now = report, now
        self._reset()

    def _reset(self) -> None:
        self.speech_end: float | None = None
        self.transcript: float | None = None
        self.started: float | None = None   # the reply was asked for (turn handed to the backend)
        self.first_text: float | None = None

    def observe(self, frame: Frame) -> None:
        t = self.now()
        if isinstance(frame, (UserStoppedSpeakingFrame, VADUserStoppedSpeakingFrame)):
            if self.started is None and self.speech_end is None:
                self.speech_end = t
        elif isinstance(frame, TranscriptionFrame):
            if self.speech_end is not None and self.transcript is None:
                self.transcript = t
        elif isinstance(frame, LLMContextFrame):
            if self.started is None:
                self.started = t
        elif isinstance(frame, LLMTextFrame):
            if self.started is not None and self.first_text is None and frame.text.strip():
                self.first_text = t
        elif isinstance(frame, TTSAudioRawFrame):
            if self.started is not None:
                self._finish(t)
        elif isinstance(frame, InterruptionFrame):
            self._reset()  # the caller talked over Bolo: this reply is not a finished measurement

    def _finish(self, t: float) -> None:
        origin = self.speech_end if self.speech_end is not None else self.started
        ms = lambda x: round((x - origin) * 1000, 1) if x is not None else None  # noqa: E731
        self.report({"kind": "turn" if self.speech_end is not None else "greet",
                     "stt_ms": ms(self.transcript), "first_text_ms": ms(self.first_text), "first_audio_ms": ms(t)})
        self._reset()


class TimingTap(FrameProcessor):
    """Passes every frame on unchanged and shows it to the clock."""

    def __init__(self, clock: TurnClock, **kwargs) -> None:
        super().__init__(**kwargs)
        self._clock = clock

    async def process_frame(self, frame: Frame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            try:
                self._clock.observe(frame)
            except Exception:  # noqa: BLE001 - timing must never break a call
                pass
        await self.push_frame(frame, direction)
