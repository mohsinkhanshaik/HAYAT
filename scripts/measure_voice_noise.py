"""Measure how much the noise reduction helps speech recognition, with real speech and real models, all local.

    .\\.venv\\Scripts\\python.exe scripts/measure_voice_noise.py

Each command is spoken by HAYAT's own Piper voice, resampled to 16 kHz, mixed with fan-like pink noise plus a 50 Hz
hum at several signal-to-noise ratios, and transcribed by the configured Whisper model with noise reduction off and on.
The word error rate is printed per condition, and the run is written to .test-runs/voice-noise-<time>.json.
Synthetic speech is cleaner than a person in a room, so read the numbers as a comparison, not as real-world accuracy.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

COMMANDS = ["open notepad", "what's the weather in hyderabad today", "set a timer for ten minutes",
            "hayat play some music", "remind me to call my sister at five", "how many days until christmas",
            "turn the volume down", "search for cheap flights to dubai"]
SNRS = (10, 5, 0)


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def wer(reference: str, hypothesis: str) -> float:
    ref, hyp = words(reference), words(hypothesis)
    rows = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        previous, rows[0] = rows[0], i
        for j, h in enumerate(hyp, 1):
            previous, rows[j] = rows[j], min(rows[j] + 1, rows[j - 1] + 1, previous + (r != h))
    return rows[-1] / max(1, len(ref))


def noise(length: int, rate: int, rng) -> object:
    import numpy as np

    white = rng.standard_normal(length)
    spectrum = np.fft.rfft(white) / np.maximum(1.0, np.sqrt(np.arange(length // 2 + 1)))  # pink: 1/f power
    pink = np.fft.irfft(spectrum, n=length)
    hum = 0.3 * np.sin(2 * np.pi * 50 * np.arange(length) / rate)
    mixed = pink / (np.std(pink) + 1e-9) + hum
    return mixed / (np.std(mixed) + 1e-9)


def main() -> int:
    import numpy as np
    from scipy import signal

    from app.config import load_yaml
    from app.voice.models import AudioData
    from app.voice.stt import FasterWhisperSTT
    from app.voice.tts import PiperTTS
    from app.voice.rendering import collect_piper  # noqa: F401  (import check: Piper is installed)

    settings = load_yaml("config/settings.yaml")["voice"]
    piper = PiperTTS(settings.get("tts", {}))
    rng = np.random.default_rng(7)
    results = {"generated_at": datetime.now(UTC).isoformat(), "model": settings["stt"].get("model"), "rows": []}
    engines = {}
    for flag in (False, True):
        engine = FasterWhisperSTT({**settings["stt"], "noise_reduction": flag, "multi_decode": {"enabled": False}})
        engines[flag] = engine
    for command in COMMANDS:
        rendered = collect_piper_for(piper, command)
        clean, rate = rendered
        speech = signal.resample_poly(clean, 16000, rate).astype(np.float32)
        speech = np.concatenate([np.zeros(4000, np.float32), speech, np.zeros(4000, np.float32)])
        for snr in SNRS:
            level = np.std(speech[np.abs(speech) > 1e-4]) / (10 ** (snr / 20))
            noisy = np.clip(speech + level * noise(len(speech), 16000, rng).astype(np.float32), -1, 1)
            row = {"command": command, "snr_db": snr}
            for flag, engine in engines.items():
                heard = engine.transcribe(AudioData(noisy.tolist(), 16000, 1)).text
                row["with_reduction" if flag else "without"] = {"heard": heard, "wer": round(wer(command, heard), 3)}
            results["rows"].append(row)
            print(f"{snr:>3} dB  {command[:38]:40} off: {row['without']['wer']:.2f} {row['without']['heard'][:40]!r:44}"
                  f" on: {row['with_reduction']['wer']:.2f} {row['with_reduction']['heard'][:40]!r}", flush=True)
    summary = {}
    for snr in SNRS:
        rows = [row for row in results["rows"] if row["snr_db"] == snr]
        summary[snr] = {key: round(sum(row[key]["wer"] for row in rows) / len(rows), 3)
                        for key in ("without", "with_reduction")}
    results["mean_wer_by_snr"] = summary
    print("\nmean word error rate by signal-to-noise ratio:")
    for snr, values in summary.items():
        print(f"  {snr:>3} dB: without {values['without']:.3f}  with noise reduction {values['with_reduction']:.3f}")
    out = ROOT / ".test-runs" / f"voice-noise-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nwritten to {out}")
    return 0


def collect_piper_for(piper, text):
    from app.voice.rendering import collect_piper

    return collect_piper(piper._load(), text, 1.0, 0.16)


if __name__ == "__main__":
    raise SystemExit(main())
