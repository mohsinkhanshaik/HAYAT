"""HAYAT's predictions are kept as made and scored once (app/prediction_records.py, 2026-12-12).

Before this, nothing stopped a rewrite: an UPDATE of a forecast's text, its odds or its score went through silently,
and two market resolutions running together could score one forecast twice, the second time from other prices.
"""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from app.forecasts import ForecastLedger as ConversationForecasts
from app.market_intelligence import DAY, MIN_SCORED
from app.market_intelligence import ForecastLedger as MarketForecasts
from app.prediction_records import KEPT_AS_MADE, SCORED_ONCE, guard, guarded
from app.situation import SituationModel

START = 1_700_000_000.0
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
LONG_ANSWER = ("India's growth next year will most likely land between 6.2 and 6.8 percent, led by services and "
               "public investment, with the monsoon and oil prices as the main risks.")


class Alternating:
    """Daily closes 100, 101, 100, 101 ...: a market that goes up on even days and down on odd ones."""

    def __init__(self, days=80, shift=0.0):
        self.daily = [{"time": int(START + index * DAY), "close": 100.0 + (index % 2) + shift} for index in range(days)]

    def candles(self, symbol, interval=1440, asset="auto"):
        return symbol, "crypto", list(self.daily)


def _refused(db, statement, parameters, message):
    with pytest.raises(sqlite3.IntegrityError, match=message):
        db.execute(statement, parameters)


# ------------------------------------------------------------------ forecasts given in conversation
def test_a_conversation_forecast_is_never_rewritten_but_the_owner_can_correct_a_verdict(tmp_path):
    ledger = ConversationForecasts(tmp_path / "forecasts.db")
    kept = ledger.record("predict india's growth next year", LONG_ANSWER, now=NOW)
    assert kept
    with sqlite3.connect(ledger.path) as db:
        _refused(db, "UPDATE forecasts SET forecast=? WHERE id=?", ("Growth will be exactly 6.5 percent.", kept),
                 KEPT_AS_MADE)
        _refused(db, "UPDATE forecasts SET check_on=? WHERE id=?", ("2030-01-01", kept), KEPT_AS_MADE)
        db.execute("UPDATE forecasts SET forecast=forecast WHERE id=?", (kept,))  # no change: allowed
    assert ledger.judge(kept, "wrong")["judged"]
    assert ledger.judge(kept, "right", "I misread the figure")["judged"]  # the owner's verdict stays theirs to fix
    queued = []
    assert ledger.queue_lookups(queued.append, today=NOW.date() + timedelta(days=800)) == 0  # judged: not due
    row = ledger.recent(1)[0]
    assert row["forecast"] == LONG_ANSWER and row["verdict"] == "right"


def test_an_existing_forecast_database_is_guarded_when_opened(tmp_path):
    path = tmp_path / "forecasts.db"
    with sqlite3.connect(path) as db:  # the schema as it was before 2026-12-12, with one forecast in it
        db.executescript("""
            CREATE TABLE forecasts(id INTEGER PRIMARY KEY AUTOINCREMENT, made_at TEXT NOT NULL, question TEXT NOT NULL,
                forecast TEXT NOT NULL, subject TEXT NOT NULL DEFAULT '', topic_id TEXT NOT NULL DEFAULT '',
                check_on TEXT NOT NULL, lookup_queued INTEGER NOT NULL DEFAULT 0, verdict TEXT NOT NULL DEFAULT '',
                judged_at TEXT, note TEXT NOT NULL DEFAULT '');
            INSERT INTO forecasts(made_at, question, forecast, check_on) VALUES('2026-11-01', 'q', 'old forecast', '2027-01-01');
        """)
    ConversationForecasts(path).stats()
    with sqlite3.connect(path) as db:
        assert guarded(db, "forecasts") == {"kept_as_made"}
        _refused(db, "UPDATE forecasts SET forecast='rewritten' WHERE id=1", (), KEPT_AS_MADE)


# ------------------------------------------------------------------ market odds
def test_a_market_forecast_keeps_its_odds_and_is_scored_once(tmp_path):
    ledger = MarketForecasts(tmp_path / "markets.db")
    assert ledger.record("BTC", "crypto", "situation odds", 1, 100.0, .7, .5, low=95.0, high=105.0, nominal=.8,
                         now=START)
    with ledger._connect() as db:
        _refused(db, "UPDATE forecasts SET p_up=.9 WHERE symbol='BTC'", (), KEPT_AS_MADE)
    assert ledger.resolve(Alternating(), now=START + 10 * DAY) == 1
    with ledger._connect() as db:
        row = db.execute("SELECT outcome, up FROM forecasts").fetchone()
        assert row == (101.0, 1)
        _refused(db, "UPDATE forecasts SET outcome=99.0, up=0", (), SCORED_ONCE)
        _refused(db, "UPDATE forecasts SET resolved_at=NULL", (), SCORED_ONCE)
        _refused(db, "UPDATE forecasts SET high=200.0", (), KEPT_AS_MADE)
    assert ledger.resolve(Alternating(shift=50.0), now=START + 20 * DAY) == 0  # nothing open: nothing scored again


def test_two_resolutions_at_once_score_a_forecast_once(tmp_path):
    first = MarketForecasts(tmp_path / "markets.db")
    second = MarketForecasts(tmp_path / "markets.db")
    first.record("BTC", "crypto", "situation odds", 1, 100.0, .7, .5, now=START)

    class ResolvedMeanwhile(Alternating):
        """While the second resolution reads prices, the first one scores the same forecast."""

        def candles(self, symbol, interval=1440, asset="auto"):
            assert first.resolve(Alternating(), now=START + 10 * DAY) == 1
            return symbol, "crypto", [{**candle, "close": candle["close"] + 50} for candle in self.daily]

    # Before 2026-12-12 the second resolution overwrote the score with its own prices (outcome 151).
    assert second.resolve(ResolvedMeanwhile(), now=START + 10 * DAY) == 0
    with first._connect() as db:
        assert db.execute("SELECT outcome FROM forecasts").fetchone()[0] == 101.0


def test_the_record_card_shows_whether_the_stated_chances_meant_what_they_said(tmp_path):
    ledger = MarketForecasts(tmp_path / "markets.db")
    for index in range(MIN_SCORED):  # 90 % "up" every day, on a market that goes up every other day
        ledger.record("BTC", "crypto", "confident", 1, 100.0 + index % 2, .9, .5, now=START + index * DAY)
    assert ledger.resolve(Alternating(), now=START + 60 * DAY) == MIN_SCORED
    card = ledger.record_card("BTC")["cards"][0]
    assert card["calibration"] == [{"said_up": "90-100 %", "forecasts": MIN_SCORED, "said_up_pct": 90.0,
                                    "went_up_pct": 50.0}]
    assert card["calibration_gap_pts"] == 40.0
    assert "40 points from what happened" in card["verdict"]
    assert MarketForecasts._calibration([]) == {"buckets": [], "gap_pts": None}
    few = MarketForecasts._verdict(3, .1, [], 12.0)
    assert few.startswith("Only 3 scored") and "points" not in few  # too few to judge: no calibration claim


# ------------------------------------------------------------------ the guess of the next request
class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 1, 9, 0).astimezone()

    def __call__(self):
        return self.now


def test_a_guess_of_the_next_request_is_kept_and_scored_once(tmp_path):
    clock = Clock()
    model = SituationModel(tmp_path / "experience.db", clock=clock)
    for _ in range(3):
        model.observe_turn("search the web for the latest AI news")
        clock.now += timedelta(minutes=2)
        model.observe_turn("turn on the camera and tell me what you see")
        clock.now += timedelta(minutes=2)
    with sqlite3.connect(model.path) as db:
        assert guarded(db, "situation_predictions") == {"kept_as_made", "scored_once"}
        scored = db.execute("SELECT id FROM situation_predictions WHERE resolved=1 LIMIT 1").fetchone()[0]
        _refused(db, "UPDATE situation_predictions SET hit=1 - hit WHERE id=?", (scored,), SCORED_ONCE)
        _refused(db, "UPDATE situation_predictions SET areas='[\"research\"]' WHERE id=?", (scored,), KEPT_AS_MADE)
        _refused(db, "UPDATE situation_predictions SET resolved=0 WHERE id=?", (scored,), SCORED_ONCE)
    assert model.accuracy()["checked"] >= 1


# ------------------------------------------------------------------ the guard itself
def test_the_guard_accepts_only_plain_names(tmp_path):
    with sqlite3.connect(tmp_path / "x.db") as db:
        db.execute("CREATE TABLE odds (id INTEGER PRIMARY KEY, p REAL, done INTEGER, hit INTEGER)")
        with pytest.raises(ValueError):
            guard(db, "odds; DROP TABLE odds", made=("p",))
        with pytest.raises(ValueError):
            guard(db, "odds", made=("p) OR (1",))
        with pytest.raises(ValueError):
            guard(db, "odds", made=())
        guard(db, "odds", made=("p",), scored=("hit",), scored_flag="done")
        guard(db, "odds", made=("p",), scored=("hit",), scored_flag="done")  # idempotent
        assert guarded(db, "odds") == {"kept_as_made", "scored_once"}
        db.execute("INSERT INTO odds (p, done, hit) VALUES (.6, 0, NULL)")
        db.execute("UPDATE odds SET hit=1, done=1")  # scoring an open guess is allowed, once
        _refused(db, "UPDATE odds SET hit=0", (), SCORED_ONCE)
