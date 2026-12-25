"""The findings of the live audit of 1.5.2 (docs/live-audit-2026-12-20.md), each with the case that showed it."""
from __future__ import annotations

import types
from datetime import date
from types import SimpleNamespace

import pytest
import yaml

from app.config import PROJECT_ROOT
from app.dates import calendar_note, date_answer, last_and_coming
from app.intent.live_web import about_hayat_itself, needs_live_web
from app.intent.router import IntentRouter
from app.self_knowledge import answer, own_facts, recognise, without_own_questions
from tests.test_memory_recall_2026_11_29 import _prompt

SUNDAY = date(2026, 12, 20)

# ------------------------------------------------------------------------- 1. which date a weekday falls on


def test_the_moved_appointment_gets_the_right_dates():
    """"Tuesday was December 16th (4 days ago)": in 2026 the 16th is a Wednesday, and the appointment was still to come."""
    note = calendar_note("My appointment was moved from Tuesday to the day after. Which day is it, and is it a weekend?",
                         today=SUNDAY)
    assert "Today is Sunday, 20 December 2026" in note
    assert "the last one was 15 December 2026 (5 days ago), the coming one is 22 December 2026 (in 2 days)" in note
    assert "Mon 21 Dec, Tue 22, Wed 23" in note and "Sun 20 (today)" in note
    assert "the coming one unless they say it has happened" in note


def test_a_follow_up_counts_on_from_the_day_named_before():
    assert "Thursday: the last one was 17 December 2026" in calendar_note(
        "and the day after?", ["I have a meeting on Thursday"], today=SUNDAY)
    assert calendar_note("and the day after?", ["I like apples"], today=SUNDAY) is None


@pytest.mark.parametrize("text", ["I like apples.", "", "What is a monad?", "The sun is hot.", "He sat down in march.",
                                  "Explain how the first world war began."])
def test_a_message_that_means_no_day_gets_no_calendar(text):
    assert calendar_note(text, today=SUNDAY) is None


@pytest.mark.parametrize("today", [date(2026, 12, 14 + offset) for offset in range(7)] + [date(2024, 2, 27), date(2026, 12, 31)])
def test_every_weekday_is_found_on_both_sides_of_today(today):
    for index, name in enumerate(("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")):
        before, coming = last_and_coming(name, today)
        assert before.weekday() == coming.weekday() == index
        assert before < today < coming
        assert 1 <= (today - before).days <= 7 and 1 <= (coming - today).days <= 7


@pytest.mark.parametrize("question, said", [
    ("What date is next Tuesday?", "The coming Tuesday is 22 December 2026, in 2 days. Some people say “next Tuesday” for "
                                   "the one after that, 29 December 2026."),
    ("what day is tomorrow?", "Tomorrow is Monday, 21 December 2026."),
    ("when is the day after tomorrow?", "The day after tomorrow is Tuesday, 22 December 2026."),
    ("What date was last Friday?", "The last Friday was 18 December 2026, 2 days ago."),
    ("what date is Sunday", "Today is Sunday, 20 December 2026. The next one is 27 December 2026."),
    ("What day is it on the 3rd of March?", "3 March 2027 will be a Wednesday; this year's, 3 March 2026, was a Tuesday."),
    ("what day was 3 March?", "3 March 2026 was a Tuesday."),
])
def test_whole_questions_about_a_day_are_answered_exactly(question, said):
    assert date_answer(question, SUNDAY).split("\n")[0] == said


@pytest.mark.parametrize("question", ["when is thursday's meeting", "when is Friday the 13th?", "What day is payday?"])
def test_a_named_event_is_not_read_as_the_weekday_in_it(question):
    assert date_answer(question, SUNDAY) is None


def test_the_calendar_reaches_the_brain(tmp_path):
    notes = _prompt(tmp_path, [], "They moved my dentist from Tuesday to the day after. When is it now?")
    assert any(note.startswith("Worked out on this computer's calendar. Today is ") for note in notes)


# ------------------------------------------------------------------------- 2. questions about HAYAT itself

RUNTIME = types.SimpleNamespace(router=types.SimpleNamespace(
    config=yaml.safe_load((PROJECT_ROOT / "config" / "models.yaml").read_text(encoding="utf-8"))))


def test_the_two_part_question_about_hayat_is_answered_from_its_own_facts():
    question = "What version are you, and which model is answering me right now?"
    assert needs_live_web(question) is None and about_hayat_itself(question)
    intent = IntentRouter().route(question)
    assert intent.control == "SELF_SEVERAL"
    said = answer(intent.control, intent.entities, RUNTIME)
    assert said.startswith("I am HAYAT ") and "My answers are written by hayat:latest, built on qwen4-35b-a3b" in said


@pytest.mark.parametrize("question", [
    "which model is answering me right now?", "what model are you", "which AI model are you running on right now?",
    "what llm powers you", "what are you built on?", "what's your model", "which language model do you use",
    "what model am I talking to?", "are you based on gpt-4?"])
def test_which_model_is_a_question_for_the_settings(question):
    assert recognise(question)[0] == "SELF_MODEL"
    assert needs_live_web(question) is None


def test_being_taken_for_another_assistant_is_answered_plainly():
    control, entities = recognise("are you chatgpt?")
    assert answer(control, entities, RUNTIME).startswith("No, I am HAYAT, not chatgpt.")
    control, entities = recognise("are you Qwen?")
    assert answer(control, entities, RUNTIME).startswith("In part: my model is built on qwen4-35b-a3b")


@pytest.mark.parametrize("question", [
    "what version of python do you use", "which version should I install", "which model is best for coding right now?",
    "what model is this car?", "Is Tesla's new model out right now?", "what is a language model",
    "Which phone model is best?", "what is the best AI right now?"])
def test_other_versions_and_models_are_not_about_hayat(question):
    assert recognise(question) is None and without_own_questions(question) == question


def test_only_the_part_about_the_world_is_looked_up():
    question = "What version are you and what's the weather in Oslo right now?"
    assert recognise(question) is None
    need = needs_live_web(question)
    assert need is not None and need.query == "what's the weather in Oslo right now"
    assert own_facts(question, RUNTIME).startswith("I am HAYAT ")
    assert own_facts("how do planes fly?", RUNTIME) == "" == own_facts("what version are you?", RUNTIME)


def test_the_brain_is_given_the_part_about_hayat(tmp_path):
    from app.agent.conversation import ConversationService
    from tests.test_memory_recall_2026_11_29 import RecordingModel, _memory

    model = RecordingModel()
    chat = ConversationService(model, _memory(tmp_path), "session")
    chat.own_facts = lambda text: own_facts(text, RUNTIME)
    chat.reply("are you chatgpt and how do planes fly?")
    notes = [message.content for message in model.calls[0] if message.role == "system"]
    assert any(note.startswith("Facts about yourself") and "No, I am HAYAT, not chatgpt." in note for note in notes)


# ------------------------------------------------------------------------- 3. the everyday sources in plain words

@pytest.fixture
def robots_skipped(monkeypatch):
    from app.research import access_routes

    monkeypatch.setattr(access_routes, "owner_settings", lambda: {"robots": "skip_for_owner"})


@pytest.mark.parametrize("question, tool, arguments", [
    ("What is the air quality in Delhi right now?", "air_quality", {"place": "Delhi"}),
    ("how's the air in Beijing today", "air_quality", {"place": "Beijing"}),
    ("Delhi AQI", "air_quality", {"place": "Delhi"}),
    ("is the air safe to breathe in New York City today?", "air_quality", {"place": "New York City"}),
    ("public holidays in Germany 2027", "public_holidays", {"country": "Germany", "year": 2027}),
    ("when is the next public holiday in Spain?", "public_holidays", {"country": "Spain"}),
    ("is today a public holiday in France?", "public_holidays", {"country": "France"}),
    ("US federal holidays 2027", "public_holidays", {"country": "US", "year": 2027}),
    ("molecular weight of caffeine", "chemical_compound", {"name": "caffeine"}),
    ("what is the chemical formula of aspirin?", "chemical_compound", {"name": "aspirin"}),
])
def test_plain_questions_reach_the_everyday_sources(robots_skipped, question, tool, arguments):
    from app.intelligence.tools import ROUTED_NAMES, direct_plan

    assert tool in ROUTED_NAMES
    step = direct_plan(question, set(ROUTED_NAMES))
    assert (step["tool"], step["arguments"]) == (tool, arguments)


@pytest.mark.parametrize("question", [
    "how do I improve the air quality in my house?", "what is an air quality index", "what's a good aqi",
    "holidays in Japan", "what is a public holiday", "formula for the area of a circle",
    "what's the formula for compound interest", "chemical formula of the thing we discussed"])
def test_other_questions_do_not_reach_them(robots_skipped, question):
    from app.intelligence.explore import explore_request

    assert explore_request(question) is None


def test_while_the_owner_obeys_robots_txt_nothing_is_routed_to_them():
    from app.intelligence.explore import explore_request

    assert explore_request("What is the air quality in Delhi right now?") is None


def test_the_everyday_replies_say_the_figures_in_words():
    from app.intelligence.everyday import Everyday
    from app.intelligence.explore import explore_report
    from tests.test_everyday_facts import CAFFEINE, COUNTRIES, DELHI, US_2027, Explore

    everyday = Everyday(Explore({"AvailableCountries": COUNTRIES, "PublicHolidays/2027/US": US_2027,
                                 "PublicHolidays/2028/US": [{"date": "2028-01-01", "name": "New Year's Day"}],
                                 "air-quality-api": DELHI, "caffeine": CAFFEINE}), today=lambda: date(2027, 2, 1))
    air = explore_report(everyday.air("delhi"))
    assert air.startswith("Air quality in Delhi, India at 22:30 there: US index 196, unhealthy; European index 116")
    assert "worst 210 (very unhealthy) at 01:00, best 98 (moderate) at 09:00" in air and air.count("CC BY 4.0") == 1
    listed = explore_report(everyday.holidays("US"))
    assert listed.startswith("Today, Mon 1 Feb 2027, is not a public holiday in the United States.\nNext: Fri 12 Feb 2027, "
                             "Lincoln's Birthday (only US-CA, US-CT, US-IL, US-NY), in 11 days.")
    everyday.today = lambda: date(2027, 12, 27)           # after the year's last one, the next is in next year's list
    assert "Next: Sat 1 Jan 2028, New Year's Day, in 5 days." in explore_report(everyday.holidays("US"))
    assert explore_report(everyday.compound("caffeine")).startswith("Caffeine: formula C8H10N4O2, 194.19 g/mol.")


# ------------------------------------------------------------------------- the conversation's own language

def test_a_short_follow_up_stays_in_the_conversations_language():
    from app.languages import in_conversation

    assert in_conversation("E se depois eu der 15?", "pt").code == "pt"        # 99.7% French on its own
    assert in_conversation("¿Y si después regalo 20?", "es").code == "es"
    assert in_conversation("Und wenn ich dann 7 verschenke?", "es").code == "de"
    assert in_conversation("and if I give away 5?", "es").code == "en"
    assert in_conversation("E se depois eu der 15?", "").code == "fr"          # nothing to go by: as before


def test_the_offer_to_speak_a_language_is_made_in_it():
    from app.languages import OFFERS, install_offer, language_code, language_name

    assert install_offer("es").startswith("Leo y escribo español. Di «install Spanish»")
    assert install_offer("fi").startswith("You wrote in Finnish.")
    for code in OFFERS:
        assert f"install {language_name(code)}" in install_offer(code)
        assert language_code(language_name(code)) == code                      # the command it names is understood


@pytest.mark.parametrize("ending, finished", [
    ("121 - 15 = 106 biscoitos", True), ("4 × 5 = 20 kg", True), ("so 121 - 15 = 106 because we", False),
    ("121 - 15 = 106 and", False), ("which leaves you with a total of about one hundred and six", False)])
def test_a_sum_with_its_unit_closes_a_reply(ending, finished):
    from app.answers import _ends_finished

    assert _ends_finished("You had 25, you bought 8 packs of 12, which is 96 more, and that makes 121. " + ending) is finished


def test_a_continuation_that_opens_with_dots_joins_cleanly():
    from app.answers import merge

    assert merge("I counted the boxes and then I", "...wrote the total down.") == \
        "I counted the boxes and then I wrote the total down."


# ------------------------------------------------------------------------- 4. what the metacognition stage claims

def _judged(folder, rows):
    """A self-review log with (score, right) verdicts, and the stage HAYAT makes of it."""
    from app.cognitive_development import CognitiveDevelopment
    from app.self_review import SelfReviewLog, level_of

    memory = SimpleNamespace(path=folder / "agent.db")
    log = SelfReviewLog.beside(memory)
    for index, (score, right) in enumerate(rows):
        log.record({"at": "2026-12-20T10:00:00+00:00", "score": score, "level": level_of(score)}, "s", f"answer {index}")
        assert log.judge("s", f"answer {index}", 1 if right else -1)
    return CognitiveDevelopment(lambda: None, folder / "development.db")._metacognition(SimpleNamespace(memory=memory))


def test_equal_rates_are_not_called_a_relation(tmp_path):
    stage = _judged(tmp_path, [(0.8, False)] * 12 + [(0.55, False)] * 12)
    assert not stage.passed and "Higher self-confidence went with" not in stage.detail
    assert stage.detail.endswith("You found none of them right, so nothing shows yet whether its confidence tells a right reply "
                                 "from a wrong one.")
    assert "right. You found none" in stage.detail                                # the sentences are separated
    (tmp_path / "all").mkdir()
    assert "You found every one of them right" in _judged(tmp_path / "all", [(0.8, True)] * 25).detail


def test_confidence_that_tells_right_from_wrong_passes_and_a_coin_does_not(tmp_path):
    for name in ("good", "coin", "few"):
        (tmp_path / name).mkdir()
    good = _judged(tmp_path / "good", [(0.9, True)] * 14 + [(0.55, True)] * 2 + [(0.9, False)] * 2 + [(0.3, False)] * 12)
    assert good.passed and "so its confidence tells them apart" in good.detail and good.value > 0.8
    coin = _judged(tmp_path / "coin", [(0.9, True), (0.3, True), (0.9, False), (0.3, False)] * 6)
    assert not coin.passed and coin.value == 0.5 and "not yet clearly better than chance" in coin.detail
    few = _judged(tmp_path / "few", [(0.9, True)] * 22 + [(0.3, False)] * 2)
    assert not few.passed and "2 of the 5 replies you found wrong" in few.next_step


# ------------------------------------------------------------------------- 5. dates on the owner's calendar

def test_stored_times_are_shown_on_this_computers_calendar():
    from datetime import timedelta, timezone

    from app import localtime
    from app.research.citations import markdown_sources

    phoenix = timezone(timedelta(hours=-7))
    assert localtime.day("2026-12-21T01:40:12+00:00", phoenix) == "2026-12-20"
    assert localtime.minute("2026-12-21 01:40:12", phoenix) == "2026-12-20 18:40"      # stored without an offset: UTC
    assert localtime.day("2026-12-21", phoenix) == "2026-12-21"                         # a calendar day does not move
    assert localtime.minute(None) == "" and localtime.day("soon") == "soon"
    stamp = "2026-12-21T01:40:12+00:00"
    source = SimpleNamespace(title="Page", final_url="https://example.org/", retrieved_at=stamp)
    assert markdown_sources([source]) == f"[1] [Page](https://example.org/) — retrieved {localtime.day(stamp)}"


# ------------------------------------------------------------------------- 8. names of topics, and replies in the Voice studio

@pytest.mark.parametrize("message, title, subject", [
    ("Did you send that email to my landlord yesterday?", "Did you send that email to my landlord yesterday?",
     "send that email to my landlord yesterday"),
    ("How much free space is left on drive D?", "Free space left on drive D", "free space left on drive D"),
    ("What is the GDP forecast for India?", "GDP forecast for India", "GDP forecast for India"),
    ("What is wrong with my build?", "What is wrong with my build?", "wrong with my build"),
    ("can you explain how a transformer works?", "How a transformer works", "transformer works"),
    ("tell me what the difference between TCP and UDP is", "Difference between TCP and UDP", None),
    ("How do I bake sourdough bread at home?", "How to bake sourdough bread at home", "bake sourdough bread at home"),
    ("how many people live in India?", "How many people live in India?", "people live in India"),
    ("Can you draft an email to my landlord about the leaking tap?", "Draft an email to my landlord about the leaking tap",
     "draft an email to my landlord about the leaking tap"),
    ("My dentist appointment moved to Tuesday. What date is that?", "My dentist appointment moved to Tuesday", None),
    ("I'm reading Dune right now", "Dune", "Dune"),
    ("write a poem about rain", "Write a poem about rain", "write a poem about rain"),
])
def test_a_topics_name_reads_on_its_own(message, title, subject):
    from app.topics import subject_phrase, topic_title

    assert topic_title(message) == title
    assert subject is None or subject_phrase(message) == subject


def test_a_long_first_message_gives_a_short_name():
    from app.topics import topic_title

    title = topic_title("What are the best ways to save money on groceries when you have a family of five and a tight budget?")
    assert title == "Best ways to save money on groceries when you have a…" and len(title) <= 60


def test_a_cut_reply_never_ends_inside_a_link():
    from app.gui_rich import shortened

    assert shortened("Read [Weather in Phoenix](https://example.org/a/very/long/address) today", 40) == "Read …"
    assert shortened("short", 40) == "short"
    assert shortened("one two three four five", 12) == "one two …"


# ---------------------------------------------------------------------- 3b. a fact its own source could not give


def _outcome(tool: str, error: str = "", *, success: bool = False, complete: bool = False, cancelled: bool = False):
    return SimpleNamespace(complete=complete, cancelled=cancelled,
                           history=[{"tool": tool, "result": {"success": success, "error": error}}])


@pytest.fixture
def looking():
    """The assistant with its web search and its brain replaced by names."""
    from app.assistant import AssistantService

    service = object.__new__(AssistantService)
    service._research_in_background = lambda text, query=None: f"[searched: {query}]"
    service._conversation_reply = lambda text: f"[from memory: {text}]"
    return service


def test_a_country_the_holiday_source_does_not_list_is_searched_for(looking):
    said = looking._looked_up_instead("when is the next public holiday in Bhutan?", _outcome(
        "public_holidays", "Tool failed: LookupError: The holiday calendar does not cover Bhutan.\nmore"))
    assert said == ("The holiday calendar does not cover Bhutan.\nI searched the web instead.\n\n"
                    "[searched: when is the next public holiday in Bhutan?]")
    assert "[searched:" in looking._looked_up_instead("weather in Porto?", _outcome("weather_forecast", "MET Norway did not answer."))


def test_a_formula_the_chemistry_source_could_not_give_comes_from_memory_and_says_so(looking):
    said = looking._looked_up_instead("what is the formula of caffeine?", _outcome("chemical_compound"))
    assert said.startswith("Its source gave no answer.\nThis is from my own knowledge instead, not looked up:")
    assert said.endswith("[from memory: what is the formula of caffeine?]")


@pytest.mark.parametrize("outcome", [
    _outcome("public_holidays", success=True), _outcome("public_holidays", "x", complete=True),
    _outcome("public_holidays", "x", cancelled=True), _outcome("send_email", "x"), SimpleNamespace(history=[])])
def test_every_other_outcome_is_left_as_it_is(looking, outcome):
    assert looking._looked_up_instead("anything", outcome) is None
