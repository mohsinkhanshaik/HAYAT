"""Questions about holidays, clock changes, the Sun, the Moon and eclipses are worked out, not remembered (app/calendar_facts.py).

"When is the next total solar eclipse?" was answered with one of the past, "When is the next leap year?" and "When do the clocks
go back in 2027?" with the subject of the question before. The dates behind them are checked in test_sky.py and test_moving_days.py.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app import calendar_facts as calendar
from app.answer_format import exact_local_answer
from app.intent.live_web import needs_live_web
from app.intent.router import IntentRouter
from app.session import SessionState

NOW = datetime(2026, 12, 22, 14, 30, tzinfo=timezone(timedelta(hours=-8)))     # a Tuesday


#: Rows of the GeoNames list that Location privacy installs. It is on the owner's computer and not in a fresh copy, and changed answers there: "UK" was the town Uk in Russia.
_TOWNS = """lat,lon,name,admin1,admin2,cc
43.20978,-77.69306,Greece,New York,Monroe County,US
55.079,98.8586,Uk,Irkutsk,,RU
34.54426,-91.96903,England,Arkansas,Lonoke County,US
13.6978,123.4892,Goa,Bicol,Province of Camarines Sur,PH
15.49574,73.82624,Panaji,Goa,North Goa,IN
42.39972,43.93667,Java,Mtskheta-Mtianeti,,GE
-6.9932,110.4203,Semarang,Central Java,,ID
40.05475,-88.25172,Savoy,Illinois,Champaign County,US
10.63504,-85.43772,Liberia,Guanacaste,,CR
41.98421,-86.10862,Dowagiac,Michigan,Cass County,US
39.33312,-82.9824,Chillicothe,Ohio,Ross County,US
37.99896,-86.16941,Brandenburg,Kentucky,Meade County,US
52.39886,13.06566,Potsdam,Brandenburg,,DE
53.92547,-1.82249,Ilkley,England,Bradford,GB
"""


@pytest.fixture(autouse=True)
def the_same_towns_everywhere(tmp_path, monkeypatch):
    """No list of towns, on whatever computer the tests run; ``town_list`` puts a small one in its place."""
    kept = (calendar._towns, calendar._region_names, calendar._known_spot, calendar.zone_of)
    monkeypatch.setattr(calendar, "_ROOT", tmp_path)
    for one in kept:
        one.cache_clear()
    yield
    for one in kept:
        one.cache_clear()


@pytest.fixture
def town_list(tmp_path):
    (tmp_path / "data" / "places").mkdir(parents=True)
    (tmp_path / "data" / "places" / "places.csv").write_text(_TOWNS, encoding="utf-8")


def answer(text: str) -> str:
    return calendar.calendar_answer(text, NOW) or "None"


@pytest.mark.parametrize("question,begins", [
    ("When is Easter 2027?", "Easter is on Sunday 28 March 2027, in 96 days (Good Friday 26 March, Easter Monday 29 March)."),
    ("When was Easter in 1987?", "Easter was on Sunday 19 April 1987, about 40 years ago"),
    ("Hey Hayat, when is Easter next year please?", "Easter is on Sunday 28 March 2027"),
    ("when is orthodox easter 2027", "Orthodox Easter is on Sunday 2 May 2027"), ("when is pancake day 2027", "Pancake Day (Shrove Tuesday) is on Tuesday 9 February 2027"),
    ("When is Mother's Day in the UK in 2027?", "Mother's Day in the UK and Ireland is on Sunday 7 March 2027"), ("what date is Mother's Day in America", "Mother's Day in the US, Canada, Australia, India and most of Europe is on Sunday 9 May 2027"),
    ("When is Black Friday 2027?", "Black Friday is on Friday 26 November 2027, in 339 days (Cyber Monday 29 November)."), ("when is thanksgiving in canada", "Thanksgiving in Canada is on Monday 11 October 2027"),
    ("when does ramadan 2028 begin", "Ramadan is expected to begin on Friday 28 January 2028, in 402 days (until 25 February; Eid al-Fitr is 26 February)."),
    ("When is Eid al-Adha 2027?", "Eid al-Adha is expected on Sunday 16 May 2027"), ("when is Eid in India", "Eid al-Fitr in India is expected on Wednesday 10 March 2027"),
    ("when is Ramadan 2027 in Pakistan?", "Ramadan in Pakistan is expected to begin on Tuesday 9 February 2027"), ("When does Ramadan end next year?", "Ramadan ends on Monday 8 March 2027, in 76 days; Eid al-Fitr is the day after, Tuesday 9 March."),
    ("When is Holi 2027?", "Holi is on Monday 22 March 2027"), ("how many days until Diwali 2027?", "311 days until Diwali: Friday 29 October 2027."), ("When is Chinese New Year 2027?", "The Chinese new year is on Saturday 6 February 2027, in 46 days (the Year of the Goat begins)."),
    ("When is Hanukkah 2026?", "Hanukkah began on Saturday 5 December 2026, 17 days ago"), ("when is nowruz", "Nowruz is on Sunday 21 March 2027"), ("when is independence day in india", "Independence Day in India is on Sunday 15 August 2027"),
    ("how many weeks till ramadan", "6 weeks and 6 days until Ramadan: Monday 8 February 2027."), ("how many sleeps till christmas", "3 days until Christmas Day: Friday 25 December 2026."),
    ("what is the chinese zodiac animal for 2027", "2027 is the Year of the Goat"), ("what is my chinese zodiac if I was born in 1994", "1994 is the Year of the Dog"),
])
def test_holidays_and_feasts(question, begins):
    assert answer(question).startswith(begins)


@pytest.mark.parametrize("question,begins", [
    ("is monday a bank holiday", "Yes, Monday 28 December 2026 is a bank holiday in England and Wales: Boxing Day (substitute day)."),
    ("is boxing day a bank holiday", "Yes, Boxing Day is a bank holiday in England and Wales. In 2026 it falls on a Saturday, so the day off is Monday 28 December 2026."),
    ("is easter monday a bank holiday in scotland", "No, Monday 29 March 2027 is not a bank holiday in Scotland."), ("is independence day 2027 a federal holiday", "Yes, Independence Day is a federal holiday in the United States. In 2027 it falls on a Sunday"),
    ("bank holidays in northern ireland 2027", "The 10 bank holidays in Northern Ireland in 2027:"), ("when is the next bank holiday in Scotland?", "The next bank holiday in Scotland is on Friday 25 December 2026"),
    ("when is the next public holiday in Ireland", "The next public holiday in Ireland is on Friday 25 December 2026, in 3 days: Christmas Day."), ("US federal holidays 2027", "The 12 federal holidays in the United States in 2027:"),
])
def test_bank_and_federal_holidays(question, begins):
    assert answer(question).startswith(begins)


@pytest.mark.parametrize("question,begins", [
    ("When do the clocks go back in the UK in 2027?", "In the UK the clocks go back on Sunday 31 October 2027, in 313 days: at 2:00 am they are set to 1:00 am, so that night is an hour longer. They go forward on Sunday 28 March 2027."),
    ("When does British Summer Time end in 2027?", "In the UK the clocks go back on Sunday 31 October 2027"), ("When does daylight saving time start in the US?", "In the US the clocks go forward on Sunday 14 March 2027, in 82 days: at 2:00 am they are set to 3:00 am"),
    ("have the clocks gone back?", "Yes. In the UK and the rest of Europe the clocks went back on Sunday 25 October 2026"), ("have the clocks gone forward yet in the UK", "Not yet."),
    ("do the clocks change in India?", "No, India doesn't change its clocks."), ("does Arizona observe daylight saving time?", "No, Arizona doesn't change its clocks."), ("do the clocks change this weekend?", "No. In the UK and the rest of Europe the clocks go forward on Sunday 28 March 2027"),
    ("is it daylight saving time in New York now?", "No, New York is not on summer time now (EST, UTC-05:00)."), ("when do the clocks go forward in Australia", "In Australia the clocks go forward on Sunday 3 October 2027"),
])
def test_clock_changes(question, begins):
    assert answer(question).startswith(begins)


@pytest.mark.parametrize("question,begins", [
    ("When is the next leap year?", "The next leap year is 2028: its 29 February is a Tuesday."), ("is 2100 a leap year?", "No, 2100 is not a leap year: it divides by 100 but not by 400."), ("What are the next five leap years?", "The next 5 leap years are 2028, 2032, 2036, 2040 and 2044."),
    ("How many days are in February 2028?", "February 2028 has 29 days."), ("What week number is it?", "It is week 52 of 2026, Monday 21 December 2026 to Sunday 27 December 2026"), ("what day of the year is it", "Today, Tuesday 22 December 2026, is day 356 of 365."),
    ("how many days are left in the year?", "9 days are left in 2026 after today"), ("how many working days are left this month", "7 weekdays (Monday to Friday, holidays not taken off) are left in December"),
    ("last friday of march 2027", "The last Friday of March 2027 is 26 March 2027"), ("what is the date of the third Monday of January 2027?", "The third Monday of January 2027 is 18 January 2027"), ("when is the next friday the 13th?", "The next Friday the 13th is in August 2027"),
    ("what day does christmas fall on in 2027", "Christmas Day is on Saturday 25 December 2027"),
])
def test_the_calendar_itself(question, begins):
    assert answer(question).startswith(begins)


@pytest.mark.parametrize("question,begins", [
    ("When is the next total solar eclipse?", "The next total solar eclipse is on Monday 2 August 2027, in 223 days, deepest at 10:06 UTC. It is total along a narrow path over Morocco, Spain, Algeria, Tunisia, Libya, Egypt"),
    ("when is the next solar eclipse", "The next solar eclipse is on Saturday 6 February 2027"), ("when was the last total solar eclipse?", "The last total solar eclipse was on Wednesday 12 August 2026"),
    ("when is the next total lunar eclipse", "The next total lunar eclipse is on Sunday 31 December 2028"), ("when is the next solar eclipse in India", "The next solar eclipse seen in India is on Monday 2 August 2027, in 223 days. There it is partial"),
    ("when is the next lunar eclipse in New York", "The next lunar eclipse seen in New York is on Tuesday 11 January 2028, in 385 days, deepest at 11:13 pm there (04:13 UTC)."),      # by its own date
    ("when was the last total solar eclipse in the UK", "The last total solar eclipse seen in the United Kingdom was on Wednesday 11 August 1999"),
    ("when is the next annular solar eclipse in india", "The next annular solar eclipse seen in India is on Wednesday 21 May 2031"), ("is there an eclipse this month", "No. There is no eclipse in December 2026. The next one is on Saturday 6 February 2027."),
    ("what eclipses are there in 2027?", "There are 4 eclipses in 2027:"),
    ("Can I see the next solar eclipse from London?", "No. The next solar eclipse, on Saturday 6 February 2027, is not seen from London. The next solar eclipse seen in London is on Monday 2 August 2027, in 223 days. In London it is partial, with up to 52%"),
    ("Is the next lunar eclipse visible from New York?", "Hardly. The next lunar eclipse, on Saturday 20 February 2027, is only a pale one"), ("Can we see the 2 August 2027 solar eclipse from Hyderabad?", "Yes. The solar eclipse is on Monday 2 August 2027, in 223 days. In Hyderabad it is partial, with up to 38%"),
    ("Was the solar eclipse in August 2026 visible in Spain?", "Yes. The solar eclipse was on Wednesday 12 August 2026"), ("Can people in Spain see the 2027 eclipse?", "Yes, 2 of them in 2027:"), ("Can I see an eclipse this year in Egypt?", "No. There is no eclipse left in 2026."),
    ("Can I see the eclipse from London tonight?", "No. There is no eclipse tonight."), ("Will the moon eclipse be visible in Tokyo next year?", "No. None of the 2 lunar eclipses in 2027 is seen from Tokyo."),
])
def test_eclipses(question, begins):
    assert answer(question).startswith(begins)


@pytest.mark.parametrize("question,begins", [
    ("When is the next full moon?", "The next full moon is tomorrow, Wednesday 23 December 2026, at 5:28 pm (this computer's time). The one after it is on Friday 22 January 2027."), ("is it a full moon tonight?", "Almost."), ("is it a new moon today?", "No. The last new moon was on Tuesday 8 December 2026"),
    ("how full is the moon tonight", "The Moon is a waxing gibbous: 98% of its face is lit."), ("When is the next blue moon?", "The next blue moon, the second full moon in one month, is on Sunday 31 December 2028"), ("When's the next supermoon", "The next supermoon is tomorrow"),
    ("when is the winter solstice", "The December solstice was yesterday, Monday 21 December 2026, at 12:50 pm"), ("when does spring start", "The March equinox is on Saturday 20 March 2027 at 12:24 pm"), ("when does summer start in Australia?", "In Australia and New Zealand summer starts on 1 December."),
    ("What time is sunset in London today?", "In London the Sun sets at 3:53 pm today (Tuesday 22 December) and rises at 8:05 am; the day is 7 h 48 min long."), ("what time does the sun come up tomorrow in Sydney", "In Sydney the Sun rises at 5:43 am on Wednesday 23 December 2026"),
    ("daylight hours in Reykjavik on 21 June", "In Reykjavik the day is 21 h 5 min long on Monday 21 June 2027: the Sun rises at 2:56 am and sets at 12:02 am (just after midnight that night)."),
    ("prayer times in Hyderabad today", "Prayer times in Hyderabad on Tuesday 22 December 2026: Fajr 5:25 am, Sunrise 6:43 am, Dhuhr 12:16 pm, Asr 3:24 pm, Maghrib 5:46 pm, Isha 7:04 pm."), ("what time is iftar in Istanbul today", "Maghrib (Iftar) in Istanbul is at 5:38 pm"),
])
def test_the_sun_and_the_moon(question, begins):
    assert answer(question).startswith(begins)


@pytest.mark.parametrize("sentence", """what is Ramadan?|what is a solar eclipse?|what is a blue moon?|when is mum's birthday?|what week is shark week?|when is the best day to visit Paris?|when is the next train to Leeds|when is the next election in the UK?
when is the next season of The Witcher|when does the next iPhone come out|how many days does it take to walk to Rome|when is my dentist appointment|how long until dinner|why do we have leap years?|what happens in a lunar eclipse|write a poem about the full moon
what should I cook for Christmas|remind me on Christmas Day to call mum|how do I photograph a solar eclipse|what do people eat at Diwali|set an alarm for sunrise|how far is the moon|when was the eclipse album released|what time does the bank close on Christmas Eve
book a table for new year's eve|when was Easter Island discovered|when does winter olympics start|how many days until my holiday|when did daylight saving time start in history|how do I change the clock on my oven|why do the clocks change|when is the next long weekend
how many weeks pregnant am I|when is spring break|when is the moon landing anniversary|what is dark matter|when does it get dark matter|is it dark in here|what is my star sign|what day did World War 2 end|is monday free for you|when do sunflowers bloom|when is sunday lunch served
Can I see the eclipse in the photo?|Can I watch Eclipse in Leeds?|will the eclipse plugin be visible in the menu?|Can you see the northern lights and the eclipse from Leeds?|eclipse""".replace("\n", "|").split("|"))
def test_other_questions_are_left_alone(sentence):
    assert answer(sentence) == "None"


def test_only_the_value_when_only_the_value_is_asked_for():
    assert exact_local_answer("When is Easter 2027? Just the date.") == "Sunday 28 March 2027"
    assert exact_local_answer("When is the next leap year? Reply with only the year.") == "2028"
    assert exact_local_answer("Is 2028 a leap year? Just the answer.") == "Yes"


# --------------------------------------------------------------- one question after another
def _told(router: IntentRouter, state: SessionState, text: str):
    intent = router.route(text, state)
    state.last_user_input = text
    return intent


def test_a_follow_up_keeps_the_question_it_follows():
    router, state = IntentRouter(None), SessionState()
    assert _told(router, state, "When is Easter 2027?").classification_source == "local_calculation"
    assert "Easter is on Sunday 16 April 2028" in _told(router, state, "and in 2028?").response
    assert "Diwali is on Tuesday 17 October 2028" in _told(router, state, "and Diwali?").response           # after a follow-up, not only after a question
    assert "Diwali is on" in _told(router, state, "what about next year?").response
    _told(router, state, "When do the clocks go back in the UK in 2027?")
    assert _told(router, state, "and in the US?").response.startswith("In the US the clocks go back on Sunday 7 November 2027")
    _told(router, state, "What time is sunset in London?")
    step = _told(router, state, "and in Leeds?").entities["plain_steps"][0]
    assert step == ("sky_times", {"place": "Leeds", "asked": "What time is sunset in Leeds"})
    _told(router, state, "What time is it in London?")
    step = _told(router, state, "and in Leeds?").entities["plain_steps"][0]
    assert step == ("sky_times", {"place": "Leeds", "about": "time", "asked": "what time is it in Leeds"})
    assert _told(router, state, "and in Nairobi?").response.startswith("In Nairobi it's")                  # after a town that was looked up


def test_a_follow_up_needs_a_question_before_it():
    router, state = IntentRouter(None), SessionState()
    state.last_user_input = "What is the capital of France?"
    assert router.route("and in 2028?", state).classification_source != "plain_request"


# --------------------------------------------------------------- a town that has to be looked up
@pytest.mark.parametrize("sentence,place", [
    ("What time is sunset in Leeds?", "Leeds"), ("what time is sunset today?", "here"), ("when does it get dark tonight", "here"), ("prayer times", "here"), ("when is fajr in Bradford", "Bradford"), ("When is the next solar eclipse in Leeds?", "Leeds"),
    ("Can I see the next solar eclipse from my house?", "here"), ("Will the next lunar eclipse be visible in Leeds?", "Leeds"), ("What time is sunrise in Srinagar on 1 June 2027? Just the time.", "Srinagar"),
])
def test_the_tool_is_asked_about_towns_unknown_here(sentence, place):
    intent = IntentRouter(None).route(sentence, SessionState())
    ((tool, arguments),) = intent.entities["plain_steps"]
    assert (tool, arguments["place"]) == ("sky_times", place)


def _leeds(place: str) -> dict:
    if place == "Nowhere":
        raise ValueError("not found")
    if not place:
        raise ValueError("I could not read this computer's location")
    return {"name": "Leeds, England, United Kingdom", "latitude": 53.79648, "longitude": -1.54785, "country_code": "GB", "timezone": "Europe/London"}


def test_the_tool_answers_for_the_town_that_was_found():
    tool = calendar.SkyTimes(_leeds, clock=lambda: NOW)
    said = tool.answer("Leeds", "What time is sunset in Leeds")
    assert said["answer"].startswith("In Leeds the Sun sets at 3:46 pm today (Tuesday 22 December) and rises at 8:23 am") and said["zone"] == "Europe/London"
    assert "In Leeds it is partial, with up to 45%" in tool.answer("Leeds", "When is the next solar eclipse in Leeds?")["answer"]
    assert tool.answer("Leeds", "What time is sunset in Leeds? Just the time.")["answer"] == "3:46 pm"
    assert tool.answer("Leeds", about="prayers", day="tomorrow")["answer"].startswith("Prayer times in Leeds")
    with pytest.raises(calendar.PlaceUnknown, match="I couldn't find a place called “Nowhere”"):
        tool.answer("Nowhere", "sunset in Nowhere")
    with pytest.raises(calendar.PlaceUnknown, match="Name the town"):
        tool.answer("here", "what time is sunset?")
    assert calendar.PlaceUnknown.for_owner


def test_the_chat_says_what_the_tool_worked_out():
    from app.plain_requests import told

    said = calendar.SkyTimes(_leeds, clock=lambda: NOW).answer("Leeds", "What time is sunset in Leeds")
    event = {"tool": "sky_times", "arguments": {}, "result": {"success": True, "output": said, "error": None}, "verification": {"passed": True}}
    assert "In Leeds the Sun sets at 3:46 pm" in told([event]) and "timezone" not in told([event])


# --------------------------------------------------------------- dates for a longer request
@pytest.mark.parametrize("request_,lines", [
    ("Plan my Diwali party", ["- Diwali: Friday 29 October 2027, in 311 days"]), ("When is the next solar eclipse and how do I photograph it?", ["The next solar eclipse is on Saturday 6 February 2027"]),
    ("I want to visit my mum in Hyderabad for Eid al-Fitr 2027, when should I book the flights?", ["- Eid al-Fitr: Tuesday 9 March 2027", "in Hyderabad most likely a day later, Wednesday 10 March 2027"]),
    ("Give me a content calendar for my bakery covering Valentine's Day, Mother's Day in the UK and Easter", ["Sunday 7 March 2027", "Sunday 28 March 2027", "Sunday 14 February 2027"]),
    ("Explain why the clocks change in the UK and when they change next", ["the clocks go forward on Sunday 28 March 2027"]), ("Is Ramadan during winter next year, and how long are the days in London then?", ["Monday 8 February 2027", "In London the day is 9 h 32 min long"]),
])
def test_the_brain_is_given_the_dates_a_request_needs(request_, lines):
    note = calendar.facts_note(request_, NOW)
    assert all(line in note for line in lines) and "today is Tuesday 22 December 2026" in note


@pytest.mark.parametrize("request_", ["Write a short poem about Easter", "Tell me a joke about Black Friday", "What is the capital of France?", "How do I boil an egg?"])
def test_and_nothing_where_no_date_is_needed(request_):
    assert not calendar.facts_note(request_, NOW)


def test_a_worked_out_date_needs_no_web_search():
    assert needs_live_web("When is the next total solar eclipse?") is None and needs_live_web("When do the clocks go back this year?") is None


def test_the_ability_is_in_the_catalog_and_on_the_shortlist():
    from app.capabilities import CATALOG

    area = next(area for area in CATALOG if area.key == "calendar")
    assert "sky_times" in area.tools and calendar.TOOL_NAMES == {"sky_times"}


def test_every_country_has_a_clock_and_samoa_is_not_american_samoa():
    """The time-zone list's "Samoa (American)" was taken for Samoa, a day away; twelve countries had no clock at all (2026-12-24)."""
    from app.calendar_facts import zone_of
    from app.country_figures import _countries

    assert [row[0] for row in _countries().values() if not zone_of(row[0])] == []
    assert zone_of("Samoa")[1] == "Pacific/Apia" and zone_of("American Samoa")[1] == "Pacific/Pago_Pago"
    assert zone_of("Taiwan")[1] == "Asia/Taipei" and zone_of("the Vatican")[1] == "Europe/Rome" and zone_of("Kosovo")[1] == "Europe/Belgrade"


# --------------------------------------------------------------- what a name stands for, and whose clock counts there
@pytest.mark.parametrize("place,zone", [("Greece", "Europe/Athens"), ("UK", "Europe/London"), ("Liberia", "Africa/Monrovia"), ("England", "Europe/London"), ("Greece, New York", "America/New_York"), ("Ilkley", "Europe/London"),
                                        ("Chillicothe", "America/New_York")])
def test_a_country_is_no_small_town_of_the_same_name(town_list, place, zone):
    """With the list of towns installed, the last eclipse "in the UK" was the one of Uk in Russia, and Greece a town in the state of New York (2026-12-24)."""
    assert calendar.zone_at(place)[1] == zone


@pytest.mark.parametrize("place", ["Goa", "Java", "Savoy", "Brandenburg", "Dowagiac"])
def test_a_region_and_a_town_between_two_clocks_are_looked_up(town_list, place):
    assert calendar.zone_at(place) is None
    assert calendar.sky_request(f"What time is it in {place}?") == {"place": place, "about": "time", "asked": f"What time is it in {place}"}


def test_a_town_that_only_the_list_knows_is_named_with_its_state_or_country(town_list):
    assert calendar.clock_in("Chillicothe", NOW).startswith("In Chillicothe, Ohio it's 5:30 PM on Tuesday, 22 December 2026")
    assert calendar.clock_in("Ilkley", NOW).startswith("In Ilkley, United Kingdom it's 10:30 PM")


def test_the_nearest_main_city_is_not_always_the_clock():
    """It was an hour out for nine of HAYAT's own cities and for one town in eleven (2026-12-24)."""
    for town in ("Odesa", "Kharkiv", "Donetsk"):
        assert calendar.zone_at(town)[1] == "Europe/Kyiv"
    assert calendar.sure_zone(45.36, 36.47, "UA", "Crimea") == "Europe/Simferopol"
    assert calendar.sure_zone(41.98, -86.11, "US", "Michigan") == "" and calendar.sure_zone(39.33, -82.98, "US", "Ohio") == "America/New_York"
    assert calendar.sure_zone(-23.4, -46.5, "BR", "São Paulo") == "America/Sao_Paulo" and calendar.sure_zone(60.0, 105.0, "RU", "") == ""
    assert calendar.sure_zone(15.4, 74.0, "IN", "Goa") == "Asia/Kolkata"


@pytest.mark.parametrize("sentence,place", [("What time is it in Leeds?", "Leeds"), ("What's the time in Goiânia?", "Goiânia"), ("what time is it in nashville, tennessee", "nashville, tennessee"), ("What time is it in Leeds? Just the time.", "Leeds")])
def test_the_time_in_a_town_unknown_here_is_looked_up(sentence, place):
    """The clock knew only the cities with a time zone of their name; the rest was left to the brain's memory."""
    intent = IntentRouter(None).route(sentence, SessionState())
    ((tool, arguments),) = intent.entities["plain_steps"]
    assert (tool, arguments["place"], arguments["about"]) == ("sky_times", place, "time")


@pytest.mark.parametrize("sentence", ["What time is it in UTC?", "What time is it in the meeting?", "what time is it in seconds", "What time is it in my village?", "What time is it in Leeds when it's 3pm in London?", "What time is it?", "time in prison"])
def test_other_times_are_no_town(sentence):
    assert calendar.sky_request(sentence, NOW) is None


def test_the_tool_tells_the_time_in_a_town_that_was_found():
    tool = calendar.SkyTimes(_leeds, clock=lambda: NOW)
    assert tool.answer("Leeds", "What time is it in Leeds?")["answer"].startswith("In Leeds it's 10:30 PM on Tuesday, 22 December 2026 (GMT")
    assert tool.answer("Leeds", about="time")["answer"].startswith("In Leeds it's 10:30 PM")
    assert calendar.report_lines(tool.answer("Leeds", "What time is it in Leeds?")).endswith("\nFor Leeds, England, United Kingdom.")
    assert calendar.report_lines(tool.answer("Leeds", "What time is it in Leeds? Just the time.")) == "10:30 PM"


def test_no_clock_is_guessed_where_several_count():
    from app.plain_requests import not_done

    siberia = calendar.SkyTimes(lambda place: {"name": "Siberia, Russia", "latitude": 60.0, "longitude": 105.0, "country_code": "RU", "region": "Krasnoyarsk Krai", "timezone": None}, clock=lambda: NOW)
    with pytest.raises(calendar.PlaceUnknown, match="more than one time zone around Siberia"):
        siberia.answer("Siberia", "What time is it in Siberia?")
    event = {"tool": "sky_times", "arguments": {}, "expected": {"final": True}, "result": {"success": False, "error": "PlaceUnknown: I couldn't find a place called “Nowhereville”. Say the town with its country."}}
    assert not_done([event]) == "I couldn't find a place called “Nowhereville”. Say the town with its country."       # not "I couldn't find that out: sky times failed: …"


def test_this_computers_own_place_has_this_computers_clock():
    """Dowagiac lies nearer to Knox in Indiana, an hour behind, than to Detroit."""
    here = calendar.SkyTimes(lambda place: {"name": "Dowagiac", "latitude": 41.98, "longitude": -86.11, "country_code": "US"}, clock=lambda: NOW.astimezone(ZoneInfo("America/Detroit")))
    assert calendar._hours_ahead(here.answer("here", "what time is sunset today?")["zone"], 2026) == (-5.0, -4.0)
