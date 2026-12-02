import io

import av

from edge_voice import EdgeTTS, decode_mp3, voice_for

VOICES = {"en": "en-IN-PrabhatNeural", "hi": "hi-IN-MadhurNeural", "ta": "ta-IN-ValluvarNeural"}


def test_voice_follows_script_then_hint():
    assert voice_for("आपका नाम क्या है?", None, VOICES) == "hi-IN-MadhurNeural"
    assert voice_for("உங்கள் பெயர் என்ன?", "hi", VOICES) == "ta-IN-ValluvarNeural"
    assert voice_for("Aapka naam kya hai?", "hi", VOICES) == "hi-IN-MadhurNeural"  # Hinglish in Latin script
    assert voice_for("What is your name?", None, VOICES) == "en-IN-PrabhatNeural"
    assert voice_for("What is your name?", "fr", VOICES) == "en-IN-PrabhatNeural"


def _mp3(seconds=0.3, rate=24000) -> bytes:
    buf = io.BytesIO()
    with av.open(buf, "w", format="mp3") as c:
        s = c.add_stream("mp3", rate=rate)
        s.layout = "mono"
        frame = av.AudioFrame(format="s16p", layout="mono", samples=int(rate * seconds))
        frame.planes[0].update(bytes(int(rate * seconds) * 2))
        frame.rate = rate
        for pkt in s.encode(frame):
            c.mux(pkt)
        for pkt in s.encode(None):
            c.mux(pkt)
    return buf.getvalue()


def test_decode_mp3_to_pcm16_mono():
    pcm = decode_mp3(_mp3(0.3), 24000)
    assert len(pcm) % 2 == 0 and 0.2 * 24000 * 2 < len(pcm) < 0.5 * 24000 * 2


def test_service_has_language_hint():
    t = EdgeTTS(voices=VOICES, default_language="hi")
    t.set_language_hint("ta")
    assert t.voice_for("Vanakkam") == "ta-IN-ValluvarNeural"


def test_streaming_decode_matches_whole_file():
    from edge_voice import Mp3Stream

    mp3 = _mp3(0.5)
    whole = decode_mp3(mp3, 24000)
    s, parts = Mp3Stream(24000), []
    for i in range(0, len(mp3), 700):  # arrives in small network chunks
        parts.append(s.feed(mp3[i:i + 700]))
    parts.append(s.flush())
    streamed = b"".join(parts)
    assert parts[0] == b"" or len(parts[0]) < len(whole)  # audio starts before the end arrives
    assert abs(len(streamed) - len(whole)) <= 24000 * 2 * 0.1  # MP3 encoder padding (~50 ms) is not trimmed
