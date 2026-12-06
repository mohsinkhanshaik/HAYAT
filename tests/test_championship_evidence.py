"""The championship's published results, recomputed from the rows archived in the repository.

docs/championship-2026-12-05.md quotes these numbers; data/benchmarks/championship/evidence/2026-12-05 holds every row
they come from (app/evaluation/championship/evidence.py). If an archived file changes, or a number stops following
from the rows, these tests fail.
"""
from __future__ import annotations

import gzip
import json

import pytest

from app.evaluation.championship import core, evidence, stats

ROUND = evidence.EVIDENCE / "2026-12-05"
SEED = 5444410735484517921


def _rows(name: str) -> dict[str, dict]:
    return {r["task"]: r for r in evidence.load_rows(ROUND, name)}


def _pair(first: str, second: str) -> tuple[list[bool], list[bool]]:
    a, b = _rows(first), _rows(second)
    common = sorted(set(a) & set(b))
    return [bool(a[t]["correct"]) for t in common], [bool(b[t]["correct"]) for t in common]


def test_the_archive_matches_its_manifest_byte_for_byte():
    assert evidence.verify(ROUND) == []


def test_a_changed_row_is_caught(tmp_path):
    copy = tmp_path / "round"
    copy.mkdir()
    for path in ROUND.iterdir():
        (copy / path.name).write_bytes(path.read_bytes())
    name = "hayat-upgraded-holdout"
    text = gzip.decompress((copy / f"{name}.jsonl.gz").read_bytes()).decode("utf-8")
    flipped = text.replace('"correct": false', '"correct": true', 1)
    assert flipped != text
    (copy / f"{name}.jsonl.gz").write_bytes(gzip.compress(flipped.encode("utf-8"), mtime=0))
    assert evidence.verify(copy) == [f"{name}: rows differ from the manifest's SHA-256"]


def test_an_archive_is_written_once(tmp_path):
    source = tmp_path / "results.jsonl"
    source.write_text(json.dumps({"task": "t1", "correct": True}) + "\n", encoding="utf-8")
    made = evidence.archive("r1", {"x-dev": source}, root=tmp_path / "evidence")
    assert made["files"]["x-dev"]["rows"] == 1 and made["files"]["x-dev"]["correct"] == 1
    with pytest.raises(FileExistsError):
        evidence.archive("r1", {"x-dev": source}, root=tmp_path / "evidence")


def test_the_unseen_holdout_through_the_whole_assistant():
    a, b = _pair("hayat-original-holdout", "hayat-upgraded-holdout")
    assert (len(a), sum(a), sum(b)) == (18, 11, 17)
    test = stats.mcnemar_exact(a, b)
    assert (test["only_a"], test["only_b"]) == (0, 6) and test["p"] == pytest.approx(0.03125)
    _, lo, hi = stats.paired_bootstrap(a, b)
    assert stats.verdict(lo, hi, test["p"]) == "better"


def test_the_unseen_holdout_for_the_bare_brains():
    a, b = _pair("qwen36-off-holdout", "qwen4abl-off-holdout")
    assert (len(a), sum(a), sum(b)) == (54, 46, 47)
    test = stats.mcnemar_exact(a, b)
    assert (test["only_a"], test["only_b"]) == (4, 5) and test["p"] == pytest.approx(1.0)


def test_the_failed_first_attempt_never_reached_a_model():
    rows = list(_rows("hayat-original-holdout--invalid-setup-0.35-results").values())
    assert len(rows) == 18 and not any(r["correct"] for r in rows)
    assert all("unavailable" in r["reply"] for r in rows) and max(r["seconds"] for r in rows) < 17


def test_the_development_results():
    a, b = _pair("hayat-original-dev", "hayat-upgraded-dev")
    assert (len(a), sum(a), sum(b)) == (36, 19, 33)
    assert stats.mcnemar_exact(a, b)["p"] < 0.002
    correct = {name: sum(r["correct"] for r in _rows(name).values())
               for name in ("qwen36-off-dev", "qwen4-off-dev", "qwen4abl-off-dev", "qwen4-off-tools-dev")}
    assert correct == {"qwen36-off-dev": 90, "qwen4-off-dev": 95, "qwen4abl-off-dev": 93, "qwen4-off-tools-dev": 102}
    a, b = _pair("qwen36-off-dev", "qwen4-off-tools-dev")
    assert stats.mcnemar_exact(a, b)["p"] < 0.005


def test_the_screens_after_the_holdout():
    brain = _rows("qwen4abl-off-dev")
    for name, right, shared in (("gemma4-off-dev", 33, 36), ("gptoss-low-dev", 31, 36), ("inkling-off-dev", 16, 18)):
        rows = _rows(name)
        assert (len(rows), sum(r["correct"] for r in rows.values())) == (shared, right)
        a = [bool(brain[t]["correct"]) for t in sorted(rows)]
        b = [bool(rows[t]["correct"]) for t in sorted(rows)]
        assert stats.mcnemar_exact(a, b)["p"] > 0.05, name    # none is measurably better or worse


def test_the_ledger_agrees_with_the_archive():
    holdout = next(h for h in json.loads(core.LEDGER.read_text(encoding="utf-8"))["holdouts"] if h["seed"] == SEED)
    assert holdout["status"] == "retired"
    for label, result in holdout["result"].items():
        rows = _rows(f"{label}-holdout")
        assert (result["tasks"], result["correct"]) == (len(rows), sum(r["correct"] for r in rows.values())), label
