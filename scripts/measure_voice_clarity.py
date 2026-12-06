"""How clearly HAYAT's voices say hard sentences, judged by its own speech recogniser (all local).

    .\\.venv\\Scripts\\python.exe scripts/measure_voice_clarity.py

Each sentence is said by Kokoro (through the full speech plan: pace, pauses, pronunciations) and by Piper, then
transcribed by the configured Whisper model. The word error rate against what was meant is printed per voice, with
the heard text for every miss, and the run is written to .test-runs/voice-clarity-<time>.json. A recogniser is a
stricter listener than a person for names and a looser one for rhythm, so read it as a comparison between voices.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import wave
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.measure_voice_noise import wer  # noqa: E402

#: (what is said, what a listener should hear). The second is how the words are written when heard.
SENTENCES = [
    ("Your meeting with Dr. Patel is at 9:30 a.m. on Jan. 5.", "your meeting with doctor patel is at 9 30 am on january 5"),
    ("The GPU has 8 GB, but the model needs 22.5 GB.", "the gpu has 8 gb but the model needs 22.5 gb"),
    ("Yeah, you've been at this for a while. Want to leave it here for today?",
     "yeah you've been at this for a while want to leave it here for today"),
    ("It costs $49.99, which is 15% off.", "it costs 49.99 which is 15 off"),
    ("Hey Mohsin, the weather in Hyderabad is 31 degrees and sunny.",
     "hey mohsin the weather in hyderabad is 31 degrees and sunny"),
    ("Hmm, I'm not sure. Let me check the API docs, e.g. the auth section.",
     "hmm i'm not sure let me check the api docs for example the auth section"),
    ("Okay! That's done. Anything else?", "okay that's done anything else"),
    ("Haha, fair enough. I'd pick Interstellar, honestly.", "haha fair enough i'd pick interstellar honestly"),
    ("The U.S. economy grew 2.5% vs. 1.9% expected.", "the us economy grew 2.5 versus 1.9 expected"),
    ("Your flight to Dubai leaves Thursday at 6:45 p.m. from gate B12.",
     "your flight to dubai leaves thursday at 6 45 pm from gate b12"),
]


def normal(text: str) -> str:
    text = text.lower().replace("%", "").replace("$", "").replace(":", " ").replace("dr.", "doctor")
    text = re.sub(r"\b(a|p)\.?\s?m\b\.?", r"\1m", text)
    text = re.sub(r"\bu\.?\s?s\.?(?=\s)", "us", text)
    text = text.replace("jan.", "january").replace("e.g.", "for example").replace(" vs.", " versus").replace(" vs ",
                                                                                                          " versus ")
    text = text.replace("gigabytes", "gb").replace("g.p.u.", "gpu").replace("a.p.i.", "api")
    text = re.sub(r"(\d),(\d{3})\b", r"\1\2", text)  # 1,200 -> 1200; "22, 5" stays a miss
    text = re.sub(r"\b(\d{1,2})[.:](\d\d)\s?(am|pm)\b", r"\1 \2 \3", text)  # 9.30am / 9:30 am -> 9 30 am
    text = re.sub(r"(\d)(gb|am|pm)\b", r"\1 \2", text)
    text = re.sub(r"\bpercent\b", "", text)
    text = re.sub(r"(?<!\d)\.(?!\d)", " ", text)
    return " ".join(text.split())


def load(path: Path):
    import numpy as np

    with wave.open(str(path), "rb") as source:
        rate = source.getframerate()
        samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(np.float32) / 32768
    return samples, rate


def main() -> int:
    import numpy as np
    from scipy import signal

    from app.config import load_yaml
    from app.voice.models import AudioData
    from app.voice.stt import FasterWhisperSTT
    from app.voice.tts import IsolatedPiperTTS, KokoroTTS

    settings = load_yaml("config/settings.yaml")["voice"]
    listener = FasterWhisperSTT({**settings["stt"], "multi_decode": {"enabled": False}})
    voices = {"kokoro": KokoroTTS(settings["tts"]), "piper": IsolatedPiperTTS(settings["tts"])}
    results = {"generated_at": datetime.now(UTC).isoformat(), "listener": settings["stt"].get("model"), "rows": []}
    totals = {name: [] for name in voices}
    work = Path(tempfile.mkdtemp(prefix="hayat-clarity-"))
    try:
        for said, meant in SENTENCES:
            row = {"said": said}
            for name, voice in voices.items():
                path = voice.synthesize_to_file(said, work / f"{name}.wav")
                samples, rate = load(path)
                speech = signal.resample_poly(samples, 16000, rate).astype(np.float32)
                speech = np.concatenate([np.zeros(4000, np.float32), speech, np.zeros(4000, np.float32)])
                heard = listener.transcribe(AudioData(speech.tolist(), 16000, 1)).text
                error = wer(normal(meant), normal(heard))
                totals[name].append(error)
                row[name] = {"heard": heard, "wer": round(error, 3)}
                mark = "ok " if error == 0 else f"{error:.0%}"
                print(f"{name:6} {mark:>4}  {said}\n{'':12}heard: {heard}", flush=True)
            results["rows"].append(row)
    finally:
        for voice in voices.values():
            voice.close()
    for name, errors in totals.items():
        results[name] = round(sum(errors) / len(errors), 4)
        print(f"{name}: word error rate {results[name]:.1%}, {sum(e == 0 for e in errors)}/{len(errors)} exact")
    out = ROOT / ".test-runs" / f"voice-clarity-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
