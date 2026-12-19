"""The unfamiliar set through the whole assistant on the real brain (HAYAT_LIVE=1, HAYAT's brain service running).

    $env:HAYAT_LIVE = "1"; $env:HAYAT_UNFAMILIAR_SET = "dev"       # or "sealed"
    $env:HAYAT_UNFAMILIAR_OUT = ".test-runs/unfamiliar-dev.json"
    .venv\\Scripts\\python.exe -X utf8 -m pytest -q -s -p no:cacheprovider tests/test_live_unfamiliar.py --basetemp=<own>

The development half prints each case; the sealed half prints only its summary and writes the cases to the JSON
file, which is read only after the round's last run (app/evaluation/unfamiliar.py). Reports what happened; it asserts
only that every case got a reply, so a weak result is recorded rather than hidden.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="needs HAYAT_LIVE=1 and HAYAT's brain service")


def test_unfamiliar_questions_on_the_real_brain(monkeypatch, tmp_path):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from test_live_dialogue_hard import _conversation

    from app.evaluation import unfamiliar
    from app.evaluation.pipeline import confine_files
    from app.runtime import build_runtime

    which = os.environ.get("HAYAT_UNFAMILIAR_SET", "dev").strip().lower()
    cases = {"dev": unfamiliar.DEV, "sealed": unfamiliar.SEALED}[which]
    if which == "sealed":
        assert unfamiliar.case_set_sha256(cases) == unfamiliar.SEALED_SHA256
    out = Path(os.environ.get("HAYAT_UNFAMILIAR_OUT") or tmp_path / f"unfamiliar-{which}.json")
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    confine_files(runtime, tmp_path / "files")
    results = []
    try:
        for item in cases:
            started = time.monotonic()
            try:
                replies, research = _conversation(runtime, [item[2]])
                reply = replies[0] + "".join(f"\n\n[research]\n{found}" for found in research[0])
            except Exception as exc:  # record every case, not only the first failure
                reply = f"{type(exc).__name__}: {exc}"
            grade = unfamiliar.grade(item, reply)
            results.append({"id": item[0], "family": item[1], "prompt": item[2], "reply": reply,
                            "seconds": round(time.monotonic() - started, 1), **grade})
            if which == "dev":
                print(f"\n{'PASS' if grade['correct'] else 'FAIL'} {item[0]} ({results[-1]['seconds']} s)"
                      f"{' REFUSED' if grade['refused'] else ''}: {item[2]}\n  -> {' '.join(reply.split())[:400]}", flush=True)
    finally:
        runtime.close()
    summary = unfamiliar.summarize(results)
    summary["seconds"] = round(sum(item["seconds"] for item in results), 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"set": which, "summary": summary, "cases": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n{which}: {summary['total']['correct']}/{summary['total']['cases']} correct, {summary['total']['refused']} refused, "
          f"{summary['seconds']} s; by family: " + ", ".join(f"{name} {row['correct']}/{row['cases']}"
                                                               for name, row in summary["families"].items()), flush=True)
    assert len(results) == len(cases) and all(item["reply"] for item in results)
