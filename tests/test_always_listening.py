"""Always-on listening: no prompt once chosen, steps aside for other apps on the microphone, cleaner audio in noise."""
from __future__ import annotations

import sys
import threading
import types
from types import SimpleNamespace

import numpy as np


def _snr(clean, test):
    noise = test - clean
    return 10 * np.log10(np.sum(clean ** 2) / max(np.sum(noise ** 2), 1e-12))


def test_noise_reduction_lifts_a_voice_out_of_steady_noise_and_leaves_short_audio_alone():
    from app.voice.denoise import reduce_noise

    rate = 16000
    t = np.arange(rate * 2) / rate
    envelope = (np.sin(2 * np.pi * 3 * t) > 0).astype(np.float32)  # syllables: a voice comes and goes
    voice = (0.3 * envelope * (np.sin(2 * np.pi * 220 * t) + 0.5 * np.sin(2 * np.pi * 440 * t))).astype(np.float32)
    rng = np.random.default_rng(1)
    noisy = voice + (0.08 * rng.standard_normal(len(t)) + 0.1 * np.sin(2 * np.pi * 50 * t)).astype(np.float32)
    cleaned = reduce_noise(noisy, rate)
    assert cleaned.shape == noisy.shape and np.isfinite(cleaned).all()
    assert _snr(voice, cleaned) > _snr(voice, noisy) + 3  # measured on a voice-like signal: noise and hum reduced
    short = np.zeros(1000, dtype=np.float32)
    assert reduce_noise(short, rate) is not None and len(reduce_noise(short, rate)) == 1000


def _fake_winreg(entries):
    """entries: {path: {"children": [...], "values": {...}}} under HKCU."""
    module = types.ModuleType("winreg")
    module.HKEY_CURRENT_USER = "HKCU"

    class Key:
        def __init__(self, path):
            if path not in entries:
                raise OSError(path)
            self.path = path

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    module.OpenKey = lambda root, path: Key(path)

    def enum(key, index):
        children = entries[key.path].get("children", [])
        if index >= len(children):
            raise OSError("no more")
        return children[index]

    def query(key, name):
        values = entries[key.path].get("values", {})
        if name not in values:
            raise OSError(name)
        return values[name], 4

    module.EnumKey = enum
    module.QueryValueEx = query
    return module


def test_other_apps_using_the_microphone_are_found_and_hayat_itself_is_not(monkeypatch):
    from app.config import PROJECT_ROOT
    from app.voice import mic_sharing

    store = mic_sharing.STORE
    own = str(PROJECT_ROOT / "runtime" / "python" / "python.exe").replace("\\", "#")
    entries = {
        store: {"children": ["MSTeams_8wekyb3d8bbwe", "Spotify_abc", "NonPackaged"]},
        store + "\\MSTeams_8wekyb3d8bbwe": {"values": {"LastUsedTimeStart": 5, "LastUsedTimeStop": 0}},
        store + "\\Spotify_abc": {"values": {"LastUsedTimeStart": 5, "LastUsedTimeStop": 9}},
        store + "\\NonPackaged": {"children": ["C:#Zoom#bin#Zoom.exe", own]},
        store + "\\NonPackaged\\C:#Zoom#bin#Zoom.exe": {"values": {"LastUsedTimeStart": 5, "LastUsedTimeStop": 0}},
        store + "\\NonPackaged\\" + own: {"values": {"LastUsedTimeStart": 5, "LastUsedTimeStop": 0}},
    }
    monkeypatch.setitem(sys.modules, "winreg", _fake_winreg(entries))
    monkeypatch.setattr(mic_sharing.os, "name", "nt")
    assert mic_sharing.others_using_microphone() == ["MSTeams", "Zoom"]


def test_listening_pauses_while_another_app_has_the_microphone_and_says_when_it_is_back(monkeypatch):
    from app.voice import mic_sharing
    from app.voice.manager import VoiceManager

    said, states = [], []
    monkeypatch.setattr("app.voice.manager.get_output", lambda: SimpleNamespace(emit=lambda text, **_: said.append(text)))
    fake = SimpleNamespace(config={}, set_state=states.append, cancellation=SimpleNamespace(shutdown=threading.Event()),
                           _log=lambda *a, **k: None)
    using = [["Zoom"]]
    monkeypatch.setattr(mic_sharing, "others_using_microphone", lambda: using[0])
    monkeypatch.setattr(fake.cancellation.shutdown, "wait", lambda seconds: None)
    assert VoiceManager._yield_microphone(fake) is True
    assert VoiceManager._yield_microphone(fake) is True  # said once, not every cycle
    assert said == ["Paused listening while Zoom uses the microphone. I'll listen again when it's done."]
    using[0] = []
    assert VoiceManager._yield_microphone(fake) is False and said[-1] == "Listening again."
    fake.config = {"pause_when_mic_in_use": False}
    using[0] = ["Zoom"]
    assert VoiceManager._yield_microphone(fake) is False


def test_always_listen_is_a_remembered_choice_set_and_undone_in_plain_words(tmp_path):
    from app.intent.router import IntentRouter
    from app.voice.preferences import VoicePreferences

    router = IntentRouter()
    assert router.route("always listen").control == "ALWAYS_LISTEN"
    assert router.route("keep listening").control == "ALWAYS_LISTEN"
    assert router.route("always listen and talk freely").control == "ALWAYS_LISTEN_FREE"
    assert router.route("stop always listening").control == "ALWAYS_LISTEN_OFF"
    prefs = VoicePreferences(tmp_path / "voice-preferences.json")
    prefs.save(always_listen=True, mode="wake_word")
    assert prefs.load() == {"mode": "wake_word", "always_listen": True}
    prefs.save(always_listen=False)
    assert prefs.load()["always_listen"] is False


def test_saying_always_listen_starts_wake_mode_and_remembers_it(tmp_path):
    from tests.test_assistant_service import runtime
    from app.voice.preferences import VoicePreferences

    rt = runtime(tmp_path)
    prefs = VoicePreferences(tmp_path / "voice-preferences.json")
    modes, started = [], []
    rt.voice = SimpleNamespace(preferences=prefs, mode="push_to_talk", set_mode=modes.append,
                               status=lambda: {"enabled": False}, start_background=lambda: started.append(1) or True,
                               wakeword=SimpleNamespace(describe=lambda: "Hayat or Jarvis"))
    reply = rt.assistant.handle("always listen").display_response
    assert modes == ["wake_word"] and started and prefs.load() == {"mode": "wake_word", "always_listen": True}
    assert "Hayat or Jarvis" in reply and "pause on my own" in reply
    rt.assistant.handle("stop always listening")
    assert prefs.load()["always_listen"] is False


def test_the_speaking_voice_is_chosen_in_plain_words_and_remembered(tmp_path):
    from app.intent.router import IntentRouter
    from app.voice.preferences import VoicePreferences
    from app.voice.tts import PiperTTS
    from tests.test_assistant_service import runtime

    router = IntentRouter()
    assert router.route("use the male voice").entities == {"voice": "en_US-ryan-high"}
    assert router.route("switch to the female voice").entities == {"voice": "en_US-lessac-high"}
    assert router.route("talk in an american accent").control == "VOICE_CHOOSE"
    root = tmp_path / "voices"
    root.mkdir()
    for name in ("en_US-lessac-high", "en_US-ryan-high"):
        (root / f"{name}.onnx").write_bytes(b"model")
    engine = PiperTTS({"voice": "en_US-lessac-high", "voice_root": str(root)})
    engine.use_voice("en_US-ryan-high")
    assert engine.voice_name == "en_US-ryan-high" and engine.model_path.name == "en_US-ryan-high.onnx"
    try:
        engine.use_voice("en_GB-not-downloaded")
        raise AssertionError("an absent voice must be refused")
    except ValueError:
        pass
    rt = runtime(tmp_path)
    prefs = VoicePreferences(tmp_path / "voice-preferences.json")
    from app.voice.manager import VoiceManager

    rt.voice = SimpleNamespace(speaking_voice=lambda: engine, preferences=prefs, status=lambda: {"enabled": False},
                               muted=True)
    rt.voice.set_voice = lambda name: VoiceManager.set_voice(rt.voice, name)
    reply = rt.assistant.handle("use the female voice").display_response
    assert engine.voice_name == "en_US-lessac-high" and prefs.load()["voice"] == "en_US-lessac-high"
    assert "American English" in reply
    assert "already speaking with an American English voice" in rt.assistant.handle("talk in an american accent") \
        .display_response
