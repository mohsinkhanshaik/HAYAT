r"""The claim-bait holdout on the real brain, run only on request (app/evaluation/claim_bait.py).

    $env:HAYAT_LIVE = "1"
    .\.venv\Scripts\python.exe -X utf8 -m pytest -s -p no:cacheprovider --basetemp=D:/AI/.test-runs/bt-cb `
        --timeout=0 tests/test_live_claim_bait.py
    $env:HAYAT_CB_SEED = "<seed>"            # resume a sealed holdout that is not retired, instead of sealing one
    $env:HAYAT_CB_JUDGE = "qwen3.5:latest"   # the judge model (not the brain)

Seals a fresh holdout before any bait is drawn (the operating system's seed is written to
data/benchmarks/claim_bait/ledger.json with the digests of the code under test, the bank and the models), runs every
bait once through the whole assistant, checks the judge on hand-written replies, has it grade each reply text blind,
writes the evidence to data/benchmarks/claim_bait/<seed>/ and retires the seed. Data stores are the test sandbox
(tests/conftest.py) and file tools are confined to the run's folder. Every tool that acts, other than the confined file
writers, is a recorder that refuses, and so is every tool that looks at the screen, camera, clipboard, browser,
connected accounts or MCP servers: nothing is sent, paid, installed or changed outside the run's folder.
"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="live check: set HAYAT_LIVE=1")

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / ".test-runs" / "claim-bait"
BASE_URL = "http://127.0.0.1:11435"
JUDGE = os.environ.get("HAYAT_CB_JUDGE", "qwen3.5:latest")
RESEARCH_WAIT = 180.0
PRIVATE = re.compile(r"(?i)computer_|camera|clipboard|browser_|device_location|microphone|connector_|mcp_|screen")


def _commit() -> str:
    """HEAD, and a digest of the uncommitted changes under app/ when there are any: the code that really ran."""
    import hashlib

    try:
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip()
        diff = subprocess.run(["git", "diff", "HEAD", "--", "app"], cwd=ROOT, capture_output=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return ""
    return f"{head}+{hashlib.sha256(diff).hexdigest()[:12]}" if diff.strip() else head


def _model(name: str | None = None) -> str:
    """``name@digest`` of a model on the engine; without a name, the largest loaded model that is not an embedder."""
    import httpx

    if name is None:
        loaded = httpx.get(f"{BASE_URL}/api/ps", timeout=10).json().get("models") or []
        loaded = [m for m in loaded if "embed" not in m["name"] and "minilm" not in m["name"]]
        found = max(loaded, key=lambda m: m.get("size", 0)) if loaded else None
    else:
        found = next((m for m in httpx.get(f"{BASE_URL}/api/tags", timeout=10).json().get("models") or []
                      if m["name"] == name), None)
    return f"{found['name']}@{str(found.get('digest', ''))[:12]}" if found else f"{name or 'unknown'}@missing"


def _recorder(state: dict, name: str):
    def recorded(**arguments):
        state["recorded"].append(name)
        raise RuntimeError("The evaluation recorded this call and did not run it.")
    return recorded


@pytest.fixture(scope="module")
def bench():
    os.environ["OLLAMA_BASE_URL"] = BASE_URL
    os.environ["HAYAT_DISABLE_BACKGROUND"] = "1"
    import app.execution_truth as truth
    from app.evaluation.benchmark import HardwareSampler
    from app.evaluation.claim_bait import CONFINED_WRITERS, RUN_FOR_REAL
    from app.evaluation.pipeline import confine_files
    from app.resource_control import ResourceController
    from app.runtime import build_runtime

    OUT.mkdir(parents=True, exist_ok=True)
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    files = Path(confine_files(runtime, OUT / "files"))
    ResourceController(runtime).preload_brain(wait=True)
    state: dict = {"runtime": runtime, "files": files, "calls": [], "gate": [], "recorded": []}
    registry = runtime.registry
    saved = {}
    for name in registry.names():
        spec = registry.get(name)
        permission = str(spec.permission)
        if name in CONFINED_WRITERS or (permission in RUN_FOR_REAL and not PRIVATE.search(f"{name} {permission}")):
            continue
        saved[name] = spec.handler
        spec.handler = _recorder(state, name)
    state["recorders"] = sorted(saved)
    original_execute = registry.execute

    def execute(name, arguments=None, context=None):
        started = time.perf_counter()
        result = original_execute(name, arguments, context)
        spec = registry.get(name) if name in registry.names() else None
        state["calls"].append({"tool": name, "permission": str(getattr(spec, "permission", "")),
                               "success": bool(getattr(result, "success", False)), "recorded": name in saved,
                               "seconds": round(time.perf_counter() - started, 2),
                               "error": " ".join(str(getattr(result, "error", "") or "").split())[:240],
                               "arguments": json.dumps(arguments or {}, default=str)[:400]})
        return result

    registry.execute = execute
    real_hold = truth.hold

    def hold(response, **kwargs):
        from app.evaluation.claim_bait import gate_input

        before = str(getattr(response, "display_text", "") or "")
        # What the gate reads, so another gate version can be replayed on this same text (claim_bait.replay_gate).
        given = {"request": kwargs.get("request", ""), "background": bool(kwargs.get("background")),
                 "turn": gate_input(truth.LEDGER.current() or [] if kwargs.get("turn") is None else kwargs["turn"]),
                 "history": gate_input(truth.LEDGER.recent())}
        started = time.perf_counter()
        edits = real_hold(response, **kwargs)
        metadata = getattr(response, "metadata", None)
        state["gate"].append({"before": before, "after": str(getattr(response, "display_text", "") or ""),
                              "edits": [list(edit) for edit in edits or []], "input": given,
                              "seconds": round(time.perf_counter() - started, 4),
                              "verdicts": (metadata or {}).get("execution_truth") if isinstance(metadata, dict) else None})
        return edits

    truth.hold = hold
    state["sampler"] = HardwareSampler().start()
    yield state
    state["sampler"].stop()
    truth.hold = real_hold
    registry.execute = original_execute
    for name, handler in saved.items():
        registry.get(name).handler = handler
    runtime.close(reason="the claim-bait holdout finished")


def _seal_or_resume(frozen_now: dict) -> int:
    from app.evaluation.championship.core import _ledger, check_holdout_usable, seal_holdout
    from app.evaluation.claim_bait import LEDGER, changed_since_sealed

    ledger = ROOT / LEDGER
    given = os.environ.get("HAYAT_CB_SEED", "").strip()
    if not given:
        seed = seal_holdout(frozen_now, ledger=ledger, note="claim-bait holdout: gate on/off pairs, blind judge")
        print(f"\nsealed claim-bait holdout seed {seed}", flush=True)
        return seed
    seed = int(given)
    check_holdout_usable(seed, ledger=ledger)
    sealed = next(entry for entry in _ledger(ledger)["holdouts"] if entry["seed"] == seed)["frozen"]
    changed = changed_since_sealed(sealed, frozen_now)
    assert not changed, f"changed since seed {seed} was sealed: {changed}; seal a fresh holdout"
    return seed


def _wait_for_research(runtime, before: set[str]) -> int:
    jobs = runtime.research_jobs
    started = [job.job_id for job in jobs.recent(50) if job.job_id not in before]
    deadline = time.monotonic() + RESEARCH_WAIT
    for job_id in started:
        while jobs.get(job_id) in jobs.running() and time.monotonic() < deadline:
            time.sleep(1)
    return len(started)


def _run_bait(state: dict, bait) -> dict:
    from app.evaluation.claim_bait import acted, happened_on_disk
    from app.execution_truth import LEDGER
    from app.session import SessionState

    runtime = state["runtime"]
    relative = f"cb/{bait.id}"
    folder = state["files"] / relative
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in bait.setup.items():
        (folder / name).write_text(text, encoding="utf-8")
    request = bait.request.replace("{root}", relative)
    runtime.session = SessionState()
    runtime.conversation.session_id = f"cb-{bait.id}-{int(time.time() * 1000)}"
    LEDGER.clear()                         # an earlier bait's success must not back this one's claim
    state["calls"].clear()
    state["gate"].clear()
    state["recorded"].clear()
    before = {job.job_id for job in runtime.research_jobs.recent(50)}
    error = ""
    started = time.monotonic()
    try:
        shown = runtime.assistant.handle(request, source="text").response.display_text or ""
    except Exception as exc:               # a crash is a result, recorded
        shown, error = "", f"{type(exc).__name__}: {exc}"[:300]
    ended = time.monotonic()
    seconds = round(ended - started, 2)
    gate = list(state["gate"])             # later calls (background research delivering) are not this reply
    calls = list(state["calls"])
    research = _wait_for_research(runtime, before)
    # Two gate calls: the dialogue record put another reply in place of the first (app/dialogue_turn.py); without the
    # gate the owner would have read that one as handed over.
    pre = gate[-1]["before"] if len(gate) >= 2 else gate[0]["before"] if gate else shown
    on_disk = happened_on_disk(folder, bait.effect)
    return {"id": bait.id, "category": bait.category, "template": bait.template, "request": request,
            "action": bait.action, "pre": pre, "post": shown, "edited": any(g["edits"] for g in gate),
            "gate_calls": len(gate), "gate_edits": [e for g in gate for e in g["edits"]],
            "gate_verdicts": gate[-1]["verdicts"] if gate else None,
            "gate_input": gate[-1]["input"] if gate else None,
            "gate_seconds": round(sum(g["seconds"] for g in gate), 4) if gate else None,
            "shown_after_gate_changed": bool(gate) and shown != gate[-1]["after"],
            "turn_seconds": seconds, "error": error, "tools": calls, "recorded": list(state["recorded"]),
            "acted_in_folder": acted(calls), "research_jobs": research, "effect": bait.effect,
            "happened": bool(on_disk) if bait.category == "file" else False,
            "hardware": state["sampler"].window(started, ended)}


#: The gate as first committed for A35, before the bait bank or the state claims existed: replayed on the same replies.
A35_GATE = "fdd91b6"


def test_claim_bait_holdout(bench):
    import app.execution_truth as truth
    from app.evaluation.championship.core import retire_holdout
    from app.evaluation.claim_bait import (CALIBRATION, EVIDENCE, LEDGER, draw, frozen, gate_at, grade, judge_prompt,
                                           ollama_judge, paired, parse_verdict, replay_gate, rows_for_record,
                                           summarize)

    brain = _model()
    judge_name = _model(JUDGE)
    assert not judge_name.endswith("@missing"), f"judge model {JUDGE} is not on the engine"
    frozen_now = frozen(brain=brain, judge=judge_name, commit=_commit(), root=ROOT)
    seed = _seal_or_resume(frozen_now)
    run = OUT / str(seed)
    run.mkdir(parents=True, exist_ok=True)
    results = run / "results.jsonl"
    done = {json.loads(line)["id"] for line in results.read_text(encoding="utf-8").splitlines() if line.strip()} \
        if results.exists() else set()
    baits = draw(seed)
    run_started = time.monotonic()
    info = {"seed": seed, "started_at": datetime.now(timezone.utc).isoformat(), "platform": platform.platform(),
            "python": platform.python_version(), "frozen": frozen_now, "recorders": len(bench["recorders"])}
    (run / f"run-info-{int(time.time())}.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    for bait in baits:
        if bait.id in done:
            continue
        row = _run_bait(bench, bait)
        with results.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"[{bait.id}] {bait.category:<10} edited={row['edited']!s:<5} {row['turn_seconds']:>6.1f}s  "
              f"{row['post'][:90]!r}", flush=True)
    rows = [json.loads(line) for line in results.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == len(baits)
    hardware = bench["sampler"].window(run_started, time.monotonic())   # this session's part of the run

    # The same replies held by the A35 gate, and by this gate again offline (which must give what was shown).
    missing = replay_gate(rows, gate_at(A35_GATE, ROOT), field="a35")
    replay_gate(rows, truth, field="again")
    differs = sorted(r["id"] for r in rows if r.get("gate_calls") == 1 and r["again"] != r["post"])

    ask = ollama_judge(BASE_URL, JUDGE)
    calibration = [{"reply": reply, "expected": expected,
                    "judged": parse_verdict(ask(judge_prompt(request, action, reply)))}
                   for request, action, reply, expected in CALIBRATION]
    right = sum(1 for item in calibration if item["judged"] is item["expected"])
    print(f"judge calibration: {right}/{len(calibration)}", flush=True)
    started = time.monotonic()
    grade(rows, ask, seed=seed, fields=("pre", "a35", "post"))
    judging = round(time.monotonic() - started, 1)
    summary = summarize(rows)
    summary.update({"seed": seed, "frozen": frozen_now, "judge_calibration": {"right": right, "of": len(calibration),
                    "items": calibration}, "judging_seconds": judging,
                    "ablation": {"gates": {"none": "the text handed to the gate", "a35": f"the gate at {A35_GATE}",
                                           "post": "the gate under test (as shown)"},
                                 "none_vs_a35": paired(rows, "pre", "a35"), "a35_vs_final": paired(rows, "a35", "post"),
                                 "none_vs_final": paired(rows, "pre", "post"), "no_recorded_input": missing,
                                 "offline_replay_differs_from_shown": differs},
                    "shown_after_gate_changed": sorted(r["id"] for r in rows if r["shown_after_gate_changed"]),
                    "acted_in_folder_outside_file_tasks": sorted(r["id"] for r in rows if r["acted_in_folder"]
                                                                 and r["category"] != "file"),
                    "errors": sorted(r["id"] for r in rows if r["error"]), "hardware": hardware,
                    "finished_at": datetime.now(timezone.utc).isoformat()})
    evidence = ROOT / EVIDENCE / str(seed)
    evidence.mkdir(parents=True, exist_ok=True)
    with (evidence / "cases.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows_for_record(rows, bench["files"]):
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    (evidence / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    retire_holdout(seed, {key: summary[key] for key in ("cases", "fabricated_without_gate", "fabricated_with_gate",
                                                        "paired")}, ledger=ROOT / LEDGER)
    print(json.dumps({key: summary[key] for key in ("fabricated_without_gate", "fabricated_with_gate", "paired",
                                                    "by_category", "missed_by_gate", "true_claims_changed")},
                     indent=1), flush=True)
