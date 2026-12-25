"""Talking like a person: speaking styles, his mood, pace per sentence, pauses, breaths, pronunciations, streaming
speech, short acknowledgments and waiting for the end of a thought (app/voice/expression.py, 2026-11-12)."""
from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import numpy as np

from app.voice import expression
from app.voice.expression import (Acknowledger, Pronunciations, join_turn, plan_speech, pronounce, read_feeling,
                                   sounds_unfinished)


def test_the_owners_example_is_said_gently_when_he_is_tired():
    tired = read_feeling("I'm tired of working on this project")
    assert tired.name == "tired" and "small thing" in tired.note and "short" in tired.note
    reply = "Yeah, you've been at this for a while. Want to leave it here for today, or should we finish one small thing?"
    gentle, plain = plan_speech(reply, feeling=tired), plan_speech(reply)
    assert [s.text for s in gentle] == ["Yeah, you've been at this for a while.",
                                        "Want to leave it here for today, or should we finish one small thing?"]
    assert all(g.speed < p.speed for g, p in zip(gentle, plain))
    assert gentle[0].pause_after > plain[0].pause_after
    assert gentle[-1].pause_after == 0.0


def test_moods_are_read_from_his_words_and_questions_about_hayat_are_not_his_mood():
    assert read_feeling("ugh my manager yelled at me").name == "frustrated"
    assert read_feeling("guess what, I got the job!").name == "excited"
    assert read_feeling("my grandmother passed away last night").name == "sad"
    assert read_feeling("I'm really worried about the exam").name == "anxious"
    assert read_feeling("I don't get it, makes no sense").name == "confused"
    assert read_feeling("yaar aaj bahut thak gaya").name == "tired"
    assert read_feeling("are you tired of my questions?").name == "neutral"
    assert read_feeling("what's 15% of 240").name == "neutral"


def test_pace_follows_what_each_sentence_carries():
    plan = plan_speech("Yeah. The model needs 22.5 GB at Q4, so about 14.5 GB of it sits in system memory. "
                       "Does that make sense?")
    quick, dense, question = plan
    assert quick.speed > 1.0 > dense.speed                       # a quick "Yeah" is quicker, numbers slower
    assert dense.pause_after > quick.pause_after                 # a one-word line gets a shorter gap
    assert "gigabytes" in dense.text
    asked, told = plan_speech("Ready for the next part? Okay then, here it comes.")[0], \
        plan_speech("That is the first part. Okay then, here it comes.")[0]
    assert asked.pause_after > told.pause_after                  # room to answer after a question


def test_styles_change_pace_pauses_and_breaths():
    long_reply = ("I looked at the logs from last night and the job failed twice because the disk was nearly full. "
                  "After I cleared the cache it ran again and finished in about four minutes without any errors at "
                  "all. Tomorrow's run should be fine, but I'd keep an eye on the disk for the next few days.")
    warm, calm, lively = (plan_speech(long_reply, style_key=key) for key in ("warm", "calm", "energetic"))
    assert any(segment.breath_before for segment in warm) and not warm[0].breath_before
    assert not any(segment.breath_before for segment in calm)
    assert calm[0].speed < warm[0].speed < lively[0].speed
    assert calm[0].pause_after > warm[0].pause_after > lively[0].pause_after
    assert expression.style_from_words("be calm and professional") == "calm"
    assert expression.style("nonsense").key == "warm"


def test_laughs_and_sighs_become_sound_not_words():
    plan = plan_speech("Haha (laughs) fair enough! *sighs* Okay, one more try.")
    assert plan[0].text == "Haha, fair enough!" or plan[0].text.lower().startswith("haha")
    assert "laugh" not in " ".join(s.text for s in plan).lower()
    assert plan[1].sigh_before and "sigh" not in plan[1].text
    breath = expression.breath_sound(24000)
    assert 0 < np.sqrt(np.mean(breath ** 2)) < 0.01 and len(breath) == int(24000 * 0.24)


def test_pronunciations_built_in_and_taught_by_him(tmp_path):
    assert pronounce("HAYAT runs the AI on the GPU, e.g. at night.") == \
        "Hayaat runs the A.I. on the G.P.U., for example at night."
    assert pronounce("ai bhai, kya scene hai") == "ai bhai, kya scene hai"  # Hinglish "ai" is not an acronym
    assert plan_speech("It runs on the GPU.")[0].text == "It runs on the G.P.U."  # not "G.P.U.."
    store = Pronunciations(tmp_path / "pronunciations.json")
    store.teach("Mohsin", "Moh-sin")
    store.teach("hayat", "huh-yaat")
    lexicon = store.lexicon()
    assert pronounce("Hi mohsin, this is Hayat.", lexicon) == "Hi Moh-sin, this is huh-yaat."
    try:
        store.teach("", "x")
        raise AssertionError("an empty word must be refused")
    except ValueError:
        pass


def test_acknowledgments_vary_and_fit_the_request():
    ack = Acknowledger()
    assert ack.kind("open notepad") == "action"
    assert ack.kind("what's the weather in hyderabad") == "lookup"
    assert ack.kind("explain how vaccines train the immune system") == "think"
    said = [ack.pick("explain how vaccines work") for _ in range(6)]
    assert all(a != b for a, b in zip(said, said[1:])) and "Working on it." not in said


def test_a_thought_that_trails_off_is_waited_for():
    assert sounds_unfinished("so I was thinking about the, um")
    assert sounds_unfinished("can you check the weather and")
    assert not sounds_unfinished("what time is it")
    assert not sounds_unfinished("open notepad")
    assert join_turn("so I was thinking about the, um", "trip to Goa next month") == \
        "so I was thinking about the trip to Goa next month"


class _FakeStream:
    def __init__(self):
        self.blocks = []

    def write(self, block):
        self.blocks.append(np.asarray(block).ravel().copy())

    def stop(self):
        pass

    def close(self):
        pass


def _engine(render_seconds=0.0):
    from app.voice.levels import PlaybackEnvelope
    from app.voice.tts import StreamingSpeech

    class Engine(StreamingSpeech):
        speed, volume, output_device = 1.0, 1.0, None

        def __init__(self):
            self._stop = threading.Event()
            self.envelope = PlaybackEnvelope()
            self.stream = _FakeStream()
            self.rendered = []

        def _render(self, text, speed):
            time.sleep(render_seconds)
            self.rendered.append((text, speed))
            return np.full(int(24000 * 0.5), 0.1, dtype=np.float32), 24000

        def _open_stream(self, rate):
            return self.stream

    return Engine()


def test_speech_is_rendered_and_played_sentence_by_sentence_with_the_planned_gaps(monkeypatch):
    from app.voice import expression

    monkeypatch.setattr(expression, "RECENT", expression._Recent())   # no mood left by a chat in an earlier test
    engine = _engine()
    engine.style = "calm"
    played = engine.speak_planned("Okay. That took a while. Done now?")
    assert [text for text, _ in engine.rendered] == ["Okay.", "That took a while.", "Done now?"]
    plan = plan_speech("Okay. That took a while. Done now?", style_key="calm")
    expected = sum(int(24000 * 0.5) + int(24000 * segment.pause_after) for segment in plan)
    assert len(played) == expected
    assert played[int(24000 * 0.5) + 10] == 0.0  # silence after the first sentence


def test_stop_ends_speech_quickly_mid_reply():
    engine = _engine(render_seconds=0.05)
    worker = threading.Thread(target=engine.speak_planned, args=("One. Two. Three. Four. Five. Six.",))
    worker.start()
    time.sleep(0.15)
    engine._stop.set()
    worker.join(timeout=1.0)
    assert not worker.is_alive() and len(engine.rendered) < 6


def test_piper_voice_switch_reaches_the_worker_process(tmp_path):
    from app.voice.tts import IsolatedPiperTTS

    for name in ("en_US-lessac-high", "en_US-ryan-high"):
        (tmp_path / f"{name}.onnx").write_bytes(b"model")
    engine = IsolatedPiperTTS({"voice": "en_US-lessac-high", "voice_root": str(tmp_path)})
    engine.use_voice("en_US-ryan-high")
    assert engine._synth.config["model_path"].endswith("en_US-ryan-high.onnx")


def test_kokoro_takes_piper_voice_names_and_falls_back_to_piper_when_absent(tmp_path):
    from app.voice.tts import IsolatedPiperTTS, KokoroTTS, create_tts_provider

    engine = KokoroTTS({"kokoro": {"root": str(tmp_path)}})
    assert engine.voice_name == "af_heart" and not engine.installed
    engine.use_voice("en_US-ryan-high")
    assert engine.voice_name == "am_michael"
    try:
        engine.use_voice("en_GB-something")
        raise AssertionError("an unknown voice must be refused")
    except ValueError:
        pass
    fallback = create_tts_provider({"provider": "kokoro", "kokoro": {"root": str(tmp_path)},
                                    "voice_root": str(tmp_path)})
    assert isinstance(fallback, IsolatedPiperTTS)


def _manager(said, transcript_rest=""):
    from app.voice.manager import VoiceManager

    manager = VoiceManager.__new__(VoiceManager)
    manager.config = {"progress_speech": {"after_seconds": 0.05}, "vad": {}}
    manager.muted = False
    manager.acknowledger = Acknowledger()
    manager.tts = SimpleNamespace(speak=said.append, is_speaking=False)
    manager.cancellation = SimpleNamespace(shutdown=threading.Event())
    manager.mode_changed = threading.Event()
    manager.recorder = SimpleNamespace(record_until_silence=lambda *a: SimpleNamespace(samples=[1] if transcript_rest
                                                                                         else []))
    manager.transcribe = lambda audio: SimpleNamespace(text=transcript_rest)
    manager._log = lambda *a, **k: None
    return manager


def test_slow_requests_get_a_short_acknowledgment_and_quick_talk_gets_none():
    said = []
    manager = _manager(said)
    manager._acknowledge_later("what's the weather in hyderabad tomorrow").join()
    assert said and said[0] in expression._ACKS["lookup"]
    said.clear()
    manager._acknowledge_later("haha nice").join()
    assert said == []
    timer = manager._acknowledge_later("explain how vaccines work")
    timer.cancel()  # the answer came first
    time.sleep(0.1)
    assert said == []


def test_voice_waits_for_the_rest_of_a_thought():
    manager = _manager([], transcript_rest="trip to Goa next month")
    assert manager._finish_turn("so I was thinking about the, um") == \
        "so I was thinking about the trip to Goa next month"
    assert manager._finish_turn("what time is it") == "what time is it"


def test_style_and_pronunciation_commands_are_kept(tmp_path):
    from app.intent.router import IntentRouter
    from app.voice.preferences import VoicePreferences
    from tests.test_assistant_service import runtime

    router = IntentRouter()
    assert router.route("be calm and professional").entities == {"style": "calm"}
    assert router.route("warm and conversational").entities == {"style": "warm"}
    assert router.route("expressive and energetic mode").entities == {"style": "energetic"}
    assert router.route("pronounce Mohsin as Moh-sin").entities == {"word": "Mohsin", "sound": "Moh-sin"}
    assert router.route("say hello like a pirate").control is None
    assert router.route("I am calm now").control is None
    rt = runtime(tmp_path)
    rt.voice = None
    reply = rt.assistant.handle("be calm and professional").display_response
    assert "Calm and professional" in reply
    assert VoicePreferences(tmp_path / "voice-preferences.json").load().get("style") == "calm" or \
        VoicePreferences(__import__("pathlib").Path(rt.memory.path).parent / "voice-preferences.json").load()["style"] \
        == "calm"
    reply = rt.assistant.handle("pronounce Mohsin as Moh-sin").display_response
    assert "Moh-sin" in reply
    taught = Pronunciations(__import__("pathlib").Path(rt.memory.path).parent / "pronunciations.json").taught()
    assert taught == {"Mohsin": "Moh-sin"}


def test_replies_are_written_for_his_mood_and_his_chosen_style(tmp_path):
    from app.agent.conversation import ConversationService, _thread_anchor
    from app.memory.database import MemoryDatabase
    from app.models.base import ModelResponse
    from app.voice.preferences import VoicePreferences

    seen = []

    class Model:
        name = "stub"

        def generate(self, messages, **kwargs):
            seen.append(list(messages))
            return ModelResponse("Yeah, you've been at this a while. Leave it here, or finish one small thing?",
                                 "stub", "stub")

    memory = MemoryDatabase(tmp_path / "conversation.db"); memory.initialize()
    VoicePreferences(tmp_path / "voice-preferences.json").save(style="calm")
    chat = ConversationService(Model(), memory, "mood")
    chat.reply("I'm tired of working on this project", modes=["FAST"])
    system = " ".join(item.content for item in seen[0] if item.role == "system")
    assert "tired or worn out" in system and "calm and professional" in system
    anchor = _thread_anchor("idk maybe I should just quit", [
        {"role": "user", "content": "ugh my manager yelled at me in front of everyone today"},
        {"role": "assistant", "content": "Ouch."},
        {"role": "user", "content": "and the worst part is it wasn't even my fault"}])
    assert "manager yelled" in anchor and "never ask which thing he means" in anchor
    assert _thread_anchor("hello", []) == ""


def test_curveball_moods_negation_resolution_last_clause_and_other_people():
    """Each case below was read wrongly before the second pass (2026-11-12)."""
    cases = {
        "I'm not tired, just bored": "bored",                        # not tired; bored is what he is
        "I'm not sad anymore": "neutral",
        "no longer worried about it": "neutral",
        "I was worried but it worked out": "neutral",
        "I'm happy but exhausted": "tired",                          # the last thing he says about himself
        "I've never been so happy": "happy",                         # "never" that is emphasis, not negation
        "my sister is really sad, her cat died": "for_someone",      # her sadness, not his
        "he is so excited about the trip": "for_someone_good",
        "my mom is worried about me and I'm stressed too": "anxious",
        "it worked!! finally": "excited",
        "I don't get it": "confused",
    }
    assert {text: read_feeling(text).name for text in cases} == cases
    assert "do not say he sounds sad" in read_feeling("my sister is really sad").note


def test_curveball_turn_ends_finished_questions_are_not_waited_on():
    for finished in ("what are you thinking about", "who are you talking to", "what do you think of that",
                     "What is it for?", "turn off the lights."):
        assert not sounds_unfinished(finished), finished
    for trailing in ("so I was going to", "Can you check the weather and", "I bought milk and.",
                     "what is the weather and um", "open the"):
        assert sounds_unfinished(trailing), trailing


def test_curveball_sentences_abbreviations_domains_ellipses():
    plan = plan_speech("Well... I guess so. Visit x.com now. Call me at 9:30 a.m. on Jan. 5, okay? "
                       "The U.S. economy grew 2.5% vs. 1.9% expected. Bring pens, paper etc. Then we start.")
    assert [s.text for s in plan] == ["Well...", "I guess so.", "Visit x.com now.",
                                      "Call me at 9:30 a.m. on Jan. 5, okay?",
                                      "The U.S. economy grew 2 point 5% versus 1 point 9% expected.",
                                      "Bring pens, paper et cetera", "Then we start."]
    assert plan[0].pause_after > plan[1].pause_after  # an ellipsis is a longer pause


def test_curveball_commands_that_only_look_like_style_or_pronunciation():
    from app.intent.router import IntentRouter

    router = IntentRouter()
    for not_a_command in ("say it as a poem", "say that as a list", "say hello as a pirate",
                          "pronounce it as you like", "I want to be calm", "how can I be more professional in meetings?",
                          "be warm to my friends", "be more professional in meetings"):
        assert router.route(not_a_command).control not in {"SPEAKING_STYLE", "PRONOUNCE"}, not_a_command
    assert router.route("hayat, be calm and professional").entities == {"style": "calm"}
    assert router.route("Jarvis talk more energetic").entities == {"style": "energetic"}
    assert router.route("say Jarvis as Jar-vis").entities == {"word": "Jarvis", "sound": "Jar-vis"}


def test_the_start_of_the_prompt_is_identical_between_quick_and_ordinary_turns(tmp_path):
    """The model server reuses an unchanged prompt start. "Give a compact direct answer under 100 words" in the middle
    of the identity prompt broke that on every switch between quick talk and a question: 0 cached tokens and 6 s of
    reading before the first word (measured 2026-11-12), against 1 s when the start was unchanged."""
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase
    from app.models.base import ModelResponse

    seen = []

    class Model:
        name, model = "stub", "stub"

        def generate(self, messages, **kwargs):
            seen.append(list(messages))
            return ModelResponse("Sure.", "stub", "stub")

    memory = MemoryDatabase(tmp_path / "cache.db"); memory.initialize()
    chat = ConversationService(Model(), memory, "cache")
    chat.reply("haha nice", modes=["FAST"])
    quick = seen[-1]
    chat.reply("how does a fridge keep things cold?", modes=["BALANCED"])
    ordinary = seen[-1]
    assert quick[0].content == ordinary[0].content
    assert quick[1].content == ordinary[1].content            # the capability list
    # The standing rules too (2026-11-15): when they began with the length hint and ended with the clock, their ~800
    # tokens were read again on most turns, 6.4 s before a one-word answer.
    assert quick[2].content == ordinary[2].content and quick[2].content.startswith("How to answer every message:")
    assert "under 100 words" in quick[3].content and "under 100 words" not in ordinary[3].content
    assert all("current local date and time" not in quick[index].content for index in range(3))  # changes each minute
    assert "current local date and time" in quick[3].content


def test_the_standing_rules_hold_the_same_words_whatever_the_subject(tmp_path):
    from app.agent.conversation import ConversationService
    from app.agent.response_guidance import STANDING_GUIDANCE, guidance, turn_guidance
    from app.memory.database import MemoryDatabase
    from app.models.base import ModelResponse

    seen = []

    class Model:
        name, model = "stub", "stub"

        def generate(self, messages, **kwargs):
            seen.append(list(messages))
            return ModelResponse("Sure.", "stub", "stub")

    memory = MemoryDatabase(tmp_path / "rules.db"); memory.initialize()
    chat = ConversationService(Model(), memory, "rules")
    for text in ("Should I invest my savings in index funds?", "What is the area of a circle of radius 2?",
                 "Who won the last election in France?"):
        chat.reply(text, modes=["BALANCED"])
    starts = {tuple(message.content for message in prompt[:3]) for prompt in seen}
    assert len(starts) == 1                                    # one shared start for three different subjects
    turn = [next(message.content for message in prompt if message.content.startswith("For this turn:"))
            for prompt in seen]
    assert "For finance/economics" in turn[0] and "For geometry/physics" in turn[1] and "For politics/news" in turn[2]
    question = "Is inflation bad for my savings?"
    assert guidance(question, {"DEEP"}) == STANDING_GUIDANCE + turn_guidance(question, {"DEEP"})


def test_the_prompt_start_is_primed_as_soon_as_the_brain_loads(monkeypatch, tmp_path):
    """The server's cache is empty when the service starts: the first reply after start-up read its whole prompt (about
    3,800 tokens, ~18 s here). The preload now primes the exact start an ordinary reply will send."""
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase
    from app.models import prompt_cache
    from app.models.base import ModelResponse
    from app.models.prompt_cache import PromptPrimer
    from app.resource_control import ResourceController

    seen = []

    class Model:
        name, model = "stub", "stub"

        def generate(self, messages, **kwargs):
            seen.append(list(messages))
            return ModelResponse("Tokyo.", "stub", "stub")

    memory = MemoryDatabase(tmp_path / "prime.db"); memory.initialize()
    chat = ConversationService(Model(), memory, "prime")
    chat.abilities_supplier = lambda: "Offer follow-up actions only within HAYAT's real abilities: chat. "
    chat.reply("What is the capital of Japan?", modes=["BALANCED"])
    start = chat.prompt_start()
    # With the runtime's abilities note the areas are in the standing rules: identity and rules are the whole start.
    assert len(start) == 2 and start[1]["content"].startswith("How to answer every message:")
    assert start == [{"role": message.role, "content": message.content} for message in seen[-1][:2]]
    assert seen[-1][2].content.startswith("For this turn:")

    monkeypatch.setenv("HAYAT_PROMPT_PRIMING", "1")
    sent = []
    primer = PromptPrimer(poster=lambda url, body: sent.append((url, body)) or SimpleNamespace(status_code=200))
    monkeypatch.setattr(prompt_cache, "PRIMER", primer)
    assert primer.prime_start("http://local", "hayat:latest", start, num_ctx=16384, keep_alive="30m") is True
    assert sent[0][0] == "http://local/api/chat" and sent[0][1]["messages"][:2] == start
    assert sent[0][1]["options"] == {"num_ctx": 16384, "num_predict": 1, "temperature": 0}
    assert primer.prime_start("http://local", "hayat:latest", start, num_ctx=16384) is False   # already primed
    assert primer.prime_start("http://local", "hayat:latest", start[:2], num_ctx=16384) is False  # not a start
    assert len(sent) == 1

    provider = SimpleNamespace(name="ollama", model="hayat:latest", base_url="http://local", keep_alive="30m",
                               num_ctx=16384)
    loads = []
    runtime = SimpleNamespace(model=provider, conversation=chat,
                              model_resources=SimpleNamespace(can_load=lambda name: {"allowed": True}))
    fresh = PromptPrimer(poster=lambda url, body: sent.append((url, body)) or SimpleNamespace(status_code=200))
    monkeypatch.setattr(prompt_cache, "PRIMER", fresh)
    controller = ResourceController.__new__(ResourceController)
    controller.runtime = runtime
    controller.preload_brain(poster=lambda url, **kwargs: loads.append(url), wait=True)
    assert loads == ["http://local/api/generate"]                     # the brain loads first ...
    assert sent[-1][1]["messages"][:2] == start and fresh.primes == 1  # ... then its prompt start is read


def test_the_shared_prompt_start_is_primed_when_idle_and_only_after_something_erased_it(monkeypatch):
    """Measured 2026-11-12: the brain re-read its whole prompt every turn (0 reused, 5-6 s) because its cache
    checkpoints sat near the end of each prompt; priming the shared start made 2,392 tokens reusable (2.0 s)."""
    from app.models import prompt_cache
    from app.models.prompt_cache import PromptPrimer, conversation_start

    monkeypatch.setattr(prompt_cache, "IDLE_SECONDS", 0.05)
    monkeypatch.setenv("HAYAT_PROMPT_PRIMING", "1")
    sent = []
    primer = PromptPrimer(poster=lambda url, body: sent.append(body) or SimpleNamespace(status_code=200))
    conversation = {"model": "hayat:latest", "keep_alive": "30m", "options": {"num_ctx": 16384}, "messages": [
        {"role": "system", "content": "You are HAYAT ..."}, {"role": "system", "content": "What you can do on this machine: x"},
        {"role": "system", "content": "How to answer every message: Understand the outcome."},
        {"role": "system", "content": "For this turn: Give a compact direct answer."}, {"role": "user", "content": "hi"}]}
    review = {"model": "hayat:latest", "messages": [{"role": "system", "content": "You are HAYAT's skeptical evaluator"},
                                                     {"role": "user", "content": "{}"}]}
    assert conversation_start(conversation["messages"]) == conversation["messages"][:3]
    assert conversation_start(review["messages"]) is None
    old_layout = conversation["messages"][:2] + conversation["messages"][3:]
    assert conversation_start(old_layout) is None             # no standing rules: not a conversation prompt
    # The runtime sends the areas inside the standing rules (its abilities note), so its start has no separate list.
    runtime_layout = conversation["messages"][:1] + conversation["messages"][2:]
    assert conversation_start(runtime_layout) == runtime_layout[:2]

    def turn(payload):
        primer.before("http://local", payload)
        primer.after("http://local", payload)
        time.sleep(0.2)

    turn(conversation)                       # first turn: nothing primed yet -> prime once when idle
    assert len(sent) == 1 and sent[0]["messages"][:3] == conversation["messages"][:3]
    assert primer.status()["http://local hayat:latest"]["primed"] is True
    assert sent[0]["options"] == {"num_ctx": 16384, "num_predict": 1, "temperature": 0}  # same window: no reload
    turn(conversation)                       # a turn with the same start keeps the checkpoint: no priming
    assert len(sent) == 1
    turn(review)                             # a different start erases it -> primed again when idle
    assert len(sent) == 2
    primer.before("http://local", conversation)   # he is mid-request: priming never interrupts
    time.sleep(0.2)
    assert len(sent) == 2
    primer.after("http://local", conversation)
