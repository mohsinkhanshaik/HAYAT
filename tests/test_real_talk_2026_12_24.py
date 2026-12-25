"""What only the real conversation on screen showed on 2026-12-24: thinking shown as an answer, a speed nobody measured, advice looked up on the
web, "forget that ..." answered with nothing done, and requests lost behind "ok," or "thanks!"."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.answer_format import exact_local_answer
from app.intent.live_web import asks_for_everyday_advice, needs_live_web
from app.intent.models import IntentKind
from app.intent.normalize import led_in
from app.intent.router import IntentRouter
from app.models import local
from app.models.server_tuning import TOOL, direct_plan, reading_speed
from app.notes_read_out import SORRY, THOUGHTS_AGAIN, after_the_thinking, thinking_aloud
from app.self_knowledge import recognise, speed_answer
from app.session import SessionState

THOUGHT = ("He's asking me to \"measure my speed\" - this is ambiguous in the context of our conversation about leap years. He could mean:\n1. How fast I process/respond\n"
           "2. Something related to the previous topics (unlikely given the jump)\n\nGiven the conversational flow and his direct style, he's probably asking something straightforward. "
           "I should answer directly without overthinking it. If he wants specifics, I'd need to know what metric matters to him.\n\nBest approach: acknowledge the ambiguity briefly and "
           "ask what he's actually trying to measure. Keep it short and conversational like we've been doing.")


def route(text: str, state: SessionState | None = None):
    return IntentRouter(None).route(text, state or SessionState())


# ---------------------------------------------------------------------- thinking is no answer
@pytest.mark.parametrize("reply", [
    THOUGHT, "The user wants a recipe. I should give a short one with the three things they have.",
    "They're asking me whether I can sing. Best approach: a light joke and an honest no.", "She wants me to pick one. Let me think about how to respond.",
    "The owner is probably joking. My reply should be warm and brief.",
])
def test_the_brains_own_thinking_is_recognised(reply):
    assert thinking_aloud(reply, "measure your speed")


@pytest.mark.parametrize(("reply", "question"), [
    ("He's asking you to send the report by Friday. Keep it short: \"Thanks, you'll have it on Friday.\"", "what does my boss want?"),
    ("He probably wants to talk about the project. Best approach: stay calm and ask him what it is about.", "my boss wrote 'we need to talk', what does he want?"),
    ("She says the meeting moved to three. I should mention that your train leaves at four.", "what does Ana's mail say?"),
    ("I read about 440 tokens a second. I should be honest: that depends on the text.", "how fast are you?"),
    ("He said he wanted the truth. I should answer him, she thought, and closed the door.", "write a short story about a secret"),
    ("The user wants one clear button. I should keep the form short, says every guide on design.", "what do users want from a sign-up form?"),
    ("Keep it short and warm: two lines are enough.", "how long should a thank-you note be?"), ("", "hi"),
])
def test_an_answer_about_somebody_is_left_alone(reply, question):
    assert not thinking_aloud(reply, question)


def test_the_answer_after_the_thinking_is_kept():
    assert after_the_thinking(THOUGHT + "\n\nI read about 440 tokens a second on this computer.") == "I read about 440 tokens a second on this computer."
    assert after_the_thinking(THOUGHT) == "" and after_the_thinking("") == ""


def test_the_brain_is_asked_again_and_thinking_is_never_shown(tmp_path):
    from tests.test_exact_working import Brain, conversation

    said = {"answer": ("I can tell you how fast I read and write. Which of the two do you mean?", "I can tell you"), "thinking": (THOUGHT, SORRY),
            "answer_after_it": (THOUGHT + "\n\nDo you mean how fast I read, or how fast I write?", "Do you mean how fast")}
    for name, (second, shown) in said.items():
        folder = tmp_path / name; folder.mkdir()
        brain = Brain("", THOUGHT if name != "answer_after_it" else second, second)
        service, _memory = conversation(folder, brain, compute=False)
        reply = service.reply("What do you make of the word pace?")
        assert reply.startswith(shown) and "He's asking me" not in reply, name
        assert brain.calls[1][-1].content == THOUGHTS_AGAIN


# ---------------------------------------------------------------------- how fast it is
@pytest.mark.parametrize("text", ["measure your speed", "Measure your speed again please.", "test how fast you read", "check your own reading speed", "run a speed test on yourself", "can you measure your speed on this computer?",
                                  "ok, measure your speed", "tune your model server for this laptop"])
def test_told_to_measure_it_measures(text):
    assert route(text).entities.get("modality") == "own_speed"


@pytest.mark.parametrize("text", ["how do you measure your speed?", "don't measure your speed", "did you test your reading speed?", "test your brain", "check the model", "check the brain", "measure the speed of my internet",
                                  "how fast can a cheetah run?", "test my typing speed"])
def test_talk_about_speed_measures_nothing(text):
    assert direct_plan(text, [TOOL]) is None


@pytest.mark.parametrize("text", ["how fast are you?", "How fast do you read?", "how fast can you write on this computer?", "what's your reading and writing speed?", "how many tokens per second do you write?",
                                  "how many words a minute can you write?", "so how quick are you?", "measure your writing speed"])
def test_questions_about_its_speed_are_answered_from_what_was_measured(text):
    assert recognise(text) == ("SELF_SPEED", {}) and route(text).control == "SELF_SPEED"


def test_the_speed_answer_names_reading_and_writing_apart(tmp_path, monkeypatch):
    monkeypatch.setattr(local, "LAST_GENERATION", {})
    nothing = speed_answer(tmp_path)
    assert "has not been measured" in nothing and '"measure your speed"' in nothing and "has not written anything" in nothing and reading_speed(tmp_path) is None
    from app import portable

    measured = {"measured_at": "2026-12-24T14:55:56-08:00", "computer": portable.this_computer(), "model": "brain", "readings": [
        {"tokens": 100, "copied_seconds": 1.7, "in_place_seconds": .5}, {"tokens": 2000, "copied_seconds": 6.4, "in_place_seconds": 4.5}]}
    portable.save_server_settings({**measured, "copy_from_tokens": 2048}, tmp_path)
    monkeypatch.setattr(local, "LAST_GENERATION", {"tokens_per_second": 34.2})
    said = speed_answer(tmp_path)
    assert "reads about 440 tokens of new text a second, roughly 330 English words (measured on 24 December 2026)" in said
    assert "at 34 tokens a second, roughly 26 words" in said
    portable.save_server_settings({**measured, "copy_from_tokens": 512}, tmp_path)
    assert "about 310 tokens" in speed_answer(tmp_path)                                                           # from 512 tokens on it copies: 2,000 in 6.4 s


# ---------------------------------------------------------------------- advice is the brain's own
@pytest.mark.parametrize("text", [
    "what should I cook tonight with rice, eggs and spinach?", "what can I make for dinner tonight?", "what should I eat today?", "any ideas for dinner tonight?", "what could I watch tonight?", "what movie should I watch tonight?",
    "should I go for a run today?", "how can I sleep better tonight?", "how do I fall asleep faster tonight?", "which exercises should I do today?", "how can I stay focused today?", "what book should I read this month?",
    "what can I do with leftover turkey this week?", "is it a good idea to text my ex tonight?", "what's a good way to relax tonight?", "ok, what should I cook tonight?",
])
def test_everyday_advice_is_not_searched(text):
    assert needs_live_web(text) is None and route(text).intent in {IntentKind.QUESTION, IntentKind.CONVERSATION}


@pytest.mark.parametrize("text", [
    "who is playing tonight?", "what is happening tonight in Berlin?", "what time is the game tonight?", "what should I know about the storm tonight?", "which stock should I buy today?", "what should I do this week in Lisbon?",
    "what should I watch on tv tonight?", "should I buy bitcoin today?", "should I travel to Porto this week?", "how do I file my taxes this year?",
])
def test_questions_about_today_are_still_looked_up(text):
    assert not asks_for_everyday_advice(text) and needs_live_web(text) is not None


def test_what_to_wear_is_still_the_weather():
    assert all(route(text).entities.get("modality") == "public_intelligence" for text in ("what should I wear today?", "should I take an umbrella today?"))


# ---------------------------------------------------------------------- forgetting a statement
def forgetting(tmp_path):
    from app.memory.database import MemoryDatabase
    from app.safety.permissions import PermissionManager
    from app.tools.memory import register_memory_tools
    from app.tools.registry import ToolRegistry

    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    register_memory_tools(registry, memory)
    return memory, registry


@pytest.mark.parametrize(("text", "subject"), [
    ("forget that I like tea", "I like tea"), ("Please forget that I live in Leeds.", "I live in Leeds"), ("forget that my friend is moving away next week", "my friend is moving away next week"),
    ("forget the fact that we have a dog, please", "we have a dog"), ("forget that I told you I'm vegan, thanks", "I'm vegan"), ("ok, forget that I like tea", "I like tea"),
    ("forget that I told you about my sister", "sister"), ("forget what I told you about my sister", "sister"), ("forget my birthday", "birthday"),
])
def test_a_statement_to_forget_reaches_the_memory(text, subject):
    intent = route(text)
    assert intent.classification_source == "forget_memory" and intent.entities["forget_memory"] == subject


@pytest.mark.parametrize("text", ["forget it", "forget that", "forget that, let's talk about football", "forget that I asked", "forget that I said that", "forget that we talked about this", "forget that idea and tell me about tea",
                                  "don't forget that I like tea", "I forget that I like tea", "forget that my last message was rude"])
def test_talk_about_the_talk_forgets_nothing(text):
    assert route(text).classification_source != "forget_memory"


def test_forgetting_a_statement_removes_that_memory_and_says_so(tmp_path):
    memory, registry = forgetting(tmp_path)
    for content in ("The owner likes tea.", "The owner lives in Leeds.", "The owner likes the job at the bakery.", "The owner does not eat meat.", "The owner eats meat on Sundays."):
        memory.store_memory("semantic", content, .7, "conversation", "s1", {})
    forget = registry.get("memory_forget_matching").handler
    left = lambda: {item["content"] for item in memory.retrieve_page("owner", page_size=25)["items"]}
    tea = forget(subject="I like tea", confirm=True)
    assert tea["forgotten"] == 1 and "“I like tea”" in tea["summary"] and "The owner likes tea." not in left() and "The owner likes the job at the bakery." in left()
    assert forget(subject="I'm living in Leeds", confirm=True)["forgotten"] == 1
    # "I don't eat meat" is kept as "does not eat meat"; the opposite stays.
    assert forget(subject="I don't eat meat", confirm=True)["forgotten"] == 1 and "The owner eats meat on Sundays." in left()
    nothing = forget(subject="my friend is moving away next week", confirm=True)
    assert nothing["forgotten"] == 0 and "no saved memory that says “my friend is moving away next week”" in nothing["summary"] and "conversation history" in nothing["summary"]


def test_after_forgetting_a_statement_the_others_stay_what_was_told(tmp_path):
    memory, _registry = forgetting(tmp_path)
    memory.record_message("s1", "user", "I like tea and I like my job at the bakery.")
    memory.record_message("s2", "user", "I live in Leeds.")
    memory.record_message("s3", "user", "Forget that I like tea.")
    memory.record_message("s4", "user", "Forget it, what's the weather in Leeds?")
    memory.record_message("s5", "user", "forget that and tell me about the bakery")
    told = " ".join(row["content"] for row in memory.owner_statements(["like", "tea", "live", "job"], exclude_session="s9"))
    assert "tea" not in told and "my job at the bakery" in told and "I live in Leeds" in told


# ---------------------------------------------------------------------- the request behind "ok," and "thanks!"
@pytest.mark.parametrize(("text", "behind"), [
    ("ok, what's the weather in Leeds?", "what's the weather in Leeds?"), ("Thanks! Open calculator", "Open calculator"), ("never mind, what time is it in Oslo?", "what time is it in Oslo?"), ("and then open calculator", "then open calculator"),
    ("sorry, I meant the time in Oslo", "I meant the time in Oslo"), ("I meant the time in Oslo", "the time in Oslo"), ("actually open calculator", "open calculator"), ("one more thing: open calculator", "open calculator"),
    ("right turn on red, is it legal?", None), ("well done", None), ("so what?", None), ("wait, what?", None), ("no, Leeds", None), ("yes, 2 pm", None), ("thanks", None), ("nice to meet you", None), ("so long and thanks", None),
    ("now is fine", None), ("okra soup with rice", None), ("", None),
])
def test_what_only_leads_in(text, behind):
    assert led_in(text) == behind or behind is None and led_in(text) == "is fine"


@pytest.mark.parametrize("opener", ["ok,", "ok", "Thanks!", "thank you so much.", "never mind,", "forget it,", "actually,", "no wait,", "oh,", "by the way,", "btw", "and", "one more thing:", "great, and", "sorry,", "yes,", "right,", "good morning, thanks!"])
@pytest.mark.parametrize("request_", ["what's the weather in Leeds?", "what time is it in Oslo?", "open calculator", "how many people live in Kenya?"])
def test_a_request_reaches_its_tool_behind_an_opener(opener, request_):
    behind, alone = route(f"{opener} {request_}"), route(request_)
    assert (behind.intent, behind.entities.get("modality"), behind.entities.get("plain_steps"), bool(behind.response)) == (alone.intent, alone.entities.get("modality"), alone.entities.get("plain_steps"), bool(alone.response))


@pytest.mark.parametrize("text", ["actually, I live in Leeds", "no, Lisbon is the capital of Portugal", "no, 5 euros", "ok, 3", "thanks, that was wrong", "but what do you think?", "well, how do I tell my boss?", "ok, I see what you mean"])
def test_a_remark_stays_a_remark(text):
    assert route(text).classification_source in {"safe_fallback", "question_form"} and route(text).goal == text


def test_a_sum_behind_an_opener_is_worked_out_here():
    assert all(exact_local_answer(f"{opener} what's 15% of 80?").startswith("15% of 80 = 12") for opener in ("ok,", "Thanks! And", "actually,", "never mind,"))
    assert exact_local_answer("ok, how are you?") is None


# ---------------------------------------------------------------------- stop, and thanks
@pytest.mark.parametrize(("text", "control"), [("stop please", "STOP_SPEAKING"), ("ok, stop now", "STOP_SPEAKING"), ("no, stop", "STOP_SPEAKING"), ("stop it", "STOP_SPEAKING"), ("that's enough, thanks", "STOP_SPEAKING"),
                                               ("mute please", "VOICE_MUTE"), ("ok cancel", "CANCEL_TASK"), ("never mind, thanks", "CANCEL_TASK"), ("ok, help", "HELP")])
def test_a_control_word_said_politely(text, control):
    assert route(text).control == control


def test_words_with_a_control_word_in_them_control_nothing():
    assert not any(route(text).control for text in ("stop now or later?", "that's enough sugar", "quiet hours", "ok thanks", "help me please", "no", "please"))


def test_stop_names_a_search_that_still_runs():
    from app.assistant import AssistantService

    said = []
    runtime = SimpleNamespace(voice=None, research_jobs=SimpleNamespace(running=lambda: [SimpleNamespace(query="the history of tea")]))
    AssistantService._control(SimpleNamespace(runtime=runtime, _direct=lambda _intent, text, **_more: said.append(text)), route("stop please"))
    assert said[0].startswith("There is no speech playing.") and "the history of tea" in said[0] and '"cancel"' in said[0]


@pytest.mark.parametrize("text", ["ok thanks", "great, thank you so much!", "perfect, thanks, that's all", "Thank you for your help!", "thanks a lot, that helped"])
def test_thanks_with_more_around_it_needs_no_brain(text):
    assert route(text).entities.get("presence") == "gratitude" and route(text).response


def test_thanks_after_an_offer_and_thanks_with_a_request_are_not_only_thanks():
    state = SessionState()
    state.last_response = "Shall I add it to your calendar?"
    assert route("ok thanks", state).entities.get("presence") is None
    assert all(route(text).entities.get("presence") is None for text in ("thanks for the recipe, can you shorten it?", "thanks for nothing", "thanks but no", "no thanks"))


# ---------------------------------------------------------------------- why a source gave nothing, in plain words
def test_a_failure_is_named_in_plain_words():
    import httpx

    from app.research.access import after_its_name
    from app.research.fetcher import AccessRefused, RobotsDisallowed

    request = httpx.Request("GET", "https://example.org/x")
    refused = AccessRefused("403", request=request, response=httpx.Response(403, request=request))
    assert after_its_name(RobotsDisallowed("https://example.org/x")) == "does not allow automated reading" and after_its_name(refused) == "refused the request"
    assert after_its_name(httpx.ReadTimeout("slow", request=request)) == "took too long to answer" and after_its_name(ValueError("odd")) == "gave no usable answer"


@pytest.mark.parametrize("error, said", [
    ("AccessRefused: Client error '403 Forbidden' for url 'https://eth.blockscout.example/api/v2/blocks?type=block' For more information check: "
     "https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/403", "The site eth.blockscout.example refused to answer (403)."),
    ("HTTPStatusError: Client error '429 Too Many Requests' for url 'https://api.example.org/v1'", "The site api.example.org asked for fewer requests (429)."),
    ("Server error '503 Service Unavailable' for url 'https://api.example.org/v1?key=abc'", "The site api.example.org has a fault of its own now (503)."),
    ("Client error '418 I'm a teapot' for url 'https://api.example.org/v1'", "The site api.example.org refused the request (418)."),
])
def test_a_refused_page_is_said_in_words_not_as_a_developers_sentence(error, said):
    """Seen in the Web3 window on 24 December 2026, link to a page for developers included."""
    from app.research.jobs import plain_source_errors

    assert plain_source_errors([("", error)]) == said
    assert plain_source_errors([("workingnomads", error)]).startswith("Working Nomads failed: the site ")


def test_a_map_closed_by_robots_txt_is_said_in_words_with_the_place_to_decide_it():
    """On 24 December 2026 "Weather map" answered with "Operation issue: RobotsDisallowed: robots.txt disallows retrieval: https://…" and its whole address."""
    from app.research.jobs import plain_source_errors

    said = plain_source_errors([("", "RobotsDisallowed: robots.txt disallows retrieval: https://nowcoast.example.gov/geoserver/observations/satellite/ows?service=WMS&version=1.3.0")])
    assert said == ("The site nowcoast.example.gov closes this address to automatic readers (robots.txt). "
                    "Studios → Research access decides whether HAYAT may read such pages when you ask for them.")
