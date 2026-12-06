"""Tracing back HAYAT's own shutdowns from the record (2026-11-21).

Until then nothing recorded HAYAT's starts and stops: RUNTIME_STARTING/READY/STOPPING were registered event types
that no code published, and "why did you shut down?" was not even read as a question about HAYAT. Now the runtime
records each start (with whether the run before it had stopped normally), when it is ready, and each stop with its
reason, and an investigation reads them.
"""
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.investigation import HYPOTHESIS, NOT_RECORDED, VERIFIED, Investigator, investigation_request

DAY = "2026-11-21"
SCHEMA = ("CREATE TABLE events(id INTEGER PRIMARY KEY AUTOINCREMENT,timestamp TEXT NOT NULL,event_type TEXT NOT NULL,"
          "source TEXT NOT NULL,payload_json TEXT NOT NULL,handled INTEGER NOT NULL DEFAULT 0, sequence INTEGER, "
          "runtime_id TEXT, session_id TEXT, turn_id TEXT, task_id TEXT, final INTEGER NOT NULL DEFAULT 0, supersedes TEXT)")


def store(path: Path, rows) -> Path:
    db = sqlite3.connect(path)
    db.execute(SCHEMA)
    for event_id, clock, kind, runtime, payload in rows:
        db.execute("INSERT INTO events(id,timestamp,event_type,source,payload_json,runtime_id) VALUES(?,?,?,?,?,?)",
                   (event_id, f"{DAY}T{clock}.000000+00:00", kind, "runtime", json.dumps(payload), runtime))
    db.commit()
    db.close()
    return path


#: Run A starts and works, then ends without a stop; run B finds that out, works, and is closed normally; run C starts.
ROWS = [
    (10, "06:00:00", "RUNTIME_STARTING", "run-a", {"pid": 11, "previous_run_ended_cleanly": True}),
    (11, "06:00:20", "RUNTIME_READY", "run-a", {"pid": 11, "tools": 662}),
    (12, "06:40:05", "TOOL_COMPLETED", "run-a", {"tool": "web_search"}),
    (20, "07:02:00", "RUNTIME_STARTING", "run-b", {"pid": 22, "previous_run_ended_cleanly": False, "previous_pid": 11,
                                                   "previous_started_at": f"{DAY}T06:00:00+00:00"}),
    (21, "07:02:30", "RUNTIME_READY", "run-b", {"pid": 22, "tools": 662}),
    (22, "07:30:00", "RUNTIME_STOPPING", "run-b", {"pid": 22, "reason": "the desktop window was closed"}),
    (30, "07:35:00", "RUNTIME_STARTING", "run-c", {"pid": 33, "previous_run_ended_cleanly": True}),
]


def test_a_clean_stop_is_reported_with_its_reason_around_the_last_stop(tmp_path):
    events = store(tmp_path / "events.db", ROWS)
    result = Investigator(events).investigate(text="why did you shut down?", now=datetime(2026, 11, 21, 8, 0, tzinfo=UTC))
    # No window named: the window is the two hours up to the last stop (07:30) and ten minutes after it.
    assert result.start == datetime(2026, 11, 21, 5, 30, tzinfo=UTC)
    claims = [finding.claim for finding in result.findings if finding.status == VERIFIED]
    assert any("stopped normally" in claim and "the desktop window was closed" in claim for claim in claims)
    assert any("not stopped normally" in claim for claim in claims)      # run A's end is inside the window too


def test_a_run_that_ended_without_its_stop_is_traced_to_its_last_record(tmp_path):
    events = store(tmp_path / "events.db", ROWS)
    result = Investigator(events).investigate(start=datetime(2026, 11, 21, 6, 50, tzinfo=UTC),
                                              end=datetime(2026, 11, 21, 7, 10, tzinfo=UTC),
                                              text="what happened when you crashed")
    unclean = next(finding for finding in result.findings if "not stopped normally" in finding.claim)
    assert unclean.status == VERIFIED
    assert "TOOL_COMPLETED" in unclean.claim and "06:40:05 UTC" in unclean.claim and "06:00:00 UTC" in unclean.claim
    assert any("#20" in cite for cite in unclean.evidence) and any("#12" in cite for cite in unclean.evidence)
    cause = next(finding for finding in result.findings if finding.status == HYPOTHESIS and "ended from outside" in finding.claim)
    assert "cannot tell which" in cause.claim                            # the cause is never presented as known


def test_a_window_without_a_start_or_stop_says_so_only_when_asked(tmp_path):
    events = store(tmp_path / "events.db", [(1, "03:00:00", "TOOL_COMPLETED", "run-x", {"tool": "web_search"})])
    window = {"start": datetime(2026, 11, 21, 2, 0, tzinfo=UTC), "end": datetime(2026, 11, 21, 4, 0, tzinfo=UTC)}
    asked = Investigator(events).investigate(text="why did you restart at 3am", **window)
    assert any(finding.status == NOT_RECORDED and "recorded from 2026-11-21" in finding.claim for finding in asked.findings)
    other = Investigator(events).investigate(text="why did the search fail", **window)
    assert not any("recorded from 2026-11-21" in finding.claim for finding in other.findings)


@pytest.mark.parametrize("text", ["why did you shut down?", "what happened before you closed?", "trace back the shutdown",
                                  "what caused the restart?", "why did you stop responding", "why were you offline",
                                  "why did your reply fail", "investigate the crash at 9pm"])
def test_questions_about_hayat_going_away_are_investigations(text):
    assert investigation_request(text)


@pytest.mark.parametrize("text", ["why did your team fail to qualify", "why did the stock market crash",
                                  "what caused the 2008 crash", "why did my laptop shut down",
                                  "trace back the history of rome", "investigate the crash of flight 370",
                                  "why did my store close early", "trace the error in my python script"])
def test_other_shutdowns_and_crashes_stay_research(text):
    assert not investigation_request(text)


def test_the_runtime_records_its_own_start_ready_and_stop(tmp_path):
    from app.runtime import build_runtime

    runtime = build_runtime(use_model=False, start_background_services=False, safe_mode=True)
    path = Path(runtime.events.path)
    try:
        runtime.events.flush(timeout=5)
        kinds = [row["event_type"] for row in runtime.events.recent(400)]
        assert "RUNTIME_STARTING" in kinds and "RUNTIME_READY" in kinds
    finally:
        runtime.close(reason="the test finished")
    with sqlite3.connect(path) as db:
        payload = db.execute("SELECT payload_json FROM events WHERE event_type='RUNTIME_STOPPING' ORDER BY id DESC LIMIT 1").fetchone()
    assert payload is not None and json.loads(payload[0])["reason"] == "the test finished"


def test_close_with_reason_suits_the_runtime_and_its_stand_ins():
    from app.runtime import close_with_reason

    calls = []

    class Plain:
        def close(self):
            calls.append("plain")

    class Reasoned:
        def close(self, reason=""):
            calls.append(reason)

    close_with_reason(Plain(), "the window was closed")
    close_with_reason(Reasoned(), "the window was closed")
    assert calls == ["plain", "the window was closed"]
