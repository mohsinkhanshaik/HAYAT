"""The face is discoverable and chat reactions use the real animation layers."""
from types import SimpleNamespace

import pytest

from app.avatar import chat
from app.avatar.animation import Cue, DEFAULT_SETTINGS, FaceAnimator
from app.avatar.director import Director
from app.avatar.library import BY_NAME
from app.assistant import AssistantService


@pytest.mark.parametrize("text,name", [("Smile", "Happy"), ("Can you wink?", "Wink"),
                                      ("Nod", "Nod (yes)"), ("Shake your head", "Shake (no)"),
                                      ("Show a curious expression", "Curious"), ("reset your face", "release")])
def test_commands_address_real_presets(text, name):
    command = chat.request(text)
    assert command["tool"] == "avatar_expression" and command["arguments"]["name"] == name
    assert name in BY_NAME or name == "release"


@pytest.mark.parametrize("text", ["Don't smile", "She said 'wink'", "What does a smile mean?",
                                  "If you could smile, would you?", "Show a face in this photograph"])
def test_ordinary_text_is_not_a_face_action(text):
    assert chat.request(text) is None


def test_delivered_reply_reacts_without_speech_and_expires(monkeypatch, tmp_path):
    from app.avatar import director
    clock = [10.0]
    control = Director(tmp_path / "settings.json", clock=lambda: clock[0])
    monkeypatch.setattr(director, "DIRECTOR", control)
    AssistantService._express_reply(SimpleNamespace(display_response="Thank you for explaining."))
    state = control.state()
    assert state["chat"][0] == "Grateful" and state["speech"] is None
    animator = FaceAnimator([], seed=1)
    cue = Cue(direction=state)
    assert animator._expression_target(11, cue, DEFAULT_SETTINGS)[0] == "Grateful"
    assert animator._expression_target(11, cue, {**DEFAULT_SETTINGS, "chat_faces": False})[0] == "Calm"
    assert animator._expression_target(11, Cue(speaking=True, direction=state), DEFAULT_SETTINGS)[0] == "Calm"
    clock[0] = 19
    assert control.state()["chat"] is None


def test_manual_expression_and_spoken_sentence_keep_priority(tmp_path):
    control = Director(tmp_path / "settings.json", clock=lambda: 10)
    control.chat_reply("Thanks!")
    control.speech_face("Concerned", .5, start=10, end=15)
    animator = FaceAnimator([], seed=1)
    assert animator._expression_target(11, Cue(speaking=True, direction=control.state()), DEFAULT_SETTINGS)[0] == "Concerned"
    control.hold("Serious")
    assert animator._expression_target(11, Cue(direction=control.state()), DEFAULT_SETTINGS)[0] == "Serious"
    control.release()
    control.chat_reply("The file is saved.")
    assert control.state()["chat"] is None   # do not leave an earlier emotional reaction hanging


def test_status_does_not_claim_a_visible_or_built_face(monkeypatch):
    from app.avatar import asset
    from app.avatar_speech import ANIMATION
    monkeypatch.setattr(asset, "available", lambda: False)
    monkeypatch.setattr(ANIMATION, "watched", lambda: False)
    value = chat.status()
    assert not value["asset_ready"] and not value["view_recently_active"]
    assert value["expression_count"] == len(BY_NAME)


def test_account_capabilities_do_not_deny_registered_inbox_and_calendar():
    from app.capabilities import abilities_note, missing_abilities
    assert "read the owner's email inbox" not in missing_abilities(["account_read"])
    assert "read or change a calendar" not in missing_abilities(["account_read"])
    assert "granted scopes" in abilities_note(["account_read"])
    assert "read the owner's email inbox" in missing_abilities([])


def test_superseded_frame_cannot_confirm_a_new_command(tmp_path):
    control = Director(tmp_path / "settings.json", clock=lambda: 10)
    control.hold("Happy", .65)
    revision = control.state()["revision"]
    control.release()
    control.displayed(revision, b"old image")
    assert control.state()["displayed"] is None
    control.displayed(revision + 1, b"new image")
    receipt = control.state()["displayed"]
    assert receipt[0] == revision + 1 and len(receipt[1]) == 64


@pytest.mark.parametrize("text", ["I raised my eyebrows.", "I edited your image.", "I retrieved the live camera frame."])
def test_unexecuted_multimodal_claims_are_detected(text):
    from app.action_claims import unbacked_claims
    assert unbacked_claims(text)


def test_intensity_and_direct_controls_resolve_to_available_presets():
    for command in ("blink", "look left", "look up", "puff your cheeks", "raise your eyebrows", "tilt your head right"):
        assert chat.request(command)["arguments"]["name"] in BY_NAME
    assert chat.request("smile at 22 percent")["arguments"] == {"name": "Happy", "intensity": .22}


@pytest.mark.parametrize("text,arguments", [
    ("Hayat, can you smile for me please?", {"name": "Happy", "intensity": .65}),
    ("smile a little", {"name": "Happy", "intensity": .35}),
    ("give me a big smile", {"name": "Happy", "intensity": .9}),
    ("grin", {"name": "Toothy smile"}), ("frown", {"name": "Brow furrow"}),
    ("raise one eyebrow", {"name": "One brow raise"}), ("make a sad face", {"name": "Sad"}),
    ("look surprised", {"name": "Surprised"}), ("show me a curious expression", {"name": "Curious"}),
    ("can you nod?", {"name": "Nod (yes)"}), ("smile while you talk", {"name": "Happy", "intensity": .65, "speak": True}),
    ("talk while smiling on my laptop", {"name": "Happy", "intensity": .65, "speak": True}),
    ("look at me with your avatar", {"name": "Focused"}), ("put your face back to normal", {"name": "release"}),
    ("show me your thinking face", {"name": "Thinking"}), ("show me a wink", {"name": "Wink"}),
])
def test_requests_are_read_by_their_structure_not_from_a_list_of_sentences(text, arguments):
    # Until 2026-11-21 a few exact test sentences were special-cased; the parser now strips the address ("Hayat,"),
    # the politeness ("can you", "please"), the place ("on my laptop", "for me") and the strength, then names a preset.
    assert chat.request(text) == {"tool": "avatar_expression", "arguments": arguments}


@pytest.mark.parametrize("text", ["look up the weather in Paris", "make a website for my shop", "show me the files",
                                  "can you think about this problem", "laugh at my joke if it's funny", "look into it",
                                  "smile at 140%", "She said 'wink' twice",
                                  # Other commands' words, which the first structural reader took (full suite, 2026-11-21):
                                  "look up again", "look again", "look at me", "look at me again", "back to normal",
                                  "show me your thinking", "can you think?", "show me thinking"])
def test_requests_that_only_share_a_word_with_a_face_command_are_left_alone(text):
    assert chat.request(text) is None


def test_consciousness_questions_keep_their_own_answer_and_it_knows_the_face():
    from app import self_knowledge
    from app.intent.router import IntentRouter

    for question in ("are you conscious?", "are you self aware?", "do you experience anything?"):
        assert chat.feelings_question(question) is None
        assert IntentRouter().route(question).control == "SELF_EXPERIENCE"
    answer = self_knowledge.answer("SELF_EXPERIENCE", {}, None)
    assert "debated" in answer and "animated face" in answer and "not evidence of feelings" in answer


def test_status_questions_with_a_possessive_still_reach_the_face():
    assert chat.request("hayat's face status") == {"tool": "avatar_status", "arguments": {"list_expressions": False}}
    assert chat.request("what expressions can you make?")["arguments"] == {"list_expressions": True, "abilities": True}
    assert chat.request("What can your face do?")["arguments"] == {"list_expressions": False, "abilities": True}


#: Live, 2026-11-21: "Can you really feel happy, or is your face only an animation?" was read as "can you <ability>?",
#: missed the catalog and waited 69 s on the brain.
FEELINGS = [
    ("Can you really feel happy, or is your face only an animation?", "happy"),
    ("can you feel happy?", "happy"), ("can you feel pain?", "pain"), ("do you have feelings?", "feelings"),
    ("do you have emotions?", "emotions"), ("do you get lonely when I'm away?", "lonely"),
    ("can you be angry?", "angry"), ("Hayat, do you really feel anything?", "anything"),
    ("could you feel anything at all?", "anything"), ("can you feel happy or sad?", "happy"),
    ("are you alive or just a program?", "alive"), ("are you conscious, or is your face acting?", "conscious"),
    ("is your face real?", "face:real"), ("are your smiles fake?", "smiles:fake"),
    ("are your emotions real?", "feelings"), ("do you mean it when you smile?", "smile:mean"),
    ("is your face only an animation?", "face:animation"),
]


@pytest.mark.parametrize("text,feeling", FEELINGS)
def test_questions_about_its_feelings_reach_the_face_from_the_router(text, feeling):
    from app.intent.router import IntentRouter
    from app.session import SessionState

    assert chat.feelings_question(text) == feeling
    intent = IntentRouter().route(text, SessionState())
    assert intent.entities["avatar_command"] == {"tool": "avatar_status", "arguments": {"feeling": feeling}}


@pytest.mark.parametrize("text", [
    "can you get something for me?", "do you feel like pizza?", "can you feel the keyboard?",
    'She asked "can you feel happy?"', "if you could feel happy, what would make you happy?", "are you happy?",
    "how are you feeling?", "can you smile?", "I feel sad today", "my sister can't feel her legs",
    "can you check if the server is alive?", "is the camera real?", "do you have a face?"])
def test_other_questions_are_not_read_as_questions_about_its_feelings(text):
    assert chat.feelings_question(text) is None


class _Registry:
    def __init__(self):
        self.tools = {}

    def register(self, name, description, schema, risk, category, handler):
        self.tools[name] = (schema, handler)


@pytest.fixture
def face_tools(monkeypatch):
    real = chat.status
    monkeypatch.setattr(chat, "status", lambda: {**real(), "asset_ready": True,
                                                 "behaviours": {"blink": True, "hair": False, "fps": 30}})
    registry = _Registry()
    chat.register_tools(registry)
    return registry.tools


def test_the_feelings_answer_is_honest_and_offers_only_what_the_face_can_show(face_tools):
    schema, read = face_tools["avatar_status"]
    assert {"feeling", "abilities", "list_expressions"} <= set(schema["properties"])
    happy = read(feeling="happy")["message"]
    assert happy.startswith("Not the way a person does.") and "won't claim to feel happy" in happy
    assert '"look happy"' in happy and f"{len(BY_NAME)} expressions" in happy and "animations" in happy
    assert "I feel happy" not in happy and "I do feel" not in happy
    assert '"look' not in read(feeling="pain")["message"]                  # no face for pain is offered
    assert read(feeling="conscious")["message"].startswith("Nothing shows that I am conscious")
    real = read(feeling="face:real")["message"]
    assert real.startswith("It's a real 3D face") and "It has" in real and "What I do have" not in real
    assert read(feeling="feelings")["message"].count("to have them") == 1
    assert read(feeling="smile:mean")["message"].startswith("Not the way a person would.")


def test_what_the_face_can_do_names_its_groups_its_own_movements_and_how_to_ask(face_tools):
    from app.avatar.library import CATEGORIES

    message = face_tools["avatar_status"][1](abilities=True)["message"]
    assert all(category.lower() in message for category in CATEGORIES)
    assert "blinking" in message and "hair motion" not in message           # only the movements that are switched on
    assert '"smile at 40%"' in message and '"reset your face"' in message
    for example in ("smile", "look surprised", "wink", "nod", "smile at 40%", "talk while smiling", "reset your face"):
        assert chat.request(example), example                              # every example it offers really works


def test_the_whole_assistant_answers_the_feelings_question_without_the_model():
    import time

    from app.runtime import build_runtime

    runtime = build_runtime(use_model=False, start_background_services=False, safe_mode=True)
    try:
        started = time.perf_counter()
        reply = runtime.assistant.handle("Can you really feel happy, or is your face only an animation?")
        seconds = time.perf_counter() - started
    finally:
        runtime.close(reason="test finished")
    text = reply.display_response
    assert "won't claim to feel happy" in text and "animations" in text, text
    assert seconds < 20, seconds
