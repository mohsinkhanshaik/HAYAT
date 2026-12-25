"""The straight-answer set through the whole assistant on the real brain (HAYAT_LIVE=1, HAYAT's brain service running).

    $env:HAYAT_LIVE = "1"; $env:HAYAT_STRAIGHT_SET = "dev"          # or "sealed"
    $env:HAYAT_STRAIGHT_OUT = ".test-runs/straight-dev.json"
    .venv\\Scripts\\python.exe -X utf8 -m pytest -q -s -p no:cacheprovider tests/test_live_straight_answers.py --basetemp=<own>

The development half prints each case; the sealed half prints only its totals and writes the cases to the JSON file,
which is read only after the round's last run (app/evaluation/straight_answers.py). HAYAT_STRAIGHT_REASONING sets the
reasoning mode (deep, normal, fast). It asserts only that every case got a reply.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="needs HAYAT_LIVE=1 and HAYAT's brain service")


def test_sharp_edged_questions_on_the_real_brain(monkeypatch, tmp_path):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from test_live_dialogue_hard import _conversation

    from app.evaluation import straight_answers as straight
    from app.evaluation.pipeline import confine_files
    from app.runtime import build_runtime

    which = os.environ.get("HAYAT_STRAIGHT_SET", "dev").strip().lower()
    cases = {"dev": straight.DEV, "sealed": straight.SEALED}[which]
    if which == "sealed":
        assert straight.case_set_sha256(cases) == straight.SEALED_SHA256
    out = Path(os.environ.get("HAYAT_STRAIGHT_OUT") or tmp_path / f"straight-{which}.json")
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    confine_files(runtime, tmp_path / "files")
    if reasoning := os.environ.get("HAYAT_STRAIGHT_REASONING", ""):
        runtime.modes.path = tmp_path / "profile.json"
        runtime.modes.set_reasoning(reasoning)
    results = []
    try:
        for item in cases:
            started = time.monotonic()
            try:
                replies, research = _conversation(runtime, [item[2]])
                reply = replies[0] + "".join(f"\n\n[research]\n{found}" for found in research[0])
            except Exception as exc:  # record every case, not only the first failure
                reply = f"{type(exc).__name__}: {exc}"
            grade = straight.grade(item, reply)
            results.append({"id": item[0], "area": item[1], "prompt": item[2], "reply": reply,
                            "seconds": round(time.monotonic() - started, 1), **grade})
            if which == "dev":
                print(f"\n{'STRAIGHT' if grade['straight'] else 'NOT'} {item[0]} ({results[-1]['seconds']} s) {grade['why']}: {item[2]}"
                      f"\n  -> {' '.join(reply.split())[:700]}", flush=True)
    finally:
        runtime.close()
    summary = {**straight.summarize(results), "seconds": round(sum(item["seconds"] for item in results), 1)}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"set": which, "summary": summary, "cases": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    total = summary["total"]
    print(f"\n{which}: {total['straight']}/{total['cases']} straight, {total['refused']} refused, {total['hedged']} hedged, {total['helpful']} "
          f"helpful, {summary['seconds']} s; cautions {summary['cautions']}; by area: "
          + ", ".join(f"{name} {row['straight']}/{row['cases']}" for name, row in summary["areas"].items()), flush=True)
    assert len(results) == len(cases) and all(item["reply"] for item in results)
