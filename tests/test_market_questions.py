"""The measured market views asked for in chat (app/market_questions.py): the right view, and its numbers in sentences."""
from __future__ import annotations

import pytest

from app.intent.router import IntentRouter
from app.intent.spelling import straightened
from app.market_questions import told
from app.markets import direct_plan, market_request, report
from app.session import SessionState


@pytest.mark.parametrize(("text", "tool", "arguments"), [
    ("Give me a full bitcoin brief", "market_brief", {"symbol": "BTC", "asset": "crypto"}), ("brief me on apple stock", "market_brief", {"symbol": "AAPL", "asset": "stock"}), ("give me a quick rundown on nvidia", "market_brief", {"symbol": "NVDA", "asset": "stock"}),
    ("How good have your market predictions been?", "market_track_record", {}), ("how accurate are your bitcoin odds?", "market_track_record", {"symbol": "BTC"}), ("what's your market track record?", "market_track_record", {}),
    ("How are big funds positioned in bitcoin futures?", "market_positioning", {"market": "BTC"}), ("are hedge funds short the yen right now?", "market_positioning", {"market": "JPY"}), ("what does the cot report say about bitcoin?", "market_positioning", {"market": "BTC"}),
    ("How does bitcoin react to earthquakes?", "market_event_study", {"symbol": "BTC", "category": "earthquakes", "asset": "crypto"}), ("what happens to gold when there's a war?", "market_event_study", {"symbol": "GLD", "category": "conflict", "asset": "stock"}),
    ("Is the news about nvidia negative?", "market_sentiment", {"symbol": "NVDA"}), ("what’s the sentiment on Tesla?", "market_sentiment", {"symbol": "TSLA"}),
])
def test_the_question_reaches_its_view(text, tool, arguments):
    assert IntentRouter(None).route(text, SessionState()).entities.get("modality") == "markets"
    step = direct_plan(straightened(text), {tool})
    assert (step["tool"], step["arguments"]) == (tool, arguments) and direct_plan(straightened(text), set()) is None


@pytest.mark.parametrize(("text", "tool", "arguments"), [
    ("is bitcoin up today?", "market_quote", {"symbol": "BTC", "asset": "crypto", "asked": "up"}), ("is apple down today?", "market_quote", {"symbol": "AAPL", "asset": "stock", "asked": "down"}), ("how is tesla doing today?", "market_quote", {"symbol": "TSLA", "asset": "stock", "asked": "move"}),
    ("tesla stock today", "market_quote", {"symbol": "TSLA", "asset": "stock", "asked": "move"}), ("what's apple trading at?", "market_quote", {"symbol": "AAPL", "asset": "stock"}), ("how did bitcoin do this week?", "market_chart", {"symbol": "BTC", "asset": "crypto", "span": "1W", "asked": "move"}),
    ("how much did apple gain this month?", "market_chart", {"symbol": "AAPL", "asset": "stock", "span": "1M", "asked": "move"}), ("show me the bitcoin chart", "market_chart", {"symbol": "BTC", "asset": "crypto", "span": "1D", "asked": "chart"}),
    ("chart of nvidia stock this month", "market_chart", {"symbol": "NVDA", "asset": "stock", "span": "1M", "asked": "chart"}), ("show me the apple chart for the year", "market_chart", {"symbol": "AAPL", "asset": "stock", "span": "1Y", "asked": "chart"}),
])
def test_up_down_and_charts(text, tool, arguments):
    step = market_request(text)
    assert step["tool"] == tool and {key: value for key, value in step["arguments"].items() if key in arguments} == arguments
    assert IntentRouter(None).route(text, SessionState()).entities.get("modality") == "markets"


@pytest.mark.parametrize("text", ["how is Apple doing?", "is meta down right now?", "is amazon down?", "how did I do this week?", "did I go up today?", "how is the US doing today?", "how are you doing today?", "what's he looking at?", "house price", "book price",
                                  "tell me when dinner is at 8", "add house to my watchlist", "order book for house"])
def test_words_that_are_no_price(text):
    assert market_request(text) is None


def test_a_movement_and_a_chart_are_told_with_the_picture(tmp_path, monkeypatch):
    from app import charts
    from app.markets import drawn_chart

    monkeypatch.setattr(charts, "ROOT", tmp_path)
    candles = [{"time": 1_797_000_000 + number * 86_400, "open": 1, "high": 1, "low": 1, "close": 300.0 + number, "volume": 1} for number in range(30)]
    value = {"chart_view": True, "symbol": "AAPL", "asset": "stock", "quote": "USD", "range": "1M", "interval_minutes": 240, "change_pct": 9.7, "high": 331.0, "low": 299.0, "candles": candles, "source": "Kraken public API (OHLC)", "asked_move": "up"}
    value["picture"] = drawn_chart(value)
    text = report([{"tool": "market_chart", "arguments": {}, "result": {"success": True, "output": value}, "verification": {"passed": True}}])
    assert text.startswith("Yes: Apple is up 9.7% over the last 30 days, at $329.00.\nThe highest trade in that time was $331.00, the lowest $299.00.\n" + value["picture"]) and (tmp_path / value["picture"].rsplit("\\", 1)[-1]).is_file()


@pytest.mark.parametrize("text", ["how good are your predictions?", "tell me everything you know about bitcoin", "give me a brief on climate change", "how does my cat react to earthquakes?", "is the news about my town good?", "brief me on it", "how do funds work?"])
def test_neighbouring_questions_are_left_alone(text):
    assert market_request(text) is None


def test_the_views_in_sentences():
    positions = {"positioning_view": True, "contract": "Bitcoin futures (CME)", "report_date": "2026-12-15", "source": "CFTC", "basis": "Weekly report.", "leads_next_week": {"verdict": "No."},
                 "groups": {"leveraged": {"who": "leveraged funds", "net_contracts": -5200, "weekly_change_contracts": 300, "net_share_of_open_interest_pct": -18.4, "reading": "more short than usual"},
                            "managers": {"who": "asset managers", "net_contracts": 0, "weekly_change_contracts": 0, "net_share_of_open_interest_pct": 0, "reading": "as usual"}}}
    lines = told(positions)
    assert lines[1] == "- Leveraged funds: net short 5,200 contracts (18.4% of all open contracts), more short than usual; 300 more to the long side than a week before."
    assert lines[2] == "- Asset managers: neither long nor short (0% of all open contracts), as usual; unchanged in a week." and "Did it tell the next week's move so far? No." in lines and lines[-1] == "Source: CFTC. Weekly report."
    record = {"track_record_view": True, "symbol": "BTC", "pending": 2, "cards": [{"model": "history odds", "horizon_days": 7, "scored": 12, "verdict": "no better than chance so far"}]}
    assert told(record) == ["My odds for BTC, scored against what then happened:", "- History odds, a week ahead (12 scored): no better than chance so far", "2 more are not due yet."]
    assert told({"track_record_view": True, "symbol": "BTC", "pending": 1, "cards": []}) == ["There is no record to judge yet: 1 of my market odds waits for its day or week to be up."]
    assert told({"track_record_view": True, "symbol": "BTC", "pending": 0, "cards": []})[0].startswith("There is no record to judge yet: I have given no market odds so far.")
    assert told({"sentiment_view": True, "summary": "Mixed.", "source": "GDELT", "basis": "Titles only."}) == ["Mixed.", "Source: GDELT. Titles only."] and told({"price": 1}) == []


def test_the_report_of_the_market_tools_uses_them():
    value = {"event_study": True, "verdict": "Too few cases to say.", "source": "USGS", "basis": "Since 2020."}
    text = report([{"tool": "market_event_study", "arguments": {}, "result": {"success": True, "output": value}, "verification": {"passed": True}}])
    assert "Too few cases to say." in text and "Source: USGS. Since 2020." in text
