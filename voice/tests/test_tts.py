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
