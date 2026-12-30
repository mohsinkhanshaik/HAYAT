r"""The field exam (app/evaluation/exam/) asked through HAYAT's whole assistant, on the real brain. Run on request only.

    $env:HAYAT_LIVE = "1"; $env:HAYAT_EXAM_LABEL = "branch"
    .\.venv\Scripts\python.exe -X utf8 -m pytest -s --timeout=0 --basetemp=.test-runs/bt-exam tests/test_live_exam.py
    $env:HAYAT_EXAM_SPLIT = "dev"                 # dev | validation | holdout (holdout needs HAYAT_EXAM_SEED, sealed)
    $env:HAYAT_EXAM_PER = "1"                     # units per family (one unit is 64 tasks)
    $env:HAYAT_EXAM_AREAS = "conversation,coding" # optional subset
    $env:HAYAT_EXAM_FAMILIES = "correction"       # optional subset
    $env:HAYAT_EXAM_ONLY = "correction-d00"       # optional task ids
    $env:HAYAT_EXAM_FRESH = "1"                   # start the label's results over
    $env:HAYAT_EXAM_OUT = "D:\AI\.test-runs\exam" # where runs are kept (default: <project>\.test-runs\exam)
    $env:HAYAT_EXAM_LEDGER = "...\ledger.json"    # the sealed-holdout ledger (default: data\benchmarks\exam)
    $env:HAYAT_EXAM_MODE = "deep"                 # the reasoning mode (default: the owner's setting for a new profile)
    $env:HAYAT_EXAM_SECOND_LOOK = "always"        # always | asked | never: how often it looks at its own answers again

What each task cost the brain (calls, tokens read and written) and every reviewed draft are kept in brain-calls.jsonl.

It runs as the desktop window does (ResourceController's Balanced mode, the brain preloaded and primed), with every
data store sandboxed by the conftest and the file tools confined to the run's scratch folder, where each task's files
are laid out. ``python scripts/exam.py report|compare`` reads the results.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="live check: set HAYAT_LIVE=1")


def _names(variable: str) -> list[str]:
    return [name.strip() for name in os.environ.get(variable, "").split(",") if name.strip()]


def test_field_exam_through_the_assistant(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", os.environ.get("HAYAT_EXAM_OLLAMA", "http://127.0.0.1:11435"))
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.config import PROJECT_ROOT
    from app.evaluation import real_use
    from app.evaluation.exam import core, results, runner
    from app.evaluation.pipeline import confine_files
    from app.resource_control import ResourceController
    from app.runtime import build_runtime

    split = os.environ.get("HAYAT_EXAM_SPLIT", "dev")
    per = int(os.environ.get("HAYAT_EXAM_PER", "1"))
    label = os.environ.get("HAYAT_EXAM_LABEL", "hayat")
    seed = int(os.environ["HAYAT_EXAM_SEED"]) if split == "holdout" or os.environ.get("HAYAT_EXAM_SEED") else None        # "dev" with a seed of its own: tasks nobody has worked with yet
    ledger = Path(os.environ.get("HAYAT_EXAM_LEDGER") or PROJECT_ROOT / core.LEDGER)
    if split == "holdout":
        core.check_holdout_usable(seed, ledger=ledger)
    tasks = core.generate(split, per, seed=seed, families=_names("HAYAT_EXAM_FAMILIES") or None,
                          areas=_names("HAYAT_EXAM_AREAS") or None)
    if only := set(_names("HAYAT_EXAM_ONLY")):
        tasks = [task for task in tasks if task.id in only]
    out = Path(os.environ.get("HAYAT_EXAM_OUT") or PROJECT_ROOT / ".test-runs" / "exam") / f"{label}-{split}"
    info = runner.run_info(PROJECT_ROOT, label=label, split=split, seed=seed, per=per, tasks=len(tasks))
    runner.prepare(out, info, fresh=os.environ.get("HAYAT_EXAM_FRESH") == "1")
    before = {path.name for path in PROJECT_ROOT.iterdir()}
    brain = real_use.CallLog(monkeypatch)
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    print("GUI resource mode:", ResourceController(runtime).preload_brain(wait=True), flush=True)
    if mode := os.environ.get("HAYAT_EXAM_MODE"):
        runtime.modes.path = out / "profile.json"
        runtime.modes.set_reasoning(mode)
    if by_hand := os.environ.get("HAYAT_EXAM_CODE_BY_HAND"):
        runtime.conversation.code_by_hand = by_hand == "1"
    if sentence := os.environ.get("HAYAT_EXAM_CALCULATOR_SAYS"):                 # one more sentence with the calculation function, to see what it changes
        from app.agent import hands

        hands.FUNCTIONS[2]["function"]["description"] += " " + sentence
    if ways := os.environ.get("HAYAT_EXAM_METHODS"):
        runtime.conversation.hands.methods = ways == "1"
    if figures := os.environ.get("HAYAT_EXAM_FIGURES_BY_HAND"):
        runtime.conversation.figures_by_hand = figures == "1"
    if again := os.environ.get("HAYAT_EXAM_SECOND_LOOK"):
        runtime.conversation.second_look = again
    root = confine_files(runtime, out / "files")
    tools = runner.ToolLog(runtime.registry)
    reviews: list[dict] = []
    review = runtime.dual_brain.review

    def reviewing(question, draft, model, **kwargs):
        seen = review(question, draft, model, **kwargs)
        reviews.append({"draft": draft.content, "final": seen.response.content, "report": seen.report})
        return seen

    runtime.dual_brain.review = reviewing
    programs: list[dict] = []                          # every program of the brain's with what it printed: where a right result got lost is seen here
    from app import exact_working

    run_program, calculated = exact_working.run_program, runtime.conversation.hands._calculated

    def running(code, *files):
        printed = run_program(code, *files)
        programs.append({"code": code, "printed": printed[-1200:]})
        return printed

    def calculating(work, code):
        printed = calculated(work, code)
        programs.append({"code": code, "printed": printed[-1200:]})
        return printed

    monkeypatch.setattr(exact_working, "run_program", running)
    monkeypatch.setattr(runtime.conversation.hands, "_calculated", calculating)

    def log(line: str) -> None:
        used = brain.take()
        cost = (f"{len(used['calls'])} calls, read {sum(call['prompt'] - call['kept'] for call in used['calls'])}, "
                f"wrote {sum(call['wrote'] for call in used['calls'])}")
        print(f"{line} | {cost}", flush=True)
        with (out / "brain-calls.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"line": line, **used, "reviews": reviews, "programs": programs}, ensure_ascii=False) + "\n")
        reviews.clear()
        programs.clear()

    try:
        runner.run_exam(runtime, tasks, out=out, root=root, label=label, split=split, tools=tools, log=log)
    finally:
        runtime.close(reason="the field exam finished")
    rows = [row for row in runner.load_rows(out) if row["task"] in {task.id for task in tasks}]
    print(results.markdown(results.report(rows), title=f"{label} on {split}"), flush=True)
    print("new in the project folder:", sorted({path.name for path in PROJECT_ROOT.iterdir()} - before))
    print("written outside the task folders:", runner.stray_files(root, tasks))
