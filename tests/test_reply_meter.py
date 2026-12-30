"""What every reply cost is noted in numbers, and told when asked (app/reply_meter.py)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app import concurrency
from app.reply_meter import ReplyMeter, note_generation, note_step
from tests.test_capabilities import runtime as runtime  # noqa: F401 (the fixture)

CALL = {"prompt_eval_count": 3000, "prompt_eval_cached_count": 2600, "eval_count": 120, "prompt_eval_duration": 500_000_000, "eval_duration": 3_500_000_000, "load_duration": 0}


@pytest.fixture
def meter(tmp_path):
    return ReplyMeter(tmp_path / "costs.db")


def _rows(meter):
    db = meter._connect()
    try:
        return [dict(row) for row in db.execute("SELECT * FROM replies ORDER BY id")]
    finally:
        db.close()


def test_a_turn_leaves_one_row_of_numbers_with_what_its_threads_did(meter):
    with meter.turn(lambda: {"way": "QUESTION question_form", "mode": "DEEP", "model": "hayat:latest"}):
        note_generation(CALL)
        note_step()
        worker = concurrency.thread(target=lambda: note_generation(CALL), context=concurrency.CALLER)        # part of the reply
        worker.start()
        worker.join()
        other = concurrency.thread(target=lambda: note_generation(CALL), context=concurrency.FRESH)          # the background learner
        other.start()
        other.join()
        with meter.turn():                                                                                    # a turn asked from inside it
            note_step()
    rows = _rows(meter)
    assert len(rows) == 1
    assert {key: rows[0][key] for key in ("calls", "read", "wrote", "brain_ms", "steps", "way")} == {
        "calls": 2, "read": 800, "wrote": 240, "brain_ms": 8000, "steps": 2, "way": "QUESTION question_form"}


def test_the_report_compares_the_last_days_with_those_before(meter):
    now = datetime.now(UTC)
    db = meter._connect()
    with db:
        for number in range(20):
            db.execute("INSERT INTO replies(at,seconds,way,mode,calls,read,wrote,brain_ms,steps) VALUES(?,?,?,?,?,?,?,?,?)",
                       ((now - timedelta(days=1, minutes=number)).isoformat(timespec="seconds"), 5 + number, "QUESTION", "AUTO", number % 2, 400, 200, 4000, 0))
            db.execute("INSERT INTO replies(at,seconds,way,mode,calls,read,wrote,brain_ms,steps) VALUES(?,?,?,?,?,?,?,?,?)",
                       ((now - timedelta(days=9)).isoformat(timespec="seconds"), 78, "LEARNING", "DEEP", 5, 9000, 900, 70000, 0))
    db.close()
    found = meter.report()
    assert (found["replies"], found["median_s"], found["with_the_brain"], found["before"]["median_s"]) == (20, 14.5, 10, 78)
    assert meter.line() == ("- Speed in the last 7 days: 20 replies, half of them within 14.5 seconds, nine in ten within 23. 10 needed my brain: half within 15 seconds, 1 calls each on "
                            "average. The 7 days before: half within 78 seconds.")


def test_the_whole_assistant_is_measured_and_no_word_is_kept(runtime):  # noqa: F811
    runtime.assistant.handle("what is 17 * 23?")
    meter = ReplyMeter.beside(runtime.memory)
    row = _rows(meter)[-1]
    assert row["seconds"] > 0 and row["calls"] == 0 and not any("17" in str(value) for key, value in row.items() if key in ("way", "mode", "model"))
    assert "Speed in the last 7 days" in runtime.registry.execute("usefulness_report", {}).output["text"]


def test_a_record_that_can_not_be_written_costs_no_reply(tmp_path):
    meter = ReplyMeter(tmp_path / "missing" / "costs.db")
    with meter.turn(lambda: SimpleNamespace()):
        note_step()
    assert meter.line() == "- Speed: no reply was timed in the last 7 days."
