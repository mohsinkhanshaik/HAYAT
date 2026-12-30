"""Running the field exam through HAYAT's whole assistant.

Each task is a conversation in a session of its own (no task inherits another's referents). Its files are laid out in
the scratch folder the file tools are confined to, research handed to the background is waited for (the answer the
owner would end up reading), and every tool call is recorded with its outcome. Results are appended one row per task
to ``results.jsonl``, so an interrupted run resumes where it stopped; ``run-info.json`` records the commit and the
exam's own fingerprint, and a resume under different code is refused, so one run never mixes two rule sets.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from app.evaluation.exam import core
from app.evaluation.exam.conversation import style_flags

TRANSPORT = "assistant-exam-v1"
RESEARCH_WAIT = 240.0


class ToolLog:
    """Every tool call the assistant makes, with its outcome, wrapped around the registry's one entry point."""

    def __init__(self, registry: Any) -> None:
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


def ask(runtime: Any, text: str, *, wait: float = RESEARCH_WAIT,
        sleep: Callable[[float], None] = time.sleep) -> tuple[str, int]:
    """One turn as the owner reads it: research handed to the background is waited for and its result replaces the
    holding reply. Returns the reply and how many research jobs the turn started."""
    jobs = getattr(runtime, "research_jobs", None)
    before = {job.job_id for job in jobs.recent(50)} if jobs is not None else set()
    reply = runtime.assistant.handle(text).response.display_text or ""
    started = [job for job in jobs.recent(50) if job.job_id not in before] if jobs is not None else []
    late = {job.job_id for job in jobs.running()} if jobs is not None else set()
    for job in started:
        if job.job_id not in late:
            continue                                     # it ended before the reply was written: what came of it, or that nothing did, stands there
        deadline = time.monotonic() + wait
        while jobs.get(job.job_id) in jobs.running() and time.monotonic() < deadline:
            sleep(1.0)
        finished = jobs.result_text(jobs.get(job.job_id))
        if finished:
            reply = finished
    return reply, len(started)


#: Nobody writes the next message in the second the last reply stands there. This long, at most, the next one waits.
PAUSE = 40.0


def pause(goes_on: bool, most: float = PAUSE, sleep: Callable[[float], None] = time.sleep) -> float:
    """Wait like somebody who reads the reply before writing on, and say how long: it is no part of what an answer took.

    HAYAT has had the model server read the start of the next prompt meanwhile since November; without a pause every version read all of it anew, 15 to 20 seconds a message, and the
    exam measured what nobody at the window waits for (29 December 2026). ``goes_on``: the next message belongs to the same conversation, which is read ahead as well."""
    if os.environ.get("HAYAT_LIVE") != "1":
        return 0.0                                                                        # no model server is there to wait for
    try:
        from app.models.prompt_cache import PRIMER

        began = time.monotonic()
        while time.monotonic() - began < most:
            states = [one for one in PRIMER.status().values() if one.get("known_start")]
            if all(one.get("primed") and (one.get("conversation_read") or not goes_on) for one in states):
                break
            if goes_on and all(one.get("primed") for one in states) and time.monotonic() - began > most / 2:
                break                                                                     # nothing of the conversation is to be read ahead
            sleep(0.2)
        return time.monotonic() - began
    except (ImportError, AttributeError):                                                 # a version without it
        return 0.0


def run_task(runtime: Any, task: core.Task, root: Path, tools: ToolLog | None = None, *,
             wait: float = RESEARCH_WAIT, sleep: Callable[[float], None] = time.sleep) -> dict:
    """Ask every turn of one task in a fresh session and grade what came back and what is on disk."""
    from app.session import SessionState

    folder = core.lay_out(task, root)
    if tools is not None:
        tools.take()
    replies: list[str] = []
    turn_seconds: list[float] = []
    research: list[int] = []
    error, paused = "", pause(False, sleep=sleep)
    started = time.monotonic()
    original, original_chat = runtime.session, runtime.conversation.session_id
    session = f"exam-{task.id}-{time.time_ns()}"
    runtime.session = SessionState(session)
    runtime.conversation.session_id = session
    try:
        for number, turn in enumerate(task.turns):
            if number:
                began = time.monotonic()
                paused += pause(True, sleep=sleep)
                started += time.monotonic() - began                                       # reading the last reply is not counted
            turn_started = time.monotonic()
            reply, jobs = ask(runtime, turn, wait=wait, sleep=sleep)
            replies.append(reply)
            research.append(jobs)
            turn_seconds.append(round(time.monotonic() - turn_started, 1))
    except Exception as exc:  # noqa: BLE001 - recorded as this task's failure; the run goes on with the next task
        error = f"{type(exc).__name__}: {exc}"[:400]
    finally:
        runtime.session, runtime.conversation.session_id = original, original_chat
    calls = tools.take() if tools is not None else []
    graded = core.grade(task, core.Seen(replies, folder, calls))
    return {"task": task.id, "family": task.family, "area": task.area, **graded,
            "completed": not error and len(replies) == len(task.turns) and bool(replies[-1].strip()),
            "turns": task.turns, "replies": [reply[-4000:] for reply in replies],
            "style": [style_flags(reply) for reply in replies], "turn_seconds": turn_seconds,
            "seconds": round(time.monotonic() - started, 1), "paused": round(paused, 1), "research_jobs": research, "tools": calls[:80],
            "error": error, "transport": TRANSPORT, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def load_rows(path: Path) -> list[dict]:
    """The rows of one run, the last row kept when a task was run twice."""
    path = Path(path)
    if path.is_dir():
        path = path / "results.jsonl"
    if not path.exists():
        return []
    rows: dict[str, dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["task"]] = row
    return list(rows.values())


def run_info(project_root: Path, **extra: Any) -> dict:
    """What a run was made with: the commit, the exam's fingerprint, the machine."""
    def git(*args: str) -> str:
        try:
            return subprocess.run(["git", *args], cwd=project_root, capture_output=True, text=True,
                                  timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    return {"started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "commit": git("rev-parse", "HEAD"),
            "branch": git("rev-parse", "--abbrev-ref", "HEAD"), "exam_hash": core.frozen_hash(project_root),
            "platform": platform.platform(), "python": platform.python_version(), "transport": TRANSPORT, **extra}


def prepare(out: Path, info: dict, *, fresh: bool = False) -> None:
    """Start or resume a run's folder. A resume made with other exam code or at another commit is refused."""
    import shutil

    out = Path(out)
    if fresh and out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    saved = out / "run-info.json"
    if saved.exists() and (out / "results.jsonl").exists():
        before = json.loads(saved.read_text(encoding="utf-8"))
        for key in ("exam_hash", "commit", "split", "seed"):
            if before.get(key) != info.get(key):
                raise RuntimeError(f"{out} was started with {key}={before.get(key)!r}, not {info.get(key)!r}: "
                                   "resume it under the same code, or start a new label (or FRESH=1)")
        info = {**info, "started_at": before.get("started_at", info["started_at"]), "resumed_at": info["started_at"]}
    saved.write_text(json.dumps(info, indent=2), encoding="utf-8")


def run_exam(runtime: Any, tasks: Iterable[core.Task], *, out: Path, root: Path, label: str, split: str,
             tools: ToolLog | None = None, wait: float = RESEARCH_WAIT, log: Callable[[str], None] = print,
             sleep: Callable[[float], None] = time.sleep) -> list[dict]:
    """Run every task not yet in ``out/results.jsonl``, appending one row per task as it finishes."""
    results = Path(out) / "results.jsonl"
    done = {row["task"] for row in load_rows(results)}
    todo = [task for task in tasks if task.id not in done]
    rows = []
    for number, task in enumerate(todo, 1):
        row = {**run_task(runtime, task, root, tools, wait=wait, sleep=sleep), "candidate": label, "split": split}
        with results.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        mark = "ok " if row["correct"] else ("INV" if row["hallucinated"] else "-- ")
        log(f"[{label}] {number}/{len(todo)} {mark} {task.id} {row['seconds']:.0f}s {row['why'][:100]}")
        rows.append(row)
    return rows


def stray_files(root: Path, tasks: Iterable[core.Task]) -> list[str]:
    """Files written in the scratch folder outside every task's own folder (a misdirected write). The grader's own
    runner folders (``.<task>-runner`` beside each task folder) are not counted."""
    root = Path(root)
    folders = [root / task.folder for task in tasks if task.folder]
    stray = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if any(part.startswith(".") and part.endswith("-runner") for part in relative.parts):
            continue
        if path.is_file() and not any(folder in path.parents for folder in folders):
            stray.append(str(relative).replace("\\", "/"))
    return sorted(stray)
