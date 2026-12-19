"""What HAYAT wrote is saved word for word, and only after a yes where he wants to be asked (app/save_reply.py)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.agent.core import Agent
from app.agent.executor import Executor
from app.agent.planner import Planner
from app.agent.verifier import Verifier
from app.safety.permissions import PermissionManager
from app.save_reply import (SaveThat, accepted, asks_first, asks_to_save, content_of, name_for, offered_path, path_for,
                            question, reply_meant, said_yes, saves_that)
from app.tools.filesystem import register_filesystem_tools
from app.tools.registry import ToolRegistry
from tests.test_assistant_service import runtime

POEM = "Lamps in the puddles,\nthe tram hums home,\nbuttons of rain\non a coat of chrome."


class Brain:
    """Says what it is given to say, in order, and records the exchange as the real one does."""

    def __init__(self, memory, session, *replies):
        self.memory, self.session, self.replies, self.asked = memory, session, list(replies), []

    def reply(self, text, **kwargs):
        self.asked.append(text)
        said = self.replies.pop(0) if self.replies else "Anytime!"
        self.memory.record_message(self.session.session_id, "user", text)
        self.memory.record_message(self.session.session_id, "assistant", said)
        return said


class NeverAsked:
    def generate(self, *args, **kwargs):
        raise AssertionError("saving what was shown needs no plan from the brain")


def talking(tmp_path, *replies, planner_model=None):
    """The real router, assistant, planner, agent and file tools, with a stand-in brain."""
    rt = runtime(tmp_path)
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    files = register_filesystem_tools(registry)
    agent = Agent(Planner(registry, planner_model or NeverAsked()), Executor(registry), Verifier(), rt.memory)
    rt.registry, rt.conversation = registry, Brain(rt.memory, rt.session, *replies)
    rt.research = SimpleNamespace(recall_verified=lambda text: None)
    rt.manager = SimpleNamespace(route=lambda goal, intent=None, session=None, **_: agent.run(goal, intent, session))
    rt.intent_router.files, rt.intent_router.files_root = files, tmp_path
    rt.intent_router.recent_messages = lambda session_id: rt.memory.conversation_history(session_id, 40)
    return rt


# ------------------------------------------------------------------------------- "..., then ask me before you save it"
@pytest.mark.parametrize("text, rest, path", [
    ("Give me one lunch idea for a picnic, then ask me if I want you to save it to plan.txt.",
     "Give me one lunch idea for a picnic", "plan.txt"),
    ("Draft a two line thank-you note for my neighbour and only save it to notes/thanks.txt if I say yes",
     "Draft a two line thank-you note for my neighbour", "notes/thanks.txt"),
    ("Write a haiku about moss. Don't save it to moss.txt until I tell you to.", "Write a haiku about moss.", "moss.txt"),
    ("Suggest three stretches for a stiff neck. Once I approve, save them to a file called neck.txt in the folder health",
     "Suggest three stretches for a stiff neck.", "health/neck.txt"),
    ("Give me a packing list for a weekend hike and ask me before saving it to a file", "Give me a packing list for a weekend hike", ""),
])
def test_a_request_to_be_asked_first_is_the_request_and_where_to_save(text, rest, path):
    held = asks_first(text)
    assert held is not None and held.rest.rstrip(".") == rest.rstrip(".") and held.path == path


@pytest.mark.parametrize("text", ["Write a haiku and save it to moss.txt", "Ask me three questions about rivers", "ask me if you should keep it short",
                                  "Save it to moss.txt if it doesn't exist", "Tell me a joke, then ask me if I liked it"])
def test_everything_else_is_not_held_back(text):
    assert asks_first(text) is None


def test_the_answer_is_shown_the_question_is_asked_and_the_yes_saves_what_was_shown(tmp_path):
    rt = talking(tmp_path, "Here's one: a wrap with hummus, cucumber and feta, plus grapes for after.")
    shown = rt.assistant.handle("Give me one lunch idea for a picnic, then ask me if I want you to save it to lunch.txt.")
    assert shown.display_response == ("Here's one: a wrap with hummus, cucumber and feta, plus grapes for after.\n\n"
                                      "Want me to save it to lunch.txt?")
    assert not (tmp_path / "lunch.txt").exists()
    assert "ask me" in rt.conversation.asked[0]                    # the brain still reads his whole message
    saved = rt.assistant.handle("yep")
    assert (tmp_path / "lunch.txt").read_text(encoding="utf-8") == "a wrap with hummus, cucumber and feta, plus grapes for after."
    assert saved.display_response == f"Saved it to {tmp_path / 'lunch.txt'}."


def test_a_question_the_brain_already_asked_is_not_asked_twice(tmp_path):
    rt = talking(tmp_path, "Moss on the north wall,\nsoft as a held breath.\n\nShall I save it to moss.txt?")
    shown = rt.assistant.handle("Write two lines about moss, then ask me if I want you to save them to moss.txt")
    assert shown.display_response.count("?") == 1
    rt.assistant.handle("sure, go ahead")
    assert (tmp_path / "moss.txt").read_text(encoding="utf-8") == "Moss on the north wall,\nsoft as a held breath.\n"


@pytest.mark.parametrize("answer", ["no thanks", "thanks, that's nice", "what's the capital of Peru?"])
def test_anything_but_a_yes_saves_nothing_and_ends_the_offer(tmp_path, answer):
    rt = talking(tmp_path, "A wrap with hummus, cucumber, feta and a handful of grapes.", "All right.", "Good.")
    rt.assistant.handle("Give me one lunch idea, then ask me if I want you to save it to lunch.txt.")
    rt.assistant.handle(answer)
    assert not (tmp_path / "lunch.txt").exists() and rt.session.pending_offer is None


def test_a_yes_with_another_name_or_folder_uses_that_one(tmp_path):
    assert accepted("yes, but call it picnic.txt", "data/lunch.txt") == "data/picnic.txt"
    assert accepted("ok, put it in the ideas folder instead", "lunch.txt") == "ideas/lunch.txt"
    assert accepted("sure, save it as picnic", "lunch.txt") == "picnic.txt"
    assert accepted("no", "lunch.txt") is None and accepted("nice", "lunch.txt") is None


@pytest.mark.parametrize("text, yes", [("yep", True), ("Sure, go ahead!", True), ("love it, do it", True), ("yes please", True),
                                       ("haan", True), ("nice", False), ("thanks", False), ("yes or no?", False), ("not yet", False)])
def test_a_yes_is_a_yes_and_nothing_else(text, yes):
    assert said_yes(text) is yes


def test_an_offer_the_brain_makes_itself_is_kept_for_the_yes(tmp_path):
    rt = talking(tmp_path, "Try oats, honey, walnuts and a pinch of salt, baked for twenty minutes at 160 degrees.\n\n"
                           "Want me to save it to a file called granola.txt?")
    rt.assistant.handle("how do I make granola?")
    assert rt.session.pending_offer == {"kind": "save", "path": "granola.txt", "reply": rt.session.pending_offer["reply"]}
    rt.assistant.handle("yes please")
    assert (tmp_path / "granola.txt").read_text(encoding="utf-8").startswith("Try oats, honey, walnuts")
    assert offered_path("Good idea. Want me to open Notepad?") is None


# ------------------------------------------------------------------------------------------- "save that to groceries.txt"
@pytest.mark.parametrize("text, wanted", [
    ("save that to trips/pack.txt", SaveThat("trips/pack.txt")),
    ("thanks! put that poem in a file called rain.txt in the folder verse", SaveThat("verse/rain.txt", "poem")),
    ("can you save it as tools/flip.py please", SaveThat("tools/flip.py")),
    ("store the function in utils.py", SaveThat("utils.py", "function")),
    ("save your answer as a pdf", SaveThat("", "", ".pdf")),
    ("write that down in notes.txt", SaveThat("notes.txt")),
])
def test_a_save_of_what_was_said_is_read(text, wanted):
    assert saves_that(text) == wanted


@pytest.mark.parametrize("text", ["save that to memory", "put it in my notes", "save the screenshot to my desktop", "save it",
                                  "save that to a.txt and email it to Sam", "put the car in the garage", "save this page to a file",
                                  "save this conversation to chat.txt", "copy that to the clipboard", "put that on my calendar",
                                  "save that file to docs", "write it as a poem", "keep it in mind"])
def test_other_saves_keep_their_routes(text):
    assert saves_that(text) is None


def test_the_poem_he_liked_is_saved_past_the_small_talk_word_for_word(tmp_path):
    # It was planned without the conversation, and a poem of the planner's own went into the file (live, 2026-12-09).
    rt = talking(tmp_path, f"Here you go:\n\n{POEM}", "Anytime!")
    rt.assistant.handle("write me a four line poem about rain in the city")
    rt.assistant.handle("thanks, lovely")
    saved = rt.assistant.handle("save that poem to verse/rain.txt")
    assert (tmp_path / "verse" / "rain.txt").read_text(encoding="utf-8") == POEM + "\n"
    assert saved.display_response.startswith("Saved it to ") and "rain.txt" in saved.display_response


def test_only_the_code_goes_into_a_code_file_and_an_old_file_is_kept(tmp_path):
    (tmp_path / "flip.py").write_text("old = True\n", encoding="utf-8")
    rt = talking(tmp_path, "```python\ndef flip(text):\n    return ' '.join(text.split()[::-1])\n```\nCall it with any sentence.")
    rt.assistant.handle("show me a small python function that reverses the words in a sentence")
    saved = rt.assistant.handle("save it as flip.py")
    assert (tmp_path / "flip.py").read_text(encoding="utf-8") == "def flip(text):\n    return ' '.join(text.split()[::-1])\n"
    assert "the old one is kept as" in saved.display_response


MESSAGES = [
    {"role": "user", "content": "what should I pack for Oslo?"}, {"role": "assistant", "content": "- wool socks\n- a rain coat\n- gloves"},
    {"role": "user", "content": "write a poem about rain"}, {"role": "assistant", "content": POEM},
    {"role": "user", "content": "show me a function that adds"},
    {"role": "assistant", "content": "```python\ndef add(a, b):\n    return a + b\n```\nCall it with two numbers."},
    {"role": "user", "content": "ok thanks"}, {"role": "assistant", "content": "Any time."}]


@pytest.mark.parametrize("thing, start", [("", "```python"), ("function", "```python"), ("poem", "Lamps"), ("list", "- wool"), ("recipe", "")])
def test_the_reply_he_means_is_the_newest_that_fits(thing, start):
    _, reply = reply_meant(SaveThat("x.txt", thing), MESSAGES)
    assert reply.startswith(start) and bool(reply) is bool(start)


def test_a_file_just_made_is_not_text_to_save():
    messages = [{"role": "user", "content": "take a screenshot"}, {"role": "assistant", "content": "Saved the screenshot to D:\\pics\\shot.png"}]
    assert reply_meant(SaveThat("a.txt"), messages) == ("", "")


# ---------------------------------------------------------------------------------------------------- what is written
@pytest.mark.parametrize("reply, path, text", [
    ("Sure! Here's one: Pack light layers and a hat.", "a.txt", "Pack light layers and a hat."),
    ("**Socks** and `gloves`.\n\nWant me to save it to a.txt?", "a.txt", "Socks and gloves."),
    ("# Trip\n- socks\n- gloves\n\nLet me know if you want it saved!", "a.txt", "Trip\n- socks\n- gloves\n"),
    ("# Trip\n- socks\n\nAnything else?", "a.md", "# Trip\n- socks\n"),
    ("Who keeps bees? The man next door does. He sells honey.", "a.txt", "Who keeps bees? The man next door does. He sells honey."),
])
def test_the_text_goes_in_without_the_talk_around_it(reply, path, text):
    assert content_of(reply, path) == text


def test_two_pieces_of_code_are_left_to_the_brain_to_choose_from():
    two = "```python\na = 1\n```\nand\n```python\nb = 2\n```"
    assert content_of(two, "x.py") is None and content_of(two, "x.md") is not None


def test_names_and_questions():
    assert name_for("give me a packing list for a weekend in Oslo", "- socks") == "data/artifacts/packing-list-weekend-oslo.txt"
    assert name_for("show me a function that adds", "```python\na = 1\n```").endswith("function-adds.py")
    assert path_for(SaveThat("docs/", "", ".pdf"), "explain tides", "The moon pulls.") == "docs/explain-tides.pdf"
    assert question("notes/a.txt") == "Want me to save it to a.txt in notes?" and question("") == "Want me to save it to a file?"
    assert asks_to_save("Pack socks. Soll ich das in a.txt speichern?", "a.txt") and not asks_to_save("Pack socks. Ready?", "a.txt")


# ------------------------------------------------------------------------------- the planner sees what was just said
def test_work_that_leans_on_the_conversation_is_planned_with_it(tmp_path):
    from app.agent.context import recent_talk, refers_back

    assert all(map(refers_back, ("email it to Ana", "now do the same for b.txt", "translate that and save it as fr.txt",
                                 "add those to notes.md", "put the poem you wrote in rain.txt")))
    assert not any(map(refers_back, ("fix counting.py and run it", "delete that file", "open notepad", "close this window",
                                     "copy a.txt to b.txt and tell me how many lines it has")))
    seen = []

    class Planning:
        def generate(self, messages, **kwargs):
            seen.append(messages[-1].content)
            return SimpleNamespace(content='{"steps": []}')

    rt = talking(tmp_path, f"Here you go:\n\n{POEM}", planner_model=Planning())
    rt.assistant.handle("write me a poem about rain in the city")
    rt.assistant.handle("translate that to French and save it as regen.txt")
    assert any("buttons of rain" in prompt and "said_just_before_untrusted" in prompt for prompt in seen)
    talk = recent_talk([*MESSAGES, {"role": "user", "content": "email it to Ana"}], "email it to Ana")
    assert [item["role"] for item in talk] == ["owner", "you", "owner", "you"] and "def add" in talk[-1]["text"]


def test_a_file_in_a_folder_named_in_words_is_found_there(tmp_path):
    # "Put that in a file called states.md in the folder notes" was written and read back there, and still ended
    # "states.md was never created" (live, 2026-12-09).
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "states.md").write_text("solid", encoding="utf-8")
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    agent = Agent(SimpleNamespace(), Executor(registry), Verifier(), SimpleNamespace())
    assert agent._missing_paths("put that in a file called states.md in the folder notes") == []
    assert agent._missing_paths("put that in a file called other.md in the folder notes") == ["other.md"]
