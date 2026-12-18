"""The voice bot's turn clock: what the caller waits for, measured from the end of their speech."""

from pipecat.frames.frames import (
    InterruptionFrame,
    LLMContextFrame,
    LLMTextFrame,
    TranscriptionFrame,
    TTSAudioRawFrame,
    UserStoppedSpeakingFrame,
)
from pipecat.processors.aggregators.llm_context import LLMContext

from timing import TurnClock


def clock_at(times):
    it = iter(times)
    reports = []
    return TurnClock(reports.append, now=lambda: next(it)), reports


def audio():
    return TTSAudioRawFrame(audio=b"\0\0" * 160, sample_rate=16000, num_channels=1)


def test_one_turn():
    c, reports = clock_at([10.0, 10.25, 10.3, 10.9, 11.2, 11.5])
    c.observe(UserStoppedSpeakingFrame())
    c.observe(TranscriptionFrame("haan", "u", "t"))
    c.observe(LLMContextFrame(LLMContext()))
    c.observe(LLMTextFrame("Theek hai"))
    c.observe(audio())
    c.observe(audio())  # later audio of the same reply is not a new measurement
    assert reports == [{"kind": "turn", "stt_ms": 250.0, "first_text_ms": 900.0, "first_audio_ms": 1200.0}]


def test_greeting_measured_from_the_request():
    c, reports = clock_at([5.0, 5.4, 5.7])
    c.observe(LLMContextFrame(LLMContext()))
    c.observe(LLMTextFrame("Namaste"))
    c.observe(audio())
    assert reports == [{"kind": "greet", "stt_ms": None, "first_text_ms": 400.0, "first_audio_ms": 700.0}]


def test_interrupted_reply_not_reported():
    c, reports = clock_at([1.0, 1.1, 1.5, 2.0, 2.1, 2.2, 2.6, 2.9])
    c.observe(UserStoppedSpeakingFrame())
    c.observe(LLMContextFrame(LLMContext()))
    c.observe(InterruptionFrame())
    c.observe(UserStoppedSpeakingFrame())
    c.observe(TranscriptionFrame("nahi", "u", "t"))
    c.observe(LLMContextFrame(LLMContext()))
    c.observe(LLMTextFrame("Achha"))
    c.observe(audio())
    assert len(reports) == 1 and reports[0]["first_audio_ms"] == 900.0
