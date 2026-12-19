"""The tool evidence report counts what was observed and nothing else (scripts/tool_evidence.py, tool_status_report.py)."""
from __future__ import annotations

import sys

from app.safety.permissions import PermissionManager
from app.tools.registry import ToolRegistry
from scripts import tool_evidence
from scripts.tool_status_report import levels, render

SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}


def boom():
    raise RuntimeError("a fault inside the tool")


def _registry(tmp_path):
    registry = ToolRegistry(PermissionManager({"default": "ALLOW"}, tmp_path), approval_callback=lambda *args: True)
    registry.register("works", "A test tool that answers", SCHEMA, "low", "system_read", lambda: {"ok": True})
    registry.register("breaks", "A test tool that always fails", SCHEMA, "low", "system_read", boom)
    return registry


def _recording(monkeypatch):
    # Unwrapped first: when this session itself runs with -p scripts.tool_evidence, execute is already wrapped.
    # Both are restored after the test, and the session's own counts are kept apart from this test's.
    monkeypatch.setattr(ToolRegistry, "execute", getattr(ToolRegistry.execute, "__wrapped__", ToolRegistry.execute))
    monkeypatch.setattr(tool_evidence, "_tools", {})


def test_the_recorder_counts_real_runs_and_changes_no_result(tmp_path, monkeypatch):
    _recording(monkeypatch)
    registry = _registry(tmp_path)
    plain = registry.execute("works")
    tool_evidence.install()
    tool_evidence.install()  # once only
    assert getattr(ToolRegistry.execute, "_tool_evidence", False)
    wrapped = registry.execute("works")
    assert (wrapped.success, wrapped.output) == (plain.success, plain.output) == (True, {"ok": True})
    assert not registry.execute("breaks").success
    assert not registry.execute("works", {"unexpected": 1}).success  # refused before the handler: not a run
    seen = tool_evidence.snapshot()
    assert seen["works"]["calls"] == 2 and seen["works"]["handler_started"] == 1 and seen["works"]["succeeded"] == 1
    assert seen["breaks"]["failed_after_start"] == 1 and not seen["breaks"]["succeeded"]
    assert seen["works"]["test_files"] == ["tests/test_tool_evidence.py"]
    assert seen["works"]["succeeded_through_pipeline"] == 0  # called straight from a test
    works = tool_evidence.handler_name(registry.get("works").handler)
    assert seen["works"]["by_handler"] == {works: {
        "started": 1, "succeeded": 1, "succeeded_through_pipeline": 0, "failure_classes": {},
        "succeeded_in": ["tests/test_tool_evidence.py"]}}  # the refused call started nothing
    breaks = seen["breaks"]["by_handler"][tool_evidence.handler_name(boom)]
    assert (breaks["started"], breaks["succeeded"], sum(breaks["failure_classes"].values())) == (1, 0, 1)


def test_a_stubs_success_neither_counts_nor_hides_the_real_handlers_failures(tmp_path, monkeypatch):
    """The certification sweep swaps every handler for a recording stub; before 2026-12-12 its successes made all 678
    tools look offline tested, and hid the real handlers that failed every time they ran."""
    _recording(monkeypatch)
    registry = _registry(tmp_path)
    tool_evidence.install()
    assert not registry.execute("breaks").success  # the real handler
    spec = registry.get("breaks")
    real, spec.handler = spec.handler, (lambda name: (lambda **_kwargs: {"certification": "recorded"}))("breaks")
    try:
        assert registry.execute("breaks").success  # the stub
    finally:
        spec.handler = real
    audit = {"registered": [{"name": "breaks", "permission": "system_read", "risk": "low",
                             "handler": tool_evidence.handler_name(real)}], "issues": []}
    evidence = {"tools": tool_evidence.snapshot()}
    table = levels(audit, evidence)["breaks"]
    assert (table["level"], table["succeeded"], table["stand_in_successes"], table["never_succeeded"]) == (2, 0, 1, True)
    assert "- `breaks`: " in render(audit, evidence).split("## Started but never succeeded in a test", 1)[1]


def test_a_call_through_the_assistant_is_told_apart():
    namespace = {"sys": sys}
    exec(compile("def handle():\n    return sys._getframe()\n", "D:/HAYAT/app/assistant.py", "exec"), namespace)
    assert tool_evidence.through_pipeline(namespace["handle"]())
    assert not tool_evidence.through_pipeline(sys._getframe())


def _ran(handler, succeeded=1, pipeline=0, failed=None, files=("tests/test_x.py",)):
    failed = dict(failed or {})
    return {handler: {"started": succeeded + sum(failed.values()), "succeeded": succeeded,
                      "succeeded_through_pipeline": pipeline, "failure_classes": failed,
                      "succeeded_in": list(files) if succeeded else []}}


def test_levels_need_an_observation_each_by_the_tools_own_handler():
    names = ("declared", "offline", "integrated", "broken_schema", "fails", "stub_only")
    audit = {"registered": [{"name": name, "permission": "system_read", "risk": "low", "handler": f"app.x.{name}"}
                            for name in names],
             "issues": [{"tool": "broken_schema", "severity": "error", "code": "missing_required_argument"}]}
    stub = "app.evaluation.certification.recorders.<locals>.<lambda>.<locals>.<lambda>"
    certification = ("tests/test_certification.py",)
    evidence = {"generated": "2026-12-12T10:00:00+00:00", "tests_collected": 10, "tests_failed": 0, "exit_status": 0,
                "basis": "test basis.", "tools": {
                    "offline": {"calls": 3, "by_handler": {**_ran("app.x.offline", 2), **_ran(stub, files=certification)}},
                    "integrated": {"calls": 1, "by_handler": _ran("app.x.integrated", pipeline=1)},
                    "broken_schema": {"calls": 1, "by_handler": _ran("app.x.broken_schema", pipeline=1)},
                    "fails": {"calls": 3, "by_handler": {**_ran("app.x.fails", 0, failed={"error": 2}),
                                                         **_ran(stub, files=certification)}},
                    "stub_only": {"calls": 1, "by_handler": _ran(stub, files=certification)}}}
    table = levels(audit, evidence)
    assert {name: item["level"] for name, item in table.items()} == {
        "declared": 2, "offline": 3, "integrated": 4, "broken_schema": 1, "fails": 2, "stub_only": 2}
    assert table["stub_only"]["stand_in_successes"] == 1 and table["offline"]["succeeded"] == 2
    assert table["fails"]["never_succeeded"] and table["fails"]["failure_classes"] == {"error": 2}
    assert not table["declared"]["never_succeeded"] and not table["stub_only"]["never_succeeded"]
    text = render(audit, evidence)
    assert "| 3 offline tested | 2 |" in text and "| 4 integration tested | 1 |" in text
    assert "| 2 schema validated | 5 |" in text and "| 1 registered | 6 |" in text
    assert "2 tools succeeded only as such stubs or stand-ins" in text  # fails and stub_only
    never = text.split("## Started but never succeeded in a test", 1)[1].split("## Schema", 1)[0]
    assert "- `fails`: error x2" in never and "stub_only" not in never
    assert "- `broken_schema`" in text.split("## Schema or signature errors", 1)[1]
    sources = text.split("## Where the evidence comes from", 1)[1].split("## By capability area", 1)[0]
    assert "- `tests/test_x.py`: 3 tools" in sources  # offline, integrated and broken_schema ran their own handlers
    assert "test_certification" not in sources  # the stub's test file earns nothing
    assert "live tested, independently verified" in text  # said to be unobserved, never filled in


def test_without_handler_names_no_tool_is_counted_as_tested():
    audit = {"registered": [{"name": "old_format", "permission": "system_read", "risk": "low"}], "issues": []}
    evidence = {"tools": {"old_format": {"calls": 1, "by_handler": _ran("app.x.old_format")}}}
    assert levels(audit, evidence)["old_format"]["level"] == 2
