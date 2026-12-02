from tts import script_language


def test_script_language():
    assert script_language("आपका नाम क्या है?") == "hi"
    assert script_language("உங்கள் பெயர் என்ன?") == "ta"
    assert script_language("మీ పేరు ఏమిటి?") == "te"
    assert script_language("ನಿಮ್ಮ ಹೆಸರು ಏನು?") == "kn"
    assert script_language("What is your name?") == "en"
    assert script_language("आपका mobile number बताइए") == "hi"   # mixed: majority script wins
    assert script_language("12345") == "en"


def test_stt_language_correction():
    from stt import pick_language

    assert pick_language("hi", None) is None          # fine as detected
    assert pick_language("ur", None) == "hi"          # Hindi heard as Urdu
    assert pick_language("ur", "mr") == "mr"          # caller is known to speak Marathi
    assert pick_language("si", None) == "ta"
    assert pick_language(None, "hi") is None


def test_choose_language_never_picks_urdu():
    from stt import choose_language

    # Real-world shape: Hindi speech scored highest as Urdu
    probs = {"ur": 0.55, "hi": 0.35, "en": 0.05, "pa": 0.02}
    assert choose_language(probs, None) == "hi"
    # Hinglish leaning English, but caller is known to speak Hindi: keep Hindi
    assert choose_language({"en": 0.6, "hi": 0.35}, "hi") == "hi"
    # Caller clearly switched to Tamil: follow them even with a Hindi hint
    assert choose_language({"ta": 0.9, "hi": 0.05}, "hi") == "ta"
    assert choose_language({"fr": 1.0}, None) == "hi"


def test_voice_map_has_no_known_female():
    from bot import PIPER_VOICES
    from tts import ScriptAwarePiperTTS

    assert "lessac" not in str(PIPER_VOICES)
    assert ScriptAwarePiperTTS.parse_voice("kn_IN-google-medium#knm_02894") == ("kn_IN-google-medium", "knm_02894")
    assert ScriptAwarePiperTTS.parse_voice("hi_IN-pratham-medium") == ("hi_IN-pratham-medium", None)


def test_set_hints_passes_initial_prompt(monkeypatch):
    import sys
    import types

    import numpy as np

    from stt import BoloMLXWhisperSTT

    seen = {}
    fake = types.SimpleNamespace(transcribe=lambda audio, **kw: seen.update(kw) or {"segments": [], "language": "hi"})
    monkeypatch.setitem(sys.modules, "mlx_whisper", fake)
    stt = BoloMLXWhisperSTT(settings=BoloMLXWhisperSTT.Settings(model="m", language=None))
    stt.set_hints("SwiftDrop scooter motorcycle")
    stt._transcribe_sync(np.zeros(1600, dtype=np.float32), "hi")
    assert seen["initial_prompt"] == "SwiftDrop scooter motorcycle"


def test_hints_can_be_switched_off(monkeypatch):
    import bot

    monkeypatch.setenv("BOLO_STT_HINTS", "0")
    assert bot.hints_enabled() is False
    monkeypatch.setenv("BOLO_STT_HINTS", "1")
    assert bot.hints_enabled() is True


def test_azure_indian_male_voice_per_language():
    from bot import AZURE_VOICES, azure_switch_settings

    assert AZURE_VOICES["en"] == "en-IN-PrabhatNeural"  # Indian English, male
    assert AZURE_VOICES["hi"] == "hi-IN-MadhurNeural"
    assert AZURE_VOICES["ta"] == "ta-IN-ValluvarNeural"
    assert all("-IN-" in v for v in AZURE_VOICES.values())
    s = azure_switch_settings("hi-Latn")  # Hinglish callers get the Hindi voice
    assert s.voice == "hi-IN-MadhurNeural" and s.language == "hi-IN"
    assert azure_switch_settings("fr") is None
