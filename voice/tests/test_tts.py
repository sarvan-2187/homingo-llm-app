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
