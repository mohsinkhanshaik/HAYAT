r"""The championship's generated tasks asked through HAYAT's whole assistant, on the real brain. Run on request only.

    $env:HAYAT_LIVE = "1"; $env:HAYAT_CHAMP_LABEL = "hayat-qwen36"
    .\.venv\Scripts\python.exe -X utf8 -m pytest -s --timeout=0 tests/test_live_championship.py
    $env:HAYAT_CHAMP_SPLIT = "dev"        # dev | validation | holdout (holdout needs HAYAT_CHAMP_SEED, sealed first)
    $env:HAYAT_CHAMP_PER = "6"            # tasks per family
    $env:HAYAT_CHAMP_FAMILIES = "tracing,laws"   # optional subset

It runs as the desktop window does (ResourceController in its default Balanced mode: 16,384 tokens since 2026-12-05,
8,192 before; the brain preloaded and primed), with every data store sandboxed by the conftest and file tools confined
to a scratch folder.
Results are written in the same format as the bare-model runs (``.test-runs/championship/<label>-<split>/``), so
``scripts/championship.py report`` compares the whole assistant with bare models on identical tasks.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="live check: set HAYAT_LIVE=1")


def test_championship_through_the_assistant(monkeypatch, tmp_path):
    monkeypatch.setenv("OLLAMA_BASE_URL", os.environ.get("HAYAT_CHAMP_OLLAMA", "http://127.0.0.1:11435"))
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    import json
    import time

    from app.config import PROJECT_ROOT
    from app.evaluation.championship import core
    from app.evaluation.pipeline import confine_files, pipeline_generate
    from app.resource_control import ResourceController
    from app.runtime import build_runtime

    split = os.environ.get("HAYAT_CHAMP_SPLIT", "dev")
    per = int(os.environ.get("HAYAT_CHAMP_PER", "6"))
    label = os.environ.get("HAYAT_CHAMP_LABEL", "hayat")
    families = [f.strip() for f in os.environ.get("HAYAT_CHAMP_FAMILIES", "").split(",") if f.strip()] or None
    seed = int(os.environ["HAYAT_CHAMP_SEED"]) if split == "holdout" else None
    if split == "holdout":
        core.check_holdout_usable(seed, ledger=PROJECT_ROOT / core.LEDGER)
    tasks = core.generate(split, per, seed=seed, families=families)
    out = PROJECT_ROOT / ".test-runs" / "championship" / f"{label}-{split}" / "results.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():
        done = {json.loads(line)["task"] for line in out.read_text(encoding="utf-8").splitlines() if line.strip()}
    before = {path.name for path in PROJECT_ROOT.iterdir()}
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    print("GUI resource mode:", ResourceController(runtime).preload_brain(wait=True), flush=True)
    confined = confine_files(runtime, tmp_path / "files")
    ask = pipeline_generate(runtime)
    try:
        for k, task in enumerate([t for t in tasks if t.id not in done], 1):
            started = time.perf_counter()
            try:
                reply = ask(task.prompt)
                error = ""
            except Exception as exc:  # noqa: BLE001 - recorded as this task's failure, the run goes on
                reply, error = "", f"{type(exc).__name__}: {exc}"[:300]
            graded = core.grade(task, reply)
            row = {"task": task.id, "family": task.family, "language": task.language, **graded,
                   "seconds": round(time.perf_counter() - started, 2), "tokens": 0, "reply": reply[-6000:],
                   "expected": task.record()["answer"], "candidate": label, "transport": "assistant-pipeline-v1"}
            if error:
                row["pipeline_error"] = error
            with out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            mark = "ok " if graded["correct"] else ("abs" if graded["abstained"] else "-- ")
            print(f"[{label}] {k} {mark} {task.id} {row['seconds']:.0f}s {graded['why'][:80]}", flush=True)
    finally:
        runtime.close()
    side_effects = sorted({path.name for path in PROJECT_ROOT.iterdir()} - before)
    side_effects += sorted("files/" + str(path.relative_to(confined)) for path in Path(confined).rglob("*")
                           if path.is_file())
    print("side effects:", side_effects)
