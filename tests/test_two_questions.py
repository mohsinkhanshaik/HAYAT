"""Two questions in one message (app/two_questions.py), the people of a town (app/town_people.py) and going on from a rate. No network."""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest

from app import two_questions
from app.country_figures import CountryFigures, NotKnown, figures_request, report_lines
from app.dates import date_answer
from app.intent.router import IntentRouter
from app.money_rates import MoneyRates, rates_again, rates_request
from app.session import SessionState
from app.topics import subject_phrase
from app.town_people import town_request
from tests.test_money_rates import TODAY as RATE_DAY, Sources

TODAY = date(2026, 12, 24)


# ------------------------------------------------------------------------------------------------ two questions
@pytest.mark.parametrize(("text", "first", "second"), [
    ("What's the time in Nairobi and how many people live there?", "What's the time in Nairobi?", "how many people live in Nairobi?"),
    ("Is it raining in Leeds? What time does the sun set there?", "Is it raining in Leeds?", "What time does the sun set in Leeds?"),
    ("how much is the euro and how is gold doing?", "how much is the euro?", "how is gold doing?"),
    ("what time is it in Tokyo and in London?", "what time is it in Tokyo?", "what time is it in London?"),
    ("what's the weather in Oslo and London tomorrow?", "what's the weather in Oslo tomorrow?", "what's the weather in London tomorrow?"),
    ("what is 2+2 and what is 3*7?", "what is 2+2?", "what is 3*7?"),
    ("how many people live in Kenya and how many in Uganda?", "how many people live in Kenya?", "how many people live in Uganda?"),
    ("is 7919 a prime number and what is its square root?", "is 7919 a prime number?", "what is the square root of 7919?"),
    ("what is 12 squared and what is its double?", "what is 12 squared?", "what is 12 times 2?"),
    ("What's 18% of 2450, and how much is that in euros if it's dollars?", "What's 18% of 2450?", "how much is 441 USD in euros?"),
    ("What's 18% of 2450 dollars and what's that in euros?", "What's 18% of 2450 dollars?", "how much is 441 USD in euros?"),
])
def test_the_two_halves(text, first, second):
    assert [first, second] in two_questions.halves(text)


@pytest.mark.parametrize("text", [
    "What is the capital of Kenya? And what is its population?",            # its: of what the first answer names
    "how do I boil an egg and how long does it take?",
    "what's the weather in Trinidad and Tobago?",
    "is there a bank there and when does it open?",
    "/doctor and what is 2+2",
])
def test_what_belongs_together_is_not_cut(text):
    assert two_questions.halves(text) == []


def routed(text, session=None):
    return IntentRouter(None).route(text, session or SessionState())


@pytest.mark.parametrize(("text", "tools"), [
    ("What's the time in Nairobi and how many people live there?", ["country_figures"]),
    ("good morning! what's the time in Nairobi and how many people live there?", ["country_figures"]),
    ("hi! what's the gold price and how many people live in Leeds?", ["commodity_price", "country_figures"]),
    ("what's the weather in Oslo and what time is it there?", ["weather_forecast"]),
    ("how many people live in Peru and what is the GDP of Chile?", ["country_figures", "country_figures"]),
    ("Who owes me money and what's 15% of 80?", ["books_question"]),
])
def test_both_are_looked_up_at_once(text, tools):
    intent = routed(text)
    assert [tool for tool, _arguments in intent.entities["plain_steps"]] == tools and len(intent.entities["parts"]) == 2


@pytest.mark.parametrize("text", ["what is the capital of Kenya and how many people live there?", "open notepad and tell me the time", "how do I boil an egg and how long does it take?",
                                  "What day is it? What time is it?", "how many people live in Kenya and Uganda?"])
def test_everything_else_stays_one_message(text):
    assert "parts" not in routed(text).entities


def test_two_sums_need_no_tool():
    intent = routed("what is 2+2 and what is 3*7?")
    assert "2+2 = 4" in intent.response and "3*7 = 21" in intent.response


@pytest.fixture
def say(tmp_path, monkeypatch):
    """The whole assistant without its brain; prices, figures and the weather are stood in for."""
    from app import charts
    from app.runtime import build_runtime

    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")
    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    asked = []

    def stand_in(tool, answer):
        def handler(**arguments):
            asked.append((tool, arguments))
            found = answer(arguments)
            if isinstance(found, Exception):
                raise found
            return found
        object.__setattr__(runtime.registry.get(tool), "handler", handler)     # the specification is frozen; the runtime is this test's own

    stand_in("country_figures", lambda a: {"country_figures": True, "figure": "population", "countries": [], "town": a["town"], "country": "Kenya", "people": 5_545_000, "geonames": 4_397_073, "year": 2016, "how": "", "item": "Q3870", "others": []}
             if a.get("town") else NotKnown("I couldn't reach the World Bank just now."))
    rates = MoneyRates(Sources, today=lambda: RATE_DAY)
    stand_in("currency_convert", lambda a: rates.convert(**a))

    def said(text):
        return runtime.assistant.handle(text).response.display_text

    said.runtime, said.asked = runtime, asked
    yield said
    runtime.close()


def test_both_answers_in_one_reply(say):
    answer = say("What's the time in Nairobi and how many people live there?")
    time, people = answer.index("In Nairobi it's"), answer.index("About 5.5 million people live in Nairobi, Kenya: 5,545,000 (2016).")
    assert time < people and "GeoNames lists 4,397,073" in answer
    assert say.asked == [("country_figures", {"figure": "population", "town": "Nairobi"})]


def test_the_weather_is_told_too(say, monkeypatch):
    weather = {"explore": "weather_forecast", "place": "Lisbon", "when": "now", "about": "general", "answer": ["In Lisbon it is 14 °C and cloudy."], "source": "Open-Meteo", "note": "", "now": {"source": "Open-Meteo"}, "days": [], "coming": [], "basis": "A forecast is a model's calculation, not a measurement at the place."}
    object.__setattr__(say.runtime.registry.get("weather_forecast"), "handler", lambda **arguments: weather)
    answer = say("hey, what's the weather in Lisbon and what time is it there?")
    assert answer.index("In Lisbon it is 14 °C and cloudy.") < answer.index("In Lisbon it's ")


def test_one_that_cannot_be_found_out_leaves_the_other(say, monkeypatch):
    searched = []
    monkeypatch.setattr(say.runtime.assistant, "_research_in_background", lambda text, query="", **more: searched.append(query) or "The web says 344 billion dollars.")
    answer = say("What's the GDP of Chile and what time is it in Tokyo?")
    assert answer.index("I couldn't reach the World Bank just now. I searched the web instead.") < answer.index("The web says 344 billion dollars.") < answer.index("In Tokyo it's")
    assert len(searched) == 1 and "Tokyo" not in searched[0]
    monkeypatch.setattr(say.runtime.assistant, "_stays_offline", lambda: True)
    answer = say("What's the GDP of Chile and what time is it in Paris?")
    assert answer.startswith("I couldn't reach the World Bank just now.") and "In Paris it's" in answer and len(searched) == 1


# ------------------------------------------------------------------------------------------------ the people of a town
@pytest.mark.parametrize(("text", "town"), [
    ("how many people live in Nairobi?", "Nairobi"), ("population of Leeds", "Leeds"), ("Dubai population", "Dubai"), ("how big is the population of Dubai?", "Dubai"), ("how many inhabitants does Bergen have?", "Bergen"),
    ("what's Karachi's population?", "Karachi"), ("how many people live in Hyderabad, Pakistan?", "Hyderabad, Pakistan"), ("how many people live in nairobi", "nairobi"),
    ("how many people live in poverty?", ""), ("how many people live in the US?", ""), ("how many people live in my house?", ""), ("how many people live in space?", ""), ("how many people live in rural areas?", ""),
    ("how many people live in Taiwan?", ""), ("what is Hayat's population?", ""), ("what is the world population", ""), ("how many people live in Leeds and Bradford?", ""), ("how many people work in Leeds?", ""),
])
def test_which_town(text, town):
    assert town_request(text) == town


def test_an_unknown_town_goes_to_the_web(say, monkeypatch):
    from app.country_figures import as_question

    assert as_question("and Ambridge?", {"figure": "population", "town": "Ambridge"}) == "population of Ambridge"
    searched = []
    monkeypatch.setattr(say.runtime.assistant, "_research_in_background", lambda text, query="", **more: searched.append(query) or "Ambridge is a village in a radio play.")
    object.__setattr__(say.runtime.registry.get("country_figures"), "handler", lambda **arguments: (_ for _ in ()).throw(NotKnown("I found no town called “Ambridge” with its number of people in GeoNames.")))
    answer = say("how many people live in Ambridge?")
    assert answer.startswith("I found no town called “Ambridge”") and "I searched the web instead." in answer and len(searched) == 1


def test_a_country_stays_a_country():
    assert figures_request("how many people live in Kenya?", SessionState(), []) == {"figure": "population", "countries": ["KEN"]}


class Places:
    """GeoNames through Open-Meteo, and Wikidata; ``down`` names what doesn't answer."""

    TOWNS = {"nairobi": [("Nairobi", "Kenya", "", 184745, 4_397_073)], "hyderabad": [("Hyderabad", "India", "Telangana", 1269843, 6_993_262), ("Hyderabad", "Pakistan", "Sindh", 1176734, 1_386_330)], "ambridge": []}
    DATED = {184745: [(5_545_000, "2016", "PreferredRank", ""), (3_240_155, "2010", "NormalRank", "")], 1176734: [(1_732_693, "2017", "NormalRank", "census"), (1_166_894, "1998", "NormalRank", "census")]}

    def __init__(self, *down):
        self.down, self.asked = down, []

    def fetch(self, url, max_bytes=0, accept=None, timeout=None, request_headers=None):
        from urllib.parse import parse_qs, urlsplit

        self.asked.append(url)
        if any(part in url for part in self.down):
            raise OSError("no answer")
        query = parse_qs(urlsplit(url).query)
        if "geocoding" in url:
            rows = [{"id": number, "name": name, "country": country, "admin1": region, "population": people, "feature_code": "PPL"} for name, country, region, number, people in self.TOWNS.get(query["name"][0].casefold(), [])]
            return SimpleNamespace(content=json.dumps({"results": [{"id": 1, "name": "Nairobi County", "feature_code": "ADM1", "population": 9_999_999}, *rows]}).encode())
        assert "HAYAT" in request_headers["User-Agent"]                    # Wikimedia wants to know who asks
        number = int(query["query"][0].split('wdt:P1566 "')[1].split('"')[0])
        rows = [{"item": {"value": "http://www.wikidata.org/entity/Q3870"}, "people": {"value": str(people)}, "when": {"value": f"{year}-01-01T00:00:00Z"}, "rank": {"value": f"http://wikiba.se/ontology#{rank}"}, **({"how": {"value": how}} if how else {})}
                for people, year, rank, how in self.DATED.get(number, [])]
        return SimpleNamespace(content=json.dumps({"results": {"bindings": rows}}).encode())


def test_a_town_with_its_year_and_the_other_count():
    places = Places()
    figures = CountryFigures(lambda: places)
    answer = report_lines(figures.look_up("population", town="Nairobi"))
    assert answer.splitlines()[0] == "About 5.5 million people live in Nairobi, Kenya: 5,545,000 (2016)."
    assert "GeoNames lists 4,397,073. Cities are counted within different borders, so figures differ." in answer and "Source: Wikidata (Q3870) and GeoNames." in answer
    before = len(places.asked)
    figures.look_up("population", town="Nairobi")
    assert len(places.asked) == before                                     # read once a day


def test_two_towns_of_one_name():
    figures = CountryFigures(lambda: places)
    places = Places()
    first = report_lines(figures.look_up("population", town="Hyderabad"))
    assert "Hyderabad, India" in first and "The Hyderabad in Sindh, Pakistan has 1,386,330." in first and "which gives no year" in first
    second = report_lines(figures.look_up("population", town="Hyderabad, Pakistan"))
    assert "About 1.7 million people live in Hyderabad, Pakistan: 1,732,693 (census of 2017)." in second and "India" not in second


def test_wikidata_silent_and_no_such_town():
    places = Places("wikidata")
    figures = CountryFigures(lambda: places)
    assert "About 4.4 million people live in Nairobi, Kenya: 4,397,073." in report_lines(figures.look_up("population", town="Nairobi"))
    with pytest.raises(NotKnown, match="no town called “Ambridge”"):
        figures.look_up("population", town="Ambridge")


def test_going_on_from_a_town():
    session = SessionState()
    session.last_figures = {"figure": "population", "town": "Nairobi", "countries": []}
    answered = [{"role": "assistant", "content": "About 5.5 million people live in Nairobi, Kenya.\nSource: Wikidata (Q3870) and GeoNames."}]
    assert figures_request("and Mombasa?", session, answered) == {"figure": "population", "town": "Mombasa"}
    assert figures_request("and in Kenya?", session, answered) == {"figure": "population", "countries": ["KEN"]}
    assert figures_request("and the weather?", session, answered) is None
    assert figures_request("and Mombasa?", session, [{"role": "assistant", "content": "Hello!"}]) is None
    assert figures_request("GDP of Peru", session, answered) == {"figure": "gdp", "countries": ["PER"]}


# ------------------------------------------------------------------------------------------------ going on from a rate
def chain(*messages):
    """What each message asks for, the first one alone and the others about the one before."""
    last, found = None, []
    for text in messages:
        now = rates_again(text, last, today=TODAY) if last else rates_request(text)
        found.append(now)
        if now:
            last = {"tool": now[0], "arguments": now[1]}
    return found


def test_a_currency_goes_on():
    _first, rupees, chart, pound, up, year, round_ = chain("show me the euro rate", "and in rupees?", "chart it for the last month", "and the pound?", "is it up this week?", "and in 2015?", "the other way round")
    assert rupees == ("currency_convert", {"base": "euro", "target": "INR"})
    assert chart == ("currency_convert", {"base": "euro", "target": "INR", "asked": "chart", "span": "month"})
    assert pound == ("currency_convert", {"base": "pound", "target": "INR", "asked": "chart", "span": "month"})
    assert up == ("currency_convert", {"base": "pound", "target": "INR", "asked": "up", "span": "week"})
    assert year == ("currency_convert", {"base": "pound", "target": "INR", "since": "2015-01-01", "until": "2015-12-31"})
    assert round_ == ("currency_convert", {"base": "INR", "target": "pound"})


def test_an_amount_goes_on():
    _first, pounds, more, yen, yesterday = chain("100 dollars in euros", "and in pounds?", "and 250?", "and yen?", "what about yesterday?")
    assert pounds == ("currency_convert", {"base": "dollars", "target": "GBP", "amount": 100.0})
    assert more == ("currency_convert", {"base": "dollars", "target": "GBP", "amount": 250.0})
    assert yen == ("currency_convert", {"base": "dollars", "target": "yen", "amount": 250.0})
    assert yesterday == ("currency_convert", {"base": "dollars", "target": "yen", "amount": 250.0, "date": "2026-12-23"})


def test_a_raw_material_goes_on():
    _first, silver, rupees, gram, ten, gold, carat, nasdaq = chain("gold price", "and silver?", "in rupees", "per gram", "and for 10 grams?", "and gold?", "22 carat?", "and the nasdaq?")
    assert silver == ("commodity_price", {"name": "silver"}) and rupees == ("commodity_price", {"name": "silver", "currency": "INR"})
    assert gram == ("commodity_price", {"name": "silver", "currency": "INR", "unit": "gram", "amount": 1.0}) and ten[1]["amount"] == 10.0
    assert gold == ("commodity_price", {"name": "gold", "currency": "INR"}) and carat == ("commodity_price", {"name": "gold", "currency": "INR", "carat": 22})
    assert nasdaq == ("stock_index", {"name": "Nasdaq"})
    _first, both, kilo = chain("silver price please", "per gram in rupees", "in dollars per kilo")
    assert both == ("commodity_price", {"name": "silver", "unit": "gram", "amount": 1.0, "currency": "INR"}) and kilo[1] == {"name": "silver", "unit": "kilo", "amount": 1.0, "currency": "USD"}


@pytest.mark.parametrize("text", ["and my brother?", "thanks", "and the weather?", "ok", "in the morning", "and what about dinner?", "open notepad", "and in March?", "chart my expenses", "is he up?", ""])
def test_something_else_does_not_go_on(text):
    assert rates_again(text, {"tool": "currency_convert", "arguments": {"base": "euro"}}, today=TODAY) is None


def test_only_the_very_next_message_goes_on(say):
    from app.session import SessionState as State

    router, session = IntentRouter(None), State()
    session.last_rate, session.last_user_input = {"tool": "currency_convert", "arguments": {"base": "euro"}, "asked": "show me the euro rate"}, "show me the euro rate"
    assert router.route("and in rupees?", session).entities["plain_steps"] == [("currency_convert", {"base": "euro", "target": "INR"})]
    session.last_user_input = "how are you?"
    assert "plain_steps" not in router.route("and in rupees?", session).entities
    say("hi there, can you show me the euro rate")                         # through the whole assistant, with a greeting in front
    say("and in rupees?")
    assert say.asked[-1] == ("currency_convert", {"base": "euro", "target": "INR"})


# ------------------------------------------------------------------------------------------------ days from a date, and small things
@pytest.mark.parametrize(("text", "first"), [
    ("What day is 100 days before my deadline on 14 March 2027?", "100 days before 14 March 2027 is Friday, 4 December 2026."),
    ("what date is 3 weeks after 5 January 2027?", "3 weeks after 5 January 2027 is Tuesday, 26 January 2027."),
    ("what's the date 6 months after 31 August 2026?", "6 months after 31 August 2026 is Sunday, 28 February 2027."),
    ("what day is a week after Easter 2027?", "1 week after 28 March 2027 is Sunday, 4 April 2027."),
    ("what day is 30 days after the invoice date (12 March 2027)?", "30 days after 12 March 2027 is Sunday, 11 April 2027."),
    ("my sister's birthday is on 9 June, how many weeks until then?", "23 weeks and 6 days until Wednesday, 9 June 2027 (167 days)."),
    ("our wedding is on 31 August 2027, how many months do we have left?", "8 months and 7 days until Tuesday, 31 August 2027 (250 days)."),
    ("how many months until 24 February 2027?", "2 months until Wednesday, 24 February 2027 (62 days)."),
    ("how long until 3 March?", "69 days until Wednesday, 3 March 2027."),
])
def test_days_counted_from_a_date(text, first):
    assert date_answer(text, TODAY).splitlines()[0] == first


@pytest.mark.parametrize("text", ["what is 3 days after surgery like?", "what happens 2 weeks after 5 January?", "what is 2 years after high school worth?", "What time is 3 hours before 14:00?"])
def test_other_befores_and_afters(text):
    assert date_answer(text, TODAY) is None


@pytest.mark.parametrize(("text", "parts"), [
    ("I have 340 euros and buy 3 lamps at 45 euros each. How much do I have left?", ["**€205** left", "3 lamps at €45 each come to €135"]),
    ("I had 50 pounds and bought 2 books at 12.99 each and a pen for 3 pounds. What's my change?", ["**£21.02** left", "£28.98"]),
    ("I have $20 and spend $25, how much is left?", ["**$5** short"]),
    ("If I have 100 dollars and pay 100 dollars what is left?", ["comes out even"]),
])
def test_what_is_left(text, parts):
    from app.price_sums import asked

    assert all(part in asked(text, None)["say"] for part in parts)


@pytest.mark.parametrize("text", ["I have 100 euros and spend 20% of it, how much is left?", "I have 3 dogs and buy 2 leads at 8 euros each. How much?", "I have 500 rupees and 3 kids. How much do they get?",
                                  "I have 340 euros and 12 dollars and buy a lamp for 45 euros. How much is left?", "I have 10 minutes left, what should I do?"])
def test_other_sums_go_to_the_brain(text):
    from app.price_sums import asked

    assert asked(text, None) is None


@pytest.mark.parametrize(("text", "first"), [("What's 18% of 2450 dollars?", "18% of 2450 = 441 dollars (2450 × 18 / 100)."), ("£250 plus £37.50", "250 + 37.50 = £287.50."), ("what is 3 times 45 pounds?", "3 * 45 = 135 pounds."),
                                             ("what is $120 + €30?", None), ("how much is 100 dollars in euros?", None)])
def test_a_sum_keeps_its_currency(text, first):
    from app.calculation import calculation_answer

    assert (calculation_answer(text) or "").split("\n")[0] == (first or "")


def test_a_phrase_in_another_language_is_a_short_answer():
    from app.answers import Depth, detect_depth

    assert detect_depth("how do I say good morning in Swahili?") == detect_depth("what's the Spanish word for bread?") == Depth.NORMAL


def test_a_greeting_is_no_subject():
    assert subject_phrase("hi there, can you show me the euro rate") == "euro rate"


def test_how_many_for_a_goal():
    from app import price_sums

    assert "34" in price_sums.asked("how many tune-ups at 45 euros do I need for 1500 a month?", None)["say"]
