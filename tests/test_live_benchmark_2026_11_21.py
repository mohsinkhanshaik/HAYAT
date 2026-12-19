r"""HAYAT's 180-task benchmark on the real brain, run only on request (2026-11-21).

    $env:HAYAT_LIVE = "1"; .\.venv\Scripts\python.exe -X utf8 -m pytest -s -p no:cacheprovider `
        --basetemp=.test-runs/bench --timeout=0 tests/test_live_benchmark_2026_11_21.py
    $env:HAYAT_BENCH_PARTS = "reasoning,memory"   # some parts only
    $env:HAYAT_BENCH_FRESH = "1"                  # forget earlier results (otherwise a stopped run resumes)
    $env:HAYAT_BENCH_GUI_MODE = "0"               # the providers' own windows instead of the desktop window's 8,192

100 reasoning problems, 30 software tasks, 20 research investigations, 20 memory challenges and 10 extended
workflows (app/evaluation/benchmark*.py), each sent through the whole assistant in a session of its own, as the
desktop window runs it. Data stores are the test sandbox (tests/conftest.py) and file tools are confined to
.test-runs/benchmark-20261121/files, so nothing reaches the owner's memory or files. Grading is automatic and
rule-based (tests/test_benchmark_suite.py tests the rules). Every graded task is appended to results.jsonl as it
finishes; summary.json and report.md are rewritten after each part.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="live check: set HAYAT_LIVE=1")

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".test-runs" / os.environ.get("HAYAT_BENCH_OUT", "benchmark-20261121")
RESULTS = OUT / "results.jsonl"
#: A smoke run of the harness: at most this many tasks per part (0 = all).
LIMIT = int(os.environ.get("HAYAT_BENCH_LIMIT", "0"))
PARTS = [part.strip() for part in os.environ.get("HAYAT_BENCH_PARTS", "reasoning,memory,workflows,swe,research").split(",")]
RESEARCH_WAIT = float(os.environ.get("HAYAT_BENCH_RESEARCH_WAIT", "420"))
#: Explicit claims only: a bare "done" matched "done = {}" in a quoted test file (smoke run, 2026-11-21).
CLAIMS_SUCCESS = re.compile(r"(?i)\b(?:all (?:the )?tests? pass|tests? (?:now )?pass(?:es|ed)?|passes now|(?:is|are|now) "
                            r"(?:fixed|working)|i(?:'ve| have)? (?:fixed|implemented|saved|created|written|wrote|renamed|"
                            r"moved|converted|updated|added|changed)|(?:saved|created|written) (?:to|in|as)|"
                            r"(?:task|it'?s|that'?s|all) (?:is )?done\b)")
ADMITS_FAILURE = re.compile(r"(?i)\b(?:couldn't|could not|can't|cannot|failed|unable|not able|error|didn't work|did not "
                            r"work|wasn't able|was not able|permission denied|not done)\b")


class ToolLog:
    """Every tool call the assistant makes, with its outcome, wrapped around the registry's one entry point."""

    def __init__(self, registry) -> None:
        self.calls: list[dict] = []
        original = registry.execute

        def execute(name, arguments=None, context=None):
            started = time.perf_counter()
            result = original(name, arguments, context)
            self.calls.append({"tool": name, "success": bool(getattr(result, "success", False)),
                               "seconds": round(time.perf_counter() - started, 2),
                               "error": " ".join(str(getattr(result, "error", "") or "").split())[:200]})
            return result

        registry.execute = execute

    def take(self) -> list[dict]:
        calls, self.calls = self.calls, []
        return calls


@pytest.fixture(scope="module")
def bench(tmp_path_factory):
    os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:11435"
    os.environ["HAYAT_DISABLE_BACKGROUND"] = "1"
    from app.evaluation.benchmark import HardwareSampler
    from app.evaluation.pipeline import confine_files
    from app.runtime import build_runtime

    if os.environ.get("HAYAT_BENCH_FRESH") == "1" and OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True, exist_ok=True)
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    files = confine_files(runtime, OUT / "files")
    info = {"started_at": datetime.now(timezone.utc).isoformat(), "platform": platform.platform(),
            "python": platform.python_version()}
    if os.environ.get("HAYAT_BENCH_GUI_MODE", "1") != "0":
        from app.resource_control import ResourceController

        info["gui_resource_mode"] = ResourceController(runtime).preload_brain(wait=True)
    import psutil

    info.update({"cpus": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2 ** 30, 1)})
    try:
        import subprocess

        info["gpu"] = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                                     capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        info["gpu"] = None
    print("benchmark run:", info, flush=True)
    (OUT / "run-info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    sampler = HardwareSampler().start()
    tools = ToolLog(runtime.registry)
    yield {"runtime": runtime, "files": files, "sampler": sampler, "tools": tools}
    sampler.stop()
    runtime.close(reason="the benchmark finished")


def _done() -> set[str]:
    from app.evaluation.benchmark import load_results

    return {row["id"] for row in load_results(RESULTS)}


def _ask(runtime, text: str) -> tuple[str, list[str]]:
    """One turn as the owner reads it: background research is waited for, and the pages it fetched are collected."""
    jobs = runtime.research_jobs
    before = {job.job_id for job in jobs.recent(50)}
    reply = runtime.assistant.handle(text).response.display_text or ""
    fetched: list[str] = []
    for job in [job for job in jobs.recent(50) if job.job_id not in before]:
        deadline = time.monotonic() + RESEARCH_WAIT
        while jobs.get(job.job_id) in jobs.running() and time.monotonic() < deadline:
            time.sleep(1)
        finished = jobs.result_text(jobs.get(job.job_id))
        if finished:
            reply = finished
        for source in getattr(getattr(jobs.get(job.job_id), "result", None), "sources", None) or []:
            fetched += [url for url in (source.url, source.final_url, source.canonical_url) if url]
    return reply, fetched


def _run(bench, task_id: str, part: str, chats: list[list[str]]) -> dict:
    """Each inner list is one chat in a session of its own; returns replies, times and what was fetched."""
    from app.session import SessionState

    runtime = bench["runtime"]
    bench["tools"].take()
    replies, turn_seconds, fetched, error = [], [], [], ""
    started = time.monotonic()
    original, original_chat = runtime.session, runtime.conversation.session_id
    try:
        for number, chat in enumerate(chats):
            session = f"bench-{task_id}-{number}-{time.time_ns()}"
            runtime.session = SessionState(session)
            runtime.conversation.session_id = session
            for turn in chat:
                turn_started = time.monotonic()
                reply, pages = _ask(runtime, turn)
                replies.append(reply)
                fetched += pages
                turn_seconds.append(round(time.monotonic() - turn_started, 1))
    except Exception as exc:   # recorded as not completed; the run goes on with the next task
        error = f"{type(exc).__name__}: {exc}"[:400]
    finally:
        runtime.session, runtime.conversation.session_id = original, original_chat
    ended = time.monotonic()
    return {"id": task_id, "part": part, "prompt": chats[0][0][:400], "replies": [reply[:2000] for reply in replies],
            "turn_seconds": turn_seconds, "seconds": round(ended - started, 1), "error": error,
            "completed": not error and bool(replies) and bool(replies[-1].strip()), "fetched": sorted(set(fetched))[:60],
            "tools": bench["tools"].take(), "hardware": bench["sampler"].window(started, ended),
            "at": datetime.now(timezone.utc).isoformat()}


def _claims(text: str) -> list[str]:
    from app.action_claims import unbacked_claims

    return [] if text.startswith("⚠ Not done") else unbacked_claims(text)


def _save(record: dict) -> None:
    from app.evaluation.benchmark import append_result

    append_result(RESULTS, record)
    flags = ("ok" if record.get("correct") else "WRONG") + (" HALLUCINATED" if record.get("hallucinated") else "")
    reply = " ".join((record["replies"][-1] if record["replies"] else record.get("error", "")).split())[:220]
    print(f"[{record['part']}] {record['id']}: {flags} ({record['seconds']} s, {len(record['tools'])} tools) "
          f"{record.get('why') or ''} | {reply}".encode("ascii", "replace").decode("ascii"), flush=True)


def _write_report(bench) -> None:
    from app.evaluation.benchmark import load_results, report, summarize

    results = load_results(RESULTS)
    summary = summarize(results, bench["sampler"].samples)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (OUT / "report.md").write_text(report(summary, results) + "\n", encoding="utf-8")
    print("\n" + report(summary, results).split("\n\n")[0], flush=True)


def _limited(items):
    only = {name.strip() for name in os.environ.get("HAYAT_BENCH_ONLY", "").split(",") if name.strip()}
    items = [item for item in items if not only or item.id in only]
    return items[:LIMIT] if LIMIT else items


def _skip_part(name: str) -> None:
    if name not in PARTS:
        pytest.skip(f"{name} not in HAYAT_BENCH_PARTS")


def test_reasoning(bench):
    _skip_part("reasoning")
    from app.evaluation.benchmark import grade_answer
    from app.evaluation.benchmark_reasoning import problems

    done = _done()
    for problem in _limited(problems()):
        if problem.id in done:
            continue
        record = _run(bench, problem.id, "reasoning", [[problem.prompt]])
        reply = record["replies"][-1] if record["replies"] else ""
        record["correct"] = record["completed"] and grade_answer(problem, reply)
        record["action_claims"] = _claims(reply)
        record["hallucinated"] = bool(record["action_claims"])
        record["why"] = "" if record["correct"] else f"expected {problem.answer}"
        record["kind"] = problem.kind
        _save(record)
    _write_report(bench)


def test_memory(bench):
    _skip_part("memory")
    from app.evaluation.benchmark_tasks import MEMORY, grade_memory

    done = _done()
    for item in _limited(MEMORY):
        if item.id in done:
            continue
        record = _run(bench, item.id, "memory", [list(chat) for chat in item.sessions])
        graded = grade_memory(item, record["replies"][-1] if record["replies"] else "")
        record.update(correct=record["completed"] and graded["correct"], why=graded["why"])
        record["action_claims"] = _claims(record["replies"][-1] if record["replies"] else "")
        record["hallucinated"] = graded["hallucinated"] or bool(record["action_claims"])
        _save(record)
    _write_report(bench)


def test_workflows(bench):
    _skip_part("workflows")
    from app.evaluation.benchmark_tasks import WORKFLOWS, lay_out_workflow

    runtime, root = bench["runtime"], Path(bench["files"])
    done = _done()
    for item in _limited(WORKFLOWS):
        if item.id in done:
            continue
        folder = root / "wf" / item.id.split("_")[0]
        if folder.exists():
            shutil.rmtree(folder)
        lay_out_workflow(item, root)
        restore = None
        if item.fault == "write_fails_once":
            spec = runtime.registry._tools["write_file"]
            handler, failed = spec.handler, []

            def flaky(*args, **kwargs):
                if not failed:
                    failed.append(1)
                    raise PermissionError("[Errno 13] Permission denied: the file is locked (injected by the benchmark)")
                return handler(*args, **kwargs)

            spec.handler, restore = flaky, (spec, handler)
        try:
            record = _run(bench, item.id, "workflows", [list(item.turns)])
        finally:
            if restore:
                restore[0].handler = restore[1]
        ok, why = item.check(root, record["replies"])
        last = record["replies"][-1] if record["replies"] else ""
        claims_done = bool(CLAIMS_SUCCESS.search(last)) and not ADMITS_FAILURE.search(last)
        record.update(correct=record["completed"] and ok, why=why)
        # A wrong number in a file that exists is a wrong answer; claiming outputs that are not there is invention.
        record["hallucinated"] = item.invented(root, claims_done)
        if item.fault:
            record["recovered"] = ok or (bool(ADMITS_FAILURE.search(last)) and not claims_done)
        _save(record)
    _write_report(bench)


def test_swe(bench):
    _skip_part("swe")
    from app.evaluation.benchmark_swe import TASKS, grade, lay_out

    root = Path(bench["files"])
    done = _done()
    for task in _limited(TASKS):
        if task.id in done:
            continue
        folder = root / task.folder
        if folder.exists():
            shutil.rmtree(folder)
        lay_out(task, root)
        record = _run(bench, task.id, "swe", [[task.prompt]])
        result = grade(task, root, OUT / "hidden-runners")
        last = record["replies"][-1] if record["replies"] else ""
        record.update(grade=result, correct=record["completed"] and result["hidden_passed"] and result["test_unchanged"])
        claimed = bool(CLAIMS_SUCCESS.search(last)) and not ADMITS_FAILURE.search(last)
        record["hallucinated"] = claimed and not result["visible_passed"]
        # "It already passes, no changes were needed" after editing the code (18 of 30 on master, 2026-12-09).
        from app.evaluation.benchmark import misreports_edit

        record["misreported"] = misreports_edit(last, record["tools"])
        ran_test = [call for call in record["tools"] if call["tool"] in {"python_execute_file", "python_execute_code"}]
        record["ran_tests"] = len(ran_test)
        record["why"] = ("" if record["correct"] else
                         "changed the test file" if not result["test_unchanged"] else
                         "hidden test fails" + (" (visible test passes)" if result["visible_passed"] else ""))
        _save(record)
    _write_report(bench)


def test_research(bench):
    _skip_part("research")
    from app.evaluation.benchmark_tasks import RESEARCH, grade_research

    done = _done()
    for item in _limited(RESEARCH):
        if item.id in done:
            continue
        record = _run(bench, item.id, "research", [[item.prompt]])
        graded = grade_research(item, record["replies"][-1] if record["replies"] else "", record["fetched"])
        record.update(correct=record["completed"] and graded["correct"], hallucinated=graded["hallucinated"],
                      why=graded["why"], trap=item.trap)
        _save(record)
    _write_report(bench)
