"""Which speech recognition model hears the owner best and fast enough, measured on this computer (all local).

    .\\.venv\\Scripts\\python.exe scripts/measure_hearing.py [model ...]

Hard spoken commands (numbers, prices, times, names, a correction, the wake names) are said by HAYAT's Kokoro voice,
clean and with fan noise plus hum at 5 dB, and transcribed by each model with HAYAT's own settings. Word error rate
and seconds per command are printed and written to .test-runs/hearing-<time>.json. Synthetic speech is cleaner than a
person in a room: read the numbers as a comparison between models.
"""
from __future__ import annotations

import json
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.measure_voice_clarity import load, normal  # noqa: E402
from scripts.measure_voice_noise import noise, wer  # noqa: E402

COMMANDS = [
    ("Jarvis, what's fifteen percent of eighty?", "jarvis what's 15 of 80"),
    ("Hey Hayat, remind me to call my sister at five thirty.", "hey hayat remind me to call my sister at 5 30"),
    ("Hayat, how much is forty nine dollars ninety nine plus tax?", "hayat how much is 49.99 plus tax"),
    ("What's the weather in Hyderabad tomorrow morning?", "what's the weather in hyderabad tomorrow morning"),
    ("Jarvis, open notepad and type hello Mohsin.", "jarvis open notepad and type hello mohsin"),
    ("What's the capital of Australia, no wait, New Zealand?", "what's the capital of australia no wait new zealand"),
    ("Hayat, I'm so tired of working on this project.", "hayat i'm so tired of working on this project"),
    ("Set a timer for eighteen minutes.", "set a timer for 18 minutes"),
    ("Jarvis, send eighty rupees to Amir.", "jarvis send 80 rupees to amir"),
    ("How many days until the twenty fifth of December?", "how many days until the 25th of december"),
]
#: Hindi and Hinglish as he says them, spoken by Kokoro's Hindi voice; heard right when the meaning words come back.
HINDI = [
    ("हयात, आज हैदराबाद में मौसम कैसा है?", ("मौसम", "हैदराबाद")),
    ("भाई, कल का प्लान क्या है?", ("कल", "प्लान")),
    ("जार्विस, पाँच बजे मुझे याद दिलाना।", ("पाँच", "याद")),
]
#: "small/auto" is what HAYAT hears with when the multilingual model is installed (app/voice/manager.py).
DEFAULT_MODELS = ["base.en", "base.en/no-hints", "small/auto", "small.en", "large-v3-turbo"]


def _normal(text: str) -> str:
    text = normal(text).replace("fifteen", "15").replace("eighty", "80").replace("eighteen", "18")
    for word, number in (("five thirty", "5 30"), ("twenty fifth", "25th"), ("forty nine", "49")):
        text = text.replace(word, number)
    return text.replace("5:30", "5 30").replace("$", "")


def main(argv: list[str]) -> int:
    import numpy as np
    from scipy import signal

    from app.config import load_yaml
    from app.voice.models import AudioData
    from app.voice.stt import FasterWhisperSTT
    from app.voice.tts import KokoroTTS

    settings = load_yaml("config/settings.yaml")["voice"]
    voice = KokoroTTS(settings["tts"])
    work = Path(tempfile.mkdtemp(prefix="hayat-hearing-"))
    clips = []
    rng = np.random.default_rng(5)
    try:
        for index, (said, meant) in enumerate(COMMANDS):
            samples, rate = load(voice.synthesize_to_file(said, work / f"{index}.wav"))
            speech = signal.resample_poly(samples, 16000, rate).astype(np.float32)
            speech = np.concatenate([np.zeros(4000, np.float32), speech, np.zeros(4000, np.float32)])
            level = np.std(speech[np.abs(speech) > 1e-4]) / (10 ** (5 / 20))
            noisy = np.clip(speech + level * noise(len(speech), 16000, rng).astype(np.float32), -1, 1)
            clips.append((said, meant, speech, noisy))
        voice.voice_name, voice.lang = "hf_alpha", "hi"
        hindi_clips = []
        for index, (said, words) in enumerate(HINDI):
            samples, rate = load(voice.synthesize_to_file(said, work / f"hi{index}.wav"))
            speech = signal.resample_poly(samples, 16000, rate).astype(np.float32)
            hindi_clips.append((np.concatenate([np.zeros(4000, np.float32), speech, np.zeros(4000, np.float32)]),
                                words))
    finally:
        voice.close()
    results = {"generated_at": datetime.now(UTC).isoformat(), "models": {}}
    for name in argv or DEFAULT_MODELS:
        model, _, variant = name.partition("/")
        config = {**settings["stt"], "model": model, "multi_decode": {"enabled": False},
                  "detect_other_languages": False}
        if variant == "no-hints":
            config["hotwords"] = ""
        if variant == "auto":
            config["language"] = "auto"
        listener = FasterWhisperSTT(config)
        listener.transcribe(AudioData(clips[0][2].tolist(), 16000, 1))  # load and warm up, not timed
        errors, seconds, misses = {"clean": [], "noisy": []}, [], []
        for said, meant, clean, noisy in clips:
            for condition, audio in (("clean", clean), ("noisy", noisy)):
                started = time.perf_counter()
                heard = listener.transcribe(AudioData(audio.tolist(), 16000, 1)).text
                seconds.append(time.perf_counter() - started)
                error = wer(_normal(meant), _normal(heard))
                errors[condition].append(error)
                if error:
                    misses.append(f"{condition}: {said} -> {heard}")
        hindi_heard = []
        for clip, words in hindi_clips:
            heard = listener.transcribe(AudioData(clip.tolist(), 16000, 1)).text
            hindi_heard.append({"heard": heard, "right": all(word in heard for word in words)})
        row = {condition: round(sum(values) / len(values), 4) for condition, values in errors.items()}
        row["hindi_right"] = f"{sum(item['right'] for item in hindi_heard)}/{len(hindi_heard)}"
        row["hindi"] = hindi_heard
        row["seconds_median"] = round(sorted(seconds)[len(seconds) // 2], 2)
        row["misses"] = misses
        results["models"][name] = row
        print(f"{name:20} clean WER {row['clean']:.1%}  noisy WER {row['noisy']:.1%}  "
              f"median {row['seconds_median']:.2f}s per command  Hindi {row['hindi_right']}", flush=True)
        for item in hindi_heard:
            print(f"{'':22}hindi: {item['heard']}", flush=True)
        for miss in misses:
            print(f"{'':22}{miss}", flush=True)
    out = ROOT / ".test-runs" / f"hearing-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
