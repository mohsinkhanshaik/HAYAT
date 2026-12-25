"""When the exchanges trade (app/market_hours.py): their holidays by rule, open or closed at a moment, and how that is asked."""
from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import pytest

from app.intent.router import IntentRouter
from app.market_hours import EXCHANGES, MarketHours, easter, frankfurt_closed, hours_request, london_closed, london_early, new_york_closed, new_york_early, report_lines, state
from app.session import SessionState


def test_the_holidays_are_those_the_exchanges_publish():
    """nyse.com, londonstockexchange.com and cashmarket.deutsche-boerse.com, read on 2026-12-22."""
    assert {"2026-01-01", "2026-04-03", "2026-04-06", "2026-05-01", "2026-12-24", "2026-12-25", "2026-12-31"} <= set(map(str, frankfurt_closed(2026))) and {"2027-03-26", "2027-03-29", "2027-12-24", "2027-12-31"} <= set(map(str, frankfurt_closed(2027)))
    assert sorted(map(str, new_york_closed(2026))) == ["2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25"]
    assert sorted(map(str, new_york_closed(2027))) == ["2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24"]
    assert sorted(map(str, new_york_early(2026))) == ["2026-11-27", "2026-12-24"] and list(map(str, new_york_early(2027))) == ["2027-11-26"]
    assert {"2026-12-25", "2026-12-28", "2026-08-31"} <= set(map(str, london_closed(2026))) and {"2027-01-01", "2027-03-26", "2027-03-29", "2027-05-03", "2027-05-31", "2027-08-30"} <= set(map(str, london_closed(2027)))
    assert sorted(map(str, london_early(2026))) == ["2026-12-24", "2026-12-31"] and [str(easter(year)) for year in (2024, 2026, 2027, 2030)] == ["2024-03-31", "2026-04-05", "2027-03-28", "2030-04-21"]


@pytest.mark.parametrize(("place", "moment", "open_", "changes"), [
    ("new york", datetime(2026, 12, 22, 15, 0, tzinfo=UTC), True, "2026-12-22 16:00"), ("new york", datetime(2026, 12, 22, 1, 20, tzinfo=UTC), False, "2026-12-22 09:30"), ("new york", datetime(2026, 12, 24, 17, 59, tzinfo=UTC), True, "2026-12-24 13:00"),
    ("new york", datetime(2026, 12, 24, 19, 0, tzinfo=UTC), False, "2026-12-28 09:30"), ("london", datetime(2026, 12, 24, 13, 0, tzinfo=UTC), False, "2026-12-29 08:00"), ("tokyo", datetime(2026, 12, 22, 3, 0, tzinfo=UTC), False, "2026-12-22 12:30"),
    ("mumbai", datetime(2026, 12, 22, 5, 0, tzinfo=UTC), True, "2026-12-22 15:30"), ("dubai", datetime(2026, 12, 26, 8, 0, tzinfo=UTC), False, "2026-12-28 10:00"),
])
def test_open_or_closed_and_when_that_changes(place, moment, open_, changes):
    found = state(place, moment)
    assert found["open"] is open_ and f"{found['closes' if open_ else 'opens']:%Y-%m-%d %H:%M}" == changes


@pytest.mark.parametrize(("text", "wanted"), [
    ("is the stock market open?", {"exchange": "new york", "asked": "open"}), ("Is the stock market open today?", {"exchange": "new york", "asked": "open"}), ("is the market open right now?", {"exchange": "new york", "asked": "open"}), ("is wall street closed?", {"exchange": "new york", "asked": "closed"}),
    ("when does the stock market open?", {"exchange": "new york", "asked": "opens"}), ("what time does the stock market close?", {"exchange": "new york", "asked": "close"}), ("when does the london stock exchange close?", {"exchange": "london", "asked": "close"}),
    ("is the nyse open tomorrow?", {"exchange": "new york", "asked": "open", "date": "2026-12-23"}), ("is the stock market open on christmas?", {"exchange": "new york", "asked": "open", "date": "2026-12-25"}), ("are the markets closed on good friday?", {"exchange": "new york", "asked": "closed", "date": "2027-03-26"}),
    ("nyse hours", {"exchange": "new york", "asked": "hours"}), ("what are the trading hours of the tokyo stock exchange?", {"exchange": "tokyo", "asked": "hours"}), ("is the indian stock market open?", {"exchange": "mumbai", "asked": "open"}), ("is the dubai market open?", {"exchange": "dubai", "asked": "open"}),
    ("is the ftse open?", {"exchange": "london", "asked": "open"}), ("does the stock market close early on christmas eve?", {"exchange": "new york", "asked": "close", "date": "2026-12-24"}), ("will the stock market be open on monday?", {"exchange": "new york", "asked": "open", "date": "2026-12-28"}),
])
def test_how_people_ask(text, wanted):
    assert hours_request(text, today=date(2026, 12, 22)) == wanted
    assert IntentRouter(None).route(text, SessionState()).entities["plain_steps"][0][0] == "market_hours"


@pytest.mark.parametrize("text", ["is the fish market open?", "is the supermarket open?", "is the farmers market open today?", "is the shop open?", "when does the bank open?", "is the housing market open to first-time buyers?", "how is the market?", "open the market window"])
def test_other_markets(text):
    assert hours_request(text) is None


def test_the_answer_in_words():
    at = lambda *moment: MarketHours(lambda: datetime(*moment, tzinfo=UTC))
    text = report_lines(at(2026, 12, 22, 15, 0).check("new york", "open"))
    assert text.startswith("Yes: the New York Stock Exchange and Nasdaq are open now and close at ") and "in 6 hours." in text
    text = report_lines(at(2026, 12, 22, 1, 20).check("new york", "close"))
    assert text.startswith("The New York Stock Exchange and Nasdaq are closed. They open at ") and ", and close at " in text and "Normal hours: Monday to Friday, 09:30 to 16:00 in New York" in text
    assert report_lines(at(2026, 12, 22, 1, 20).check("new york", "open", "2026-12-25")).startswith("No: the New York Stock Exchange and Nasdaq stay closed on Friday, 25 December 2026: Christmas Day.")
    text = report_lines(at(2026, 12, 22, 1, 20).check("new york", "open", "2026-12-24"))
    assert "trade on Thursday, 24 December 2026, from " in text and "They close early: Christmas Eve." in text
    text = report_lines(at(2026, 12, 22, 3, 0).check("tokyo", "open"))
    assert "is closed for the midday break." in text and "not the public holidays in Tokyo" in text
    text = report_lines(at(2026, 12, 26, 12, 0).check("london", "closed"))
    assert text.startswith("Yes: the London Stock Exchange is closed for the weekend.")
    text = report_lines(at(2026, 12, 22, 5, 0).check("mumbai", "hours"))
    assert text.startswith("The Indian exchanges NSE and BSE trade Monday to Friday, 09:15 to 15:30 in Mumbai.\nThe Indian exchanges NSE and BSE are open now")


def test_every_exchange_has_a_real_time_zone():
    assert all(ZoneInfo(exchange.zone) and all(start < end for start, end in exchange.sessions) for exchange in EXCHANGES.values())


def test_in_the_chat():
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        text = runtime.assistant.handle("Is the stock market open?").response.display_text
        assert text.startswith(("Yes: the New York Stock Exchange", "No: the New York Stock Exchange")) and "Normal hours" in text
    finally:
        runtime.close()
