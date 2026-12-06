"""How accurate and useful HAYAT has been, read from records only (app/usefulness.py, 2026-11-21)."""
import sqlite3
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.cognitive_scorecard import mind_request
from app.forecasts import ForecastLedger
from app.owner_feedback import OwnerFeedback
from app.usefulness import usefulness_report

NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


def runtime(tmp_path, *, scorecard=None):
    memory = SimpleNamespace(path=tmp_path / "memory" / "agent.db")
    events = SimpleNamespace(path=tmp_path / "events.db")
    return SimpleNamespace(memory=memory, events=events, forecasts=ForecastLedger(tmp_path / "forecasts.db"),
                           scorecard=SimpleNamespace(status=lambda: scorecard or {"measured": "never"}))


def tool_events(path, rows):
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE events(id INTEGER PRIMARY KEY, timestamp TEXT, event_type TEXT, payload_json TEXT)")
        db.executemany("INSERT INTO events(timestamp,event_type,payload_json) VALUES(?,?,?)", rows)


def test_with_nothing_recorded_every_part_says_it_is_not_measured(tmp_path):
    value = usefulness_report(runtime(tmp_path), now=NOW)
    text = value["text"]
    assert value["replies"]["judged"] == 0 and value["tools"]["started"] == 0
    assert "none yet" in text and "none judged yet" in text and "never measured" in text
    assert "I do not grade myself" in text and "unmeasured, not good or bad" in text


def test_recorded_verdicts_forecasts_measures_and_tool_calls_are_counted(tmp_path):
    rt = runtime(tmp_path, scorecard={"measured_at": "2026-11-20T10:00:00+00:00", "held_out_accuracy": .973,
                                      "reasoning_accuracy": .9, "hallucination_rate": .005, "prediction_lift": .12,
                                      "calibration_error": .041})
    feedback = OwnerFeedback.beside(rt.memory)
    for rating in (1, 1, 1, -1):
        feedback.record(rating, "reply", "", "what is 2+2", "4")
    ledger = rt.forecasts
    for verdict in ("right", "partly", "wrong"):
        forecast_id = ledger.record("forecast india gdp growth for next year",
                                    "Probably yes: the trend and the recent volatility point to it staying above that "
                                    "level, about 60%.", now=NOW - timedelta(days=10))
        assert forecast_id
        ledger.judge(forecast_id, verdict)
    recent = (NOW - timedelta(days=1)).isoformat()
    old = (NOW - timedelta(days=30)).isoformat()
    tool_events(rt.events.path, [(recent, "TOOL_COMPLETED", "{}")] * 8 + [(recent, "TOOL_FAILED", '{"started": true}')] * 2
                + [(recent, "TOOL_FAILED", '{"started": false}')] + [(old, "TOOL_COMPLETED", "{}")] * 5)
    value = usefulness_report(rt, now=NOW)
    assert value["replies"] == {"judged": 4, "right": 3, "wrong": 1, "right_rate": .75, "corrections_checked": 0,
                                "corrections_supported": 0, "corrections_against": 0}
    assert value["forecasts"]["judged"] == 3 and value["forecasts"]["hit_rate"] == .5
    assert value["tools"] == {"days": 14, "started": 10, "finished": 8, "failed": 2, "refused_before_starting": 1,
                              "finished_rate": .8}
    text = value["text"]
    assert "3 right, 1 wrong" in text and "75% right of 4" in text and "hit rate 50%" in text
    assert "held-out accuracy 97%" in text and "prediction lift +12 points" in text and "calibration error 0.041" in text
    assert "10 calls started, 8 finished, 2 failed (80% finished)" in text and "1 was refused by policy" in text


@pytest.mark.parametrize("text,tool", [
    ("how useful are you?", "usefulness_report"), ("how helpful have you been", "usefulness_report"),
    ("how accurate are you", "usefulness_report"), ("how often are you right?", "usefulness_report"),
    ("are you actually useful", "usefulness_report"), ("how good are your answers", "usefulness_report"),
    ("how accurate are your answers?", "usefulness_report"), ("how useful have your replies been", "usefulness_report"),
    ("how reliable are you?", None),                     # the tools' track record (app/self_knowledge.py)
    ("how accurate are your forecasts?", "forecast_ledger"), ("show me your scorecard", "cognitive_scorecard"),
    ("how useful is python for data science", None), ("how accurate is this map", None),
])
def test_questions_about_hayats_usefulness_reach_the_report(text, tool):
    assert mind_request(text) == tool


def test_the_report_is_the_reply_and_the_tool_is_registered(tmp_path):
    from app.observed_reply import render
    from app.usefulness import register_usefulness_tools

    value = usefulness_report(runtime(tmp_path), now=NOW)
    assert render(value) == value["text"]
    registered = {}

    class Registry:
        def register(self, name, description, schema, risk, permission, handler):
            registered[name] = (risk, permission, handler)

    register_usefulness_tools(Registry(), lambda: runtime(tmp_path))
    risk, permission, handler = registered["usefulness_report"]
    assert (risk, permission) == ("low", "system_read") and handler()["usefulness_report"] is True


@pytest.mark.parametrize("text", ["will bitcoin be above 100k next week?", "what will the price of gold be next month?",
                                  "what are the chances that it rains tomorrow", "will the euro be worth more next year",
                                  "predict the weather tomorrow", "forecast india gdp growth for 2027"])
def test_everyday_forecast_questions_are_kept_for_a_verdict(text):
    # Until 2026-11-21 the first four were not read as forecasts, so their answers were never kept or judged.
    from app.forecasts import is_forecast_request

    assert is_forecast_request(text)


@pytest.mark.parametrize("text", ["what will you do next?", "will you be at home?", "what is the probability density function",
                                  "how do I calculate odds ratios"])
def test_questions_that_only_look_like_forecasts_are_not_kept(text):
    from app.forecasts import is_forecast_request

    assert not is_forecast_request(text)
