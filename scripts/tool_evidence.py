"""Which registered tools the test suite really ran, and how each call ended (2026-12-12).

A pytest plugin: `python -m pytest -p scripts.tool_evidence ...` writes `.test-runs/tool-evidence.json` (or the path in
HAYAT_TOOL_EVIDENCE) when the session ends. scripts/tool_status_report.py turns it into the evidence levels.

Every call through ToolRegistry.execute is counted per tool: whether the handler started (not refused by validation,
permissions or budget), whether it succeeded, the failure class, which handler function ran, and whether the call
came through the whole assistant (app/assistant.py, the agent core or the planner were on the stack) or straight from
a test. The wrapper calls the original method and returns its result unchanged; it records names, counts and test
files, never arguments or outputs. Tests that call a tool's functions without the registry are not seen.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_log = logging.getLogger(__name__)
_lock = threading.Lock()
_tools: dict[str, dict[str, Any]] = {}

#: Files whose presence on the stack means the call came through HAYAT's own pipeline, not a test calling the registry.
PIPELINE = ("/app/assistant.py", "/app/agent/core.py", "/app/agent/planner.py")


def through_pipeline(frame: Any) -> bool:
    while frame is not None:
        if frame.f_code.co_filename.replace("\\", "/").endswith(PIPELINE):
            return True
        frame = frame.f_back
    return False


def handler_name(handler: Any) -> str:
    """Which function a tool name ran: module and qualified name (as app/evaluation/certification.py names it).

    A test can register a stand-in under a real tool's name, and the certification sweep swaps every handler for one
    that only records its name. A success counts for the real tool only when this matches the handler the runtime
    registers (scripts/tool_status_report.py)."""
    target = getattr(handler, "func", None) or getattr(handler, "__func__", None) or handler
    return f"{getattr(target, '__module__', '?')}.{getattr(target, '__qualname__', type(target).__name__)}"


def record(name: str, result: Any, pipeline: bool, test: str, handler: str = "") -> None:
    """Count one call. Totals per tool, and per handler function for every call whose handler started: a recording
    stub's successes must not hide a real handler that failed every time it ran."""
    started = bool(getattr(result, "handler_started", False))
    succeeded = bool(getattr(result, "success", False))  # only a started handler can succeed (ToolRegistry.execute)
    kind = "" if succeeded else str(getattr(result, "failure_class", "") or "unclassified")
    test_file = test.split("::", 1)[0]
    with _lock:
        entry = _tools.setdefault(name, {"calls": 0, "handler_started": 0, "succeeded": 0, "failed_after_start": 0,
                                         "succeeded_through_pipeline": 0, "failure_classes": {}, "test_files": set(),
                                         "by_handler": {}})
        entry["calls"] += 1
        entry["handler_started"] += started
        entry["succeeded"] += succeeded
        entry["failed_after_start"] += started and not succeeded
        entry["succeeded_through_pipeline"] += succeeded and pipeline
        if kind:
            entry["failure_classes"][kind] = entry["failure_classes"].get(kind, 0) + 1
        if test_file:
            entry["test_files"].add(test_file)
        if started or succeeded:
            by = entry["by_handler"].setdefault(handler or "?", {"started": 0, "succeeded": 0,
                                                                 "succeeded_through_pipeline": 0,
                                                                 "failure_classes": {}, "succeeded_in": set()})
            by["started"] += 1
            by["succeeded"] += succeeded
            by["succeeded_through_pipeline"] += succeeded and pipeline
            if kind:
                by["failure_classes"][kind] = by["failure_classes"].get(kind, 0) + 1
            if succeeded and test_file:
                by["succeeded_in"].add(test_file)


def snapshot() -> dict[str, Any]:
    with _lock:
        return {name: {**entry, "test_files": sorted(entry["test_files"]),
                       "by_handler": {handler: {**by, "succeeded_in": sorted(by["succeeded_in"])}
                                      for handler, by in sorted(entry["by_handler"].items())}}
                for name, entry in sorted(_tools.items())}


def install() -> None:
    from app.tools.registry import ToolRegistry

    original = ToolRegistry.execute
    if getattr(original, "_tool_evidence", False):
        return

    def execute(self, name, arguments=None, context=None):
        spec = getattr(self, "_tools", {}).get(name)
        handler = handler_name(spec.handler) if spec is not None else ""  # before the call: what this call runs
        result = original(self, name, arguments, context)
        try:
            record(str(name), result, through_pipeline(sys._getframe(1)),
                   os.environ.get("PYTEST_CURRENT_TEST", "").split(" ", 1)[0], handler)
        except Exception:
            from app.logging import log_swallowed

            log_swallowed(_log, "counting a tool call for the evidence report")
        return result

    execute._tool_evidence = True  # type: ignore[attr-defined]
    execute.__wrapped__ = original  # type: ignore[attr-defined]
    ToolRegistry.execute = execute  # type: ignore[method-assign]


def output_path(root: Path) -> Path:
    return Path(os.environ.get("HAYAT_TOOL_EVIDENCE") or root / ".test-runs" / "tool-evidence.json")


def pytest_configure(config: Any) -> None:
    install()


def pytest_sessionfinish(session: Any, exitstatus: int) -> None:
    path = output_path(Path(str(session.config.rootpath)))
    path.parent.mkdir(parents=True, exist_ok=True)
    value = {"generated": datetime.now(UTC).isoformat(timespec="seconds"), "exit_status": int(exitstatus),
             "tests_collected": int(getattr(session, "testscollected", 0)),
             "tests_failed": int(getattr(session, "testsfailed", 0)),
             "basis": "Calls through ToolRegistry.execute during this pytest session. Tests use fakes for network, "
                      "devices and the model, so a success here is offline evidence, not a live check.",
             "tools": snapshot()}
    path.write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8")
