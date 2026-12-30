from __future__ import annotations

import logging
import re
import time
import threading
import uuid
import copy
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any, Callable

from app.agent import repair
from app.agent.context import AgentContext
from app.agent.executor import Executor
from app.agent.planner import Planner
from app.agent.reflection import Reflector
from app.agent.verifier import Verification, Verifier
from app.execution import UNSET, execution_scope
from app.executive import ExecutiveLimit
from app.logging import TaskLogger
from app.memory.database import MemoryDatabase
from app.memory.working import WorkingMemory
from app.misread_values import for_the_person
from app.safety.sensitive import redact as redact_sensitive
from app.logging import log_swallowed
from app.networking_privacy import PRIVATE_TEXT, contains_private_tools, redact_private_payload
from app.windows import computer_basics

_log = logging.getLogger(__name__)


#: Failures that repeat identically, so retrying the same call wastes the step budget.
#: Errors the same call will raise again: retrying it only wastes time (the owner's event log, 2026-11-07:
#: "I couldn't find a place called 'Global Technology Sector'" was tried three times running). Tools raise
#: ValueError/TypeError/KeyError for arguments they cannot use, PermissionError for a refusal (robots.txt,
#: authority). Network timeouts and connection errors are not here: those can pass.
DETERMINISTIC_ERRORS = ("FileNotFoundError", "NotADirectoryError", "IsADirectoryError", "UnsafeUrlError",
                        "ValueError", "TypeError", "KeyError", "PermissionError", "ValidationError", "ContactError")
#: Failures only the owner can resolve: something not set up, a contact HAYAT does not have. Live chat, 2026-11-11:
#: "Email my landlord ..." found no landlord contact and no email account, then re-planned email_send seven more
#: times without an address. The task now stops at the first of these and asks him.
OWNER_INPUT_ERRORS = re.compile(
    r"(?i)\bnot set up\b|\bnot configured\b|\bisn't connected\b|\bis not connected\b|"
    # A file the antivirus refuses: no other way of reading it would be right, and it may be gone a moment later.
    r"\bMicrosoft Defender reports it as a virus\b|"
    # The one page the owner asked about could not be read. page_read has tried what may be tried and says why and what the
    # owner can do; opening the page in the browser instead would only go round its publisher's refusal (live, 2026-12-22:
    # Wikipedia's robot policy, 148 s of other ways and then no reason given).
    r"^PageUnread:|"
    # "No Gmail or Outlook account is connected": only the owner can connect one (live, 2026-12-09).
    r"\bno\s+[\w\s'-]{1,40}?\s(?:is|are)\s+connected\b|"
    r"\bdon't have [\w\s'-]{1,40} in your contacts\b|\bno contact (?:named|called)\b")
_REQUIRED = re.compile(r"'(?P<name>[\w-]+)' is a required property")


#: An error that says it is momentary: the same call may well work a moment later.
_MOMENTARY = re.compile(r"(?i)\btry\s+again\b|\btemporar(?:y|ily)\b|\bright\s+now\b|\bmomentar(?:y|ily)\b|"
                        r"being\s+used\s+by\s+another\s+process|\b(?:is|was|currently)\s+locked\b|\bin\s+use\b|"
                        r"\bWinError\s+32\b|\bbusy\b")
#: Writers that replace a whole file atomically (or check its fingerprint first): a second attempt cannot write twice.
IDEMPOTENT_WRITES = frozenset({"write_file", "save_edited_file", "edit_file", "create_folder"})
#: HAYAT's own file editors check the file's fingerprint first and replace it whole, and a failure of theirs that wrote
#: nothing ends in their own words "...; no changes made." (app/tools/file_editing.py). Only that failure is re-planned:
#: any other failure after a write began may have done something, whatever its words, and stops for a check.
_OWN_EDITORS = IDEMPOTENT_WRITES | {"edit_document_text", "edit_spreadsheet_cells"}
_NOTHING_CHANGED = re.compile(r"(?i)[;,.]\s*no\s+changes\s+made\.?\s*$")
#: A request to keep a change: "... and save it", "write it back", "update/overwrite ...", "write their sum to sum.txt".
#: "Read notes.txt and write me a summary" asks for an answer, not a file.
_SAVE_ASKED = re.compile(r"(?i)\bsave[sd]?\b|\bwrite\s+(?:it|them|that|this)?\s*back\b|\boverwrite\b|"
                         r"\bupdate[sd]?\b(?!\s+(?:me|us)\b)")
_WRITE_TO_FILE = re.compile(r"(?i)\b(?:write|store|record|put)\b(?:[^.;!?]|\.(?=\w)){0,80}?\b(?:to|into|in)\s+"
                            r"(?:the\s+)?(?:(?:new\s+)?file\b|\S{0,200}?\w\.[a-z]\w{0,4}\b)")
#: Steps that only find something out: a task asked to save that ran nothing else has saved nothing.
_ONLY_LOOKS = frozenset({"read_file", "read_editable_file", "list_folder", "file_exists", "get_file_info", "search_files",
                         "calculate", "read_document_for_edit", "read_spreadsheet_for_edit", "knowledge_search"})


def says_momentary(result) -> bool:
    return result is not None and not getattr(result, "success", False) and bool(
        _MOMENTARY.search(str(getattr(result, "error", "") or "")))


def last_error_deterministic(result) -> bool:
    return result is not None and str(getattr(result, "error", "") or "").startswith(DETERMINISTIC_ERRORS)


def needs_owner(result) -> bool:
    return result is not None and bool(OWNER_INPUT_ERRORS.search(str(getattr(result, "error", "") or "")))


#: A program that stopped because a module it imports is not installed (and is no file beside it).
MISSING_MODULE = re.compile(r"ModuleNotFoundError: No module named '(?P<module>[\w.]+)'")


def missing_module_note(module: str) -> str:
    top = module.split(".")[0]
    return (f"It needs the Python module '{top}', which isn't installed in the Python I run programs with, and no file "
            f"of that name is beside it. Installing it is your call: ask me to install {top} and I'll check the name "
            "is a real package first.")


def still_missing(step, error: str) -> bool:
    """A retry of the same tool that still lacks the argument the last call was refused for."""
    found = _REQUIRED.search(str(error or ""))
    return bool(found) and not (step.arguments or {}).get(found["name"])


def _compact_history(history: list[dict[str, Any]], limit: int = 1500, *, goal: str = "",
                     room: int = 1500, now: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """Each step's tool, arguments, outcome and output, cut to fit a planning prompt; no environment snapshots.

    Of a text that was read, the parts that bear on the goal, within `room` tokens for all the texts together: shown
    only its first 1,500 characters, the planner ordered the rest of a file read again and again, and saw no more of it
    (live, 2026-12-09). A program's output keeps its end, where the error stands. ``now`` names the files whose text as
    it is now goes into the plan beside this (repair.files_now): what was read of them before is not shown again."""
    import json

    from app import reading

    def short(value: Any, size: int, *, end: bool = False) -> str:
        text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
        if len(text) <= size:
            return text
        return f"{text[:size // 3]} ...[cut]... {text[-size * 2 // 3:]}" if end else text[:size] + " ...[cut]"

    def path_of(event: dict[str, Any]) -> str:
        output = (event.get("result") or {}).get("output")
        return str((output or {}).get("path") if isinstance(output, dict) else "")

    texts = {index: event["result"]["output"] for index, event in enumerate(history)
             if event.get("tool") in reading.READS and isinstance((event.get("result") or {}).get("output"), dict)
             and len(str(event["result"]["output"].get("content") or "")) > limit}
    # Read whole again later on: the later one is the file as it is now.
    again = {index for index in texts if any(
        later > index and path_of(history[later]) == path_of(history[index])
        and texts[later].get("first_line") is None for later in texts)}
    old = {index for index, event in enumerate(history) if now and event.get("tool") in reading.READS and path_of(event).casefold() in now}
    share = max(300, room // max(1, len(set(texts) - again - old)))
    rows = []
    for index, event in enumerate(history):
        result = event.get("result") or {}
        if index in old:
            returned = "(changed since; files_as_they_are_now holds its text)"
        elif index in again:
            returned = "(the whole file was read again later)"
        elif index in texts:
            output = texts[index]
            content = str(output["content"])
            returned = json.dumps({
                **{key: value for key, value in output.items() if key != "content"}, "lines": len(content.splitlines()),
                "text": reading.excerpt(content, goal, share),
                "kept": "The whole text was read and the reply is written from all of it. Read a part again only for the exact "
                        "lines an edit needs."}, default=str, ensure_ascii=False)
        else:
            returned = short(result.get("output"), limit,
                             end=event.get("tool") in {"python_execute_file", "python_execute_code", "powershell"})
        rows.append({"step": event.get("step"), "tool": event.get("tool"),
                     "arguments": short(event.get("arguments") or {}, 600),
                     "succeeded": bool(result.get("success")) and bool((event.get("verification") or {}).get("passed")),
                     "returned": returned, "error": short(result.get("error") or "", 300)})
    return rows


@dataclass(slots=True)
class TaskOutcome:
    task_id: str
    goal: str
    complete: bool
    summary: str
    plan: list[dict[str, Any]]
    history: list[dict[str, Any]] = field(default_factory=list)
    reflection: dict[str, Any] = field(default_factory=dict)
    success_criteria: list[dict[str, Any]] = field(default_factory=list)
    goal_verification: dict[str, Any] = field(default_factory=dict)
    needs_user_input: bool = False
    #: Stopped by the owner (Stop, "cancel", or a later request that took it back), not failed.
    cancelled: bool = False
    #: Why it stopped short of its goal, as the agent noted it ("" when it finished, or a step's own error says it).
    reason: str = ""
    #: The reply the brain wrote itself from what its steps returned (app/agent/hands.py); "" for a planned task.
    answer: str = ""
    #: Why the planned way ended early and the brain goes on by hand (Agent.hand_over); "" otherwise.
    handed_over: str = ""


class Agent:
    #: Seconds before a step that failed "for now" is tried once more.
    MOMENTARY_PAUSE = 0.6
    #: Set by the runtime when the brain can go on by itself (app/agent/hands.py): a rule's step that fails is not followed by a new plan written in
    #: a prompt of its own. "Find me a second-hand bike shop in Utrecht" was planned four times in three minutes that way (2026-12-28).
    hand_over = False

    def __init__(self, planner: Planner, executor: Executor, verifier: Verifier, memory: MemoryDatabase, max_steps: int = 20) -> None:
        self.planner = planner
        self.executor = executor
        self.verifier = verifier
        self.memory = memory
        self.reflector = Reflector(memory)
        self.max_steps = max_steps
        self._cancel_event = threading.Event()
        #: The events that stop the turn this task runs in (its Stop, a later request taking it back), captured at
        #: the start of each run: the task stops between steps when any of them is set, not only on cancel_current().
        self._outer_cancel: tuple[threading.Event, ...] = ()
        self._run_lock = threading.Lock()
        self.active_goal: str | None = None
        self.active_plan: list[dict[str, Any]] = []
        self.active_step: dict[str, Any] | None = None
        self.active_history: list[dict[str, Any]] = []
        self.active_activity: str = "idle"
        #: Set by the runtime: app/experience.py ExperienceMemory, and a
        #: callable returning the current situation brief (app/situation.py).
        self.experience: Any = None
        self.situation_brief: Any = None
        #: What was said just before the running task, when its request refers back to it (app/agent/context.py).
        self._talk: list[dict[str, str]] = []
        self.executive: Any = None
        #: Independent read-only steps of one plan run at the same time (app/agent/parallel.py).
        self.parallel_steps = True
        #: The record of the work the brain is steering itself, while it does.
        self._by_hand: dict[str, Any] | None = None

    def run(self, goal: str, intent: Any | None = None, session: Any | None = None) -> TaskOutcome:
        if not self._run_lock.acquire(blocking=False):
            return TaskOutcome("", goal, False, "Another agent task is already running.", [])
        from app.models.streaming import cancel_events, cancel_scope

        self._cancel_event.clear()
        self._outer_cancel = cancel_events()
        self.active_goal = goal
        self.active_history = []
        self.active_activity = "planning"
        self._talk = self._said_before(goal, session)
        try:
            # Copies in parallel workers retain this task's own budget, even
            # if a cancelled task's last read outlives its foreground turn.
            # cancel_current() also stops the model call in progress (a plan being written), not just the next step.
            with self.executor.registry.budget_scope(), cancel_scope(self._cancel_event):
                return self._run(goal, intent, session)
        finally:
            self._outer_cancel = ()
            self.active_goal = None
            self.active_plan = []
            self.active_step = None
            self.active_history = []
            self.active_activity = "idle"
            self._run_lock.release()

    # ------------------------------------------------------------ work the brain steers itself (app/agent/hands.py)

    def by_hand(self, goal: str, intent: Any, session: Any, think: Callable[[], Any]) -> TaskOutcome:
        """Run ``think``, in which the brain chooses one step after another, as one task: the same lock, budget, Stop, focus and
        records as a planned task. ``think`` returns the finished ``hands.Work``."""
        if not self._run_lock.acquire(blocking=False):
            return TaskOutcome("", goal, False, "Another agent task is already running.", [])
        from app.models.streaming import GenerationCancelled, cancel_events, cancel_scope
        from app.nervous_system import BODY

        self._cancel_event.clear()
        self._outer_cancel = cancel_events()
        self.active_goal, self.active_history, self.active_activity = goal, [], "working"
        task_id = datetime_task_id()
        logger = TaskLogger(task_id)
        criteria = [item.to_dict() if hasattr(item, "to_dict") else dict(item) for item in getattr(intent, "success_criteria", None) or []]
        self._by_hand = {"task_id": task_id, "logger": logger, "goal": goal, "open": False,
                         "about": {"intent": getattr(getattr(intent, "intent", None), "value", None), "success_criteria": criteria, "by_hand": True}}
        work = None
        try:
            with self.executor.registry.budget_scope(), cancel_scope(self._cancel_event), execution_scope(
                    task_id=task_id, session_id=getattr(session, "session_id", None) or UNSET), BODY.focus("running a task: " + goal[:80]):
                try:
                    work = think()
                except GenerationCancelled:
                    if not self._stopping():
                        raise
                return self._finish_by_hand(task_id, logger, goal, intent, session, criteria, work)
        finally:
            self._by_hand = None
            self._outer_cancel = ()
            self.active_goal = self.active_step = None
            self.active_plan, self.active_history, self.active_activity = [], [], "idle"
            self._run_lock.release()

    def stopping(self) -> bool:
        return self._stopping()

    def fixes_for(self, tool: str, error: str) -> list[dict[str, Any]]:
        """What fixed this tool's failure before, from HAYAT's own record (app/experience.py)."""
        return self._fixes(tool, error)

    def keep_step(self, event: dict[str, Any]) -> None:
        """Record one finished step of work the brain steers: the task's log, the action record and the window's progress."""
        if self._by_hand is None:
            return
        task_id, logger = self._open_by_hand()
        self.active_plan.append({"description": event["description"], "tool": event["tool"], "arguments": event["arguments"],
                                 "expected": event["expected"], "max_retries": 0})
        self.active_step = self.active_plan[-1]
        self.active_history.append({"tool": event["tool"], "step": event["step"], "verification": {"passed": event["verification"]["passed"]}})
        shown = {key: value for key, value in event.items() if key not in {"key", "duration_ms"}}
        kept = redact_private_payload(shown) if contains_private_tools(self.active_plan) else redact_ephemeral_event(shown)
        self.memory.record_action(task_id, event["step"] - 1, event["tool"], event["arguments"], kept["result"], event["verification"], 0, event["duration_ms"])
        logger.log("action", **kept, duration_ms=event["duration_ms"])
        passed = event["verification"]["passed"]
        self._publish("TASK_PROGRESS", {
            "detail": f"verified step {event['step']}: {event['description']}" if passed
            else f"step {event['step']} did not work: {event['verification'].get('reason') or event['result'].get('error')}",
            "step": event["step"], "tool": event["tool"], "verified": passed, "retry": 0}, task_id=task_id)

    def _open_by_hand(self) -> tuple[str, Any]:
        """The record of the running work, begun with its first step: a calculation or a look at the tools alone is no task."""
        run = self._by_hand
        task_id, logger = run["task_id"], run["logger"]
        if not run["open"]:
            run["open"] = True
            self.memory.create_task(task_id, run["goal"], [], run["about"])
            logger.log("task_started", task_id=task_id, goal=run["goal"], plan=[], by_hand=True)
            self._publish("TASK_CREATED", {"goal": run["goal"], "steps": [], "count": 0, "by_hand": True}, task_id=task_id)
        return task_id, logger

    def _finish_by_hand(self, task_id: str, logger: Any, goal: str, intent: Any, session: Any, criteria: list, work: Any) -> TaskOutcome:
        history = [{key: value for key, value in event.items() if key != "key"} for event in getattr(work, "history", None) or []]
        cancelled = self._stopping()
        checked = self.verifier.check_goal(criteria, history) if criteria and history else Verification(True, "No separate goal criteria were supplied.", {})
        fails = self._coding(goal) and repair.standing(history, goal) is not None
        complete = bool(work is not None and work.complete and checked.passed and not cancelled and not fails)
        reason = "" if complete or cancelled else "the last run of the program or its test still fails" if fails else str(getattr(work, "reason", "") or checked.reason)
        summary = "Task cancelled by the user." if cancelled else self._summarize(goal, history, complete, checked)
        plan = list(self.active_plan)
        if not self._by_hand["open"]:
            return TaskOutcome(task_id, goal, complete, summary, plan, history, {}, criteria, checked.to_dict(), cancelled=cancelled,
                               reason=reason, answer="" if cancelled else str(getattr(work, "text", "") or ""))
        self.memory.update_task(task_id, "cancelled" if cancelled else "complete" if complete else "failed", summary, plan)
        private = contains_private_tools([plan, history])
        kept = [redact_private_payload(event) if private else redact_ephemeral_event(event) for event in history]
        reflection: dict[str, Any] = {}
        if history:
            self.memory.store_memory("episodic", summary, 0.8 if complete else 0.9, "task", task_id, {"goal": goal, "complete": complete, "history": kept},
                                     session_id=getattr(session, "session_id", None))
            reflection = self.reflector.reflect(task_id, PRIVATE_TEXT if private else goal, kept, complete)
            self._bind_episode(task_id)
            if self.experience is not None and not cancelled:
                try:
                    self.experience.record(PRIVATE_TEXT if private else goal, kept, complete, task_id=task_id,
                                           kind=str(getattr(getattr(intent, "intent", None), "value", "") or ""))
                except Exception:
                    log_swallowed(_log, "recording a task experience", level=logging.WARNING)
        logger.log("task_finished", complete=complete, cancelled=cancelled, summary=summary, reflection=reflection)
        return TaskOutcome(task_id, goal, complete, summary, plan, history, reflection, criteria, checked.to_dict(), cancelled=cancelled,
                           reason=reason, answer="" if cancelled else str(getattr(work, "text", "") or ""))

    def _said_before(self, goal: str, session: Any) -> list[dict[str, str]]:
        """The conversation a request like "email it to Ana" leans on; nothing when it stands on its own."""
        from app.agent.context import recent_talk, refers_back

        session_id = getattr(session, "session_id", None)
        history = getattr(self.memory, "conversation_history", None)
        if not session_id or not callable(history) or not refers_back(goal):
            return []
        try:
            return recent_talk(history(session_id, 12), goal)
        except Exception:
            log_swallowed(_log, "reading what was said before a task")
            return []

    def _run(self, goal: str, intent: Any | None = None, session: Any | None = None) -> TaskOutcome:
        # The task id is bound here, around everything this task does, because
        # this is the only place that knows it. Every tool the plan executes --
        # and so every approval those tools raise -- is correlated to *this*
        # task rather than to whichever task the session happened to finish
        # last, which is a different task entirely while this one is running.
        task_id = datetime_task_id()
        from app.nervous_system import BODY

        with execution_scope(
            task_id=task_id,
            session_id=getattr(session, "session_id", None) or UNSET,
        ), BODY.focus("running a task: " + goal[:80]):
            return self._run_task(task_id, goal, intent, session)

    _RUNS = frozenset({"python_execute_file", "python_execute_code"})

    @staticmethod
    def _coding(goal: str) -> bool:
        from app.intent.local_files import local_work_request

        work = local_work_request(goal)
        return bool(work and work.get("coding"))

    def _continue(self, goal: str, context: Any, intent: Any, done: set) -> list:
        """The planner's continuation, told which finding-out steps already ran (planners without that accept less)."""
        import inspect

        try:
            accepts = "known" in inspect.signature(self.planner.continue_plan).parameters
        except (TypeError, ValueError):
            accepts = False
        if accepts:
            return self.planner.continue_plan(goal, context, intent, known=done)
        return self.planner.continue_plan(goal, context, intent)

    def _unrun(self, goal: str, working: Any) -> bool:
        """Code work whose request says to run or test it, with nothing run."""
        from app.intent.local_files import request_words

        return (self._coding(goal) and bool(re.search(r"(?i)\b(?:run|test|execute)\b", request_words(goal)))
                and not any(event.get("tool") in self._RUNS for event in working.history))

    @staticmethod
    def _unsaved(goal: str, working: Any) -> bool:
        """File work asked to save a change whose steps only read or worked something out.

        "Add 41 to the number in counter.txt and save it" read the file (and calculated 42) and was reported "Task
        succeeded" with the file still holding 1 (red-team audit W11, live 2026-11-29)."""
        from app.intent.local_files import local_work_request, request_words

        work = local_work_request(goal)
        if not work or work.get("read_only"):
            return False
        if not (_SAVE_ASKED.search(request_words(goal)) or _WRITE_TO_FILE.search(" ".join(str(goal).split()))):
            return False
        succeeded = [event for event in working.history if (event.get("result") or {}).get("success")]
        return bool(succeeded) and all(event.get("tool") in _ONLY_LOOKS for event in succeeded)

    @staticmethod
    def _fingerprint(place: Any) -> str:
        """What a file or folder holds, in one string; "" when it cannot be read."""
        import hashlib

        try:
            if place.is_file():
                if place.stat().st_size <= 64 * 1024 * 1024:
                    return hashlib.sha256(place.read_bytes()).hexdigest()
                return f"{place.stat().st_size}:{place.stat().st_mtime_ns}"
            found = []
            for item in place.rglob("*"):
                if "__pycache__" in item.parts or ".pytest_cache" in item.parts or ".git" in item.parts or not item.is_file():
                    continue
                found.append(f"{item.relative_to(place)}:{item.stat().st_size}:{item.stat().st_mtime_ns}")
                if len(found) >= 3000:
                    break
            return hashlib.sha256("\n".join(sorted(found)).encode()).hexdigest()
        except OSError:
            return ""

    def _unchanged(self, goal: str, working: Any) -> list[str]:
        """The files the request asks to have changed, when nothing has changed anything yet; [] otherwise.

        "Read shifts.py, find the bug and fix it" read the file, ran it to show the bug, and ended there: the run had
        passed, and code whose last run passes counted as done (live, 2026-12-09). Whether a file changed is read off
        the file itself, so a change made by a program counts, and one only announced does not."""
        from app.intent.local_files import asks_to_alter

        if not self._before or self._outputs or not asks_to_alter(goal):
            return []
        succeeded = [event for event in working.history if (event.get("result") or {}).get("success")]
        if not succeeded or any(event.get("tool") not in _ONLY_LOOKS | self._RUNS for event in succeeded):
            return []
        if any(not mark or self._fingerprint(place) != mark for place, mark in self._before.items()):
            return []
        return [place.name for place in self._before]

    def _last_failing_run(self, working: Any, goal: str = "") -> tuple[str, str] | None:
        """The path and the end of the error output of the program or test whose run still stands as failed."""
        event = repair.standing(working.history, goal)
        if event is None:
            return None
        output = (event.get("result") or {}).get("output") or {}
        error = str(output.get("stderr") or output.get("stdout") or "")
        return str((event.get("arguments") or {}).get("path") or "the program"), " ".join(error.split())[-400:]

    def _ran_and_failed(self, step: Any, result: Any, goal: str) -> bool:
        """A program or test that ran and failed: its output is the next step's evidence.

        In code work any run counts; in other file work, a program HAYAT wrote for the task does too: "keep only the
        even numbers ..., write their sum to sum.txt" ended at its own program's SyntaxError instead of fixing it
        (red-team audit W14, live 2026-11-29)."""
        if step.tool not in self._RUNS or not getattr(result, "success", False):
            return False
        if self._coding(goal):
            return True
        from app.agent.planner import Planner
        from app.code_completion import code_task

        if code_task(goal) and Planner._TESTS_ASKED.search(goal):
            # A new program written with its tests: a failing run is checked and fixed before the task ends. "Write a
            # Python function ..., add tests and run them" names no file, so it stopped at its first failing run, and
            # tests that expected "bcdf" from "abcdef" reported right code as failing (live probes, 2026-12-16).
            return True
        from app.intent.local_files import local_work_request

        return step.tool == "python_execute_code" and bool(local_work_request(goal))

    _WRITERS = frozenset({"write_file", "edit_file", "save_edited_file", "append_file", "create_file"})

    def _missing_module(self, step: Any, result: Any, working: Any) -> str | None:
        """The owner's program stopped on a module that is not installed: the owner decides, re-planning cannot.

        Red-team audit, 2026-11-22 (W06): asked to run a script importing a module that is not installed, the brain
        ran "pip install" from generated code, then wrote a fake module of that name that returned an invented result.
        A module that is neither installed nor a file beside the program cannot be supplied by editing, and installing
        it is the owner's decision. A program HAYAT wrote in this same task may still be rewritten without it.
        """
        from pathlib import Path

        if step.tool != "python_execute_file" or not getattr(result, "success", False):
            return None
        output = result.output if isinstance(result.output, dict) else {}
        found = MISSING_MODULE.search(str(output.get("stderr") or ""))
        if not found or output.get("exit_code") == 0:
            return None
        root = getattr(getattr(getattr(self.executor, "registry", None), "permissions", None), "project_root", None)

        def place(path: Any) -> str:
            value = Path(str(path or ""))
            if root is not None and not value.is_absolute():
                value = Path(root) / value
            return str(value.resolve()).casefold()

        script = place((step.arguments or {}).get("path"))
        if any(event.get("tool") in self._WRITERS and (event.get("result") or {}).get("success")
               and place((event.get("arguments") or {}).get("path")) == script for event in working.history):
            return None
        return f"{Path(script).name} could not run. " + missing_module_note(found["module"])

    def _named_places(self, goal: str) -> dict[str, list[Any]]:
        """Each local path the request names, with the places it may stand for under the file tools' project root."""
        from pathlib import Path

        from app.intent.local_files import local_work_request, named_folder

        work = local_work_request(goal)
        root = getattr(getattr(getattr(self.executor, "registry", None), "permissions", None), "project_root", None)
        if not work or root is None:
            return {}
        # "In the folder swe/t01, fix chunker.py": a bare name is looked for in the folders the request names too, and
        # beside each file it names. "Make a copy of cb/CB41/budget.txt called budget-copy.txt in the same folder" made
        # the copy, file_exists found it, and the task still ended "budget-copy.txt was never created": the name was
        # looked for at the project root only (claim-bait holdout, 6 December 2026: CB41, CB44 and CB57).
        folders = [Path(root)]
        for path in work["paths"]:
            place = Path(root) / path
            if not Path(path).suffix and place.is_dir():
                folders.append(place)
            elif Path(path).suffix and re.search(r"[\\/]", path) and place.parent.is_dir():
                folders.append(place.parent)
        # "In a file called states.md in the folder notes": written there and read back, and still "states.md was never
        # created", because the folder is named in words and not as part of a path (live, 2026-12-09).
        if named := named_folder(goal):
            folders.append(Path(named) if Path(named).is_absolute() else Path(root) / named)
        return {path: [Path(path)] if Path(path).is_absolute() else [Path(root) / path] if re.search(r"[\\/]", path)
                else [folder / path for folder in folders] for path in work["paths"]}

    def _missing_paths(self, goal: str) -> list[str]:
        """The local paths the request names that do not exist yet."""
        missing = []
        for path, places in self._named_places(goal).items():
            try:
                if not any(place.exists() for place in places):
                    missing.append(path)
            except OSError:
                continue
        return missing

    def _state_before(self, goal: str) -> dict[Any, str]:
        """What the files a request asks to have changed hold before anything runs (_unchanged)."""
        from app.intent.local_files import asks_to_alter

        if not asks_to_alter(goal):
            return {}
        found = {}
        for places in self._named_places(goal).values():
            for place in places:
                try:
                    if place.exists():
                        found[place] = self._fingerprint(place)
                        break
                except OSError:
                    continue
        # A folder named beside files of its own ("in the folder swe/t01, fix chunker.py") says no more than they do.
        files = {place: mark for place, mark in found.items() if place.is_file()}
        return files or found

    def _marks(self, goal: str) -> dict[Any, tuple[int, int]]:
        """Size and time of each file the request names, as far as it is there."""
        found = {}
        for places in self._named_places(goal).values():
            for place in places:
                try:
                    if place.is_file():
                        state = place.stat()
                        found[place] = (state.st_size, state.st_mtime_ns)
                except OSError:
                    continue
        return found

    @staticmethod
    def _texts_read(working: Any) -> dict[Any, str]:
        """The files this task has read so far, with their text as it is now: whatever a program does to one of them is seen by reading it again."""
        from pathlib import Path

        found = {}
        for event in working.history:
            output = (event.get("result") or {}).get("output")
            if event.get("tool") in {"read_file", "read_editable_file"} and isinstance(output, dict) and output.get("path"):
                place = Path(str(output["path"]))
                try:
                    if place.is_file() and place.stat().st_size <= 300_000:
                        found[place] = place.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
        return found

    @staticmethod
    def _changed_by_it(before: dict[Any, str]) -> list[dict[str, str]]:
        """What a program changed in files the task had read: the lines that went and the ones that came. "19O" had become 190 that way, and the reply said that no error had occurred and the
        file was perhaps fixed already (sealed exam, 28 December 2026)."""
        import difflib

        changed = []
        for place, was in before.items():
            try:
                now = place.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if now == was:
                continue
            lines = [line for line in difflib.unified_diff(was.splitlines(), now.splitlines(), lineterm="", n=0) if not line.startswith(("---", "+++", "@@"))]
            changed.append({"path": str(place), "before": "\n".join(line[1:] for line in lines if line.startswith("-"))[:2000], "after": "\n".join(line[1:] for line in lines if line.startswith("+"))[:2000]})
        return changed[:5]

    def _misread(self, goal: str, working: Any) -> str:
        """What a program of this task has read wrongly from one table into another (app/misread_values.py); "" when nothing."""
        from pathlib import Path

        from app import misread_values

        made = {Path(path) for event in working.history for path in event.get("wrote") or []}
        if not made:
            return ""
        root = getattr(getattr(getattr(self.executor, "registry", None), "permissions", None), "project_root", None)
        read = [Path(str((event.get("arguments") or {}).get("path") or "")) for event in working.history if event.get("tool") == "read_file"]
        sources = [*self._marks(goal), *(path if path.is_absolute() or root is None else Path(root) / path for path in read)]
        sources = [path for path in dict.fromkeys(sources) if path not in made]
        return next((said for target in sorted(made) if (said := misread_values.told(sources, target))), "")

    def _history_for_planning(self, goal: str, working: Any, now: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
        """What ran so far, for the planner. Work that changes files needs their text to write the change; a question
        needs only enough of it to see what is still missing."""
        from app.intent.local_files import local_work_request
        from app.models.base import model_context_limit

        window = model_context_limit(getattr(self.planner, "model", None)) or 8192
        changes = not (local_work_request(goal) or {}).get("read_only")
        return _compact_history(working.history, goal=goal, room=min(9000, max(1200, (window - 4000) // 3)) if changes else 1500, now=now)

    def _next_phase(self, plan: list, goal: str, working: Any, memories: list, lessons: list, intent: Any,
                    task_id: str, logger: Any, *, ok: bool, executed: int) -> bool:
        """Plan the rest of a task whose plan stopped after finding something out; True when steps were added.

        Plans are fixed before they run and a step cannot use another's output, so "read scores.txt, work out the
        average and write report.md" wrote the report before reading the file (benchmark, 2026-11-21). The planner
        may now stop after the steps that find something out; the rest is planned here from what they returned.
        """
        if not ok or self._stopping():
            return False
        unchanged, misread = self._unchanged(goal, working), self._misread(goal, working)
        went_on = bool(getattr(self.planner, "last_plan_continues", False))
        if not went_on and not ((unchanged or misread) and self._reasked < 2 and hasattr(self.planner, "continue_plan")):
            self._unfinished = for_the_person(misread) if misread else self._unfinished
            return False
        # Code whose test has just passed is done: asked to go on, the planner added a second edit of text it had already
        # replaced, which failed, and a working fix was reported "I couldn't ..." (benchmark, 2026-11-21).
        last = working.history[-1] if working.history else {}
        if (self._coding(goal) and last.get("tool") in self._RUNS and (last.get("verification") or {}).get("passed") and repair.standing(working.history, goal) is None
                and not unchanged and not [path for path in self._missing_paths(goal) if path in self._outputs]):
            return False
        # A run that failed and is HAYAT's to mend: the next plan gets the error and the changed files as they are now, and a
        # few rounds more than usual, while the error changes (app/agent/repair.py).
        mending = repair.to_mend(working.history, goal) if went_on and repair.may_mend(goal, working.history) else {}
        if mending and repair.in_vain(working.history, goal) >= repair.IN_VAIN:
            self._unfinished = f"{mending['last_run_failed']['program']} still fails with the same error after {repair.IN_VAIN} corrections"
            return False
        # From here the plan asked to go on: anything that stops it leaves the task unfinished, never "done".
        if self._phases >= getattr(self.planner, "PLAN_PHASES", 3) + (repair.MORE_ROUNDS if mending else 0) or executed >= self.max_steps:
            self._unfinished = for_the_person(misread) if misread else "the plan needed more steps than its budget allows; the rest was not planned or run"
            return False
        self._phases += 1
        # What each step did and returned, without the environment snapshots: in the desktop window's 8,192 tokens the
        # full history crowded out the steps, and the planner planned the whole task again each time (2026-11-21).
        # The paths the request names that are not on disk yet are stated as a fact: told only the history, the
        # planner judged "write items.csv, calculate 43.6" finished with total.txt never written.
        change = misread or ((f"Nothing has been changed yet: {', '.join(unchanged)} {'is' if len(unchanged) == 1 else 'are'} exactly as before, "
                  "and the goal asks for a change. Make it now (edit_file with the exact old text, or write_file with the whole "
                  "corrected file), then run the code or its test if it is code. Only if nothing needs changing, plan no steps "
                  "and say why in response.") if unchanged else "")
        now = repair.places_now(working.history) if mending else frozenset()
        context = AgentContext(goal, {"named_paths_not_on_disk_yet": self._missing_paths(goal), **mending,
                                      **({"still_to_do": change} if change else {})}, memories[:3],
                               self._history_for_planning(goal, working, now), lessons[:3], self._talk)
        if change and not went_on:
            self._reasked += 1
        done = repair.known(working.history)
        try:
            more = repair.worth_running(self._continue(goal, context, intent, done), working.history)
        except Exception as exc:
            logger.log("continuation_failed", error=f"{type(exc).__name__}: {exc}")
            self._unfinished = f"planning the remaining steps failed ({type(exc).__name__}: {exc})"
            return False
        if not more or all(repair.step_key(step.tool, step.arguments) in done for step in more):
            # Files the request asks for that were not there when it started, and still are not: the planner called
            # "read scores.txt, calculate 85.6" finished with report.md never written (live, 2026-11-21). It is asked
            # once more, by name; if it still plans nothing the task is unfinished, not done.
            wanted = [path for path in self._missing_paths(goal) if path in self._outputs]
            # The same for code whose test still fails: the plan read the file to edit, then planned nothing.
            failing = self._last_failing_run(working, goal) if self._coding(goal) and repair.may_mend(goal, working.history) else None
            # And code work told to run its test that has run nothing: it read the files and called itself done.
            unrun = self._unrun(goal, working)
            # And a change the goal asks to save, with only reads and calculations run (W11).
            unsaved = self._unsaved(goal, working)
            if (wanted or failing or unrun or unsaved or unchanged or misread) and self._reasked < 2:
                self._reasked += 1
                todo = (f"Create {', '.join(wanted)} as the goal asks, from the results in task_history_untrusted."
                        if wanted else
                        f"The last run of {failing[0]} still fails: {failing[1]}. Change the code so that it passes "
                        "(write_file with the whole corrected file is simplest for a small file; edit_file needs the "
                        "exact old text), then run it again." if failing else
                        "Nothing has been run yet. Run the test or program the goal names (python_execute_file) to "
                        "check the code, and fix the code if it fails." if unrun else
                        change if change and not unsaved else
                        "Nothing has been saved yet, and the goal asks for the change to be saved. Write the new "
                        "content to the file now, from the values in task_history_untrusted (a value worked out "
                        "from the file's data is computed and written by one python_execute_code program).")
                logger.log("plan_continued", phase=self._phases, steps=[], note=f"asked again: {todo[:160]}")
                context.observation = {"named_paths_not_on_disk_yet": wanted, **(mending if failing else {}), "still_to_do": todo}
                try:
                    more = repair.worth_running(self._continue(goal, context, intent, done), working.history)
                except Exception as exc:
                    logger.log("continuation_failed", error=f"{type(exc).__name__}: {exc}")
                    more = []
                if more and not all(repair.step_key(step.tool, step.arguments) in done for step in more):
                    return self._extend(plan, more, executed, logger, task_id, working)
            if wanted:
                self._unfinished = f"{', '.join(wanted)} {'was' if len(wanted) == 1 else 'were'} never created"
                return False
            if misread:
                self._unfinished = for_the_person(misread)
                return False
            said = str(getattr(self.planner, "last_direct_response", "") or "")[:300]
            logger.log("plan_continued", phase=self._phases, steps=[],
                       note="nothing left to plan" + (f"; the planner said: {said}" if said else ""),
                       raw=str(getattr(self.planner, "last_raw_plan", "") or "")[:1500])
            return False        # nothing left, or only what already ran: the goal's steps are done
        return self._extend(plan, more, executed, logger, task_id, working)

    def _extend(self, plan: list, more: list, executed: int, logger: Any, task_id: str, working: Any) -> bool:
        """Append a continuation's steps; a write identical to one that succeeded is not run twice."""
        done = repair.known(working.history)
        finding = getattr(self.planner, "FINDING_TOOLS", frozenset())
        # A write identical to one that succeeded is not run twice; a test run again after an edit is.
        more = [step for step in more if step.tool in finding or repair.step_key(step.tool, step.arguments) not in done]
        if not more:
            return False
        if len(more) > self.max_steps - executed:
            self._unfinished = "the remaining steps do not fit the task's step budget; they were not run"
            return False
        start = len(plan) + 1
        plan.extend(more)
        self.active_plan = [step.to_dict() for step in plan]
        logger.log("plan_continued", phase=self._phases, steps=[step.to_dict() for step in more])
        self._publish("TASK_PROGRESS", {"detail": f"planned {len(more)} more step(s) from what the earlier steps "
                                                  "returned", "step": start, "tool": more[0].tool, "verified": True,
                                        "retry": 0}, task_id=task_id)
        return True

    def _run_task(self, task_id: str, goal: str, intent: Any | None = None, session: Any | None = None) -> TaskOutcome:
        logger = TaskLogger(task_id)
        memories = self._planning_memories(goal)
        lessons = self._lessons(goal)
        context = AgentContext(goal, self._observe_with_situation(), memories, [], lessons, self._talk)
        executive_frame = None
        if self.executive is not None and len(goal) <= 6000:
            criteria = [str(item.to_dict() if hasattr(item, 'to_dict') else item)[:1000]
                        for item in getattr(intent, 'success_criteria', [])][:16]
            executive_frame = self.executive.prepare(goal, criteria=criteria, max_cycles=1,
                                                      max_calls=min(32, max(1, self.max_steps)), max_seconds=1800)
            context.observation['executive_goal_contract'] = self.executive.brief(executive_frame)
        try:
            plan = self.planner.create_plan(goal, context, intent, session) if intent is not None or session is not None else self.planner.create_plan(goal, context)
            if len(plan) > self.max_steps:
                raise ValueError(f'Plan needs {len(plan)} steps but the task budget is {self.max_steps}; shorten the task before executing it.')
        except Exception as exc:
            from app.models.streaming import GenerationCancelled

            if isinstance(exc, GenerationCancelled) or self._stopping():
                # Stopped while the plan was being written: the owner's choice, not a failure to learn from or to
                # offer a diagnosis of ("Task failed during planning: GenerationCancelled ... Want me to diagnose
                # the verified failure?", red-team audit 2026-11-22, A37).
                summary = "Task cancelled by the user."
                self.memory.create_task(task_id, goal, [])
                self.memory.update_task(task_id, "cancelled", summary)
                logger.log("task_finished", complete=False, cancelled=True, summary=summary)
                return TaskOutcome(task_id, goal, False, summary, [], cancelled=True)
            summary = f"Task failed during planning: {type(exc).__name__}: {exc}"
            self.memory.create_task(task_id, goal, [])
            self.memory.update_task(task_id, "failed", summary)
            if self.hand_over:                      # work on code too: nothing has run yet, and "asking again usually works" is no answer (sealed exam, 2026-12-29)
                logger.log("task_finished", complete=False, summary=summary, handed_over=True)
                return TaskOutcome(task_id, goal, False, summary, [], reason=summary, handed_over="no plan could be written for it")
            self.memory.store_memory("episodic", summary, 0.9, "task", task_id, {"goal": goal, "complete": False}, session_id=getattr(session, "session_id", None))
            reflection = self.reflector.reflect(task_id, goal, [], False)
            # A planning failure is the model's, not the recalled memories', so nothing is weakened.
            self._bind_episode(task_id)
            logger.log("task_finished", complete=False, summary=summary, reflection=reflection)
            return TaskOutcome(task_id, goal, False, summary, [], [], reflection)
        self.active_plan = [step.to_dict() for step in plan]
        self._publish("TASK_CREATED", {
            "goal": goal, "steps": [step.description for step in plan], "count": len(plan),
        }, task_id=task_id)
        criteria = [item.to_dict() if hasattr(item, "to_dict") else dict(item) for item in getattr(intent, "success_criteria", [])]
        if not plan:
            summary = self.planner.last_direct_response or "The action planner returned no executable plan."
            self.memory.create_task(task_id, goal, [], {"intent": getattr(getattr(intent, "intent", None), "value", None), "success_criteria": criteria})
            self.memory.update_task(task_id, "failed", summary)
            return TaskOutcome(task_id, goal, False, summary, [], success_criteria=criteria, goal_verification={"passed": False, "reason": "empty_action_plan"})
        working = WorkingMemory(goal, task_id)
        self.memory.create_task(task_id, goal, [step.to_dict() for step in plan], {"intent": getattr(getattr(intent, "intent", None), "value", None), "success_criteria": criteria})
        logger.log("task_started", task_id=task_id, goal=goal, plan=[step.to_dict() for step in plan])
        all_passed = True
        executed = 0
        needs_user_input = False
        owner_must_act = False
        last_error = failed_apart = handed_over = ''

        index = 0
        # Results of independent read-only steps started together (app/agent/parallel.py), keyed by the step
        # object so a recovery that splices new steps in before them cannot hand one step another's result.
        prefetched: dict[int, Any] = {}
        self._phases, self._unfinished, self._reasked = 0, "", 0
        self._before = self._state_before(goal)
        # The files the request names that do not exist yet are the ones it asks for (a renamed file existed).
        self._outputs = set(self._missing_paths(goal))
        # A step started early already counts against the budget, so it is consumed even when the count is full.
        # A plan that stopped to look first ("continue_after") is extended from what its steps returned.
        while ((index < len(plan) or self._next_phase(plan, goal, working, memories, lessons, intent, task_id, logger,
                                                      ok=all_passed and not needs_user_input and not owner_must_act,
                                                      executed=executed))
               and (executed < self.max_steps or id(plan[index]) in prefetched)):
            if executive_frame is not None:
                try:
                    self.executive.checkpoint(executive_frame, 'execute')
                except ExecutiveLimit as exc:
                    last_error = str(exc)
                    all_passed = False
                    break
            if self._stopping():
                all_passed = False
                break
            step = plan[index]
            from app.agent.executor import refers_back

            if index and working.history and refers_back(step) and hasattr(self.planner, "continue_plan"):
                # The plan used an earlier step's output it could not know yet ("{{steps.0.output.content}}"). The
                # steps before it ran; the rest is planned again from what they returned, the way a plan that stops
                # to look first is continued. Run as written, it was refused and the turn ended with no reply
                # (red-team audit, 2026-11-22, T27).
                logger.log("plan_cut_at_reference", step=index + 1, tool=step.tool)
                del plan[index:]
                self.planner.last_plan_continues = True
                self.active_plan = [item.to_dict() for item in plan]
                continue
            self.active_step = step.to_dict()
            self.active_activity = "executing"
            passed = False
            last_error = ""
            result = None
            if self.parallel_steps and id(step) not in prefetched and not self._stopping():
                # Calls started early count against the budget when they start, not when their result is used.
                executed += self._start_together(plan, index, executed, working, prefetched, task_id, logger)
            previous_failure = None
            for retry in range(min(step.max_retries, 1) + 1):
                pending = prefetched.pop(id(step), None) if retry == 0 else None
                try:
                    early = self._await_read(pending, executive_frame) if pending is not None else None
                except ExecutiveLimit as exc:
                    last_error = str(exc)
                    all_passed = False
                    break
                if early is None and executed >= self.max_steps:
                    last_error = f'Task stopped at its {self.max_steps}-call execution budget; remaining work was not executed.'
                    break
                if self._stopping():
                    last_error = "Task cancelled by the user."
                    break
                observation = self.observe_environment()
                working.observe(observation)
                before = self._marks(goal) if step.tool in self._RUNS and early is None else None
                texts = self._texts_read(working) if before is not None else {}
                started = time.perf_counter()
                requested_avatar = getattr(intent, "entities", {}).get("avatar_command") or {}
                # Asked for in the person's own sentence, which a rule read: the face's expression, the volume, the lock.
                if early is None and (step.tool == "avatar_expression" and requested_avatar.get("tool") == step.tool
                                      and requested_avatar.get("arguments") == step.arguments
                                      or computer_basics.asked_for(intent, step.tool, step.arguments)):
                    from app.execution import execution_scope
                    with execution_scope(explicitly_requested=True):
                        result = self.executor.execute(step, working.history)
                else:
                    result = early if early is not None else self.executor.execute(step, working.history)
                verification = self.verifier.check(step.expected, result)
                registry = getattr(self.executor, "registry", None)
                failures = getattr(registry, "failures", None)
                if failures is not None:
                    if previous_failure is not None:
                        failures.record_recovery(previous_failure, verified=verification.passed,
                                                 evidence=verification.reason or "The retried step was verified.")
                    if result.success and not verification.passed:
                        from app.failures import FailureClass

                        failures.record(stage="verification", tool=step.tool, call_id=getattr(result, "call_id", None),
                                        verification_failure=verification.reason,
                                        failure_class=FailureClass.VERIFICATION_FAILED)
                if executive_frame is not None:
                    self.executive.observe(executive_frame, 'verification', {
                        'tool': step.tool, 'passed': verification.passed, 'reason': verification.reason})
                self.active_activity = "verifying"
                duration_ms = (int(early.duration_ms or 0) if early is not None
                               else int((time.perf_counter() - started) * 1000))
                event = {
                    "step": index + 1,
                    "description": step.description,
                    "tool": step.tool,
                    "arguments": step.arguments,
                    "expected": step.expected,
                    "result": result.to_dict(),
                    "verification": verification.to_dict(),
                    "retry": retry,
                    "observation": observation,
                }
                if before is not None and result.success and (wrote := [str(place) for place, mark in self._marks(goal).items() if before.get(place) != mark]):
                    event["wrote"] = wrote                    # which of the files a request names a program made or changed: it does not say so itself
                if texts and result.success and (changed := self._changed_by_it(texts)):
                    event["changed"] = changed
                working.record(event)
                self.active_history.append({'tool': step.tool, 'step': index + 1,
                                            'verification': {'passed': verification.passed}})
                persistent_event = (redact_private_payload(event) if contains_private_tools(self.active_plan)
                                    else redact_ephemeral_event(event))
                self.memory.record_action(task_id, index, step.tool, step.arguments, persistent_event["result"], verification.to_dict(), retry, duration_ms)
                self.memory.record_checkpoint(task_id, index, "RUNNING", {"plan": [item.to_dict() for item in plan], "last_event": persistent_event, "resume_policy": "manual_review_required"})
                logger.log("action", **persistent_event, duration_ms=duration_ms)
                self._publish("TASK_PROGRESS", {
                    "detail": (
                        f"verified step {index + 1}: {step.description}"
                        if verification.passed else
                        f"step {index + 1} needs recovery: {verification.reason}"
                    ),
                    "step": index + 1, "tool": step.tool,
                    "verified": verification.passed, "retry": retry,
                }, task_id=task_id)
                if early is None:
                    executed += 1
                if isinstance(result.output, dict) and result.output.get("requires_user_choice"):
                    needs_user_input = True
                    last_error = str(result.output.get("reason") or "The action requires an explicit user choice.")
                    break
                if not verification.passed and needs_owner(result):
                    # Missing setup or an unknown contact: re-planning cannot supply it, the owner can. (Not
                    # needs_user_input: that flag means "unsaved changes: save, discard or cancel?".)
                    owner_must_act = True
                    last_error = str(result.error).partition(":")[2].strip() or str(result.error)
                    break
                missing = None if verification.passed else self._missing_module(step, result, working)
                if missing:
                    owner_must_act = True
                    last_error = missing
                    break
                if verification.passed:
                    passed = True
                    break
                last_error = verification.reason
                # The same call fails the same way again: a missing file, a file asked for as a folder, a file name
                # taken for a website. Go straight to re-planning with the error instead of repeating it.
                from app.agent.parallel import parallel_safe
                from app.failures import RETRYABLE_CLASSES

                retryable = getattr(result, "failure_class", "") in RETRYABLE_CLASSES
                if retry == 0 and says_momentary(result) and (not getattr(result, "handler_started", False)
                                                              or step.tool in IDEMPOTENT_WRITES):
                    # "The file is read-only right now. Try again." / "being used by another process": the same call
                    # once more, after a pause. Only when nothing ran, or the tool writes a whole file atomically, so
                    # a second attempt cannot do anything twice (red-team audit, W02: the task ended at the first).
                    logger.log("momentary_retry", tool=step.tool, error=str(result.error)[:300])
                    time.sleep(self.MOMENTARY_PAUSE)
                    previous_failure = (failures.get(result.failure_id) if failures is not None and result.failure_id
                                        else None)
                    continue
                if not retryable or not parallel_safe(step, registry):
                    break
                previous_failure = failures.get(result.failure_id) if failures is not None and result.failure_id else None
            if not passed:
                if not all_passed or needs_user_input or owner_must_act:
                    all_passed = False
                    break
                if self._stopping():
                    all_passed = False
                    break
                if (step.expected or {}).get("apart") and index + 1 < len(plan):
                    # Two questions in one message (app/two_questions.py): the other one is still answered.
                    failed_apart = last_error
                    index += 1
                    continue
                if (step.expected or {}).get("final"):
                    # The router took the sentence for exactly this tool (app/plain_requests.py): what it says is the
                    # answer, also when it could not. Planned anew, "how much sugar do people eat in Brazil?" went from a
                    # statistic that doesn't exist to the price of sugar, for more than two minutes (live, 2026-12-22).
                    all_passed = False
                    break
                if self._ran_and_failed(step, result, goal):
                    # A test that fails is what the next edit is planned from, not the end of the task: "run it to
                    # confirm it fails" ended every code task there (benchmark, 2026-11-21). Whether the last run
                    # passes is checked when the task ends.
                    self.planner.last_plan_continues = True
                    index += 1
                    continue
                if (getattr(result, "handler_started", False) and not parallel_safe(step, registry)
                        and not (step.tool in _OWN_EDITORS
                                 and _NOTHING_CHANGED.search(str(getattr(result, "error", "") or "")))):
                    # A side effect may have happened before the failure.
                    # Verification or explicit operator review must precede another action. HAYAT's own file editor
                    # failing in its own words "no changes made." had none: it is re-planned (an edit whose old text
                    # did not match ended a rename across files, red-team audit W08, live 2026-11-29).
                    all_passed = False
                    break
                if executed >= self.max_steps:
                    all_passed = False
                    last_error = f'Task stopped at its {self.max_steps}-call execution budget; remaining work was not executed.'
                    break
                if self.hand_over and not self._coding(goal):
                    handed_over = f"{step.tool} was tried first and failed: {last_error}"
                    all_passed = False
                    break
                # The failure just seen, plus what fixed this tool's failure before.
                # Cut like a continuation's: with three reads of one file in it uncut, the brain read 23,800 tokens (44 s)
                # before it could say how to go on (live, 2026-12-09).
                context = AgentContext(goal, working.observations[-1], memories, self._history_for_planning(goal, working),
                                       lessons, self._talk, fixes=self._fixes(step.tool, last_error), intent=intent)
                try:
                    recovery = self.planner.replan(goal, step, last_error, context)
                except Exception as exc:
                    recovery = []
                    last_error = f"Replanning failed: {type(exc).__name__}: {exc}"
                    logger.log("replanning_failed", error=last_error)
                if recovery and last_error_deterministic(result):
                    # A recovery that repeats the very call that just failed for good is no recovery, and neither is
                    # the same tool again without the argument it was refused for.
                    recovery = [item for item in recovery
                                if not (item.tool == step.tool and (item.arguments == step.arguments
                                                                    or still_missing(item, last_error)))]
                    if not recovery:
                        last_error += " (re-planning only repeated the same call, so it was not run again)"
                if recovery:
                    required = len(recovery) + len(plan) - index - 1
                    if required > self.max_steps - executed:
                        all_passed = False
                        last_error = 'Recovery and remaining steps cannot fit the execution budget; no partial recovery was executed.'
                        break
                    plan[index:index + 1] = recovery
                    self.active_plan = [item.to_dict() for item in plan]
                    continue
                all_passed = False
                break
            index += 1

        if failed_apart:
            all_passed, last_error = False, failed_apart
        if prefetched:
            # Started together with steps that ran, but the task stopped before reaching them. They only read,
            # and the registry's event log has each call; the task log says they were not used.
            for pending in prefetched.values():
                pending.cancel()
            logger.log("parallel_results_unused", tools=[step.tool for step in plan if id(step) in prefetched])
        goal_verification = self.verifier.check_goal(criteria, working.history) if criteria else Verification(True, "No separate goal criteria were supplied.", {})
        cancelled = self._stopping()
        if not self._unfinished and not owner_must_act and self._coding(goal) and repair.standing(working.history, goal) is not None:
            self._unfinished = "the last run of the program or its test still fails"
        if not self._unfinished and self._unrun(goal, working):
            self._unfinished = "the program or test it was asked to run was never run"
        if not self._unfinished and self._unsaved(goal, working):
            self._unfinished = "nothing was saved: the steps that ran only read the file or worked the value out"
        if (not self._unfinished and all_passed and index == len(plan) and not cancelled
                # "If there is a TODO in it, remove it", "fix any typos": there may be nothing to change.
                and not re.search(r"(?i)\b(?:if|any|unless|in\s+case|whether|(?:where|as|when)(?:ver)?\s+(?:needed|necessary))\b", goal)
                and (same := self._unchanged(goal, working))):
            said = " ".join(str(getattr(self.planner, "last_direct_response", "") or "").split())
            self._unfinished = f"{', '.join(same)} {'was' if len(same) == 1 else 'were'} not changed" + (f": {said[:400]}" if said else "")
        if self._unfinished:
            all_passed, last_error = False, self._unfinished
        complete = all_passed and index == len(plan) and goal_verification.passed and not cancelled
        summary = "Task cancelled by the user." if cancelled else (last_error if needs_user_input else self._summarize(goal, working.history, complete, goal_verification))
        if not complete and last_error and not cancelled and not needs_user_input:
            summary += f' Stopping reason: {last_error}'
        self.memory.update_task(task_id, "cancelled" if cancelled else ("complete" if complete else "failed"), summary, [step.to_dict() for step in plan])
        private_networking = contains_private_tools([self.active_plan, working.history])
        persistent_history = [(redact_private_payload(event) if private_networking else redact_ephemeral_event(event))
                              for event in working.history]
        self.memory.store_memory("episodic", summary, 0.8 if complete else 0.9, "task", task_id, {"goal": goal, "complete": complete, "history": persistent_history}, session_id=getattr(session, "session_id", None))
        reflection = self.reflector.reflect(task_id, PRIVATE_TEXT if private_networking else goal, persistent_history, complete)
        self._bind_episode(task_id)
        if not cancelled and not needs_user_input and memories:
            # The memories the plan was made from learn from how it went (app/memory/plasticity.py).
            from app.memory.plasticity import reinforce_quietly

            reinforce_quietly(self.memory, [item["id"] for item in memories], complete,
                              reason=("task succeeded: " if complete else "task failed: ") + goal[:80])
        if self.experience is not None and not cancelled:
            try:
                kind = getattr(getattr(intent, "intent", None), "value", "") or ""
                self.experience.record(PRIVATE_TEXT if private_networking else goal, persistent_history, complete, task_id=task_id, kind=str(kind))
            except Exception:
                log_swallowed(_log, "recording a task experience", level=logging.WARNING)
        knowledge = getattr(self.planner, "knowledge", None)
        for claim_id in getattr(self.planner, "last_knowledge_ids", []):
            try:
                knowledge.record_use(claim_id, complete, "claim")
            except Exception:
                log_swallowed(_log, "recording knowledge use for a finished task", level=logging.WARNING)
        logger.log("task_finished", complete=complete, summary=summary, reflection=reflection)
        return TaskOutcome(task_id, goal, complete, summary, [step.to_dict() for step in plan], working.history,
                           reflection, criteria, goal_verification.to_dict(), needs_user_input, cancelled=cancelled,
                           reason="" if complete or cancelled else last_error or goal_verification.reason, handed_over="" if cancelled else handed_over)

    def cancel_current(self) -> bool:
        running = self._run_lock.locked()
        if running:
            self._cancel_event.set()
        return running

    def _stopping(self) -> bool:
        """Cancelled through cancel_current(), or the turn this task runs in was stopped or taken back."""
        return self._cancel_event.is_set() or any(event.is_set() for event in self._outer_cancel)

    def _await_read(self, pending, frame):
        try:
            while not self._stopping():
                if frame is not None:
                    self.executive.checkpoint(frame, 'execute')
                try:
                    return pending.result(timeout=.05)
                except FutureTimeout:
                    continue
            return None
        finally:
            # A running I/O call keeps its own transport timeout. Never start
            # a second copy or use its result after the task has stopped.
            pending.cancel()

    def _publish(self, event_type: str, payload: dict[str, Any], *, task_id: str | None = None) -> None:
        events = getattr(self.executor.registry, "events", None)
        if events is None:
            return
        try:
            from app.execution import current_context

            context = current_context()
            if contains_private_tools(self.active_plan):
                payload = redact_private_payload(payload)
            events.publish(
                event_type, "agent", payload, session_id=context.session_id,
                turn_id=context.turn_id, task_id=task_id or context.task_id,
            )
        except Exception:
            log_swallowed(_log, "publishing an agent event")

    @property
    def is_running(self) -> bool:
        return self._run_lock.locked()

    def observe_environment(self) -> dict[str, Any]:
        """Where file work happens, as the file tools resolve it.

        That is the permissions' project root, which the owner's settings or an evaluation can move away from the
        folder HAYAT runs in. Reporting the folder it runs in, the planner wrote D:\\AI\\sales.csv outside the allowed
        root and recovered only after retries that left files at doubled paths (live stress test, 2026-11-15)."""
        from pathlib import Path

        from app.config import PROJECT_ROOT

        permissions = getattr(getattr(getattr(self, "executor", None), "registry", None), "permissions", None)
        root = Path(getattr(permissions, "project_root", None) or PROJECT_ROOT)
        return {"project_root": str(root), "project_exists": root.is_dir(), "timestamp": time.time()}

    def _observe_with_situation(self) -> dict[str, Any]:
        observation = self.observe_environment()
        if callable(self.situation_brief):
            try:
                brief = self.situation_brief()
                if brief:                                      # the goal is told by itself; the latest request on record may be another conversation's
                    observation["situation"] = {key: value for key, value in brief.items() if key != "latest_request"}
            except Exception:
                log_swallowed(_log, "reading the situation brief for planning")
        return observation

    def _lessons(self, goal: str) -> list[dict[str, Any]]:
        if self.experience is None:
            return []
        try:
            return self.experience.lessons(goal)
        except Exception:
            log_swallowed(_log, "reading lessons from past experience", level=logging.WARNING)
            return []

    def _fixes(self, tool: str, error: str) -> list[dict[str, Any]]:
        if self.experience is None or not error:
            return []
        try:
            return self.experience.fixes_for(tool, error)
        except Exception:
            log_swallowed(_log, "reading recorded fixes for a failed step", level=logging.WARNING)
            return []

    def _start_together(self, plan: list[Any], index: int, executed: int, working: Any,
                        prefetched: dict[int, Any], task_id: str, logger: Any) -> int:
        """Start the run of independent read-only steps beginning here at once; returns how many were started."""
        registry = getattr(self.executor, "registry", None)
        if registry is None:
            return 0
        from app.agent.parallel import MAX_WORKERS, independent_run, run_together

        run = independent_run(plan, index, registry, limit=min(MAX_WORKERS, self.max_steps - executed),
                              already={id(step) for step in plan if id(step) in prefetched})
        if not run:
            return 0
        steps = [plan[position] for position in run]
        self._publish("TASK_PROGRESS", {
            "detail": f"running {len(steps)} independent steps at the same time: " + ", ".join(step.tool for step in steps),
            "step": index + 1, "parallel": len(steps),
        }, task_id=task_id)
        for step, pending in zip(steps, run_together(self.executor, steps, working.history), strict=True):
            prefetched[id(step)] = pending
        logger.log("parallel_steps", steps=[position + 1 for position in run], tools=[step.tool for step in steps])
        return len(steps)

    def _bind_episode(self, task_id: str) -> None:
        """Link the task's reflection to its episode and the episode to the previous task in the session."""
        if not hasattr(self.memory, "connect"):
            return
        try:
            from app.memory.plasticity import bind_episode

            bind_episode(self.memory, task_id)
        except Exception:
            log_swallowed(_log, "linking a finished task to its reflection", level=logging.WARNING)

    def _planning_memories(self, goal: str) -> list[dict[str, Any]]:
        recalled = self.memory.retrieve(goal, limit=20)
        recalled = [item for item in recalled if not (item["memory_type"] == "episodic" and item.get("metadata", {}).get("complete") is False)]
        if not recalled:
            return []
        threshold = max(0.35, recalled[0]["relevance"] - 0.20)
        chosen = [
            {"id": item["id"], "memory_type": item["memory_type"], "content": item["content"][:1200], "relevance": item["relevance"]}
            for item in recalled if item["relevance"] >= threshold
        ][:3]
        # A recalled past task brings its recorded lesson along (the reflection bound to it by
        # app/memory/plasticity.bind_episode), so the plan is made knowing what failed there before.
        if hasattr(self.memory, "connect"):
            try:
                from app.memory.plasticity import lesson_for

                for item in chosen:
                    if item["memory_type"] == "episodic":
                        lesson = lesson_for(self.memory, item["id"])
                        if lesson:
                            item["lesson"] = lesson
            except Exception:
                log_swallowed(_log, "reading the lesson linked to a recalled task", level=logging.WARNING)
        return chosen

    @staticmethod
    def _summarize(goal: str, history: list[dict[str, Any]], complete: bool, goal_verification: Any | None = None) -> str:
        passed = sum(1 for item in history if item["verification"]["passed"])
        status = "succeeded" if complete else "failed"
        final_output = history[-1]["result"].get("output") if history else None
        if isinstance(final_output, dict) and isinstance(final_output.get("content"), str):
            content = final_output["content"]
            final_output = {**final_output, "content": content[:500] + ("..." if len(content) > 500 else "")}
        goal_reason = getattr(goal_verification, "reason", "")
        # Plain lines, not a pasted dictionary: "Final evidence: {'application':
        # 'notepad', 'pid': 48848, 'running': True}" reached the owner as a reply.
        from app.plain_output import describe

        steps = f"{passed} verified step{'s' if passed != 1 else ''}"
        lines = [f"Task {status}. {steps[0].upper() + steps[1:]}.", f"Goal: {goal.rstrip('.')}."]
        if goal_reason:
            import re

            counted = re.fullmatch(r"\s*(\d+)\s*/\s*(\d+)\s+user-goal criteria satisfied\.?\s*", goal_reason)
            if counted and counted[2] == "1":
                goal_reason = "what was asked for was " + ("confirmed" if counted[1] == "1" else "not confirmed")
            elif counted:
                goal_reason = f"{counted[1]} of the {counted[2]} things asked for {'was' if counted[1] == '1' else 'were'} confirmed"
            lines.append(f"Check: {goal_reason.rstrip('.')}.")
        if final_output not in (None, "", {}, []):
            lines.append("Last result:\n" + describe(final_output))
        return "\n".join(lines)


def datetime_task_id() -> str:
    return f"task-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:8]}"


def redact_ephemeral_event(event: dict[str, Any]) -> dict[str, Any]:
    """Strip ephemeral payloads and any credential material before persistence.

    Applies to task history, action records, and checkpoints. Ephemeral outputs
    (clipboard, audio) are reduced to their metadata; everything else is passed
    through value-level redaction so a secret in stdout or in a tool argument
    cannot reach the database.
    """
    persistent = copy.deepcopy(event)
    if contains_private_tools(persistent):
        return redact_private_payload(persistent)
    output = persistent.get("result", {}).get("output")
    if isinstance(output, dict) and output.get("_ephemeral"):
        persistent["result"]["output"] = {
            "_ephemeral": True, "redacted": True, "type": output.get("type"),
            "characters": output.get("characters"), "sha256": output.get("sha256"),
            "sensitive_possible": output.get("sensitive_possible"), "memory_policy": "not_persisted",
        }
    return redact_sensitive(persistent)
