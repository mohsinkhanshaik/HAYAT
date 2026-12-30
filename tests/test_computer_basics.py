"""The volume, the lock and the battery by a sentence (app/windows/computer_basics.py).

Nothing here changes the real volume or locks the real computer: tests/conftest.py replaces the calls to Windows, and the tests that need
more give their own stand-ins. One test reads the real ones, from many threads, and only looks.
"""
from __future__ import annotations

import importlib.util
import os
import re
import threading
from types import SimpleNamespace
from typing import Any

import pytest

from app.execution import execution_scope
from app.windows import computer_basics as basics

ALWAYS, NEVER = (lambda _undo: True), (lambda _undo: False)


def talk(said: str = "", steps: list[tuple[str, dict[str, Any]]] | None = None, *, reply: str = "", video: dict[str, str] | None = None) -> SimpleNamespace:
    """A session as the router sees it: what was said and answered just before."""
    return SimpleNamespace(last_user_input=said, last_response=reply, last_video=video or {}, last_intent=SimpleNamespace(entities={"plain_steps": steps or []}))


def steps(text: str, session: Any = None, own_voice: Any = ALWAYS) -> Any:
    found = basics.asked(text, session or talk(), own_voice)
    return found["steps"] if found and "steps" in found else found


class Speakers:
    """A sound that remembers what was done to it."""

    def __init__(self, level: int = 40, muted: bool = False) -> None:
        self.level, self.muted, self.calls = level, muted, []

    def __call__(self, level: int | None = None, muted: bool | None = None) -> dict[str, Any]:
        self.calls.append((level, muted))
        self.level = self.level if level is None else level
        self.muted = self.muted if muted is None else muted
        return {"level": self.level, "muted": self.muted, "device": "Speakers (sample)"}


@pytest.fixture
def speakers(monkeypatch):
    sound = Speakers()
    monkeypatch.setattr(basics, "_sound", sound)
    return sound


@pytest.fixture
def lock(monkeypatch):
    """A lock that comes up at once. ``lock`` is the list of times it was asked to."""
    locked: list[bool] = []
    monkeypatch.setattr(basics, "_lock", lambda: locked.append(True))
    monkeypatch.setattr(basics, "_locked", lambda: bool(locked))
    return locked


@pytest.fixture
def runtime():
    from app.runtime import build_runtime

    made = build_runtime(use_model=False, start_background_services=False)
    yield made
    made.close()


# ---------------------------------------------------------------------- the sentences
@pytest.mark.parametrize("text, change", [
    ("turn the volume up", 10), ("Turn up the volume, please", 10), ("ok, turn it up", 10), ("hey HAYAT, volume up", 10), ("louder", 10), ("make it louder", 10),
    ("turn it back up", 10), ("can you speak up?", 10), ("it's too quiet", 10), ("raise the volume by 20 percent", 20), ("turn it up 15", 15), ("turn the volume up 20%", 20), ("turn the volume down 5", -5), ("volume up by thirty five", 35),
    ("could you turn it down a bit?", -5), ("would you mind turning it down a little?", -5), ("the music is way too loud", -25), ("turn the music down", -10), ("not so loud please", -10),
    ("lower your voice", -10), ("quieter please", -10), ("make my laptop much quieter", -25), ("turn it down before the baby wakes up", -10), ("turn the volume up if you can", 10), ("turn it up once more", 10)])
def test_louder_and_quieter(text, change):
    assert steps(text) == [("volume_set", {"change": change})]


@pytest.mark.parametrize("text, level", [
    ("volume 30", 30), ("volume: 30%", 30), ("set the volume to 45%", 45), ("hey hayat, volume fifty please", 50), ("put the volume at twenty-five percent", 25), ("turn the volume up to 60", 60),
    ("turn the radio down to 20", 20), ("max volume", 100), ("play at full volume", 100), ("turn it all the way up", 100), ("turn the sound all the way down", 0), ("volume to half", 50), ("set the volume to one hundred", 100)])
def test_a_level(text, level):
    assert steps(text) == [("volume_set", {"level": level})]


@pytest.mark.parametrize("text, mute", [
    ("mute the computer", True), ("mute my pc please", True), ("turn the sound off", True), ("turn off the sound", True), ("silence the speakers", True), ("mute everything", True), ("sound off", True), ("kill the sound", True),
    ("unmute the computer", False), ("turn the sound back on", False), ("switch on the audio", False), ("sound on", False)])
def test_mute_and_unmute(text, mute):
    assert steps(text) == [("volume_set", {"mute": mute})]


def test_mute_alone_is_hayats_own_voice_while_that_is_on():
    assert steps("mute", own_voice=ALWAYS) is None and steps("unmute", own_voice=ALWAYS) is None and basics.asked("mute", talk()) is None
    assert steps("mute", own_voice=NEVER) == [("volume_set", {"mute": True})] and steps("unmute please", own_voice=NEVER) == [("volume_set", {"mute": False})]
    muted_voice = lambda undo: undo                                    # the voice is off now, and was muted before: "unmute" is about it
    assert steps("unmute", own_voice=muted_voice) is None and steps("mute", own_voice=muted_voice) == [("volume_set", {"mute": True})]


@pytest.mark.parametrize("text, about", [
    ("how loud is it?", None), ("what's the volume?", None), ("volume level", None), ("what is the volume of my computer at?", None), ("is the sound muted?", "muted"), ("is it on mute?", "muted"), ("is the sound off?", "muted"),
    ("is the sound on?", "on"), ("there's no sound", "no_sound"), ("why can't I hear anything?", "no_sound"), ("my speakers aren't working", "no_sound")])
def test_asking_about_the_sound(text, about):
    assert steps(text) == [("volume_read", {"about": about} if about else {})]


@pytest.mark.parametrize("text", ["lock my computer", "Lock the PC, please", "could you lock my screen?", "ok, lock the laptop", "lock screen", "I'm going for lunch, lock my computer", "brb, lock the pc", "would you mind locking the computer?", "lock my computer when you can"])
def test_locking(text):
    assert steps(text) == [("lock_computer", {})]


@pytest.mark.parametrize("text, about", [
    ("how much battery is left?", None), ("battery", None), ("what's my battery at?", None), ("check my laptop's battery", None), ("is my battery low?", None), ("how much charge is left?", None), ("do I need to charge my laptop?", None),
    ("is it charging?", "charging"), ("is my laptop charging?", "charging"), ("am I plugged in?", "plugged_in"), ("is my computer on battery?", "on_battery"), ("how long will the battery last?", "time_left"),
    ("how much time is left on my battery?", "time_left"), ("is it fully charged yet?", "until_full"), ("how long until my laptop is charged?", "until_full"), ("how's my battery health?", "health"), ("is my battery still good?", "health")])
def test_asking_about_the_battery(text, about):
    assert steps(text) == [("battery_status", {"about": about} if about else {})]


@pytest.mark.parametrize("text", [
    # other volumes, other locks, other batteries
    "what is the volume of a sphere with radius 3?", "trading volume of bitcoin", "volume of a box 3 by 4 by 5", "how loud is a jet engine?", "lock the front door", "lock the file", "lock my phone", "lock down my computer",
    "phone battery", "how long does the battery of a tesla last?", "what's the battery life of an iphone 15?", "what is battery?", "buy a battery", "search for laptop batteries",
    # things with a time, a station or a place, not a loudness
    "the movie at 8", "podcast on 5", "set the radio to 98", "move the movie to 8", "volume 150",
    # praise, statements, questions about how, and the opposite of a request
    "keep it up!", "bring it up", "my sound works", "is it silent?", "should I turn the volume up?", "don't turn the volume up", "don't lock my computer", "how do I lock my computer?", "what does lock my computer do?", "why is my battery draining so fast?",
    # another thing's switch
    "turn the lights down", "turn the music off", "turn off notification sounds", "mute my microphone", "turn the computer down", "remind me to charge the battery at 6"])
def test_what_is_not_meant(text):
    assert basics.asked(text, talk(), NEVER) is None


def test_it_is_what_the_talk_is_about():
    offer, heating, fan, shares = talk("should I accept the offer from Acme?"), talk("what should the heating be at?"), talk("I bought a fan", reply="Nice! How is it?"), talk("bitcoin price")
    assert steps("turn it down", offer) is None and steps("turn it up", heating) is None and steps("it's too loud", fan) is None
    assert steps("turn the volume down", offer) == [("volume_set", {"change": -10})] and steps("the music is too loud", fan) == [("volume_set", {"change": -10})]
    assert steps("what's the volume?", shares) is None and steps("volume 30", shares) is None and steps("what's the volume of my computer?", shares) == [("volume_read", {})]
    phone = talk("which phone lasts longest?")
    assert steps("what's the battery life?", phone) is None and steps("is it charging?", phone) is None and steps("how much battery is left?", phone) == [("battery_status", {})]
    video = talk("play the clip", video={"path": "D:/clip.mp4"})
    assert steps("mute it", video) is None and steps("mute the video", video) is None          # HAYAT's own player does these
    assert steps("turn it up", video) == [("volume_set", {"change": 10})]


def test_a_change_goes_on():
    up, down, level = (talk("...", [("volume_set", arguments)]) for arguments in ({"change": 10}, {"change": -5}, {"level": 30}))
    assert steps("a bit more", up) == [("volume_set", {"change": 5})] and steps("more", down) == [("volume_set", {"change": -10})] and steps("again", down) == [("volume_set", {"change": -5})]
    assert steps("make it 60", up) == [("volume_set", {"level": 60})] and steps("to 40 percent", level) == [("volume_set", {"level": 40})] and steps("lower", up) == [("volume_set", {"change": -10})]
    assert all(steps(text) is None for text in ("a bit more", "again", "make it 60", "set it to 30", "raise it", "lower")), "without the volume just before, these are about something else"
    charging = talk("is it charging?", [("battery_status", {"about": "charging"})])
    assert steps("when will it be full?", charging) == [("battery_status", {"about": "until_full"})] and steps("when will it be full?") is None


def test_two_at_once():
    assert steps("lock the computer and mute the sound") == [("lock_computer", {}), ("volume_set", {"mute": True})]
    assert steps("mute the computer, then lock it") == [("volume_set", {"mute": True}), ("lock_computer", {})]
    assert steps("mute the sound and play some jazz") is None and steps("lock my computer and my phone") is None


def test_it_is_the_computer_the_last_request_was_about():
    """"Is my computer locked?", "No ...", "ok, lock it": the brain, which may not lock, got this (tried in the installed HAYAT, 2026-12-25)."""
    for before in (talk("is my computer locked?", [("lock_computer", {"only_look": True})]), talk("lock my computer", [("lock_computer", {})]), talk("is it charging?", [("battery_status", {"about": "charging"})]),
                   talk("mute the computer", [("volume_set", {"mute": True})])):
        assert all(steps(text, before) == [("lock_computer", {})] for text in ("lock it", "ok, lock it", "yes, lock it", "lock it again", "can you lock it now?", "then lock it please"))
        assert all(steps(text, before) == [("lock_computer", {"only_look": True})] for text in ("is it locked?", "is it locked now?", "is it still locked?", "is it locked yet?", "did you lock it?"))
        assert "“remind me in 10 minutes to lock the computer”" in basics.asked("lock it in 10 minutes", before, ALWAYS)["say"] and "PIN" in basics.asked("unlock it", before, ALWAYS)["say"]
        assert steps("lock it in the drawer", before) is None
    for before in (talk(), talk("did I close the front door?"), talk("my laptop needs a new case"), talk("turn the volume up", [("volume_set", {"change": 10})])):
        assert all(steps(text, before) is None for text in ("lock it", "lock it in 10 minutes", "unlock it", "is it locked?")), "a door, a file or how loud it is"


@pytest.mark.parametrize("text, said", [
    ("lock my computer in 10 minutes", "“remind me in 10 minutes to lock my computer”"), ("at 6 pm lock the pc", "“remind me at 6 pm to lock the pc”"), ("lock my computer when I leave", "“open sign-in options”"),
    ("turn the volume down at 10 pm", "“remind me at 10 pm to turn the volume down”"), ("volume 20 tonight", "“remind me tonight to change the volume”"), ("mute the sound until 6 pm", "not back by myself later"),
    ("unlock my computer", "PIN, face or fingerprint"), ("tell me when my battery is full", "can't watch the battery"), ("set the volume to 150", "from 0 to 100")])
def test_what_it_cannot_do_is_said(text, said):
    found = basics.asked(text, talk(), ALWAYS)
    assert found is not None and said in found["say"]


# ---------------------------------------------------------------------- the tools
def test_the_volume_is_changed_and_read_back(speakers):
    assert basics.volume_set(change=10)["level"] == 50 and basics.volume_set(level=30)["before"]["level"] == 50
    assert basics.volume_set(change=-100)["level"] == 0 and basics.volume_set(level=95) and basics.volume_set(change=10)["level"] == 100
    assert basics.report_lines(basics.volume_set(level=30)) == "The volume is 30% now; it was 100%."
    assert basics.report_lines(basics.volume_set(level=30)) == "The volume is at 30% already."
    assert basics.report_lines(basics.volume_read()) == "The volume is at 30%, on Speakers (sample)."


def test_louder_switches_a_muted_sound_on_and_quieter_does_not(speakers):
    speakers.muted = True
    assert "still muted" in basics.report_lines(basics.volume_set(change=-10)) and speakers.muted
    assert basics.report_lines(basics.volume_set(change=10)) == "The volume is 40% now; it was 30%. The sound was muted, so I switched it on again." and not speakers.muted


def test_the_reply_is_what_windows_says_afterwards(monkeypatch):
    monkeypatch.setattr(basics, "_sound", lambda level=None, muted=None: {"level": 28 if level else 40, "muted": False, "device": ""})
    assert basics.report_lines(basics.volume_set(level=30)) == "The volume is 28% now; it was 40%."


def test_one_thing_at_a_time(speakers):
    for arguments in ({}, {"level": 10, "mute": True}, {"level": 10, "change": 5}):
        with pytest.raises(ValueError, match="Give one of three"):
            basics.volume_set(**arguments)
    assert speakers.calls == []


def test_locking_needs_the_persons_own_words(lock):
    with pytest.raises(PermissionError, match="only when you ask me yourself"):
        basics.lock_computer()
    assert lock == [] and basics.lock_computer(only_look=True)["locked"] is False
    with execution_scope(explicitly_requested=True):
        assert basics.report_lines(basics.lock_computer()).startswith("The computer is locked.")
        assert basics.report_lines(basics.lock_computer()) == "The computer was locked already." and len(lock) == 1


def test_a_lock_that_is_not_seen_is_not_claimed(monkeypatch):
    monkeypatch.setattr(basics, "LOCK_SECONDS", .2)
    monkeypatch.setattr(basics, "_lock", lambda: None)
    with execution_scope(explicitly_requested=True):
        for seen in (False, None):
            monkeypatch.setattr(basics, "_locked", lambda seen=seen: seen)
            assert "haven't seen the lock screen" in basics.report_lines(basics.lock_computer())
    assert basics.report_lines(basics.lock_computer(only_look=True)) == "Windows doesn't say whether the computer is locked."


FULL = {"battery": True, "percent": 79, "plugged_in": True, "charging": False, "saver": False, "minutes_left": None, "minutes_to_full": None}


@pytest.mark.parametrize("state, about, said", [
    ({}, "", ["at 79%", "not charging", "on purpose"]), ({"percent": 12}, "", ["at 12%", "check the cable"]), ({"percent": 100}, "", ["is full: 100%"]), ({}, "charging", ["No.", "stays at 79%"]),
    ({"charging": True, "percent": 63, "minutes_to_full": 47}, "charging", ["Yes", "63%", "full in about 47 minutes"]), ({"charging": True, "percent": 63}, "until_full", ["63%", "doesn't say how fast"]),
    ({"plugged_in": False, "percent": 42, "minutes_left": 203, "saver": True}, "", ["42%", "about 3 hours 25 minutes", "Battery saver is on"]), ({"plugged_in": False, "minutes_left": 61}, "time_left", ["about 1 hour more"]),
    ({"plugged_in": False}, "time_left", ["no estimate"]), ({}, "time_left", ["isn't running down"]), ({"plugged_in": False}, "on_battery", ["Yes", "runs on its battery"]), ({}, "on_battery", ["No", "plugged in"]),
    ({"percent": None}, "", ["a level Windows doesn't give"]), ({}, "health", ["90%", "45 of 50 watt-hours"])])
def test_the_battery_in_words(monkeypatch, state, about, said):
    monkeypatch.setattr(basics, "_power", lambda: {**FULL, **state})
    text = basics.report_lines(basics.battery_status(about))
    assert all(part in text for part in said), text


def test_a_computer_without_a_battery_says_so(monkeypatch):
    monkeypatch.setattr(basics, "_power", lambda: {"battery": False})
    monkeypatch.setattr(basics, "_wear", lambda: pytest.fail("there is no battery to report on"))
    assert {basics.report_lines(basics.battery_status(about)) for about in ("", *basics.BATTERY_QUESTIONS)} == {"This computer has no battery: it runs on mains power."}


# ---------------------------------------------------------------------- through HAYAT
def say(runtime: Any, text: str) -> str:
    return runtime.assistant.handle(text).response.display_text


def test_whole_turns(runtime, speakers, lock):
    assert say(runtime, "turn the volume up") == "The volume is 50% now; it was 40%." and say(runtime, "a bit more") == "The volume is 55% now; it was 50%."
    assert "muted. Say" in say(runtime, "mute") and speakers.muted                             # HAYAT's own voice is off here
    assert say(runtime, "unmute") == "The computer's sound is on again, at 55%."
    assert "at 80%" in say(runtime, "how much battery is left?") and "at 80%" in say(runtime, "is it charging?")
    both = say(runtime, "lock the computer and mute the sound")
    assert "The computer is locked." in both and "sound is muted" in both and len(lock) == 1
    assert "remind me in 10 minutes to lock the computer" in say(runtime, "lock it in 10 minutes")
    lock.clear()                                                                               # unlocked again by the person
    assert "isn't locked" in say(runtime, "is my computer locked?")
    assert say(runtime, "ok, lock it").startswith("The computer is locked.") and len(lock) == 1


def test_mute_with_the_voice_on_says_what_was_muted(runtime, speakers, monkeypatch):
    monkeypatch.setattr(runtime.voice, "status", lambda: {"enabled": True})
    said = say(runtime, "mute")
    assert runtime.voice.muted and not speakers.muted and "“mute the computer”" in said
    assert say(runtime, "unmute") == "Voice output is on." and not runtime.voice.muted


def test_only_a_direct_request_locks(runtime, lock):
    refused = runtime.registry.execute("lock_computer", {})                                    # what a plan of the brain does
    assert not refused.success and "only when you ask me yourself" in refused.error
    with execution_scope(principal="BACKGROUND_LEARNER"):
        say(runtime, "lock my computer")                                                       # a schedule or a rule of its own
    assert lock == []
    runtime.authority.set_owner_mode(False)
    with execution_scope(principal="REMOTE_OWNER"):
        assert say(runtime, "lock my computer").startswith("The computer is locked.")           # the owner, from their phone
    assert len(lock) == 1


def test_from_the_phone_the_volume_changes_too(runtime, speakers):
    runtime.authority.set_owner_mode(False)
    with execution_scope(principal="REMOTE_OWNER"):
        assert say(runtime, "volume 20") == "The volume is 20% now; it was 40%."


def test_what_goes_wrong_is_said_plainly(runtime, monkeypatch):
    def nothing_connected(level=None, muted=None):
        raise LookupError("No speakers or headphones are connected to this computer, so there is no volume to read or change.")

    monkeypatch.setattr(basics, "_sound", nothing_connected)
    assert say(runtime, "volume 30") == "No speakers or headphones are connected to this computer, so there is no volume to read or change."
    monkeypatch.setattr(basics, "_sound", lambda level=None, muted=None: (_ for _ in ()).throw(OSError(22, "The audio service is not running.")))
    assert "Windows didn't answer about its sound (The audio service is not running)." in say(runtime, "how loud is it?")
    monkeypatch.setattr(basics, "_lock", lambda: (_ for _ in ()).throw(OSError(5, "Access is denied")))
    assert "Windows did not lock the computer (Access is denied)." in say(runtime, "lock my computer")


def test_every_sentence_a_reply_suggests_works(runtime):
    """“say “open the volume mixer””: what a reply tells the person to say has to reach something."""
    from app.session import SessionState

    states = [{"level": level, "muted": muted, "device": "Speakers", "computer_basics": "volume", "about": about} for level in (0, 40) for muted in (True, False) for about in ("", *basics.VOLUME_QUESTIONS)]
    states += [{**state, "asked": asked, "before": {"level": 40, "muted": muted}} for state in states for asked in ("mute", "level") for muted in (True, False)]
    said = [basics.report_lines(state) for state in states] + [basics.report_lines({"computer_basics": "lock", "looked": True, "locked": False})]
    said += [basics.asked(text, talk(), ALWAYS)["say"] for text in ("lock my computer in 10 minutes", "lock my computer when I leave", "volume down at 10 pm", "turn the volume up tonight", "set the volume to 150")]
    suggested = set(re.findall(r"“([^”]+)”", " ".join(said)))
    assert {"unmute the computer", "volume 30", "open sound settings", "open the volume mixer", "open sign-in options", "max volume", "lock my computer"} <= suggested
    for sentence in suggested:
        found = runtime.intent_router.route(sentence, SessionState(session_id="suggested"))
        assert found.is_action and found.requires_tools or (found.entities or {}).get("reminder"), sentence


def test_who_may_use_them(runtime):
    assert {name: runtime.registry.get(name).permission for name in basics.TOOL_NAMES} == {
        "volume_read": "system_read", "battery_status": "system_read", "volume_set": "media_control", "lock_computer": "computer_input"}


# ---------------------------------------------------------------------- the real Windows, only looked at
@pytest.mark.skipif(os.name != "nt", reason="reads Windows")
def test_the_real_readings_survive_many_threads():
    """Hundreds of readings from threads that come and go. An earlier way of reading the battery ended the whole program at the second one."""
    spec = importlib.util.spec_from_file_location("computer_basics_unguarded", basics.__file__)
    real = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(real)                                      # a copy without the stand-ins of tests/conftest.py
    seen: list[dict[str, Any]] = []
    failed: list[Exception] = []

    def look() -> None:
        try:
            power, locked = real._power(), real._locked()
            assert power["battery"] is False or power["percent"] is None or 0 <= power["percent"] <= 100
            assert locked in (True, False, None)
            sound = real._sound()
            assert 0 <= sound["level"] <= 100 and isinstance(sound["muted"], bool)
            seen.append(sound)
        except LookupError:
            seen.append({})                                            # no speakers here (a test machine in the cloud)
        except Exception as error:
            failed.append(error)

    for _ in range(12):
        threads = [threading.Thread(target=look) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    assert not failed and len(seen) == 72
