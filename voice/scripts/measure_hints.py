"""Does giving Whisper the form's vocabulary help? Measures option-word accuracy with and without hints.

Clips: Piper (Hindi male voice) speaking Hinglish sentences that contain form options, plus any
team-recorded WAVs in evals/clips/<expected_word>__anything.wav (16 kHz mono).
Writes evals/stt_hints.md. Usage: uv run --extra mac python scripts/measure_hints.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
ROOT = Path(__file__).resolve().parents[2]

SENTENCES = [  # (sentence spoken, word that must appear in the transcript)
    ("mere paas electric scooter hai", "electric scooter"),
    ("main SwiftDrop mein kaam karna chahta hoon", "swiftdrop"),
    ("mujhe Tally accounting course chahiye", "tally"),
    ("mujhe do BHK chahiye, 2BHK", "2bhk"),
    ("mera vehicle motorcycle hai", "motorcycle"),
    ("main weekday evening batch mein aaunga", "evening"),
    ("mera driving licence applied hai", "applied"),
    ("main NestEasy se ghar dhoondh raha hoon", "nesteasy"),
    ("mujhe beautician course karna hai", "beautician"),
    ("meri shift night honi chahiye", "night"),
]
HINTS = ("SwiftDrop, NestEasy, SkillUp Academy, bicycle, scooter, motorcycle, electric scooter, no vehicle, "
         "yes, no, applied, morning, afternoon, evening, night, flexible, 1RK, 1BHK, 2BHK, 3BHK, "
         "spoken English, computer basics, Tally accounting, electrician, tailoring, beautician, weekday evening")


def synth(text: str) -> np.ndarray:
    from piper import PiperVoice

    from pipecat.services.piper.tts import PIPER_CACHE_DIR

    v = PiperVoice.load(PIPER_CACHE_DIR / "hi_IN-pratham-medium.onnx")
    a = np.frombuffer(b"".join(c.audio_int16_bytes for c in v.synthesize(text)), np.int16).astype(np.float32) / 32768
    sr = v.config.sample_rate
    return np.interp(np.linspace(0, len(a) - 1, int(len(a) * 16000 / sr)), np.arange(len(a)), a).astype(np.float32)


def clips():
    for text, word in SENTENCES:
        yield "piper", text, word, synth(text)
    for wav in sorted((ROOT / "evals" / "clips").glob("*.wav")):
        import wave

        with wave.open(str(wav)) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        yield "recorded", wav.name, wav.name.split("__")[0].replace("_", " "), x


def main() -> None:
    import mlx_whisper

    model = "mlx-community/whisper-large-v3-turbo-q4"
    rows, hits = [], {"none": 0, "hints": 0}
    data = list(clips())
    for src, text, word, x in data:
        out = {}
        for mode, prompt in (("none", None), ("hints", HINTS)):
            t = time.time()
            r = mlx_whisper.transcribe(x, path_or_hf_repo=model, language="hi", initial_prompt=prompt,
                                       condition_on_previous_text=False)
            heard = r["text"].strip()
            ok = word.replace(" ", "") in heard.lower().replace(" ", "")
            hits[mode] += ok
            out[mode] = (heard, ok, time.time() - t)
        rows.append((src, text, word, out))
        print(f"{word:18s} none={'Y' if out['none'][1] else 'n'} hints={'Y' if out['hints'][1] else 'n'}", flush=True)
    n = len(rows)
    lines = ["# STT vocabulary hints: before and after", "",
             f"Model `{model}`, language forced to Hindi, {n} clips "
             f"({sum(r[0] == 'piper' for r in rows)} synthetic Piper Hindi-male, "
             f"{sum(r[0] == 'recorded' for r in rows)} team recordings).", "",
             f"**Option word recognised: {hits['none']}/{n} without hints, {hits['hints']}/{n} with hints.**", "",
             "Synthetic speech is cleaner than real calls, so treat this as a direction, not a field result.", "",
             "| source | expected | without hints | with hints |", "|---|---|---|---|"]
    for src, text, word, out in rows:
        cell = lambda m: f"{'yes' if out[m][1] else 'no'}: {out[m][0][:60]}"  # noqa: E731
        lines.append(f"| {src} | {word} | {cell('none')} | {cell('hints')} |")
    (ROOT / "evals" / "stt_hints.md").write_text("\n".join(lines) + "\n")
    print(f"without hints {hits['none']}/{n}, with hints {hits['hints']}/{n} -> evals/stt_hints.md")


if __name__ == "__main__":
    main()
