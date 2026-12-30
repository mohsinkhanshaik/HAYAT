"""What a test on the screen showed on 29 December 2026, played through whole turns with a stand-in brain."""
from __future__ import annotations

from types import SimpleNamespace

from tests.test_core_brain import assistant as assistant  # noqa: F401 (the fixture)
from tests.test_core_brain import runtime as runtime  # noqa: F401

ARGUES = ("12 gives 37.\n\nThe pattern: each output is n² − 5n + 4. For n=12: 144 − 60 + 4 = 88... wait, let me recalculate that properly.\n\nActually working through the differences:\n- 2 → 7 (difference of 5)\n\n"
          "Hmm, but checking against the given values: f(2) = −2 ≠ 7. Let me try a different approach based on what was actually calculated: the result printed as 37.")


def test_a_settled_answer_loses_the_argument_below_it(assistant, monkeypatch):
    from app.agent.conversation import before_the_doubt

    assert before_the_doubt(ARGUES, "37") == before_the_doubt(ARGUES) == "12 gives 37."
    assert before_the_doubt(ARGUES, "38") == "" and before_the_doubt("Three. You and your wife make two. Wait, let me re-read that.") == ""         # another result, or nothing before the doubt
    assert before_the_doubt("Here is the way:\n\nFirst, 4. Wait, no.") == ""
    a = assistant(ARGUES)
    # In use the calculator is there (escalation_model.compute); this runtime has no model, so it is told.
    monkeypatch.setattr(a.runtime.conversation, "council", SimpleNamespace(escalation=SimpleNamespace(compute=True), advisors=lambda *_: []))
    said = a.say("If 2 gives 7, 5 gives 16 and 9 gives 28, what does 12 give?")
    assert "37" in said and "multiply by 3, then add 1" in said and "wait" not in said and "88" not in said


def test_a_greeting_starts_no_search(assistant, monkeypatch):
    """"hey, how is it going?" was answered, compared with the web, and the owner's name went out behind the question."""
    a = assistant("Hey Ana! Going well, we just finished the business lessons. How are things with you?")
    a.brain.sure_of = lambda messages, keys: {key: .1 for key in keys}
    started = []
    monkeypatch.setattr(a.runtime.assistant, "_research_in_background", lambda *args, **more: started.append(args) or "")
    assert "Going well" in a.say("hey, how is it going?") and not started


def test_a_phrase_in_another_language_covers_the_question():
    """The right Arabic phrase ended "I could not properly cover: How do you say ..."."""
    from app.answers import assess, required_topics

    asked = 'How do you say "the parcel has arrived, thank you" in Arabic?'
    assert required_topics(asked) == [] and required_topics("Translate this into French: the lid is cracked and the box is wet") == []
    assert assess("وصل الطرد، شكرًا لك.\n\n(Waṣala aṭ-ṭard, shukran laka.)", question=asked).complete
    assert not assess("وصل الطرد، شكرًا لك.", question="Explain why the parcel is late and what I can do about it", topics=["why the parcel is late"]).missing


def test_the_difference_over_a_year_is_told_the_right_way_round(assistant):
    a = assistant("Over a year, the 50 GB plan costs $774 while the 10 GB plan costs $295.20 — so the bigger plan saves you about $478.80 annually.")
    assert "so the 10 GB plan is $478.80 cheaper." in a.say("What do 50 GB at $64.50 a month and 10 GB at $24.60 a month cost over a year?")


def _call(tool, **arguments):
    return {"function": {"name": "use_tool", "arguments": {"tool": tool, "arguments": arguments, "why": "look it up"}}}


def test_a_search_for_one_fact_goes_the_way_that_compares_pages(assistant, monkeypatch):
    """Asked who won the Tour de France in 1980, the brain searched by itself, gave the right name, added "his second and final yellow jersey" and named no source."""
    from app.models.base import ModelResponse

    a = assistant()
    a.brain.script = [ModelResponse("", "stand-in", "stand-in", tool_calls=[_call("web_search", query="Eiffel Tower height")])]
    asked = []

    def generate(messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        a.brain.prompts.append(messages)
        said = a.brain.script.pop(0) if a.brain.script else "That is all."
        return said if isinstance(said, ModelResponse) else ModelResponse(said, "stand-in", "stand-in", finish_reason="stop")

    monkeypatch.setattr(a.brain, "generate", generate)
    monkeypatch.setattr(a.runtime.assistant, "_research_in_background", lambda text, **more: asked.append(text) or "330 metres [1].\n\nSources\n[1] The tower's own page")
    monkeypatch.setattr(a.runtime.assistant, "_stays_offline", lambda: False)
    if getattr(a.runtime, "research_jobs", None) is None:
        monkeypatch.setattr(a.runtime, "research_jobs", SimpleNamespace(recent=lambda *_: [], running=lambda: []), raising=False)
    said = a.say("How tall is the Eiffel Tower?")
    assert said.startswith("330 metres [1].") and asked == ["How tall is the Eiffel Tower?"] and len(a.brain.prompts) == 1
    assert a.rows()[-1]["content"].startswith("330 metres [1].")


def test_other_searches_stay_the_brains_own():
    from app.agent.conversation import ConversationService

    wants = ConversationService._searches_for_one_fact
    assert wants([_call("web_search", query="x")], "How tall is the Eiffel Tower?")
    assert not wants([_call("web_search", query="x")], "find me three cheap flights to Rome")
    assert not wants([_call("read_file", path="a.txt")], "How tall is the Eiffel Tower?") and not wants([], "How tall is the Eiffel Tower?")


def test_a_list_stands_in_no_code_block():
    from app.answers import without_needless_blocks

    asked = "What do they cost over a year, and what is the difference?"
    said = "Over a year:\n\n```\n- 50 GB plan: $774 ($64.50 × 12)\n- 10 GB plan: $295.20 ($24.60 × 12)\n\nDifference: The 50 GB plan costs $478.80 more per year.\n```"
    assert "```" not in without_needless_blocks(said, asked) and "- 10 GB plan: $295.20" in without_needless_blocks(said, asked)
    for kept in ("```python\nprint('one and two and three')\n```", "```\npip install one two three\n```", "```\nfolder one\n├── file two three\n```", "```\nname: Ana Ruiz\nage: 40\n```",
                 "```\nif the total is more than ten:\n    say it is too much\n```", "```\ndate,client name,amount due,paid already\n2026-01-02,Harbour Cafe,20,no\n```"):
        assert without_needless_blocks(kept, asked) == kept
    assert without_needless_blocks(said, "Write me a message I can copy") == said
