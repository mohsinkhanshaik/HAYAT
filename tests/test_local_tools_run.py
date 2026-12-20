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

#: Local reads the name filter above leaves out by accident: "tor_" (meant for the Tor tools) is inside
#: connector_list and code_monitor_status, "auth" inside tax_authorities, "_map$" (meant for tools that open a map)
#: ends model_delegation_map. Each reads only HAYAT's own state or bundled data (2026-12-20).
INCLUDE = frozenset({"code_monitor_status", "connector_list", "connector_marketplace_search", "model_delegation_map",
                     "tax_authorities"})


def samples(folder: Path) -> dict:
    """Realistic inputs for tools that rightly refuse the generated smallest one (an empty number, a file named
    "audit"): with them each tool's own code runs to a result, so the evidence counts what the tool does, not that
    it refuses nonsense. Files are made in `folder` (under data/work, the scratch the sandbox leaves in place)."""
    import csv

    folder.mkdir(parents=True, exist_ok=True)
    text = folder / "notes.txt"
    text.write_text("HAYAT reads this note. It counts the words, finds the common ones and says how long the text is.\n"
                    "A second line gives the reader a little more to work with.\n", encoding="utf-8")
    table = folder / "trial.csv"
    with table.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["treated", "age", "outcome"])
        for index in range(60):
            treated = index % 2
            writer.writerow([treated, 20 + index % 30, round(3 + 2 * treated + 0.05 * (index % 30) + (index % 7) * .1, 3)])
    from PIL import Image

    first, second = folder / "first.png", folder / "second.png"
    Image.new("RGB", (64, 48), (200, 40, 40)).save(first)
    Image.new("RGB", (64, 48), (40, 40, 200)).save(second)
    from openpyxl import Workbook

    book = Workbook()
    book.active.append(["item", "price"])
    book.active.append(["tea", 3.5])
    workbook = folder / "prices.xlsx"
    book.save(workbook)
    found = {
        "calculate": {"expression": "2 + 3 * 4"},
        "text_analyze": {"path": str(text)},
        "get_file_info": {"path": str(text)},
        "read_file": {"path": str(text)},
        "read_editable_file": {"path": str(text)},
        "import_knowledge": {"path": str(text), "topic": "sample note"},
        "local_image_inspect": {"path": str(first)},
        "image_preview": {"path": str(first)},
        "local_image_compare": {"path": str(first), "other": str(second)},
        "read_spreadsheet_for_edit": {"path": str(workbook)},
        "causal_analyze": {"action": "estimate", "source": str(table), "treatment": "treated", "outcome": "outcome",
                           "confounders": ["age"]},
        "rate_calculator": {"monthly_income_goal": 5000, "billable_hours_per_week": 25},
        "pricing_engine": {"data": {"hours": 10, "hourly_cost": 40, "margin_percent": 30, "fee_percent": 5,
                                    "direct_costs": 50}},
        "content_roi": {"data": {"attributable_revenue": 1200, "production_cost": 300, "distribution_cost": 100}},
        "automation_roi_calculator": {"data": {"hours_before": 5, "hours_after": 1, "runs_per_month": 20,
                                               "hourly_cost": 30, "implementation_cost": 1500,
                                               "monthly_running_cost": 50}},
        "price_comparison_engine": {"data": {"sale_price": 40, "acquisition_cost": 15, "fee_percent": 12,
                                             "return_percent": 5, "shipping_cost": 4, "quantity": 10}},
        "inventory_profitability": {"data": {"sale_price": 40, "acquisition_cost": 15, "fee_percent": 12,
                                             "return_percent": 5, "shipping_cost": 4, "quantity": 10}},
        "subscription_metrics": {"data": {"subscriptions": [{"monthly_price": 20, "customers": 50},
                                                            {"monthly_price": 50, "customers": 10}],
                                          "starting_customers": 60, "lost_customers": 3, "acquisition_spend": 600,
                                          "new_customers": 8, "gross_margin_percent": 80}},
        "saas_pricing_optimizer": {"data": {"tiers": [{"monthly_price": 20, "customers": 50},
                                                      {"monthly_price": 50, "customers": 10}],
                                            "starting_customers": 60, "lost_customers": 3, "acquisition_spend": 600,
                                            "new_customers": 8, "gross_margin_percent": 80}},
    }
    found.update({
        "offer_unit_economics": {"data": {"price": 50, "direct_costs": 5, "delivery_hours": 1, "hourly_cost": 20}},
        "revenue_goal_planner": {"data": {"monthly_target": 1000, "monthly_fixed_costs": 80,
                                          "contribution_per_sale": 100, "hours_per_sale": 2,
                                          "monthly_available_hours": 80}},
        "recurring_revenue_planner": {"data": {"monthly_target": 1000, "monthly_fixed_costs": 80,
                                               "contribution_per_customer": 100, "hours_per_customer": 2,
                                               "monthly_available_hours": 80, "active_customers": 4,
                                               "monthly_churn_percent": 5}},
        "sales_funnel_diagnostics": {"data": {"leads": 100, "replies": 20, "qualified": 10, "proposals": 8, "wins": 2}},
        "demand_validation_plan": {"data": {"offer": "A weekly bookkeeping check for small cafés",
                                            "buyer": "café owners"}},
        "feature_priority": {"data": {"features": [
            {"name": "Dark mode", "reach": 500, "impact": 2, "confidence": 80, "effort": 3},
            {"name": "Export to CSV", "reach": 200, "impact": 3, "confidence": 60, "effort": 5}]}},
        "invention_derive_law": {"units": {"L": "m", "g": "m/s^2"}, "output": "s"},
        "invention_unit_audit": {"formula": "sqrt(L/g)", "inputs": {"L": "m", "g": "m/s^2"}, "output": "s"},
        "invention_convert_units": {"value": 1.5, "source": "km", "target": "m"},
        "model_discover": {"action": "discover", "source": str(table), "target": "outcome"},
    })
    try:
        from docx import Document
    except ImportError:
        Document = None
    if Document is not None:
        document = Document()
        document.add_paragraph("A short letter HAYAT may edit.")
        letter = folder / "letter.docx"
        document.save(letter)
        found["read_document_for_edit"] = {"path": str(letter)}
    from app.video_workflow import executable, run_process

    if executable("ffmpeg"):
        video = folder / "clip.mp4"
        run_process([executable("ffmpeg"), "-v", "error", "-n", "-f", "lavfi", "-i",
                     "testsrc2=size=160x90:rate=10:duration=4", "-c:v", "libx264", "-threads", "1", "-pix_fmt", "yuv420p",
                     str(video)])
        found["video_preview"] = {"path": str(video)}
        # Not video_analyze: it keeps sampled frames in data/cache/video, which the suite's guard rightly refuses.
    return found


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
    import shutil

    before = _data_files()
    scratch = REAL_DATA / "work" / f"tool-samples-{os.getpid()}"
    runtime = build_runtime(use_model=False, start_background_services=False)
    try:
        registry = runtime.registry
        names = sorted(name for name in registry.names()
                       if registry.get(name).permission in LOCAL_READ and (not SKIP.search(name) or name in INCLUDE))
        given = {name: value for name, value in samples(scratch).items() if name in names}
        outcome, crashed, hung, refused = {}, [], [], []
        for name in names:
            result, seconds = _run(registry, name, given.get(name) or minimal(registry.get(name).input_schema))
            if result is None:
                hung.append(name)
                continue
            error = str(result.error or "")
            outcome[name] = {"success": bool(result.success), "seconds": round(seconds, 2), "error": error[:200],
                             "sample": name in given}
            if not result.success and _CRASHES.match(error):
                crashed.append(f"{name}: {error[:200]}")
            if name in given and not result.success:
                refused.append(f"{name}: {error[:200]}")
        if report := os.environ.get("HAYAT_LOCAL_TOOLS_REPORT"):
            Path(report).write_text(json.dumps({"names": names, "outcome": outcome, "hung": hung, "crashed": crashed,
                                                "refused_samples": refused}, indent=1), encoding="utf-8")
        assert not crashed, crashed
        assert not hung, hung
        assert not refused, refused  # a realistic input must give a result
        assert INCLUDE <= set(names), sorted(INCLUDE - set(names))
        assert len(names) >= 150, len(names)
    finally:
        runtime.close()
        shutil.rmtree(scratch, ignore_errors=True)
    after = _data_files()
    touched = sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))
    assert not touched, f"files in the checkout's data folder appeared or changed: {touched[:10]}"
