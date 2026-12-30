"""A rule's guess is doubted when the trained chooser finds another tool far likelier (app/intent/second_thought.py, app/tools/chooser.py)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.intent.second_thought import doubt
from app.tools import chooser as chooser_module
from app.tools.chooser import TALK, ToolChooser, fit, tidy
from tests.test_core_brain import assistant as assistant  # noqa: F401 (the fixture)
from tests.test_capabilities import runtime as runtime  # noqa: F401 (the fixture)

EARN = "i need to earn 600 extra next month, i can paint walls and i have evenings free. what is my best way?"


def test_a_rule_that_guesses_is_doubted_when_something_else_fits_better():
    assert doubt(EARN, ["books_question"], {TALK: .9, "books_question": .002}) == TALK
    assert doubt("how old is my newest file?", ["research_topic"], {"find_my_files": .8, "research_topic": .001, "web_search": .002}) == "find_my_files"
    assert doubt("how old is my newest file?", ["research_topic"], {"find_my_files": .5, "web_search": .2}) == ""                # the web is not out of the question
    assert doubt("which of my invoices are open", ["books_question"], {"invoice_list": .2, "books_question": .01}) == ""        # not sure enough
    assert doubt("search the web for how old my newest file is", ["research_topic"], {"find_my_files": .99}) == ""              # they said where to look


def test_a_rule_that_knows_its_sentence_is_hardly_ever_doubted():
    assert doubt("open the jobs window please", ["open_by_name"], {"job_source_open": .9, "open_by_name": .001}) == ""
    assert doubt("open the jobs window please", ["open_by_name"], {"job_source_open": .97, "open_by_name": .001}) == "job_source_open"
    assert doubt("show my wallet", ["books_question"], {TALK: .99}) == ""                                                       # three words: a command
    assert doubt(EARN, ["a_tool_made_yesterday"], {TALK: .99}) == ""                                                            # it knows nothing about that one
    assert doubt(EARN, ["books_question"], {}) == "" and doubt(EARN, [], {TALK: .99}) == ""


# ------------------------------------------------------------------------------------------------- the chooser itself
WORDS = ("disk", "space", "rain", "umbrella", "weather", "sad", "day", "poem", "file", "invoice")


def _embed(texts):
    """A stand-in for the embedding model: which of a few words a text holds."""
    return [[1.0 if word in text.casefold() else 0.0 for word in WORDS] + [.1] for text in texts]


@pytest.fixture
def chooser(tmp_path):
    said = [("how much disk space is left", "disk_space"), ("is my disk full, how much space", "disk_space"), ("will it rain, do i need an umbrella", "weather_forecast"),
            ("weather tomorrow, umbrella or not", "weather_forecast"), ("i had a sad day", TALK), ("write me a poem about a sad day", TALK)]
    made = ToolChooser(_embed, path=tmp_path / "w.npz", own=tmp_path / "own.db")
    made.save(fit(_embed([text for text, _ in said]), [tool for _, tool in said], steps=150), {"messages": len(said)})
    return made


def test_it_learns_which_messages_belong_to_which_tool(chooser):
    assert chooser.ready and chooser.model["report"] == {"messages": 6}
    assert chooser.rank("is there space on my disk", {"disk_space", "weather_forecast"})[0] == "disk_space"
    assert chooser.rank("umbrella?", {"weather_forecast"}) == ["weather_forecast"] and chooser.rank("umbrella?", {"disk_space"}, least=.5) == []
    assert chooser.talk("such a sad day") > .5 and chooser.talk("is there space on my disk") < .2
    assert abs(sum(chooser.scores("rain and a sad day").values()) - 1) < 1e-6


def test_what_was_turned_down_here_is_not_done_again_and_what_worked_is(chooser):
    question = "is the invoice file on the disk"
    before = chooser.scores(question)
    assert before["disk_space"] > .5
    assert chooser.learn(question, "disk_space", False) and chooser.learn(question, "find_my_files", True)
    after = ToolChooser(_embed, path=chooser.path, own=chooser.own).scores("which disk has the invoice file")     # also after a restart, and for words like them
    assert after["find_my_files"] > .6 and after["disk_space"] < .1
    assert ToolChooser(_embed, path=chooser.path, own=chooser.own).scores("will it rain") == pytest.approx(chooser.scores("will it rain"))   # nothing else moved
    assert not chooser.learn("yes", "disk_space", True)                                                         # too little to learn from


def test_without_a_model_or_with_another_embedding_it_says_nothing(chooser, tmp_path):
    assert ToolChooser(None, path=chooser.path).scores("umbrella") == {}
    assert ToolChooser(_embed, path=tmp_path / "none.npz").scores("umbrella") == {}
    assert ToolChooser(lambda texts: [[1.0, 0.0] for _ in texts], path=chooser.path).scores("umbrella") == {}
    assert tidy(" \"what's\x00 up\"  ") == "what's up" and len(tidy("word " * 500).split()) == 90


def test_the_trained_file_is_shipped_and_knows_most_tools(runtime):  # noqa: F811
    trained = ToolChooser(_embed)
    if trained.model is None:
        pytest.skip("the chooser has not been trained in this copy")
    names = set(runtime.registry.names())
    assert len(names & set(trained.model["names"])) > .9 * len(names) and TALK in trained.model["names"]
    assert trained.model["report"]["hand_written"]["top8"] > .85


# ------------------------------------------------------------------------------------------------- through the whole assistant
def _likely(monkeypatch, **likely):
    chosen = SimpleNamespace(scores=lambda text: {**{TALK: 0.0}, **likely}, rank=lambda *a, **k: [], knows=lambda name: True, learn=lambda *a: False, ready=True)
    monkeypatch.setattr(chooser_module, "active", lambda: chosen)


def test_a_question_that_points_back_is_answered_from_the_conversation(assistant, monkeypatch):  # noqa: F811
    a = assistant("Lumo costs 2.13 a GB and Nimbus 1.17, so Nimbus is cheaper per GB.", "Lumo: 2.13 per GB. Nimbus: 1.17 per GB.")
    monkeypatch.setattr(a.runtime.conversation, "hands", SimpleNamespace(functions=lambda: [], places=lambda: "", suggestion=lambda goal: ""))
    monkeypatch.setattr(a.runtime.assistant, "_research_in_background", lambda *args, **kwargs: pytest.fail("the web was asked what stands in the conversation"))
    a.say("I'm choosing between two phone plans: Lumo is $10.65 a month for 5 GB, and Nimbus is $58.50 for 50 GB.")
    assert "Nimbus: 1.17" in a.say("how much does each one cost per GB?")


def test_a_rule_that_is_doubted_leaves_the_message_to_the_brain(assistant, monkeypatch):  # noqa: F811
    a = assistant("It is a photo from this morning.")
    monkeypatch.setattr(a.runtime.conversation, "hands", SimpleNamespace(functions=lambda: [], places=lambda: "", suggestion=lambda goal: ""))
    monkeypatch.setattr(a.runtime.assistant, "_research_in_background", lambda *args, **kwargs: "from the web")
    _likely(monkeypatch, find_my_files=.9)
    assert a.say("how old is my newest file?") == "It is a photo from this morning."
    _likely(monkeypatch, research_topic=.9)
    assert a.say("how old is the newest iPhone?") == "from the web"


def test_the_next_message_knows_what_the_last_answer_rests_on(tmp_path):
    from app.agent.conversation import ConversationService
    from app.agent.hands import used

    history = [{"tool": "read_file", "arguments": {"path": "C:/Users/ana/quote_a.txt"}, "result": {"success": True}}, {"tool": "web_search", "arguments": {"query": "x"}, "result": {"success": False}}]
    assert used(history) == ["read_file(C:/Users/ana/quote_a.txt)"]
    shown = ConversationService._history_messages([{"role": "assistant", "content": "Take Kestrel.", "metadata": {"used": used(history), "task_id": "t"}}])
    assert [message.content for message in shown] == ["Take Kestrel.", "For that reply you used: read_file(C:/Users/ana/quote_a.txt)."]
