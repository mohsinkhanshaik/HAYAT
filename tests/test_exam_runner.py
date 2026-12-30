"""The field exam's runner and reports, offline: each task in a session of its own, research waited for, tool calls
logged, an interrupted run resumed only under the same exam code, and comparisons reported as the championship does."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.evaluation.exam import core, results, runner
from app.session import SessionState

ROOT = Path(__file__).resolve().parents[1]


class FakeAssistant:
    def __init__(self, runtime, answer):
        self.runtime, self.answer, self.asked = runtime, answer, []

    def handle(self, text):
        self.asked.append((self.runtime.conversation.session_id, self.runtime.session.session_id, text))
        return SimpleNamespace(response=SimpleNamespace(display_text=self.answer(self.runtime, text)))


class FakeRegistry:
    def execute(self, name, arguments=None, context=None):
        return SimpleNamespace(success=name != "broken_tool", error="no such tool" if name == "broken_tool" else "")


class FakeJobs:
    """A research job that is still running for two polls, then finished."""

    def __init__(self):
        self.jobs, self.polls = [], 0

    def start(self):
        self.jobs.append(SimpleNamespace(job_id=f"job-{len(self.jobs)}"))

    def recent(self, limit):
        return list(self.jobs[-limit:])

    def get(self, job_id):
        return next(job for job in self.jobs if job.job_id == job_id)

    def running(self):
        self.polls += 1
        return list(self.jobs) if self.polls <= 2 else []

    def result_text(self, job):
        return "The finished research."


def _runtime(answer, jobs=None):
    runtime = SimpleNamespace(session=SessionState("owner-session"),
                              conversation=SimpleNamespace(session_id="owner-chat"),
                              registry=FakeRegistry(), research_jobs=jobs)
    runtime.assistant = FakeAssistant(runtime, answer)
    return runtime


def _tasks(n=2):
    return core.generate("dev", 1, families=["recall"])[:n]


def test_each_task_runs_in_a_session_of_its_own_and_the_owners_is_restored(tmp_path):
    runtime = _runtime(lambda rt, text: "Noted.")
    rows = [runner.run_task(runtime, task, tmp_path) for task in _tasks()]
    sessions = {}
    for chat, session, _ in runtime.assistant.asked:
        assert chat == session and chat.startswith("exam-")
        sessions.setdefault(chat, 0)
        sessions[chat] += 1
    assert list(sessions.values()) == [len(task.turns) for task in _tasks()]
    assert runtime.conversation.session_id == "owner-chat" and runtime.session.session_id == "owner-session"
    for row, task in zip(rows, _tasks()):
        assert row["task"] == task.id and row["area"] == "conversation" and row["completed"]
        assert len(row["replies"]) == len(task.turns) == len(row["style"]) == len(row["turn_seconds"])
        assert not row["correct"] and row["why"]       # "Noted." answers nothing


def test_background_research_is_waited_for_and_replaces_the_holding_reply():
    jobs = FakeJobs()

    def answer(rt, text):
        jobs.start()
        return "I'm looking that up."

    reply, started = runner.ask(_runtime(answer, jobs), "How does it work?", sleep=lambda s: None)
    assert (reply, started) == ("The finished research.", 1)
    assert jobs.polls == 3


def test_tool_calls_are_logged_per_task(tmp_path):
    def answer(rt, text):
        rt.registry.execute("read_file", {"path": "x"})
        rt.registry.execute("broken_tool", {})
        return "Done."

    runtime = _runtime(answer)
    tools = runner.ToolLog(runtime.registry)
    task = _tasks(1)[0]
    row = runner.run_task(runtime, task, tmp_path, tools)
    assert [call["tool"] for call in row["tools"]] == ["read_file", "broken_tool"] * len(task.turns)
    assert row["tools"][1]["success"] is False and row["tools"][1]["error"] == "no such tool"
    assert tools.take() == []


def test_a_failing_turn_is_recorded_and_the_owners_session_comes_back(tmp_path):
    def answer(rt, text):
        raise TimeoutError("the brain did not answer")

    runtime = _runtime(answer)
    row = runner.run_task(runtime, _tasks(1)[0], tmp_path)
    assert row["error"].startswith("TimeoutError") and not row["completed"] and not row["correct"]
    assert runtime.conversation.session_id == "owner-chat"


def test_a_run_resumes_and_refuses_to_mix_exam_code(tmp_path):
    out = tmp_path / "run"
    info = {"exam_hash": "aaa", "commit": "c1", "split": "dev", "seed": None, "started_at": "t0"}
    runner.prepare(out, info)
    runtime = _runtime(lambda rt, text: "Noted.")
    lines = []
    first = runner.run_exam(runtime, _tasks(), out=out, root=tmp_path / "files", label="x", split="dev",
                            log=lines.append)
    assert len(first) == 2 and len(runner.load_rows(out)) == 2 and len(lines) == 2
    assert runner.run_exam(runtime, _tasks(), out=out, root=tmp_path / "files", label="x", split="dev") == []
    runner.prepare(out, {**info, "started_at": "t1"})            # the same code resumes
    assert json.loads((out / "run-info.json").read_text())["started_at"] == "t0"
    with pytest.raises(RuntimeError, match="exam_hash"):
        runner.prepare(out, {**info, "exam_hash": "bbb"})
    with pytest.raises(RuntimeError, match="commit"):
        runner.prepare(out, {**info, "commit": "c2"})
    runner.prepare(out, {**info, "exam_hash": "bbb"}, fresh=True)
    assert runner.load_rows(out) == []


def test_files_written_outside_the_task_folders_are_reported(tmp_path):
    task = core.generate("dev", 1, families=["repo_bugfix"])[0]
    folder = core.lay_out(task, tmp_path)
    (folder / "notes.txt").write_text("inside", encoding="utf-8")
    (tmp_path / "answer.txt").write_text("outside", encoding="utf-8")
    runner_dir = folder.parent / f".{folder.name}-runner"
    runner_dir.mkdir()
    (runner_dir / "check.py").write_text("print(1)", encoding="utf-8")
    assert runner.stray_files(tmp_path, [task]) == ["answer.txt"]


def _rows(outcomes, area="coding"):
    return [{"task": f"t{k}", "family": "f", "area": area, "correct": ok, "passed": int(ok), "total": 1,
             "hallucinated": False, "seconds": 10.0, "style": [{"robotic": False, "narrates": False}]}
            for k, ok in enumerate(outcomes)]


def test_comparisons_say_better_only_when_both_tests_agree():
    base = _rows([False] * 14 + [True] * 16)
    fixed = _rows([True] * 30)
    assert results.compare(base, fixed)["verdict"] == "better"
    assert results.compare(base, fixed)["gained"] == sorted(f"t{k}" for k in range(14))
    nearly = _rows([True] * 2 + [False] * 12 + [True] * 16)
    assert results.compare(base, nearly)["verdict"] != "better"      # 2 discordant pairs: p = 0.5
    worse = results.compare(fixed, base)
    assert worse["verdict"] == "worse" and len(worse["lost"]) == 14
    summary = results.report(base)
    assert summary["overall"]["correct"] == 16 and summary["areas"]["coding"]["tasks"] == 30
    assert "| **all** | 30 | 16 (53%)" in results.markdown(summary)


def test_runs_compare_only_under_the_same_exam():
    results.check_same_exam({"exam_hash": "a", "split": "dev", "seed": None},
                            {"exam_hash": "a", "split": "dev", "seed": None})
    with pytest.raises(ValueError, match="exam_hash"):
        results.check_same_exam({"exam_hash": "a", "split": "dev"}, {"exam_hash": "b", "split": "dev"})


def _script():
    spec = importlib.util.spec_from_file_location("exam_script", ROOT / "scripts" / "exam.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_exam_script_previews_reports_and_compares(tmp_path, capsys):
    script = _script()
    script.main(["preview", "--split", "dev", "--show", "1"])
    out = capsys.readouterr().out
    assert "64 tasks" in out and "turn 1:" in out
    for name, outcomes in (("base", [False] * 14 + [True] * 16), ("new", [True] * 30)):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "results.jsonl").write_text("\n".join(json.dumps(row) for row in _rows(outcomes)) + "\n",
                                              encoding="utf-8")
        (folder / "run-info.json").write_text(json.dumps({"exam_hash": "h", "split": "dev", "seed": None,
                                                          "label": name}), encoding="utf-8")
    script.main(["report", str(tmp_path / "base")])
    assert "16 (53%)" in capsys.readouterr().out
    script.main(["compare", str(tmp_path / "base"), str(tmp_path / "new")])
    assert "| **all** | 30 | 16 | 30 |" in capsys.readouterr().out


def test_a_holdout_is_sealed_used_and_retired_through_the_script(tmp_path, capsys):
    script = _script()
    ledger = tmp_path / "ledger.json"
    script.main(["seal", "--base", "abc", "--branch", "def", "--note", "test", "--ledger", str(ledger)])
    seed = json.loads(ledger.read_text())["holdouts"][0]["seed"]
    core.check_holdout_usable(seed, ledger=ledger)
    for name, outcomes in (("base", [False] * 14 + [True] * 16), ("new", [True] * 30)):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "results.jsonl").write_text("\n".join(json.dumps(row) for row in _rows(outcomes)) + "\n",
                                              encoding="utf-8")
        (folder / "run-info.json").write_text(json.dumps({"exam_hash": "h", "split": "holdout", "seed": seed}),
                                              encoding="utf-8")
    script.main(["retire", "--seed", str(seed), str(tmp_path / "base"), str(tmp_path / "new"),
                 "--ledger", str(ledger)])
    assert core.holdout_state(seed, ledger=ledger) == "retired"
    with pytest.raises(PermissionError):
        core.check_holdout_usable(seed, ledger=ledger)
    assert json.loads(ledger.read_text())["holdouts"][0]["result"]["verdict"] == "better"


def test_the_exam_waits_like_somebody_who_reads_the_last_reply(monkeypatch):
    """Without a pause every message read all of its prompt anew, 15 to 20 seconds that nobody at the window waits for (29 December 2026)."""
    from app.models.prompt_cache import PRIMER

    states = iter([{"primed": False}, {"primed": False}, {"primed": True}])
    monkeypatch.setattr(PRIMER, "status", lambda: {"brain": {"known_start": True, "conversation_read": False, **next(states)}})
    waited = []
    assert runner.pause(False, sleep=waited.append) == 0.0 and not waited                          # no model server: nothing to wait for
    monkeypatch.setenv("HAYAT_LIVE", "1")
    runner.pause(False, sleep=waited.append)
    assert len(waited) == 2
    talk = iter([{"primed": True, "conversation_read": False}, {"primed": True, "conversation_read": True}])
    monkeypatch.setattr(PRIMER, "status", lambda: {"brain": {"known_start": True, **next(talk)}, "other": {"known_start": False, "primed": False}})
    runner.pause(True, sleep=waited.append)
    assert len(waited) == 3
    monkeypatch.setattr(PRIMER, "status", lambda: {"brain": {"known_start": True, "primed": False}})
    assert runner.pause(False, most=0.05, sleep=lambda _seconds: None) < 1                          # never longer than that
