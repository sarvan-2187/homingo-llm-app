"""Bolo voice bot.

Audio in  -> Silero VAD + turn detection -> Whisper STT -> BackendBrain (Bolo API: Claude + form tools)
          -> TTS (Piper / Sarvam) -> audio out

Run:
  Browser test (Mac or Linux):   uv run bot.py                  then open http://localhost:7860
  Phone via Asterisk (Linux):    uv run bot.py -t sip -d        (env SIP_USER/SIP_PASS/SIP_DOMAIN)

Engines are picked from env (see .env.example):
  STT_ENGINE = whisper (faster-whisper, CUDA) | mlx (Apple Silicon) | sarvam (hosted fallback)
  TTS_ENGINE = piper (local) | sarvam (hosted, best for Indian languages)
"""

from __future__ import annotations

import importlib.util
import json
import os

import httpx
from dotenv import load_dotenv
from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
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

load_dotenv(override=True)

API_URL = os.getenv("BOLO_API_URL", "http://localhost:8000")
FORM_ID = os.getenv("BOLO_FORM_ID") or None  # None = whichever form is active on the dashboard
DEFAULT_LANG = os.getenv("BOLO_DEFAULT_LANG", "hi")          # language of the greeting
GREETING_LANGUAGE = os.getenv("BOLO_GREETING_LANGUAGE", "Hindi")

STT_ENGINE = os.getenv("STT_ENGINE", "whisper")
TTS_ENGINE = os.getenv("TTS_ENGINE", "piper")

# Piper voice per language. Check names at https://huggingface.co/rhasspy/piper-voices
PIPER_VOICES: dict[str, str] = {
    "en": "en_US-lessac-medium",
    "hi": "hi_IN-pratham-medium",
    "ta": "ta_IN-google-medium",
    "te": "te_IN-venkatesh-medium",
    "kn": "kn_IN-google-medium",
    "ml": "ml_IN-arjun-medium",
    "mr": "mr_IN-google-medium",
    "gu": "gu_IN-google-medium",
    "bn": "bn_BD-google-medium",
    "ur": "ur_PK-fasih-medium",
    **json.loads(os.getenv("PIPER_VOICES", "{}")),
}
SARVAM_LANGS = {"hi", "ta", "te", "kn", "ml", "bn", "gu", "mr", "pa", "od", "en"}


def _lang(code: str) -> str:
    return code.split("-")[0].lower()


# ---------------- STT ----------------
def make_stt():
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


def make_language_switcher(stt, tts):
    """Called by the brain when the backend learns the caller's language."""

    def switch(code: str):
        lang = _lang(code)
        if hasattr(stt, "set_language_hint"):
            stt.set_language_hint(lang)  # used when Whisper mis-detects (e.g. Hindi heard as Urdu)
        if TTS_ENGINE == "sarvam":
            from pipecat.services.sarvam.tts import SarvamTTSService

            return SarvamTTSService.Settings(language=Language(f"{lang}-IN")) if lang in SARVAM_LANGS else None
        tts.set_language_hint(lang)  # Piper picks voices by script; the hint only splits Hindi/Marathi
        return None

    return switch


# ---------------- backend ----------------
async def start_backend_call(caller: str | None, channel: str) -> str:
    async with httpx.AsyncClient(timeout=10) as http:
        r = await http.post(f"{API_URL}/api/calls", json={
            **({"form_id": FORM_ID} if FORM_ID else {}), "caller": caller, "channel": channel, "greeting_language": GREETING_LANGUAGE,
        })
        r.raise_for_status()
        return r.json()["call_id"]


async def end_backend_call(call_id: str) -> None:
    try:
        async with httpx.AsyncClient(timeout=5) as http:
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


async def run_bot(transport, channel: str, caller: str | None = None) -> None:
    call_id = await start_backend_call(caller, channel)
    logger.info(f"call {call_id} started on {channel}")

    stt, tts = make_stt(), make_tts()
    if hasattr(tts, "preload"):
        await tts.preload([l.strip() for l in os.getenv("BOLO_PRELOAD_LANGS", "hi,en").split(",") if l.strip()])
    context = LLMContext()
    aggregators = LLMContextAggregatorPair(
        context, user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()))

    task: PipelineTask | None = None

    async def on_call_over(status: str) -> None:
        logger.info(f"call {call_id} is {status}; hanging up after the goodbye")
        await task.queue_frame(EndFrame())

    brain = BackendBrain(API_URL, call_id, tts_settings_for=make_language_switcher(stt, tts), on_call_over=on_call_over)

    pipeline = Pipeline([
        transport.input(),
        stt,
        aggregators.user(),
        brain,
        tts,
        transport.output(),
        aggregators.assistant(),
    ])
    task = PipelineTask(pipeline, params=PipelineParams(enable_metrics=True, enable_usage_metrics=True))

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        await task.queue_frames([LLMRunFrame()])  # empty context -> brain asks backend to greet

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        await task.cancel()

    try:
        await PipelineRunner(handle_sigint=False).run(task)
    finally:
        await end_backend_call(call_id)
        logger.info(f"call {call_id} closed")


async def bot(runner_args: RunnerArguments):
    transport = await create_transport(runner_args, _transport_params())
    channel = "sip" if "SIP" in type(transport).__name__ else "web"
    await run_bot(transport, channel)


if __name__ == "__main__":
    from pipecat.runner.run import main

    main()
