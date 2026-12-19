from __future__ import annotations

import logging
import os
import re
import subprocess
import tempfile
import threading
import wave
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from app.voice.devices import DeviceManager
from app.voice.levels import PlaybackEnvelope
from app.logging import log_swallowed
from app.voice.rendering import bounded, collect_piper, spoken_text
from app import concurrency

_log = logging.getLogger(__name__)


class TextToSpeechProvider(ABC):
    name = "base"

    @abstractmethod
    def speak(self, text: str, wait: bool = False) -> None:
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        raise NotImplementedError

    @property
    @abstractmethod
    def is_speaking(self) -> bool:
        raise NotImplementedError

    @property
    def envelope(self) -> PlaybackEnvelope:
        """Loudness of the reply now playing, for the voice visual."""
        envelope = self.__dict__.get("_envelope")
        if envelope is None:
            envelope = self.__dict__["_envelope"] = PlaybackEnvelope()
        return envelope


class WindowsSapiTTS(TextToSpeechProvider):
    name = "windows_sapi"

    def __init__(self, config: dict, devices: DeviceManager | None = None) -> None:
        if os.name != "nt":
            raise RuntimeError("Windows SAPI speech is available only on Windows; use Piper.")
        self.voice = str(config.get("voice", "auto"))
        self.speed = float(config.get("speed", 1.0))
        self.volume = float(config.get("volume", 1.0))
        self.devices = devices or DeviceManager()
        self.output_device = self.devices.resolve(config.get("output_device", "auto"), "output")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()

    @property
    def is_speaking(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def speak(self, text: str, wait: bool = False) -> None:
        text = " ".join(str(text).split()).strip()
        if not text:
            return
        self.stop()
        self._stop.clear()
        self._thread = concurrency.thread(target=self._worker, args=(text,), name="ai-tts", daemon=True, context=concurrency.FRESH)
        self._thread.start()
        if wait:
            self._thread.join()

    def stop(self) -> None:
        self._stop.set()
        try:
            import sounddevice as sd
            sd.stop()
        except Exception:
            log_swallowed(_log, "stopping audio playback")
        with self._lock:
            process = self._process
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
        thread = self._thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.5)

    def _worker(self, text: str) -> None:
        handle, name = tempfile.mkstemp(prefix="ai-tts-", suffix=".wav")
        os.close(handle)
        path = Path(name)
        try:
            self._synthesize(text, path)
            # mkstemp leaves an empty file, so "nothing synthesized" is size 0.
            if self._stop.is_set() or not path.exists() or path.stat().st_size == 0:
                return
            self._play(path)
        finally:
            path.unlink(missing_ok=True)

    def _synthesize(self, text: str, path: Path) -> None:
        rate = min(10, max(-10, round((self.speed - 1.0) * 5)))
        volume = min(100, max(0, round(self.volume * 100)))
        script = r"""
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($env:AI_TTS_VOICE -ne 'auto') { $synth.SelectVoice($env:AI_TTS_VOICE) }
$synth.Rate = [int]$env:AI_TTS_RATE
$synth.Volume = [int]$env:AI_TTS_VOLUME
$synth.SetOutputToWaveFile($env:AI_TTS_OUTPUT)
$synth.Speak($env:AI_TTS_TEXT)
$synth.Dispose()
"""
        environment = os.environ.copy()
        environment.update({"AI_TTS_VOICE": self.voice, "AI_TTS_RATE": str(rate), "AI_TTS_VOLUME": str(volume), "AI_TTS_OUTPUT": str(path), "AI_TTS_TEXT": text})
        with self._lock:
            self._process = subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=environment)
            process = self._process
        try:
            _, stderr = process.communicate(timeout=30)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.wait()
            raise TimeoutError("Windows speech synthesis timed out.") from exc
        finally:
            with self._lock:
                self._process = None
        if process.returncode and not self._stop.is_set():
            raise RuntimeError(stderr.strip() or "Windows speech synthesis failed.")

    def _play(self, path: Path) -> None:
        import numpy as np
        import sounddevice as sd
        with wave.open(str(path), "rb") as source:
            sample_rate = source.getframerate()
            channels = source.getnchannels()
            width = source.getsampwidth()
            frames = source.readframes(source.getnframes())
        if width != 2:
            raise RuntimeError(f"Unsupported synthesized sample width: {width}")
        samples = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
        if channels > 1:
            samples = samples.reshape(-1, channels)
        self.envelope.start(samples, sample_rate)
        try:
            sd.play(samples, sample_rate, device=self.output_device, blocking=True)
        finally:
            self.envelope.stop()

    @staticmethod
    def list_voices() -> list[str]:
        script = "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name }; $s.Dispose()"
        completed = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=10)
        return [line.strip() for line in completed.stdout.splitlines() if line.strip()]


#: Open-weight voices live here. One directory, so a voice is a file the owner
#: can inspect, copy, or delete rather than something hidden in a system store.
VOICE_ROOT = Path(__file__).resolve().parents[2] / "data" / "voices"

DEFAULT_PIPER_VOICE = "en_US-lessac-medium"


class PiperTTS(TextToSpeechProvider):
    """Speech this project owns: an ONNX voice model, run in-process.

    Windows SAPI works and never sent audio anywhere, but it is Microsoft's
    speech stack reached by spawning PowerShell for every utterance -- which
    ties the assistant's voice to the operating system, costs a process per
    sentence, and offers whatever voices happen to be installed. Piper is MIT,
    the voices are open weights sitting in data/voices, and synthesis happens
    inside this process through onnxruntime.

    Measured on this machine: 6.75s of speech generated in 1.62s, 4.2x faster
    than real time, from a 63MB voice.
    """

    name = "piper"

    def __init__(self, config: dict, devices: DeviceManager | None = None) -> None:
        self.voice_name = str(config.get("voice", DEFAULT_PIPER_VOICE))
        if self.voice_name in {"auto", ""}:
            self.voice_name = DEFAULT_PIPER_VOICE
        self.speed = float(config.get("speed", 1.0))
        self.volume = float(config.get("volume", 1.0))
        self.voice_root = Path(config.get("voice_root", VOICE_ROOT))
        self.sentence_pause = bounded(config.get("sentence_pause", 0.16), 0, 0.5, 0.16)
        self.devices = devices or DeviceManager()
        self.output_device = self.devices.resolve(config.get("output_device", "auto"), "output")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._voice = None
        self._load_lock = threading.Lock()

    # ------------------------------------------------------------- the voice

    def use_voice(self, name: str) -> None:
        """Speak with another downloaded voice from now on (the model loads on the next sentence)."""
        name = str(name or "").strip()
        if not name or not (self.voice_root / f"{name}.onnx").is_file():
            raise ValueError(f"The voice {name or '(none)'} is not downloaded.")
        with self._load_lock:
            self.voice_name, self._voice = name, None

    @property
    def model_path(self) -> Path:
        return self.voice_root / f"{self.voice_name}.onnx"

    @property
    def installed(self) -> bool:
        return self.model_path.is_file()

    def ensure_voice(self, *, download: bool = True) -> tuple[bool, str]:
        """Make sure the voice model exists locally.

        The download is the one moment this touches the network, and it fetches
        open weights rather than sending anything: no text, no audio, no
        identifier. After it, synthesis is offline forever.
        """
        if self.installed:
            return True, f"{self.voice_name} is present"
        if not download:
            return False, f"{self.voice_name} is not downloaded"
        try:
            from piper.download_voices import download_voice

            self.voice_root.mkdir(parents=True, exist_ok=True)
            download_voice(self.voice_name, self.voice_root)
        except Exception as exc:
            return False, f"could not download the voice {self.voice_name}: {exc}"
        return self.installed, (
            f"downloaded {self.voice_name}" if self.installed else "the download did not produce a model"
        )

    def _load(self):
        """Load once and keep it. Reloading a 63MB model per sentence is waste."""
        with self._load_lock:
            if self._voice is None:
                from piper import PiperVoice

                self._voice = PiperVoice.load(str(self.model_path))
            return self._voice

    # ---------------------------------------------------------------- speech

    @property
    def is_speaking(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def speak(self, text: str, wait: bool = False) -> None:
        # Emoji are fine to read and useless to hear: a synthesiser either
        # says nothing for them or reads out their unicode name. The displayed
        # reply keeps them; only the spoken rendering drops them.
        text = spoken_text(text)
        if not text:
            return
        self.stop()
        self._stop.clear()
        self._thread = concurrency.thread(target=self._worker, args=(text,), name="ai-tts-piper", daemon=True, context=concurrency.FRESH)
        self._thread.start()
        if wait:
            self._thread.join()

    def stop(self) -> None:
        self._stop.set()
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            log_swallowed(_log, "stopping audio playback")
        thread, self._thread = self._thread, None
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)

    def _worker(self, text: str) -> None:
        try:
            self.synthesize_to_array(text)
        except Exception:
            # A voice failure must never take down the turn that was speaking.
            log_swallowed(_log, "speaking a reply", level=logging.WARNING)

    def synthesize_to_array(self, text: str):
        """Synthesise and play, returning the samples for tests to inspect."""
        import numpy as np

        rendered = collect_piper(self._load(), text, self.speed, getattr(self, "sentence_pause", 0.16), self._stop)
        if rendered is None:
            return None
        samples, rate = rendered
        samples = np.clip(samples * bounded(self.volume, 0, 2, 1), -1.0, 1.0)
        if not self._stop.is_set():
            self._play(samples, rate)
        return samples

    def synthesize_to_file(self, text: str, path: Path) -> Path:
        """Write a wav without playing it. Used by benchmarks and tests."""
        import numpy as np
        rendered = collect_piper(self._load(), text, self.speed, self.sentence_pause)
        if rendered is None:
            raise ValueError("No speech audio was generated.")
        samples, rate = rendered
        samples = np.clip(samples * bounded(self.volume, 0, 2, 1), -1, 1)
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as target:
            target.setnchannels(1); target.setsampwidth(2); target.setframerate(rate)
            target.writeframes((samples * 32767).astype("<i2").tobytes())
        return path

    def _play(self, samples, sample_rate: int) -> None:
        import sounddevice as sd

        self.envelope.start(samples, sample_rate)
        try:
            sd.play(samples, sample_rate, device=self.output_device, blocking=True)
        finally:
            self.envelope.stop()

    def list_voices(self) -> list[str]:
        """Voices actually present on this disk."""
        if not self.voice_root.is_dir():
            return []
        return sorted(path.stem for path in self.voice_root.glob("*.onnx"))

    def status(self) -> dict[str, Any]:
        return {
            "provider": self.name, "voice": self.voice_name,
            "installed": self.installed, "model": str(self.model_path),
            "voices_available": self.list_voices(), "speaking": self.is_speaking,
            "local_only": True, "system_speech": False,
            "sentence_pause": self.sentence_pause, "voice_cloning": False,
        }


class StreamingSpeech:
    """Say a reply from a speech plan (app/voice/expression.py), one sentence at a time.

    Each sentence gets its own pace and the gap after it, a soft breath before a long one, and the owner's taught
    pronunciations. The next sentence is made while this one plays, so speech starts after the first sentence
    instead of after the whole reply, and "stop" takes effect within a twentieth of a second.
    """

    #: The speaking style the owner chose (warm, calm, energetic) and his pronunciations; set by the voice manager.
    style: str | None = None
    lexicon: dict | None = None
    BLOCK_SECONDS = 0.05
    #: Silence written first, while the output device wakes up.
    WAKE_SECONDS = 0.15

    def _render(self, text: str, speed: float):
        """(float32 mono samples, sample rate) for one sentence, or None when cancelled."""
        raise NotImplementedError

    def _open_stream(self, rate: int):
        import sounddevice as sd

        stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", device=self.output_device)
        stream.start()
        return stream

    def speak_planned(self, text: str):
        """Play the plan; returns all samples played (for tests and measurements), or None if nothing was said."""
        import queue

        import numpy as np

        from app.voice import expression
        from app.avatar_speech import ANIMATION

        animate = not getattr(self, "_avatar_silent", False)

        segments = expression.plan_speech(text, style_key=self.style, feeling=expression.RECENT.current(),
                                          lexicon=self.lexicon, base_speed=bounded(self.speed, 0.5, 2.0, 1.0))
        if not segments:
            return None
        ready: queue.Queue = queue.Queue(maxsize=3)

        def produce() -> None:
            try:
                for segment in segments:
                    if self._stop.is_set():
                        break
                    rendered = self._render(segment.text, segment.speed)
                    if rendered is not None:
                        animation = ANIMATION.prepare(*rendered, segment.text) if animate else None
                        ready.put((segment, *rendered, animation))
            except Exception as exc:
                ready.put(exc)
            finally:
                ready.put(None)

        concurrency.thread(target=produce, name="ai-tts-render", daemon=True, context=concurrency.FRESH).start()
        stream, played, rate = None, [], None
        volume = bounded(getattr(self, "volume", 1.0), 0, 2, 1)
        try:
            while not self._stop.is_set():
                try:
                    item = ready.get(timeout=0.1)
                except queue.Empty:
                    continue
                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item
                segment, samples, current, animation = item
                if rate is not None and current != rate:
                    raise ValueError("Speech output changed sample rate mid-reply.")
                rate = current
                parts = []
                if segment.sigh_before:
                    parts += [expression.breath_sound(rate, exhale=True, seed=len(played)),
                              np.zeros(int(rate * 0.12), dtype=np.float32)]
                elif segment.breath_before:
                    parts += [expression.breath_sound(rate, seed=len(played)),
                              np.zeros(int(rate * 0.06), dtype=np.float32)]
                lead_seconds = sum(len(part) for part in parts) / rate
                parts += [np.clip(np.asarray(samples, dtype=np.float32) * volume, -1, 1),
                          np.zeros(int(rate * segment.pause_after), dtype=np.float32)]
                audio = np.concatenate(parts)
                if stream is None:
                    stream = self._open_stream(rate)
                    # A sound device that was asleep drops what it gets first: "Jarvis, how's it going?" played as
                    # the first reply was heard back as "It's hers." (live audio test, 2026-11-12).
                    stream.write(np.zeros((int(rate * self.WAKE_SECONDS), 1), dtype=np.float32))
                self.envelope.start(audio, rate)
                if animate:
                    ANIMATION.start(animation, offset=lead_seconds + float(getattr(stream, "latency", 0.0)))
                block = max(1, int(rate * self.BLOCK_SECONDS))
                for start in range(0, len(audio), block):
                    if self._stop.is_set():
                        break
                    stream.write(audio[start:start + block].reshape(-1, 1))
                played.append(audio)
        finally:
            self.envelope.stop()
            if animate:
                ANIMATION.stop()
            if stream is not None:
                try:
                    stream.stop(); stream.close()
                except Exception:
                    log_swallowed(_log, "closing the speech stream")
        if played and rate:
            # What was actually said, so HAYAT can recognise its own voice when the microphone hears it.
            self.last_played = (np.concatenate(played), rate)
        return np.concatenate(played) if played else None


class IsolatedPiperTTS(StreamingSpeech, PiperTTS):
    """Native synthesis stays in a restartable process; playback remains local."""

    def __init__(self, config, devices=None):
        super().__init__(config, devices)
        from app.voice.isolated import SpeechWorker, piper_worker
        self._synth = SpeechWorker({**config, "model_path": str(self.model_path)}, worker=piper_worker)

    def use_voice(self, name: str) -> None:
        # The worker process loaded the old voice's model: "use the male voice" changed the name and kept the
        # sound until it was told the new model and restarted.
        super().use_voice(name)
        self._synth.config["model_path"] = str(self.model_path)
        with self._synth._lane:
            self._synth._dispose()

    def close(self):
        self.stop()
        self._synth.close()

    def _worker(self, text: str) -> None:
        try:
            self.speak_planned(text)
        except Exception:
            log_swallowed(_log, "speaking a reply", level=logging.WARNING)

    def _render(self, text: str, speed: float):
        import numpy as np

        self._synth.reopen()
        result = self._synth._request("synthesize", (text, bounded(speed, 0.5, 2.0, 1.0)), self._stop)
        if not result or not result["samples"]:
            return None
        return np.frombuffer(result["samples"], dtype="<f4"), result["sample_rate"]

    def _synthesize(self, text):
        text = spoken_text(text)
        if len(text) > 8000:
            raise ValueError("Speech synthesis supports at most 8,000 characters per utterance")
        self._synth.reopen()
        speed = bounded(self.speed, 0.5, 2.0, 1.0)
        return self._synth._request("synthesize", (text, speed) if speed != 1.0 else text, self._stop)

    def synthesize_to_array(self, text):
        import numpy as np
        result = self._synthesize(text)
        if not result or not result["samples"]:
            return None
        samples = np.frombuffer(result["samples"], dtype="<f4")
        samples = np.clip(samples * bounded(self.volume, 0, 2, 1), -1, 1)
        if not self._stop.is_set():
            self._play(samples, result["sample_rate"])
        return samples

    def synthesize_to_file(self, text, path):
        import numpy as np
        result = self._synthesize(text)
        if result is None:
            raise RuntimeError("Speech synthesis was cancelled")
        samples = np.frombuffer(result["samples"], dtype="<f4")
        samples = np.clip(samples * bounded(self.volume, 0, 2, 1), -1, 1)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as target:
            target.setnchannels(1)
            target.setsampwidth(2)
            target.setframerate(result["sample_rate"])
            target.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return path


KOKORO_ROOT = VOICE_ROOT / "kokoro"
#: American English voices in voices-v1.0.bin, best first by the model card's own grades (af_heart A, af_bella A-).
KOKORO_VOICES = ("af_heart", "af_bella", "af_nicole", "af_sarah", "af_nova", "af_sky", "af_alloy", "af_aoede",
                 "af_jessica", "af_kore", "af_river", "am_michael", "am_fenrir", "am_puck", "am_adam", "am_echo",
                 "am_eric", "am_liam", "am_onyx")
#: "Use the male voice" names a Piper voice; Kokoro answers with its own voice of the same kind.
KOKORO_FOR_PIPER = {"en_US-ryan-high": "am_michael", "en_US-lessac-high": "af_heart",
                    "en_US-lessac-medium": "af_heart"}


class KokoroTTS(StreamingSpeech, TextToSpeechProvider):
    """Kokoro-82M: the most natural open voice that fits beside the brain (Apache-2.0 weights, kokoro-onnx MIT).

    Chosen 2026-11-12 after the owner said Piper "still feels like computer". Kokoro is a StyleTTS2-style model:
    its intonation follows the sentence (a question rises, a list keeps going), which Piper's VITS voices flatten.
    Larger expressive models (Orpheus 3B, Dia 1.6B) can laugh and sigh but need the GPU the 22 GB brain already
    fills. Runs on the CPU in its own process, 6.4x faster than real time here.
    """

    name = "kokoro"

    def __init__(self, config: dict, devices: DeviceManager | None = None) -> None:
        kokoro = dict(config.get("kokoro") or {})
        self.root = Path(kokoro.get("root", KOKORO_ROOT))
        self.model_path = self.root / str(kokoro.get("model", "kokoro-v1.0.onnx"))
        self.voices_path = self.root / str(kokoro.get("voices", "voices-v1.0.bin"))
        self.voice_name = str(kokoro.get("voice", "af_heart"))
        if self.voice_name not in KOKORO_VOICES:
            self.voice_name = "af_heart"
        #: eSpeak language for the phonemes; English unless a measurement asks Kokoro's Hindi voice to speak Hindi.
        self.lang = str(kokoro.get("lang", "en-us"))
        self.speed = float(config.get("speed", 1.0))
        self.volume = float(config.get("volume", 1.0))
        self.devices = devices or DeviceManager()
        self.output_device = self.devices.resolve(config.get("output_device", "auto"), "output")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        from app.voice.isolated import SpeechWorker, kokoro_worker

        self._synth = SpeechWorker({"model_path": str(self.model_path), "voices_path": str(self.voices_path),
                                    "threads": int(kokoro.get("threads", 6)),
                                    "worker_timeout_seconds": config.get("worker_timeout_seconds", 120)},
                                   worker=kokoro_worker)

    @property
    def installed(self) -> bool:
        import importlib.util

        return self.model_path.is_file() and self.voices_path.is_file() \
            and importlib.util.find_spec("kokoro_onnx") is not None

    def use_voice(self, name: str) -> None:
        chosen = KOKORO_FOR_PIPER.get(str(name or "").strip(), str(name or "").strip())
        if chosen not in KOKORO_VOICES:
            raise ValueError(f"The voice {name or '(none)'} is not one of Kokoro's American voices.")
        self.voice_name = chosen

    def list_voices(self) -> list[str]:
        return list(KOKORO_VOICES) if self.installed else []

    @property
    def is_speaking(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def speak(self, text: str, wait: bool = False) -> None:
        text = spoken_text(text)
        if not text:
            return
        self.stop()
        self._stop.clear()
        self._thread = concurrency.thread(target=self._worker, args=(text,), name="ai-tts-kokoro", daemon=True, context=concurrency.FRESH)
        self._thread.start()
        if wait:
            self._thread.join()

    def _worker(self, text: str) -> None:
        try:
            self.speak_planned(text)
        except Exception:
            log_swallowed(_log, "speaking a reply", level=logging.WARNING)

    def stop(self) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)

    def warmup(self) -> None:
        """Load the model before the first reply (about a second), so the first sentence is not late."""
        self._synth.reopen()
        self._synth._request("warmup", {"voice": self.voice_name})

    def _render(self, text: str, speed: float):
        import numpy as np

        self._synth.reopen()
        result = self._synth._request("synthesize", {"text": text, "voice": self.voice_name, "lang": self.lang,
                                                     "speed": bounded(speed, 0.5, 2.0, 1.0)}, self._stop)
        if not result or not result["samples"]:
            return None
        return np.frombuffer(result["samples"], dtype="<f4"), result["sample_rate"]

    def synthesize_to_array(self, text: str):
        """Say it now and return what was played."""
        self._stop.clear()
        return self.speak_planned(spoken_text(text))

    def synthesize_to_file(self, text: str, path: Path) -> Path:
        """Write the planned speech (pauses and breaths included) to a wav without playing it."""
        import numpy as np

        class _Silent:
            def write(self, block):
                pass

            def stop(self):
                pass

            def close(self):
                pass

        self._stop.clear()
        opener, self._open_stream = self._open_stream, lambda rate: _Silent()
        was_silent, self._avatar_silent = getattr(self, "_avatar_silent", False), True
        try:
            samples = self.speak_planned(spoken_text(text))
        finally:
            self._open_stream = opener
            self._avatar_silent = was_silent
        if samples is None:
            raise ValueError("No speech audio was generated.")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as target:
            target.setnchannels(1); target.setsampwidth(2); target.setframerate(24000)
            target.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return path

    def close(self) -> None:
        self.stop()
        self._synth.close()

    def status(self) -> dict[str, Any]:
        return {"provider": self.name, "voice": self.voice_name, "installed": self.installed,
                "model": str(self.model_path), "voices_available": self.list_voices(), "speaking": self.is_speaking,
                "local_only": True, "system_speech": False, "voice_cloning": False, "style": self.style}


def create_tts_provider(config: dict, devices: DeviceManager | None = None) -> TextToSpeechProvider:
    """Build the configured speech provider.

    Kokoro is the default English voice when its files are present, Piper when they are not (Piper is also what
    speaks every other language). Windows SAPI stays reachable by configuration so a
    machine without a downloaded voice is not left mute, and `auto` falls back
    to it only when no Piper voice is present.
    """
    provider = str(config.get("provider", "piper")).lower()
    if provider == "kokoro":
        kokoro = KokoroTTS(config, devices)
        if kokoro.installed:
            return kokoro
        _log.warning("Kokoro voice files are not installed (scripts/setup_kokoro_voice.py); speaking with Piper.")
        provider = "piper"
    if provider == "xtts":
        from app.voice.cloning import LocalVoiceCloneTTS
        return LocalVoiceCloneTTS(config, devices)
    if provider in {"piper", "auto"}:
        piper = IsolatedPiperTTS(config, devices)
        if piper.installed or provider == "piper":
            return piper
        return WindowsSapiTTS(config, devices) if os.name == "nt" else piper
    if provider == "windows_sapi":
        return WindowsSapiTTS(config, devices)
    raise ValueError(f"Unsupported TTS provider: {provider}")


def _foreign_run_pattern():
    from app.languages import SCRIPTS

    letters = "".join(chars for _name, chars, _codes in SCRIPTS)
    return re.compile(f"[{letters}](?:[{letters}\\s\u060C\u061F\u3001\u3002.!:,-]*[{letters}\u061F\u3002.!])?")


_FOREIGN_RUN = _foreign_run_pattern()


def split_scripts(text: str) -> list[tuple[str, str]]:
    """Cut a reply into ("en", ...) runs and runs of another script, in order.

    An English voice given Arabic script reads it out letter by letter
    ("Arabic letter alif, Arabic letter lam..."), which is what Mohsin heard
    when a reply mixed the two. Each run is labelled with its language (from
    the script, and the detector when a script serves several languages) so it
    can go to a voice for that language.
    """
    from app.languages import detect

    parts: list[tuple[str, str]] = []
    cursor = 0
    for match in _FOREIGN_RUN.finditer(text or ""):
        before = text[cursor:match.start()]
        if before.strip(" \t\n()[]\"'«»-–—:,;"):
            parts.append(("en", before))
        run = match.group(0).strip()
        detection = detect(run)
        parts.append((detection.code if detection else "und", run))
        cursor = match.end()
    rest = (text or "")[cursor:]
    if rest.strip(" \t\n()[]\"'«»-–—:,;.!?"):
        parts.append(("en", rest))
    return [(language, " ".join(value.split())) for language, value in parts if value.strip()]


class BilingualTTS(TextToSpeechProvider):
    """English through the main voice, Arabic through the Arabic voice.

    Without an Arabic voice installed the Arabic runs are left out of the
    spoken reply (they are still on screen) rather than spelled out.
    """

    def __init__(self, primary: TextToSpeechProvider, arabic_supplier, *, voice_for=None,
                 language_supplier=None, talk_supplier=None) -> None:
        self.primary = primary
        self.arabic_supplier = arabic_supplier
        #: code -> a voice for that language (None when none is installed).
        self.voice_for = voice_for or (lambda code: None)
        #: The reply language: in another language the whole reply uses its voice.
        self.language_supplier = language_supplier or (lambda: "en")
        #: The language he is writing in, when replies follow it ("" for none).
        self.talk_supplier = talk_supplier or (lambda: "")
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def name(self) -> str:                      # type: ignore[override]
        return getattr(self.primary, "name", "base")

    @property
    def envelope(self) -> PlaybackEnvelope:
        return self.primary.envelope

    @property
    def speed(self) -> float:
        return float(getattr(self.primary, "speed", 1.0) or 1.0)

    @speed.setter
    def speed(self, value: float) -> None:
        # The main voice reads the reply; the Voice Studio speed control reaches it here.
        if hasattr(self.primary, "speed"):
            self.primary.speed = value

    @property
    def voice_name(self) -> str:
        return str(getattr(self.primary, "voice_name", "") or "")

    def _arabic(self):
        try:
            voice = self.arabic_supplier()
        except Exception:
            log_swallowed(_log, "finding the Arabic voice")
            return None
        return voice if voice is not None and getattr(voice, "available", False) else None

    def _voice(self, code: str):
        try:
            voice = self._arabic() if code == "ar" else self.voice_for(code)
        except Exception:
            log_swallowed(_log, "finding a voice for a language")
            return None
        return voice if voice is not None and getattr(voice, "available", False) else None

    def _talk_of(self, text: str) -> str:
        """The language of a reply that followed his (typed German answered in German), or ""."""
        try:
            talk = str(self.talk_supplier() or "")
            if not talk or talk == "en":
                return ""
            from app.languages import detect, script_of

            found = detect(text)
            # Another script already goes to its own voices, run by run.
            return talk if found is not None and found.code == talk and script_of(text) is None else ""
        except Exception:
            log_swallowed(_log, "reading the language of a reply")
            return ""

    def speak(self, text: str, wait: bool = False) -> None:
        try:
            language = str(self.language_supplier() or "en")
        except Exception:
            language = "en"
        whole = self._voice(language) if language != "en" else None
        if whole is None and (talk := self._talk_of(text)):
            # A reply in the language he wrote in: its own voice, and without one the reply stays on the screen. An
            # English voice reading German is noise.
            whole = self._voice(talk)
            if whole is None:
                from app.languages import language_name

                self.primary.speak(f"My answer is on the screen, in {language_name(talk)}.", wait=wait)
                return
        if whole is not None:
            # Replying in another language: that voice reads the whole reply.
            plan = [(whole, text)]
        else:
            parts = split_scripts(text)
            if all(code == "en" for code, _ in parts):
                self.primary.speak(text, wait=wait)
                return
            plan = []
            from app.languages import script_of

            for code, value in parts:
                voice = self.primary if code == "en" else self._voice(code)
                if voice is None and code != "en":
                    # One word of Devanagari may read as Nepali; a Hindi voice still says it right.
                    script = script_of(value)
                    voice = next((found for other in (script[1] if script else ()) if (found := self._voice(other))), None)
                if voice is not None:            # no voice for it: left out, never spelled
                    plan.append((voice, value))
            if all(voice is self.primary for voice, _ in plan):
                english = " ".join(value for _, value in plan)
                if english:
                    self.primary.speak(english, wait=wait)
                return
        self.stop()
        self._stop.clear()

        def run() -> None:
            for voice, value in plan:
                if self._stop.is_set():
                    return
                try:
                    voice.speak(value, wait=True)
                except Exception:
                    log_swallowed(_log, "speaking one part of a mixed-language reply", level=logging.WARNING)

        self._thread = concurrency.thread(target=run, name="ai-tts-multilingual", daemon=True, context=concurrency.FRESH)
        self._thread.start()
        if wait:
            self._thread.join()

    def stop(self) -> None:
        self._stop.set()
        self.primary.stop()
        arabic = self._arabic()
        if arabic is not None:
            arabic.stop()
        try:
            for language in {str(self.language_supplier() or "en"), str(self.talk_supplier() or "en")} - {"en", "ar"}:
                other = self.voice_for(language)
                if other is not None:
                    other.stop()
        except Exception:
            log_swallowed(_log, "stopping a language voice")
        thread, self._thread = self._thread, None
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)

    @property
    def is_speaking(self) -> bool:
        arabic = self._arabic()
        return bool((self._thread and self._thread.is_alive()) or self.primary.is_speaking
                    or (arabic is not None and arabic.is_speaking))

    def __getattr__(self, name: str):
        # status(), list_voices(), close(), synthesize_* ... belong to the main voice.
        if name == "primary":
            raise AttributeError(name)
        return getattr(self.primary, name)


#: The same class; the name kept for the Arabic-only callers and tests.
MultilingualTTS = BilingualTTS
