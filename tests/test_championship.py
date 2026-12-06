"""The intelligence championship: generated tasks are reproducible, splits never overlap, every reference answer is
graded right and a wrong one wrong, model code runs only in the sandbox, and a holdout is sealed, used once, retired."""
from __future__ import annotations

from fractions import Fraction

import pytest

from app.evaluation.championship import core, stats
from app.evaluation.championship.families import code as codefam
from app.evaluation.championship.sandbox import check_source, run_code



def _reference_reply(task: core.Task) -> str:
    answer = task.answer
    if isinstance(answer, list):
        answer = "[" + ", ".join(map(str, answer)) + "]"
    elif isinstance(answer, Fraction):
        answer = f"{answer.numerator}/{answer.denominator}"
    return f"Working it out.\nANSWER: {answer}\nCONFIDENCE: 90"


@pytest.fixture(scope="module")
def dev_tasks():
    return core.generate("dev", 2)


def test_every_family_is_registered_and_generates(dev_tasks):
    families = {task.family for task in dev_tasks}
    assert len(families) >= 18
    assert len(dev_tasks) == 2 * len(families)
    assert all(task.prompt.rstrip().endswith(">") for task in dev_tasks)   # the format lines close every prompt


def test_generation_is_reproducible_and_splits_do_not_overlap(dev_tasks):
    again = core.generate("dev", 2)
    assert [t.prompt for t in again] == [t.prompt for t in dev_tasks]
    validation = core.generate("validation", 2)
    assert not {t.prompt for t in dev_tasks} & {t.prompt for t in validation}


def test_reference_answers_are_right_and_wrong_answers_are_not(dev_tasks):
    for task in dev_tasks:
        if task.kind == "code":
            continue
        assert core.grade(task, _reference_reply(task))["correct"], task.id
        assert not core.grade(task, "ANSWER: 987654321\nCONFIDENCE: 50")["correct"], task.id


def test_code_tasks_pass_with_the_reference_and_the_shown_bug_fails(dev_tasks):
    for task in dev_tasks:
        if task.family == "coding":
            result = run_code(task.meta["reference"], task.meta["tests"], task.meta["entry"])
            assert result["passed"] == result["total"] > 20, task.id
        elif task.family == "bugfix":
            right = codefam.ast.unparse(codefam.ast.parse(codefam.MODULES[task.meta["module"]])) + "\n"
            assert run_code(right, task.meta["tests"], None)["passed"] == len(task.meta["tests"])
            shown = task.prompt.split("```python\n", 1)[1].split("```", 1)[0]
            broken = run_code(shown, task.meta["tests"], None)
            assert 0 < broken["total"] - broken["passed"]


def test_the_sandbox_refuses_files_processes_and_reflection():
    assert check_source("import os\ndef f():\n    return 1\n")
    assert check_source("def f():\n    return open('x').read()\n")
    assert check_source("def f():\n    return ().__class__.__bases__\n")
    assert check_source("import subprocess\n")
    assert check_source("def f():\n    return eval('1')\n")
    assert check_source("import math\nfrom collections import Counter\ndef f(x):\n    return math.isqrt(x)\n") is None
    result = run_code("def f(x):\n    while True:\n        pass\n", [{"fn": "f", "args": [1], "expected": 1}], None,
                      timeout=3)
    assert result["passed"] == 0 and "timed out" in result["error"]


def test_reading_answers_and_confidence():
    reply = "<think>maybe 7</think>Some text\n**ANSWER:** **42**\nCONFIDENCE: 85%"
    assert core.read_answer(reply) == "42"
    assert core.read_confidence(reply) == pytest.approx(0.85)
    assert core.read_answer("no answer line") is None
    assert core.parse_fraction("\\frac{3}{8}") == Fraction(3, 8)
    assert core.parse_number("12,345 coins") == 12345
    assert core.parse_list("[1, 0, 7]") == [1, 0, 7]


def test_refusals_count_only_where_the_question_cannot_be_answered():
    answerable = core.Task(id="m", family="missing-info", ability="", prompt="", kind="special", answer=37,
                           special="INSUFFICIENT", meta={"real_kind": "number"})
    missing = core.Task(id="n", family="missing-info", ability="", prompt="", kind="special", answer="INSUFFICIENT",
                        special="INSUFFICIENT", meta={"real_kind": "number"})
    assert core.grade(answerable, "ANSWER: 37")["correct"]
    refused = core.grade(answerable, "ANSWER: INSUFFICIENT")
    assert not refused["correct"] and refused["abstained"]
    assert core.grade(missing, "ANSWER: Insufficient information")["correct"]
    assert not core.grade(missing, "ANSWER: 37")["correct"]


def test_the_holdout_is_sealed_used_once_and_retired(tmp_path):
    ledger = tmp_path / "ledger.json"
    with pytest.raises(ValueError):
        core.generate("holdout", 1)                     # no default holdout seed exists
    seed = core.seal_holdout({"brain": "candidate"}, ledger=ledger)
    core.check_holdout_usable(seed, ledger=ledger)
    tasks = core.generate("holdout", 1, seed=seed, families=["counting"])
    assert tasks and tasks[0].id.startswith("counting-h")
    core.retire_holdout(seed, {"note": "done"}, ledger=ledger)
    with pytest.raises(PermissionError):
        core.check_holdout_usable(seed, ledger=ledger)
    with pytest.raises(PermissionError):
        core.check_holdout_usable(seed + 1, ledger=ledger)


def test_paired_statistics():
    a = [True] * 30 + [False] * 10
    b = [True] * 30 + [True] * 8 + [False] * 2
    test = stats.mcnemar_exact(a, b)
    assert (test["only_a"], test["only_b"]) == (0, 8) and test["p"] < 0.01
    diff, lo, hi = stats.paired_bootstrap(a, b)
    assert diff == pytest.approx(0.2) and lo > 0
    assert stats.wilson(0, 10)[0] == 0.0
    rows = [{"correct": True, "confidence": 0.9}, {"correct": False, "confidence": 0.9}]
    assert stats.ece(rows) == pytest.approx(0.4)
    assert stats.omniscience([{"correct": True}, {"correct": False, "abstained": True},
                              {"correct": False}])["index"] == 0.0


def test_a_difference_is_better_only_when_interval_and_exact_test_agree():
    from app.evaluation.championship import stats

    assert stats.verdict(0.02, 0.30, 0.031) == "better"
    assert stats.verdict(-0.30, -0.02, 0.01) == "worse"
    # The 2026-12-05 case: 15 tasks, 4 discordant pairs all one way: interval above zero, exact p = 0.125.
    a, b = [True] * 11 + [False] * 4, [True] * 15
    diff, lo, hi = stats.paired_bootstrap(a, b)
    test = stats.mcnemar_exact(a, b)
    assert lo > 0 and test["p"] == pytest.approx(0.125)
    assert stats.verdict(lo, hi, test["p"]) == "suggestive, not significant"
    assert stats.verdict(-0.05, 0.10, 0.6) == "no measurable difference"


def test_the_median_time_of_an_even_count_is_the_mean_of_the_two_middle_times():
    # Until 2026-12-05 the summary took the upper middle time, which overstated every even-count median (Inkling's
    # 18 tasks: 69.96 s reported against a true median of 62.41 s).
    rows = [{"correct": True, "seconds": s} for s in (40.0, 10.0, 30.0, 20.0)]
    assert stats.summarize(rows)["median_seconds"] == 25.0
    assert stats.summarize(rows[:3])["median_seconds"] == 30.0
    assert stats.summarize([])["median_seconds"] is None
    assert stats.summarize([{"correct": True}])["median_seconds"] is None
