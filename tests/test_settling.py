"""Contradictions in what HAYAT learned are settled: by the brain when both can be true, by the better source when not (app/research/settling.py)."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.research.knowledge import KnowledgeStore
from app.research.settling import by_evidence, settle
from tests.test_research_quality import result_for, source


@pytest.fixture
def store(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "knowledge.db")
    knowledge.initialize()
    for number, (site, text) in enumerate((("standards.example.org", "Widget 3.2 safe mode stops the pump after 40 seconds without water."),
                                           ("blog.example.net", "Widget 3.2 safe mode stops the pump after 90 seconds without water."))):
        knowledge.store_result(result_for("Widget 3.2 safe mode", source(f"https://{site}/widget", text), f"run-{number}"), "NORMAL")
    with knowledge.connect() as db:
        a, b = [str(row["id"]) for row in db.execute("SELECT id FROM claims ORDER BY run_id").fetchall()]
        db.execute("DELETE FROM claim_conflicts")
        db.execute("INSERT INTO claim_conflicts(claim_id,conflicting_claim_id,detected_at,reason,confidence) VALUES(?,?,?,?,?)", (a, b, "2026-12-01T00:00:00+00:00", "numbers", .8))
        db.execute("UPDATE claims SET status='DISPUTED'")
        db.execute("UPDATE sources SET quality=CASE WHEN domain LIKE 'standards%' THEN .92 ELSE .5 END")
    return SimpleNamespace(knowledge=knowledge, official=a, blog=b,
                           state=lambda: {str(row["id"]): row["status"] for row in _rows(knowledge, "SELECT id,status FROM claims")},
                           conflict=lambda: dict(_rows(knowledge, "SELECT * FROM claim_conflicts")[0]))


def _rows(knowledge, query):
    with knowledge.connect() as db:
        return db.execute(query).fetchall()


class _Judge:
    def __init__(self, **said):
        self.said, self.asked = said, []

    def generate(self, messages, **settings):
        self.asked.append(messages[-1].content)
        return SimpleNamespace(content=json.dumps(self.said) if self.said else "I can't say.")


def test_two_statements_that_can_both_be_true_are_told_again(store):
    done = settle(store.knowledge, _Judge(both_can_be_true=True, changes_over_time=False, why="one speaks of the small pump", question=""))
    assert done == {"looked_at": 1, "both_true": 1, "decided": 0, "to_look_up": 0, "open": 0}
    assert set(store.state().values()) == {"SUPPORTED"} and store.conflict()["resolution"] == "both can be true: one speaks of the small pump"
    assert store.knowledge.conflicts() == []
    history = _rows(store.knowledge, "SELECT old_status,new_status,reason FROM claim_history WHERE reason LIKE 'Contradiction settled%'")
    assert [(row["old_status"], row["new_status"]) for row in history] == [("DISPUTED", "SUPPORTED")] * 2           # nothing changes without a trace


def test_of_two_that_exclude_each_other_the_clearly_better_source_stands_and_the_brain_does_not_decide_it(store):
    judge = _Judge(both_can_be_true=False, changes_over_time=False, why="two times for one stop", question="After how many seconds does Widget safe mode stop the pump?")
    assert settle(store.knowledge, judge)["decided"] == 1
    assert store.state() == {store.official: "SUPPORTED", store.blog: "SUPERSEDED"}
    assert store.conflict()["winning_claim_id"] == store.official and "better source (0.92 against 0.50)" in store.conflict()["resolution"]
    assert "standards.example.org" in judge.asked[0] and "blog.example.net" in judge.asked[0]


def test_what_the_sources_do_not_decide_becomes_one_plain_question_and_is_not_asked_every_night(store):
    with store.knowledge.connect() as db:
        db.execute("UPDATE sources SET quality=.8")
    judge = _Judge(both_can_be_true=False, changes_over_time=False, why="same thing", question="After how many seconds does Widget safe mode stop the pump?")
    asked = []
    assert settle(store.knowledge, judge, look_up=lambda question: asked.append(question) or True)["to_look_up"] == 1
    assert asked == ["After how many seconds does Widget safe mode stop the pump?"] and store.conflict()["resolution_status"] == "unresolved"
    assert settle(store.knowledge, judge, look_up=asked.append)["looked_at"] == 0 and len(asked) == 1               # it rests for three weeks
    assert store.knowledge.unsettled(rest_days=0) and set(store.state().values()) == {"DISPUTED"}


def test_the_later_source_stands_for_something_that_changes():
    def side(day, quality):
        return [{"support_type": "DIRECT", "published_at": day, "quality": quality, "domain": "x.example"}]

    conflict = {"claim_id": "old", "conflicting_claim_id": "new", "claim_evidence": side("2025-02-01", .8), "conflicting_evidence": side("2026-11-01", .78)}
    assert by_evidence(conflict, True) == ("new", "the later source (2026-11-01) for something that changes")
    assert by_evidence(conflict, False) == ("", "")                                    # a fact that does not change is not truer for being told later
    worse = {**conflict, "conflicting_evidence": side("2026-11-01", .4)}
    assert by_evidence(worse, True)[0] == "old"


def test_a_brain_that_says_nothing_usable_changes_nothing(store):
    assert settle(store.knowledge, _Judge())["looked_at"] == 0
    assert store.conflict()["resolution_status"] == "unresolved" and set(store.state().values()) == {"DISPUTED"}


def test_only_facts_an_answer_was_written_from_are_kept_fresh(tmp_path):
    knowledge = KnowledgeStore(tmp_path / "knowledge.db")
    knowledge.initialize()
    for run, query, text in (("run-lamp", "Harbour lamp power", "The harbour lamp uses 60 watts of power at night."), ("run-pump", "Widget 3.2 safe mode", "Widget 3.2 safe mode stops the pump after 40 seconds.")):
        result = result_for(query, source(f"https://{run}.example.org/a", text), run)
        result.answer = f"{text} [1]"
        knowledge.store_result(result, "NORMAL")
    with knowledge.connect() as db:
        db.execute("UPDATE knowledge SET status='active',valid_until='2026-01-01T00:00:00+00:00'")
        db.execute("UPDATE claims SET successful_uses=1 WHERE run_id='run-pump'")
    assert {entry["run_id"]: entry["used"] for entry in knowledge.stale_entries()} == {"run-lamp": False, "run-pump": True}
    assert [entry["run_id"] for entry in knowledge.stale_entries(used_only=True)] == ["run-pump"]


def test_the_brain_reasons_before_it_gives_its_verdict():
    """The order of the fields is the order it writes them in: the verdict first, and three of eight real contradictions passed as "both can be true"."""
    from app.research.settling import _SCHEMA, _SYSTEM

    order = list(_SCHEMA["properties"])
    assert order.index("same_thing") < order.index("why") < order.index("both_can_be_true") and _SCHEMA["required"] == order
    assert _SYSTEM.index("same_thing") < _SYSTEM.index("why, in at") < _SYSTEM.index("both_can_be_true;")
