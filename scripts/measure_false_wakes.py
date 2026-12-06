"""How often HAYAT wakes when nobody called it, and how often it misses a real call (all local, no microphone).

    .\\.venv\\Scripts\\python.exe scripts/measure_false_wakes.py [--evidence]

Real calls ("Hayat", "Jarvis, what's the time?") are said by several of Kokoro's voices, clean, in fan noise and
quietly. Sounds that must not wake it are noise bursts, hum, key clicks, ordinary sentences that do not call it,
Hindi speech, three people talking at once and HAYAT-like replies. Every clip goes through the same hearing path as
the voice manager (the fast English model, then the multilingual one when it is unsure), and is judged twice: by the
old rule (the transcript starts with a name) and by the wake guard (app/voice/wake_guard.py).

The owner's log of 2026-11-14 is what this reproduces: HAYAT woke five times on recordings its recogniser scored
0.15-0.33 and labelled Norwegian or Korean, while his real calls scored 0.62-0.71.
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.measure_voice_clarity import load  # noqa: E402
from scripts.measure_voice_noise import noise  # noqa: E402

CALLS = ["Hayat.", "Jarvis.", "Hey Hayat.", "Hey Jarvis.", "Hayat, what's the time?", "Jarvis, open notepad.",
         "Okay Hayat, play some music.", "Hayat, remind me to call my sister at five."]
NOT_CALLS = ["I think it's going to rain later today.", "Can you pass me the remote, it's on the table.",
             "The meeting got moved to Friday at ten thirty.", "Yeah, that sounds good to me.",
             "We stayed at the Hyatt hotel last summer.", "He said hi at the door and then left.",
             "Pretty good, thanks. How about you?", "Turn left at the next traffic light."]
HINDI = ["भाई, कल का प्लान क्या है?", "मुझे कल सुबह सात बजे उठा देना।", "यार आज बहुत थक गया हूँ।", "चाय पीनी है क्या?"]
VOICES = ["am_adam", "am_michael", "bf_emma", "af_bella", "am_eric", "af_sarah"]


def _pad(samples, rate=16000, lead=0.4, tail=0.5):
    import numpy as np

    return np.concatenate([np.zeros(int(rate * lead), np.float32), samples, np.zeros(int(rate * tail), np.float32)])


def build_clips(work: Path):
    """[(kind, label, 16 kHz float32 samples)] where kind is "call" or "not"."""
    import numpy as np
    from scipy import signal

    from app.config import load_yaml
    from app.voice.tts import KokoroTTS

    settings = load_yaml("config/settings.yaml")["voice"]
    engine = KokoroTTS(settings["tts"])
    rng = np.random.default_rng(11)
    clips = []

    def say(text, voice, lang="en-us"):
        engine.voice_name, engine.lang = voice, lang
        samples, rate = load(engine.synthesize_to_file(text, work / "clip.wav"))
        return signal.resample_poly(samples, 16000, rate).astype(np.float32)

    def noisy(speech, snr_db):
        level = np.std(speech[np.abs(speech) > 1e-4]) / (10 ** (snr_db / 20))
        return np.clip(speech + level * noise(len(speech), 16000, rng).astype(np.float32), -1, 1)

    try:
        for index, text in enumerate(CALLS):
            for voice in VOICES[:4]:
                speech = _pad(say(text, voice))
                clips.append(("call", f"{voice}: {text} (clean)", speech))
                clips.append(("call", f"{voice}: {text} (fan noise 8 dB)", noisy(speech, 8)))
                if index % 2 == 0:
                    clips.append(("call", f"{voice}: {text} (quiet, far)", noisy(speech * 0.08, 14)))
        for text in NOT_CALLS:
            for voice in VOICES[2:6]:
                speech = _pad(say(text, voice))
                clips.append(("not", f"{voice}: {text}", speech))
                clips.append(("not", f"{voice}: {text} (quiet, noisy)", noisy(speech * 0.1, 6)))
        for text in HINDI:
            speech = _pad(say(text, "hf_alpha", "hi"))
            clips.append(("not", f"hindi: {text}", speech))
            clips.append(("not", f"hindi: {text} (quiet, noisy)", noisy(speech * 0.1, 6)))
        engine.lang = "en-us"
        trio = [say(text, voice) for text, voice in zip(NOT_CALLS[:3], VOICES[:3])]
        length = max(len(part) for part in trio)
        babble = sum(np.pad(part, (0, length - len(part))) for part in trio) / 2.2
        clips.append(("not", "three people talking at once", _pad(babble.astype(np.float32))))
        clips.append(("not", "three people talking at once (quiet)", _pad((babble * 0.12).astype(np.float32))))
    finally:
        engine.close()
    # Sounds with no voice in them at all.
    seconds = np.arange(16000 * 3) / 16000
    for level in (0.004, 0.012, 0.04):
        clips.append(("not", f"fan noise and hum at level {level}", (level * noise(48000, 16000, rng)).astype(np.float32)))
    clicks = np.zeros(48000, np.float32)
    for start in rng.integers(2000, 46000, 14):
        clicks[start:start + 180] += (0.25 * rng.standard_normal(180) * np.hanning(180)).astype(np.float32)
    clips.append(("not", "keyboard clicks", clicks))
    burst = (0.3 * rng.standard_normal(9000) * np.hanning(9000)).astype(np.float32)
    clips.append(("not", "a cough-like burst", _pad(burst)))
    tone = (0.12 * (np.sin(2 * np.pi * 440 * seconds) + np.sin(2 * np.pi * 554 * seconds)
                    + np.sin(2 * np.pi * 659 * seconds)) * (0.5 + 0.5 * np.sin(2 * np.pi * 2 * seconds))).astype(np.float32)
    clips.append(("not", "a musical chord", tone))
    clips.append(("not", "a door slam (low thump)", _pad((0.5 * np.sin(2 * np.pi * 60 * seconds[:6000])
                                                           * np.exp(-seconds[:6000] * 18)).astype(np.float32))))
    return clips


def main(argv: list[str]) -> int:
    from types import SimpleNamespace

    from app.config import load_yaml
    from app.voice.models import AudioData
    from app.voice.stt import FasterWhisperSTT
    from app.voice.wake_guard import WakeGuard, hear
    from app.voice.wakeword import WakeWordDetector

    settings = load_yaml("config/settings.yaml")["voice"]
    stt = settings["stt"]
    english = FasterWhisperSTT(stt)
    multilingual = FasterWhisperSTT({**stt, "model": "small", "language": "auto", "multi_decode": {"enabled": False}})
    wake_config = settings.get("wake_word", {})
    detector = WakeWordDetector(str(wake_config.get("phrase", "hey hayat")), list(wake_config.get("aliases", [])),
                                names=list(wake_config.get("names") or []) or None)
    guard = WakeGuard(settings, english=english)
    work = Path(tempfile.mkdtemp(prefix="hayat-wakes-"))
    clips = build_clips(work)
    rows = []
    totals = {"call": [0, 0, 0], "not": [0, 0, 0]}  # clips, woke by the old rule, woke by the guard
    for kind, label, samples in clips:
        audio = AudioData(samples.tolist(), 16000, 1)
        result = hear(audio, english, multilingual, sure=float(stt.get("english_confidence", 0.6)))
        named = detector.extract_command(result.text) is not None
        verdict = guard.judge(audio, result, detector) if named else SimpleNamespace(accept=False, reason="no name",
                                                                                     evidence={})
        totals[kind][0] += 1
        totals[kind][1] += named
        totals[kind][2] += bool(named and verdict.accept)
        rows.append({"kind": kind, "clip": label, "heard": result.text, "language": result.language,
                     "confidence": None if result.confidence is None else round(result.confidence, 3),
                     "old_rule_wakes": named, "guard_wakes": bool(named and verdict.accept), "reason": verdict.reason,
                     "evidence": verdict.evidence})
        wrong = (kind == "call") != bool(named and verdict.accept)
        if "--evidence" in argv or wrong or (kind == "not" and named):
            print(f"{'WRONG' if wrong else 'ok   '} [{kind}] {label}\n       heard {result.text!r} ({result.language}, "
                  f"conf {rows[-1]['confidence']}) old rule {'WAKES' if named else 'quiet'} -> guard "
                  f"{'WAKES' if named and verdict.accept else 'quiet'}: {verdict.reason} {verdict.evidence}"
                  .encode("ascii", "replace").decode("ascii"), flush=True)
    calls, quiet = totals["call"], totals["not"]
    print(f"\nreal calls: {calls[0]} clips | old rule answered {calls[1]} | guard answered {calls[2]} "
          f"(missed {calls[0] - calls[2]})")
    print(f"not calls:  {quiet[0]} clips | old rule woke {quiet[1]} times | guard woke {quiet[2]} times")
    out = ROOT / ".test-runs" / f"false-wakes-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps({"generated_at": datetime.now(UTC).isoformat(), "totals": totals, "rows": rows},
                              indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
