"""Bolo voice bot.

Audio in  -> Silero VAD + turn detection -> Whisper STT -> BackendBrain (Bolo API: Claude + form tools)
          -> TTS (Piper / Sarvam) -> audio out

Run:
  Browser test (Mac or Linux):   uv run bot.py                  then open http://localhost:7860
  Phone via Asterisk (Linux):    uv run bot.py -t sip -d        (env SIP_USER/SIP_PASS/SIP_DOMAIN)

Engines are picked from env (see .env.example):
  STT_ENGINE = whisper (faster-whisper, CUDA) | mlx (Apple Silicon) | groq (hosted Whisper, fast) | sarvam
  TTS_ENGINE = piper (local) | sarvam (hosted, Indian) | azure (Microsoft, key) | edge (same voices, no key)
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os

import httpx
from dotenv import load_dotenv
from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import EndFrame, LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.transcriptions.language import Language
from pipecat.transports.base_transport import TransportParams

from brain import BackendBrain
from timing import TimingTap, TurnClock

load_dotenv(override=True)

API_URL = os.getenv("BOLO_API_URL", "http://localhost:8000")
_SERVICE_TOKEN = (os.getenv("BOLO_SERVICE_TOKEN") or "").strip()
SERVICE_HEADERS = {"Authorization": f"Bearer {_SERVICE_TOKEN}"} if _SERVICE_TOKEN else {}
FORM_ID = os.getenv("BOLO_FORM_ID") or None  # None = whichever form is active on the dashboard
DEFAULT_LANG = os.getenv("BOLO_DEFAULT_LANG", "hi")          # language of the greeting
GREETING_LANGUAGE = os.getenv("BOLO_GREETING_LANGUAGE") or None  # None = language set on the dashboard

STT_ENGINE = os.getenv("STT_ENGINE", "whisper")
TTS_ENGINE = os.getenv("TTS_ENGINE", "piper")

# Piper voice per language. Check names at https://huggingface.co/rhasspy/piper-voices
# Male voices only (team rule). Verified by median pitch, male = 70-160 Hz (2026-12-02):
# ryan 151, pratham 102, venkatesh 135, arjun 134, Tamil speaker tag_01818 121.
# Kannada, Gujarati, Marathi and Bengali Piper voices measured female, so they are left out:
# Marathi (Devanagari) uses the Hindi voice; other scripts need TTS_ENGINE=sarvam.
PIPER_VOICES: dict[str, str] = {
    "en": "en_US-ryan-high",
    "hi": "hi_IN-pratham-medium",
    "mr": "hi_IN-pratham-medium",
    "te": "te_IN-venkatesh-medium",
    "ml": "ml_IN-arjun-medium",
    "ta": "ta_IN-google-medium#tag_01818",
    **json.loads(os.getenv("PIPER_VOICES", "{}")),
}
SARVAM_LANGS = {"hi", "ta", "te", "kn", "ml", "bn", "gu", "mr", "pa", "od", "en"}


# Microsoft Azure neural voices: Indian, male (TTS_ENGINE=azure). Override with AZURE_VOICES='{"hi": "..."}'.
AZURE_VOICES: dict[str, str] = {
    "en": "en-IN-PrabhatNeural",
    "hi": "hi-IN-MadhurNeural",
    "ta": "ta-IN-ValluvarNeural",
    "te": "te-IN-MohanNeural",
    "kn": "kn-IN-GaganNeural",
    "ml": "ml-IN-MidhunNeural",
    "mr": "mr-IN-ManoharNeural",
    "bn": "bn-IN-BashkarNeural",
    "gu": "gu-IN-NiranjanNeural",
    **json.loads(os.getenv("AZURE_VOICES", "{}")),
}


def azure_switch_settings(code: str):
    """Voice and locale for a caller's language, or None if Azure has no Indian voice for it."""
    from pipecat.services.azure.tts import AzureTTSService

    lang = code.split("-")[0].lower()
    voice = AZURE_VOICES.get(lang)
    return AzureTTSService.Settings(voice=voice, language=f"{lang}-IN") if voice else None


def _lang(code: str) -> str:
    return code.split("-")[0].lower()


# ---------------- STT ----------------
def make_stt():
    if STT_ENGINE == "groq":  # hosted Whisper: fast, and no model in this machine's memory
        from pipecat.services.groq.stt import GroqSTTService

        # pipecat's Groq default is English: Hindi/Tamil speech would come back translated. Start in the
        # line's default language; make_stt_switcher moves it to the call's language once that is known.
        return GroqSTTService(api_key=os.environ["GROQ_API_KEY"], settings=GroqSTTService.Settings(
            model=os.getenv("GROQ_STT_MODEL", "whisper-large-v3-turbo"), language=Language(_lang(DEFAULT_LANG))))
    if STT_ENGINE == "sarvam":
        from pipecat.services.sarvam.stt import SarvamSTTService

        return SarvamSTTService(api_key=os.environ["SARVAM_API_KEY"])
    if STT_ENGINE == "mlx":
        from pipecat.services.whisper.stt import MLXModel

        from stt import BoloMLXWhisperSTT

        return BoloMLXWhisperSTT(settings=BoloMLXWhisperSTT.Settings(
            model=os.getenv("WHISPER_MODEL", MLXModel.LARGE_V3_TURBO_Q4.value), language=None))
    from pipecat.services.whisper.stt import Model

    from stt import BoloWhisperSTT

    return BoloWhisperSTT(
        device=os.getenv("WHISPER_DEVICE", "cuda"),
        compute_type=os.getenv("WHISPER_COMPUTE", "int8_float16"),
        settings=BoloWhisperSTT.Settings(
            model=os.getenv("WHISPER_MODEL", Model.LARGE_V3_TURBO.value),
            language=None,  # auto-detect; BoloWhisperSTT corrects wrong detections
        ),
    )


# ---------------- TTS ----------------
def make_tts():
    if TTS_ENGINE == "edge":  # same Microsoft Indian voices, free, no key (unofficial endpoint)
        from edge_voice import EdgeTTS

        return EdgeTTS(voices=AZURE_VOICES, default_language=_lang(DEFAULT_LANG))
    if TTS_ENGINE == "azure":
        from pipecat.services.azure.tts import AzureTTSService

        lang = _lang(DEFAULT_LANG) if _lang(DEFAULT_LANG) in AZURE_VOICES else "hi"
        return AzureTTSService(
            api_key=os.environ["AZURE_SPEECH_KEY"],
            region=os.environ["AZURE_SPEECH_REGION"],
            settings=AzureTTSService.Settings(voice=AZURE_VOICES[lang], language=f"{lang}-IN"),
        )
    if TTS_ENGINE == "sarvam":
        from pipecat.services.sarvam.tts import SarvamTTSService

        return SarvamTTSService(
            api_key=os.environ["SARVAM_API_KEY"],
            settings=SarvamTTSService.Settings(model="bulbul:v3", voice=os.getenv("SARVAM_VOICE", "shubh"),
                                               language=Language(f"{DEFAULT_LANG}-IN")),
        )
    from tts import ScriptAwarePiperTTS

    return ScriptAwarePiperTTS(voices=PIPER_VOICES, default_language=DEFAULT_LANG,
                               use_cuda=os.getenv("PIPER_CUDA", "0") == "1")


def pace_settings_for(pace: str):
    """Slower speech in simple mode (confused caller)."""
    if TTS_ENGINE == "edge":
        return None  # EdgeTTS.rate is set directly; it has no runtime settings to update
    if TTS_ENGINE == "azure":
        from pipecat.services.azure.tts import AzureTTSService

        return AzureTTSService.Settings(rate="0.85" if pace == "simple" else "1.0")
    if TTS_ENGINE == "sarvam":
        from pipecat.services.sarvam.tts import SarvamTTSService

        return SarvamTTSService.Settings(pace=0.85 if pace == "simple" else 1.0)
    from pipecat.services.piper.tts import PiperTTSService

    return PiperTTSService.Settings(length_scale=1.25 if pace == "simple" else 1.0)


def make_language_switcher(stt, tts):
    """Called by the brain when the backend learns the caller's language."""

    def switch(code: str):
        lang = _lang(code)
        if hasattr(stt, "set_language_hint"):
            stt.set_language_hint(lang)  # used when Whisper mis-detects (e.g. Hindi heard as Urdu)
        if TTS_ENGINE == "azure":
            return azure_switch_settings(lang)
        if TTS_ENGINE == "sarvam":
            from pipecat.services.sarvam.tts import SarvamTTSService

            return SarvamTTSService.Settings(language=Language(f"{lang}-IN")) if lang in SARVAM_LANGS else None
        tts.set_language_hint(lang)  # Piper picks voices by script; the hint only splits Hindi/Marathi
        return None

    return switch


def make_stt_switcher(stt):
    """Called by the brain with the call's language (and whether it is fixed): transcribe in that language.

    Returns a settings delta for STT services changed by frame (Groq), or None when set directly.
    Hinglish/Tanglish transcribe as Hindi/Tamil; the backend asks the model to answer in Roman letters.
    """

    def switch(code: str, locked: bool):
        lang = _lang(code)
        if hasattr(stt, "set_language_lock"):  # local Whisper: per-utterance detection off while known
            stt.set_language_lock(lang if locked else None)
            stt.set_language_hint(lang)
            return None
        if STT_ENGINE == "groq":
            from pipecat.services.groq.stt import GroqSTTService

            return GroqSTTService.Settings(language=Language(lang))
        return None

    return switch


# ---------------- backend ----------------
async def start_backend_call(caller: str | None, channel: str, dialed: str | None = None) -> str:
    async with httpx.AsyncClient(timeout=10, headers=SERVICE_HEADERS) as http:
        r = await http.post(f"{API_URL}/api/calls", json={
            **({"form_id": FORM_ID} if FORM_ID else {}), "caller": caller, "channel": channel,
            **({"dialed": dialed} if dialed else {}),
            **({"greeting_language": GREETING_LANGUAGE} if GREETING_LANGUAGE else {}),
        })
        r.raise_for_status()
        return r.json()["call_id"]


def hints_enabled() -> bool:
    """BOLO_STT_HINTS=0 turns off form vocabulary hints (they can push Hindi into Latin letters)."""
    return os.getenv("BOLO_STT_HINTS", "1") != "0"


async def fetch_hints(call_id: str) -> str | None:
    """Form vocabulary for Whisper (brand name, question labels, answer options)."""
    try:
        async with httpx.AsyncClient(timeout=5, headers=SERVICE_HEADERS) as http:
            form_id = (await http.get(f"{API_URL}/api/calls/{call_id}/brief")).json()["form_id"]
            if form_id.startswith("__"):
                return None
            return (await http.get(f"{API_URL}/api/forms/{form_id}/hints")).json()["text"]
    except (httpx.HTTPError, KeyError, ValueError):
        return None


async def end_backend_call(call_id: str) -> None:
    try:
        async with httpx.AsyncClient(timeout=5, headers=SERVICE_HEADERS) as http:
            await http.post(f"{API_URL}/api/calls/{call_id}/end")
    except httpx.HTTPError as exc:
        logger.warning(f"could not end call {call_id}: {exc}")


# ---------------- pipeline ----------------
def _audio_params(cls):
    return lambda: cls(audio_in_enabled=True, audio_out_enabled=True)


def _transport_params() -> dict:
    params = {"webrtc": _audio_params(TransportParams)}
    if importlib.util.find_spec("baresip"):  # SIP extra is only installed on the Linux phone box
        from pipecat.transports.sip.transport import SIPParams

        params["sip"] = _audio_params(SIPParams)
    return params


def caller_from_sip(data: dict) -> str | None:
    """10-digit caller number from a SIP dial-in event. Prefers the X-Bolo-Caller header Asterisk adds,
    then the From URI. Short extensions (softphone 6001) are not phone numbers and give None."""
    import re

    candidates = [(data.get("sipHeaders") or {}).get("X-Bolo-Caller"), data.get("sipFrom")]
    for c in candidates:
        if not c:
            continue
        m = re.search(r"sip:([^@>;]+)", c)
        digits = re.sub(r"\D", "", m.group(1) if m else c)
        if len(digits) >= 10:
            return digits[-10:]
    return None


def vad_stop_secs(channel: str) -> float:
    """Silence that ends the caller's turn. Phone callers pause mid-sentence, so calls wait longer."""
    raw = os.getenv("BOLO_VAD_STOP_SECS")
    if raw:
        return float(raw)
    return 0.5 if channel == "sip" else 0.2


def task_idle_kwargs(channel: str) -> dict:
    """The phone bot waits for calls indefinitely: an idle restart would leave the line dead for seconds."""
    return {"idle_timeout_secs": None} if channel == "sip" else {}


BOLO_SIP_HEADERS = ("X-Bolo-Caller", "X-Bolo-Dialed")


def _expose_bolo_headers() -> None:
    """The SIP stack drops custom headers unless asked for by name, and pipecat's runner never asks.
    Wrap SIPConnection so every connection keeps the caller's number and the number they dialled."""
    try:
        from pipecat.transports.sip.connection import SIPConnection
    except ImportError:  # SIP extra not installed (browser-only setups)
        return
    if hasattr(SIPConnection.__init__, "__wrapped__"):
        return

    def init(self, *args, **kwargs):
        kwargs.setdefault("expose_headers", BOLO_SIP_HEADERS)
        init.__wrapped__(self, *args, **kwargs)

    init.__wrapped__ = SIPConnection.__init__
    SIPConnection.__init__ = init


_expose_bolo_headers()


def dialed_from_sip(data: dict) -> str | None:
    """The number the caller dialled (Asterisk adds X-Bolo-Dialed): 9595 applicants, 4444 organisations, 95xx a form."""
    headers = {k.lower(): v for k, v in (data.get("sipHeaders") or {}).items()}
    value = (headers.get("x-bolo-dialed") or "").strip()
    return value if value.isdigit() and len(value) <= 6 else None


async def send_timing(call_id: str, timing: dict) -> None:
    """One turn's timing to the backend's metrics (best effort)."""
    try:
        async with httpx.AsyncClient(timeout=5, headers=SERVICE_HEADERS) as http:
            await http.post(f"{API_URL}/api/calls/{call_id}/timing", json=timing)
    except httpx.HTTPError as exc:
        logger.debug(f"timing not sent: {exc}")


async def run_bot(transport, channel: str, caller: str | None = None) -> None:
    stt, tts = make_stt(), make_tts()
    if hasattr(tts, "preload"):
        await tts.preload([l.strip() for l in os.getenv("BOLO_PRELOAD_LANGS", "hi,en").split(",") if l.strip()])
    context = LLMContext()
    aggregators = LLMContextAggregatorPair(
        context, user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=vad_stop_secs(channel)))))

    task: PipelineTask | None = None
    call = {"id": None, "caller": caller, "dialed": None}

    async def on_call_over(status: str) -> None:
        logger.info(f"call {call['id']} is {status}; hanging up after the goodbye")
        await task.queue_frame(EndFrame())

    # The backend call starts when the caller connects, so a SIP caller's number can be passed
    # in and an unfinished application resumed ("welcome back").
    brain = BackendBrain(API_URL, None, tts_settings_for=make_language_switcher(stt, tts),
                         on_call_over=on_call_over,
                         language_of_last_turn=lambda: getattr(stt, "last_language", None),
                         pace_settings_for=pace_settings_for,
                         stt_settings_for=make_stt_switcher(stt))

    def report_timing(t: dict) -> None:
        if call["id"] and os.getenv("BOLO_METRICS", "1") != "0":
            asyncio.get_running_loop().create_task(send_timing(call["id"], t))

    clock = TurnClock(report_timing)
    pipeline = Pipeline([
        transport.input(),
        stt,
        TimingTap(clock),  # end of speech, transcript
        aggregators.user(),
        TimingTap(clock),  # turn handed to the backend
        brain,
        TimingTap(clock),  # first words of the reply
        tts,
        TimingTap(clock),  # first audio of the reply
        transport.output(),
        aggregators.assistant(),
    ])
    task = PipelineTask(pipeline, params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
                        **task_idle_kwargs(channel))

    if channel == "sip":
        @transport.event_handler("on_dialin_connected")
        async def on_dialin_connected(transport, data):
            call["caller"] = caller_from_sip(data or {}) or call["caller"]
            call["dialed"] = dialed_from_sip(data or {})
            logger.debug(f"SIP header names: {sorted((data or {}).get('sipHeaders') or {})}")
            logger.info(f"SIP call from {call['caller'] or 'unknown number'} to {call['dialed'] or 'the default line'}")

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        call["id"] = await start_backend_call(call["caller"], channel, call["dialed"])
        brain.set_call_id(call["id"])
        if hasattr(stt, "set_hints") and hints_enabled():
            stt.set_hints(await fetch_hints(call["id"]))
        logger.info(f"call {call['id']} started on {channel}")
        await task.queue_frames([LLMRunFrame()])  # empty context -> brain asks backend to greet

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        await task.cancel()

    try:
        await PipelineRunner(handle_sigint=False).run(task)
    finally:
        if call["id"]:
            await end_backend_call(call["id"])
        logger.info(f"call {call['id']} closed")


async def bot(runner_args: RunnerArguments):
    transport = await create_transport(runner_args, _transport_params())
    channel = "sip" if "SIP" in type(transport).__name__ else "web"
    await run_bot(transport, channel)


if __name__ == "__main__":
    from pipecat.runner.run import main

    main()
