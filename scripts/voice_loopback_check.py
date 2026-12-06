"""Check the real microphone, noise handling, speech recognition and wake words end to end, with no one speaking.

    .\\.venv\\Scripts\\python.exe scripts/voice_loopback_check.py

HAYAT's own voice says each phrase through the speakers while HAYAT records it from the real microphone exactly as it
listens in wake mode (the same recorder, speech detector, noise reduction and Whisper settings), then checks whether
a wake word was heard and what the command was. It plays sound out loud; keep the volume audible. Close HAYAT first:
two listeners on one microphone would compete. A laptop speaker into its own microphone is a hard case (echo, room
reflections), so a pass here is a fair sign the chain works; a failure says which link to look at.
"""
from __future__ import annotations

import json
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PHRASES = [
    ("Jarvis, what time is it?", "what time is it"),
    ("Hey Hayat, open notepad.", "open notepad"),
    ("Hayat.", ""),
    ("I watched a film about Jarvis yesterday.", None),  # a name in passing must not wake it
]


def main() -> int:
    from app.config import load_yaml
    from app.voice.devices import DeviceManager
    from app.voice.mic_sharing import others_using_microphone
    from app.voice.microphone import MicrophoneRecorder
    from app.voice.stt import create_stt_provider
    from app.voice.tts import create_tts_provider
    from app.voice.vad import EnergyVoiceActivityDetector
    from app.voice.wakeword import WakeWordDetector

    config = load_yaml("config/settings.yaml")["voice"]
    devices = DeviceManager()
    busy = others_using_microphone()
    print(f"other apps using the microphone now: {busy or 'none'}")
    vad = EnergyVoiceActivityDetector(float(config.get("vad", {}).get("energy_threshold", 0.0035)))
    recorder = MicrophoneRecorder(config.get("microphone", {}), devices, vad)
    probe = recorder.probe(1.0)
    print(f"microphone: {probe}")
    stt = create_stt_provider(config.get("stt", {}))
    tts = create_tts_provider(config.get("tts", {}), devices)
    wake = WakeWordDetector(str(config.get("wake_word", {}).get("phrase", "hey hayat")),
                            list(config.get("wake_word", {}).get("aliases", [])),
                            names=config.get("wake_word", {}).get("names"))
    stt.warmup() if hasattr(stt, "warmup") else None
    results = []
    for spoken, expected in PHRASES:
        captured = {}

        def listen():
            captured["audio"] = recorder.record_until_silence(threading.Event(), 6.0, 1.2)

        listener = threading.Thread(target=listen)
        listener.start()
        time.sleep(0.6)
        tts.speak(spoken, wait=True)
        listener.join(timeout=20)
        audio = captured.get("audio")
        heard = stt.transcribe(audio).text if audio is not None and len(audio.samples) else ""
        command = wake.extract_command(heard)
        ok = (command is None) if expected is None else (command is not None and
                                                          set(expected.split()) <= set((command or "").split()))
        results.append({"spoken": spoken, "heard": heard, "wake_command": command, "passed": ok,
                        "seconds_of_audio": round(audio.duration_seconds, 2) if audio is not None else 0,
                        "capture": dict(recorder.last_capture)})
        print(f"{'PASS' if ok else 'FAIL'}  said {spoken!r:46} heard {heard!r:46} -> command {command!r}", flush=True)
        time.sleep(0.8)
    out = ROOT / ".test-runs" / f"voice-loopback-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"microphone": probe, "results": results}, indent=2, default=str), encoding="utf-8")
    passed = sum(item["passed"] for item in results)
    print(f"\n{passed}/{len(results)} passed; written to {out}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
