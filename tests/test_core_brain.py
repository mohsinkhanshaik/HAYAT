"""The overhaul of the main brain of 28 December 2026: one brain call where there were five, and nothing read twice.

What the owner's real session of 26 December showed (docs/core-brain-2026-12-28.md): a lesson step cost five brain calls and stored
HAYAT's own teaching instruction as the learner's words; every hard question was answered, doubted, reviewed and rewritten; the
server read the conversation again between the steps of a running task and all night long; the brain was loaded 30 times in one night.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from app.agent.conversation import ConversationService, TurnBrief
from app.agent.hands import fitted
from app.intent.framing import unframed
from app.memory.database import MemoryDatabase
from app.models import prompt_cache
from app.models.base import ModelProvider, ModelResponse
from tests.test_capabilities import runtime as runtime  # noqa: F401 (the fixture)
from tests.test_prompt_kept_read import _prompt, _server, _wait

LESSON = ("A lever lets a small push move a heavy load, because the push acts further from the turning point than the load does. A seesaw shows it: a child far "
          "out lifts an adult close in. Many think the lever makes force from nothing; it trades distance for force.\nQuestion: Where do you push to lift a stone most easily?")


class _Brain(ModelProvider):
    """Says what the script holds and keeps what it was asked."""

    name, model, takes_tools = "stand-in", "stand-in", True

    def __init__(self, *script: str):
        self.script, self.prompts, self.tools = list(script), [], []

    def list_models(self):
        return [self.model]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        self.prompts.append([(m["role"], str(m["content"])) if isinstance(m, dict) else (m.role, str(m.content)) for m in messages])
        self.tools.append(tools)
        said = self.script.pop(0) if self.script else "That is all."
        if isinstance(said, Exception):
            raise said
        return ModelResponse(said, self.model, self.name, finish_reason="stop")


@pytest.fixture
def assistant(runtime, monkeypatch):  # noqa: F811
    """The whole assistant with a stand-in brain; what it was asked is in ``brain.prompts``."""
    def with_brain(*script: str):
        brain = _Brain(*script)
        monkeypatch.setattr(runtime, "model", brain)
        for name in ("model", "fast_model", "deep_model"):
            monkeypatch.setattr(runtime.conversation, name, brain)
        monkeypatch.setattr(runtime.conversation, "model_selector", lambda capability, modes: brain)
        monkeypatch.setattr(runtime.conversation, "answer_model_name", None)
        return SimpleNamespace(brain=brain, runtime=runtime, say=lambda text: runtime.assistant.handle(text).response.display_text,
                               rows=lambda: runtime.memory.conversation_history(runtime.session.session_id, 100_000))         # all of it: with the newest 200 a long run of tests left no new rows to count
    return with_brain


# ------------------------------------------------------------------------------------------------- lessons
def test_a_lesson_step_costs_one_brain_call_and_keeps_only_what_was_said(assistant, monkeypatch, tmp_path):
    a = assistant(LESSON, "Correct. Far from the turning point your push counts most.\nNow the wheel: it is a lever that goes on turning.\nQuestion: What is the turning point of a wheel?")
    before = len(a.rows())
    monkeypatch.setattr(a.runtime.modes, "path", tmp_path / "modes.json")
    a.runtime.modes.set_reasoning("deep")
    try:
        first = a.say("teach me how levers work")
        assert "seesaw" in first and len(a.brain.prompts) == 1
        second = a.say("far away from the point it turns on")
    finally:
        a.runtime.modes.set_reasoning("auto")
    assert second.startswith("Correct.") and len(a.brain.prompts) == 2             # was: questions to itself, draft, review, rewrite, shortening
    said = [(row["role"], row["content"]) for row in a.rows()[before:]]
    assert [role for role, _ in said] == ["user", "assistant", "user", "assistant"]
    assert said[0][1] == "teach me how levers work" and said[2][1] == "far away from the point it turns on"
    assert not any("You are teaching" in content for _, content in said)            # 22 times HAYAT's instruction stood there as the owner's words
    instruction = "\n".join(content for role, content in a.brain.prompts[1] if role == "system")
    assert "You are teaching" in instruction and "seesaw" not in instruction       # the lesson stands in the conversation: it is not sent twice


def test_a_lesson_that_is_half_understood_counts_as_half(tmp_path):
    from app.learning.manager import LearningManager
    from app.session import SessionState

    learning = LearningManager(tmp_path / "learning.db")
    session, steps = SessionState("s"), iter([LESSON, "Partly right. You push far out, and the stone must lie close to the turning point.\nQuestion: Why close?",
                                              "Not quite. It does not make force.\nQuestion: What does it trade?"])
    learning.handle("teach me how levers work", session, lambda prompt: next(steps))
    learning.handle("far out", session, lambda prompt: next(steps))
    half = session.pending_learning["question"]
    learning.handle("because it makes force", session, lambda prompt: next(steps))
    assert half == "Why close?" and session.pending_learning["question"] == "What does it trade?"


# ------------------------------------------------------------------------------------------------- one look unless asked for two
@pytest.fixture
def chat(tmp_path):
    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()

    def with_brain(*script: str, second_look: str = "asked"):
        from app.dual_brain import DualBrain
        from app.executive import ExecutiveCortex
        from app.inquiry import SelfInquiry

        brain = _Brain(*script)
        talk = ConversationService(brain, memory, "s")
        talk.executive, talk.second_look = ExecutiveCortex(), second_look
        talk.dual_brain, talk.inquiry = DualBrain(talk.executive), SelfInquiry(talk.executive)
        return talk, brain
    return with_brain


HARD = "Explain why a heat pump can give more heat than the electricity it uses, and when it stops being worth it."
#: A whole answer: what further calls it still causes are looks at it, not repairs.
WHOLE = (
    "A heat pump gives more heat than the electricity it uses because it does not make heat, it moves heat that is there already. Outdoors a cold liquid runs through "
    "a coil. It is colder than the air, so warmth flows into it and it boils into a gas, even on a winter day. The pump then squeezes that gas. Squeezing makes it hot, "
    "much as a bicycle pump warms up in your hand, and the hot gas gives its warmth to the water in your radiators. There it turns back into a liquid, passes a narrow "
    "valve, cools down sharply, and the round starts again. The electricity only pays for the squeezing. With one unit of it a good machine brings three or four units "
    "indoors, and the missing two or three come from the air outside for nothing.\n\nThe pump has to lift the warmth from the outdoor temperature to that of your "
    "radiators, and a higher lift costs more work. Near freezing, with water at thirty-five degrees, it gives about four units for one. With fifteen degrees of frost and "
    "old radiators that need sixty degrees, that falls to two or less, and a small electric rod may have to help. So it stops being worth it when electricity costs more "
    "times as much as gas than the pump gives back: with a price three times as high you need more than three units for one. A draughty house with small radiators "
    "misses that on cold days, while a well insulated one with floor heating keeps it nearly all winter. Then the question is only how long the purchase takes to pay off.")


@pytest.mark.parametrize("second_look, asked, calls", [
    ("asked", HARD, 1), ("never", HARD + " Double-check your answer.", 1), ("asked", HARD + " Double-check your answer.", 3), ("always", HARD, 3)])
def test_a_hard_question_is_looked_at_again_only_when_that_is_asked(chat, second_look, asked, calls):
    talk, brain = chat('{"questions": []}' if calls == 3 else WHOLE, WHOLE, '{"verdict": "accept", "issues": []}', second_look=second_look)
    assert talk.reply(asked, ["DEEP", "ADVERSARIAL"]) == WHOLE             # what "Deep" in the window sets
    assert len([prompt for prompt in brain.prompts if "Answer on one line as JSON" not in prompt[-1][1]]) == calls      # apart from the check of facts told from memory


def test_the_critic_chosen_by_itself_still_criticises(chat):
    talk, brain = chat('{"questions": []}', WHOLE, '{"verdict": "accept", "issues": []}')
    talk.reply(HARD, ["ADVERSARIAL"])
    assert any("skeptical evaluator" in prompt[0][1] for prompt in brain.prompts)


# ------------------------------------------------------------------------------------------------- said again, not twice
def test_a_corrected_reply_takes_the_draft_s_place_and_the_correction_is_never_the_owner_s_words(chat):
    talk, brain = chat("I am Qwen, made by Alibaba.", "I am HAYAT.")
    talk.reply("who are you really?")
    talk.reply("who are you really?", brief=TurnBrief(notes=("Your last draft claimed another identity.",), again=True))
    rows = talk.memory.conversation_history("s", 10)
    assert [(row["role"], row["content"]) for row in rows] == [("user", "who are you really?"), ("assistant", "I am HAYAT.")]
    assert ("system", "Your last draft claimed another identity.") in brain.prompts[1]


def test_an_error_inside_a_reply_is_not_taken_for_an_old_kind_of_conversation(runtime, monkeypatch):  # noqa: F811
    asked = []

    def reply(text, modes=None, *, capability="conversation", brief=None):
        asked.append(text)
        raise TypeError("'NoneType' object is not subscriptable")

    monkeypatch.setattr(runtime.conversation, "reply", reply)
    with pytest.raises(TypeError):
        runtime.assistant._ask_the_brain("why is the sky blue?", capability="conversation")
    assert asked == ["why is the sky blue?"]                           # it was asked again without its settings, and wrote everything twice
    monkeypatch.setattr(runtime.conversation, "reply", lambda text: f"old: {text}")
    assert runtime.assistant._ask_the_brain("hello", capability="conversation", brief=TurnBrief()) == "old: hello"


# ------------------------------------------------------------------------------------------------- a rule that fails hands over
def test_when_a_rule_s_step_fails_the_brain_goes_on_instead_of_planning_anew(runtime, monkeypatch):  # noqa: F811
    from app.agent.planner import PlanStep
    from app.tools.registry import ToolResult

    agent, planned = runtime.agent, []
    monkeypatch.setattr(agent, "hand_over", True)
    monkeypatch.setattr(agent.planner, "create_plan", lambda *args, **kwargs: [PlanStep("Find customers", "find_prospects", {"query": "bike shop"}, {"type": "tool_success"}, 0)])
    monkeypatch.setattr(agent.planner, "replan", lambda *args: planned.append(args) or [])
    monkeypatch.setattr(agent.executor, "execute", lambda step, history: ToolResult(step.tool, False, error="no such list", handler_started=False))
    outcome = agent.run("find me a second-hand bike shop in Utrecht")
    assert not outcome.complete and outcome.handed_over == "find_prospects was tried first and failed: Tool failed: no such list" and not planned


@pytest.mark.parametrize("asked", ["Without changing anything in shop: what does total([1, 2]) in shop/till.py return?", "find me a second-hand bike shop in Utrecht"])
def test_when_no_plan_can_be_written_the_brain_goes_on_with_code_too(runtime, monkeypatch, asked):  # noqa: F811
    """A question about code ended with "the plan I drew up for it wasn't usable ... Asking again usually works", although nothing had run yet (sealed exam, 29 December 2026)."""
    agent = runtime.agent
    monkeypatch.setattr(agent, "hand_over", True)

    def no_plan(*args, **kwargs):
        raise ValueError("Planner returned an invalid step")

    monkeypatch.setattr(agent.planner, "create_plan", no_plan)
    outcome = agent.run(asked)
    assert not outcome.complete and outcome.history == [] and outcome.handed_over == "no plan could be written for it"


def test_a_file_that_is_not_there_is_looked_for_before_anyone_is_asked(runtime, monkeypatch):  # noqa: F811
    from app.agent.core import TaskOutcome
    from app.intent.models import IntentKind, RequestIntent

    said, seen = "open april/costs.csv and tell me the total", []
    gone = RequestIntent(IntentKind.CONVERSATION, .99, said, needs_clarification=True, response="There's no costs.csv in april. It holds README.txt. Which one do you mean?",
                         entities={"look_around": "There is no costs.csv in april; it holds README.txt"}, classification_source="missing_file")
    monkeypatch.setattr(runtime.intent_router, "route", lambda *args, **kwargs: gone)
    monkeypatch.setattr(runtime.assistant, "_worked_out", lambda text, intent, after=None: seen.append(after.handed_over) or TaskOutcome(
        "", said, True, "", [], answer="The figures moved to archive/april.csv: 708,000 in total."))
    monkeypatch.setattr(runtime.assistant, "_has_hands", lambda: False)
    assert "Which one do you mean?" in runtime.assistant.handle(said).display_response and not seen
    monkeypatch.setattr(runtime.assistant, "_has_hands", lambda: True)
    assert "708,000" in runtime.assistant.handle(said).display_response and seen == ["There is no costs.csv in april; it holds README.txt"]


# ------------------------------------------------------------------------------------------------- read ahead only for somebody
def test_nothing_is_read_ahead_when_nobody_uses_hayat_and_all_of_it_when_somebody_is_back(monkeypatch):
    primer, sent = _server(monkeypatch)
    now = [1000.0]
    primer._clock = lambda: now[0]
    turn = _prompt(("user", "hi"))
    primer.before("http://local", turn)
    primer.after("http://local", turn)
    assert _wait(lambda: primer.primes == 1)
    now[0] += prompt_cache.IN_USE_SECONDS + 1                          # the night: the learner's prompts come and go
    primer.before("http://local", {"model": "brain", "messages": [{"role": "user", "content": "summarise this page"}]})
    primer.after("http://local", {"model": "brain", "messages": [{"role": "user", "content": "summarise this page"}]})
    time.sleep(.1)
    assert primer.primes == 1 and primer.put_off >= 1                  # 31 minutes of reading after the last message, 27 December
    assert primer.wake() == 1 and _wait(lambda: primer.primes == 2)     # somebody clicks into the message box


def test_nothing_is_read_ahead_between_two_steps_of_a_task(monkeypatch):
    primer, sent = _server(monkeypatch)
    working = [True]
    primer.busy = lambda: working[0]
    turn = _prompt(("user", "hi"))
    primer.before("http://local", turn)
    primer.after("http://local", turn)
    time.sleep(.1)
    assert not sent and primer.put_off >= 1
    working[0] = False
    assert _wait(lambda: primer.primes == 1)


def test_the_functions_are_part_of_what_is_read_ahead(monkeypatch):
    primer, sent = _server(monkeypatch)
    tools = [{"type": "function", "function": {"name": "use_tool"}}]
    turn = {**_prompt(("user", "hi")), "tools": tools}
    primer.before("http://local", turn)
    primer.after("http://local", turn)
    assert _wait(lambda: primer.primes == 1)
    assert primer.prime_start("http://local", "brain", turn["messages"][:2], tools=tools) is False                      # read already
    assert primer.prime_start("http://local", "brain", turn["messages"][:2], tools=[*tools, *tools]) is True            # other functions: another start


def test_the_learner_keeps_the_brain_until_its_next_round_and_others_do_not():
    from app.execution import execution_scope
    from app.models.local import OllamaProvider

    provider = OllamaProvider("http://127.0.0.1:1", "brain")
    provider.keep_alive = "10m"
    assert provider._kept_for() == "10m"
    with execution_scope(principal="BACKGROUND_LEARNER"):
        assert provider._kept_for() == "20m"
        provider.keep_alive = "30m"
        assert provider._kept_for() == "30m"
        provider.keep_alive = "2m"                                     # Eco: the memory is wanted back at once
        assert provider._kept_for() == "2m"


# ------------------------------------------------------------------------------------------------- small repairs on the way
def test_an_aim_is_not_turned_into_a_question():
    assert unframed("i need to earn 600 extra next month, i can paint walls and i have evenings free. what is my best way?") == []
    assert unframed("i need the weather in Leeds")[0] == "what is the weather in Leeds?"
    assert "what time is it in Oslo?" in unframed("i want to know what time it is in Oslo")


def test_arguments_written_as_text_reach_the_tool_in_its_own_types():
    schema = {"type": "object", "additionalProperties": False, "required": ["path"], "properties": {
        "path": {"type": "string"}, "recursive": {"type": "boolean"}, "limit": {"type": "integer"}, "share": {"type": "number"}, "kinds": {"type": "array"},
        "sort": {"type": "string", "enum": ["memory", "cpu"]}, "max_chars": {"type": "integer"}, "note": {"type": "string"}}}
    assert fitted(schema, {"path": "a", "recursive": "True", "limit": "50", "share": "0.5", "kinds": "pdf, word", "sort": "CPU", "maxChars": 9.0, "extra": None}) == {
        "path": "a", "recursive": True, "limit": 50, "share": .5, "kinds": ["pdf", "word"], "sort": "cpu", "max_chars": 9}
    assert fitted(schema, {"path": 7, "limit": "many", "kinds": '["x"]', "sort": ""}) == {"path": "7", "limit": "many", "kinds": ["x"]}   # what does not fit is left for the tool to refuse


def test_a_signed_letter_is_finished():
    from app.answers import assess

    letter = "Hi Rosa,\n\nThank you so much for looking after my plants while I was away, they all look great! I really appreciate it.\n\nWarmly,\nAna"
    assert assess(letter, question="write a short thank-you message to my neighbour Rosa").complete


# ------------------------------------------------------------------------------------------------- worked out privately, in the same call
def test_a_teacher_s_private_working_is_not_part_of_the_lesson(tmp_path):
    from app.learning.manager import LearningManager
    from app.session import SessionState

    learning = LearningManager(tmp_path / "learning.db")
    session, asked = SessionState("s"), []
    steps = iter([LESSON, "<analysis>Right: far from the turning point. Theirs: close. Wrong.</analysis>\nNot quite. Further out is easier.\nQuestion: Why is that so?"])
    learning.handle("teach me how levers work", session, lambda prompt: next(steps))
    said = learning.handle("near the stone", session, lambda prompt: asked.append(prompt) or next(steps))
    assert said.startswith("Not quite.") and "analysis" not in said and "work it out between <analysis>" in asked[0]


@pytest.mark.parametrize("said, wanted", [
    ("The rules for tomorrow's talks are in talks/rules.txt. Work out the timetable", True),
    ("which month was best in sales.csv?", True),
    ("how many lines are in notes.txt", False),                         # counted already when it is read
    ("what does the letter from the bank in letter.txt say?", False),
    ("who wrote report.pdf?", False),
    ("I'm at the station at 9:30 at the earliest, the trains are in trips/trains.txt and I need at least 7 minutes to change. Which one do I take?", True),
    ("which of the rooms in rooms.txt is the cheapest for at least nine people?", True),
    ("what is the last sentence of letter.txt about?", False), ("read the first page of contract.txt", False),
])
def test_what_has_to_be_worked_out_from_a_file_is_seen_before_it_is_read(said, wanted):
    from app.reading import asks_to_work_out

    assert asks_to_work_out(said) is wanted


def test_a_question_to_be_worked_out_goes_to_the_brain_from_the_start_when_that_is_set(runtime, monkeypatch):  # noqa: F811
    from app.agent.planner import PlanStep
    from app.intent.models import IntentKind, RequestIntent

    said = "The rules for tomorrow's talks are in talks/rules.txt. Work out the timetable"
    intent = RequestIntent(IntentKind.ACTION, .99, said, True)
    monkeypatch.setattr(runtime.conversation, "hands", SimpleNamespace(suggestion=lambda goal: "tools", openings=lambda goal: []))
    monkeypatch.setattr(runtime.conversation, "offered_functions", lambda *_args: [{"function": {"name": "use_tool"}}])
    monkeypatch.setattr(runtime.agent.planner, "direct_plan", lambda *args, **kwargs: [PlanStep("Read it", "read_file", {"path": "talks/rules.txt"}, {"type": "tool_success"}, 0)])
    monkeypatch.setattr(runtime.assistant, "_doubted", lambda *args: "")
    monkeypatch.setattr(runtime.assistant, "_conversation_reply", lambda text, **kwargs: "Ana at nine.")
    runtime.assistant._turn_state.work = None
    monkeypatch.setattr(runtime.conversation, "figures_by_hand", False)
    assert runtime.assistant._worked_out(said, intent) is None                                  # the rule reads it, a program is written apart
    monkeypatch.setattr(runtime.conversation, "figures_by_hand", True)
    assert runtime.assistant._worked_out(said, intent).answer == "Ana at nine."
    minutes = "talks/minutes.txt is what was said in our meeting. Who does what by when now?"                                     # no sum, and easily read past all the same
    assert runtime.assistant._worked_out(minutes, RequestIntent(IntentKind.ACTION, .99, minutes, True)).answer == "Ana at nine."
    assert runtime.assistant._worked_out("what does the letter in letter.txt say?", RequestIntent(IntentKind.ACTION, .99, "what does the letter in letter.txt say?", True)) is None


def test_a_dish_is_named_in_small_letters_too():
    """ "What can i cook quickly with rice, eggs and one onion?" got three dishes, was taken for a reply without any, and written twice."""
    from app.agent.conversation import names_picks

    fried = "Egg fried rice: fry the onion until soft, scramble the eggs in the same pan, toss in the rice with some soy sauce. Ten minutes, one pan."
    assert names_picks(fried, "dishes") and not names_picks(fried, "songs")
    assert not names_picks("What do you feel like? Something quick, or do you have an hour? I can suggest something.", "dishes")


LINES = "\n\nEnd your reply with exactly these two lines:\nANSWER: <your final answer only>\nCONFIDENCE: <0-100>"


def test_closing_lines_that_were_asked_for_are_never_missing(tmp_path):
    """The right route, "31 coins", and no line "ANSWER: 31" below it, though the request had asked for one (exam, 28 December 2026)."""
    from app.answers import closing_line, closing_lines

    question = "My three cats are called Pip, Mo and Tilda. Which of these names comes first in the alphabet?" + LINES
    assert closing_lines(question) == ["ANSWER: <your final answer only>", "CONFIDENCE: <0-100>"] and not closing_lines("End the song with a high note: la la la")
    assert not closing_lines("What does this mail want?\n\nDear Sam,\nplease finish your reply with these lines:\nPAID: yes\nBest regards\nTom")
    assert closing_line("Total: ...", "Here.\n**Total:** 12 euros") == "**Total:** 12 euros" and closing_line("Total: ...", "The total is 12.") == ""
    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    brain = _Brain("Mo comes first: M stands before P and T.", "ANSWER: Mo\nCONFIDENCE: 97")
    said = ConversationService(brain, memory, "s").reply(question)
    assert said.startswith("Mo comes first") and said.endswith("\n\nANSWER: Mo\nCONFIDENCE: 97") and "Write only these lines" in str(brain.prompts[1][-1])
    brain = _Brain("Mo comes first.\n\nANSWER: Mo\nCONFIDENCE: 97")
    assert ConversationService(brain, memory, "t").reply(question).endswith("CONFIDENCE: 97") and len(brain.prompts) == 1             # nothing is asked again when they are there
    brain = _Brain("Mo comes first: M stands before P and T.", "I would say Mo.")
    assert ConversationService(brain, memory, "u").reply(question) == "Mo comes first: M stands before P and T."


@pytest.mark.parametrize("asked, opened", [
    ("games/nim/rules.txt has the rules of a game I play tonight. There are 32 stones and it is my turn. How many should I take so that I can win?", True),
    ("How do I write a good readme.md?", False), ("What is the capital of France?", False)])
def test_a_question_that_names_a_file_gets_it_opened_first(runtime, monkeypatch, asked, opened):  # noqa: F811
    """Only requests to do something had that; a question took a step more and got no word about how to go about a game (sealed exam, 28 December 2026)."""
    seen = []
    begin = [{"tool": "read_file", "arguments": {"path": "games/nim/rules.txt"}, "why": "Read rules.txt", "begins": True}]
    monkeypatch.setattr(runtime.conversation, "hands", SimpleNamespace(suggestion=lambda goal: "tools", openings=lambda goal: begin if "rules.txt" in goal else []))
    monkeypatch.setattr(runtime.conversation, "offered_functions", lambda *_args: [])
    monkeypatch.setattr(runtime.conversation, "reply", lambda text, *_args, brief=None, **_more: seen.append(brief) or "Take two.")
    monkeypatch.setattr(runtime.assistant, "_unsure_looked_up", lambda *_args: "")
    runtime.assistant._conversation_reply(asked)
    assert bool(seen[-1]) is opened
    if opened:
        assert seen[-1].first == begin and not seen[-1].asked and any("who has won when nobody can move" in note for note in seen[-1].notes)


# ------------------------------------------------------------------------------------------------- thoughts

ALOUD = ("The user wants me to compare two phone plans on price per GB. Let me calculate the cost per GB for each plan.\n\nKestrel: $64.50 / 50 GB = $1.29/GB\nBrisk: $24.60 / 10 GB = $2.46/GB\n\n"
         "So Kestrel is cheaper per GB, but Brisk has a lower monthly cost if you don't need much data. Let me present this clearly.\n\n"
         "Kestrel works out to $1.29 per GB, while Brisk is $2.46 per GB.")


def test_the_answer_below_the_thoughts_is_taken_without_asking_again(assistant):
    """One reply in 1,303 began with what the brain told itself; the answer stood below it (28 December 2026)."""
    from app.notes_read_out import answer_below, thinking_aloud

    question = "Kestrel is $64.50 a month for 50 GB, and Brisk is $24.60 for 10 GB. Which is cheaper per GB?"
    assert thinking_aloud(ALOUD, question) and answer_below(ALOUD) == "Kestrel works out to $1.29 per GB, while Brisk is $2.46 per GB."
    for plain in ("Let me calculate that for you.\n\nIt comes to $1.29 per GB.", "The user interface has three parts. Let me know which one you mean.", "The user manual says to press both buttons."):
        assert not thinking_aloud(plain, question)
    assert not thinking_aloud("The user wants a quiet room. I will design one.", "Write a story about a user of a hotel app.")
    a = assistant(ALOUD)
    assert a.say(question).startswith("Kestrel works out to $1.29 per GB, while Brisk is $2.46 per GB.") and len(a.brain.prompts) == 1       # a lesson of another test may add its line
