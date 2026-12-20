"""Every tool that only reads local state, run for real in the test sandbox with its smallest valid input (2026-12-19).

The tool evidence report (docs/generated/tool-status.md) counted 210 of 693 tools as offline tested: only those had
a test in which their own handler ran and succeeded. The certificate runs network tools' handlers with the network
cut, but local reads only through recorders. Here each local-read tool's real handler runs once through
ToolRegistry.execute, as the owner's explicit request, inside the sandbox the suite keeps owner data out of. A tool
may refuse the smallest input (an empty required list, an unknown identifier); none may crash, and none may hang.

Left out, by name: tools that touch the camera, location, screen, microphone, clipboard or windows, scan the network
or devices, start, open, play or record something, reach Tor, or ask Windows Hello or any sign-in (verify_owner_present
asks Windows Hello and waited 18 s in the first run). Those are covered by their own tests.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

LOCAL_READ = frozenset({"system_read", "filesystem_read", "dependency_inspect", "application_discover"})
SKIP = re.compile(r"camera|location|csi|sensing|screen|wifi|network|router|device|microphone|voice|face|clipboard|window|"
                  r"desktop|process|open|play|launch|start|record|snapshot|watch|^ui_|computer|mask|tor_|onion|_map$|"
                  r"share_video|speak|listen|avatar|wake|radar|anpr|plate_read|serial|printer|bluetooth|usb|"
                  r"verify_owner|hello|biometric|fingerprint|auth|login|password|credential|secret|vault")
# get_agent_state, metacognition_status and sensory_fusion_status were left out for the v1.5.0 build (458cec0): in its
# full run they waited past 20 s here. Not a lock: their active-window read sent this process's window a message
# whenever a test's window was in front, and only the main thread, waiting in join() below, could answer it. Fixed in
# app/windows/top_windows.window_title (tests/test_window_title_reads.py); they run here again.
PER_TOOL_SECONDS = 20.0


def _run(registry, name, arguments):
    from app import concurrency
    from app.execution import execution_scope
    from app.safety.authority import Principal

    box = {}

    def work():
        started = time.perf_counter()
        with registry.budget_scope():
            box["result"] = registry.execute(name, arguments)
        box["seconds"] = time.perf_counter() - started

    with execution_scope(principal=Principal.LOCAL_OWNER.value, explicitly_requested=True):
        worker = concurrency.thread(target=work, name=f"local-tool-{name}", daemon=True, context=concurrency.CALLER)
        worker.start()
    worker.join(PER_TOOL_SECONDS)
    return (None, PER_TOOL_SECONDS) if worker.is_alive() else (box.get("result"), box.get("seconds", 0.0))


#: The checkout's own data folder. In the main installation it is the owner's: the first run there (2026-12-19, in
#: check_main) left SQLite journal files beside the owner's agent.db and tool_understanding.db (nothing was written:
#: the journals stayed empty and both databases kept their sizes and times). The suite's sandbox moves every
#: connection under data/ elsewhere, and a worktree or a public build has no such databases, so nothing reaches
#: there; this test therefore runs only where the data folder holds no real memory database, and it fails if any
#: file in the data folder appears or changes while it runs.
REAL_DATA = Path(__file__).resolve().parents[1] / "data"


def _data_files() -> dict[str, tuple[int, int]]:
    found = {}
    for path in REAL_DATA.rglob("*") if REAL_DATA.is_dir() else ():
        relative = path.relative_to(REAL_DATA)
        if relative.parts[:1] == ("work",) or not path.is_file():  # data/work is scratch the sandbox leaves in place
            continue
        try:
            state = path.stat()
        except OSError:
            continue
        found[relative.as_posix()] = (state.st_size, state.st_mtime_ns)
    return found


def test_every_local_read_tool_runs_with_its_smallest_input_without_crashing():
    import pytest

    from app.evaluation.certification import _CRASHES, minimal
    from app.runtime import build_runtime

    if (REAL_DATA / "memory" / "agent.db").exists():
        pytest.skip("This checkout's data folder holds a real memory database (the main installation): these handlers run "
                    "only in a worktree or a build, where nothing of the owner's can be reached.")
    before = _data_files()
    runtime = build_runtime(use_model=False, start_background_services=False)
    try:
        registry = runtime.registry
        names = sorted(name for name in registry.names()
                       if registry.get(name).permission in LOCAL_READ and not SKIP.search(name))
        outcome, crashed, hung = {}, [], []
        for name in names:
            result, seconds = _run(registry, name, minimal(registry.get(name).input_schema))
            if result is None:
                hung.append(name)
                continue
            error = str(result.error or "")
            outcome[name] = {"success": bool(result.success), "seconds": round(seconds, 2), "error": error[:200]}
            if not result.success and _CRASHES.match(error):
                crashed.append(f"{name}: {error[:200]}")
        if report := os.environ.get("HAYAT_LOCAL_TOOLS_REPORT"):
            Path(report).write_text(json.dumps({"names": names, "outcome": outcome, "hung": hung, "crashed": crashed},
                                               indent=1), encoding="utf-8")
        assert not crashed, crashed
        assert not hung, hung
        assert len(names) >= 150, len(names)
    finally:
        runtime.close()
    after = _data_files()
    touched = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    assert not touched, f"files in the checkout's data folder appeared or changed: {touched[:10]}"
