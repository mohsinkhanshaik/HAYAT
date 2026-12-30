r"""What HAYAT is really used for (app/evaluation/real_use.py), on the real brain at the owner's Deep setting. Run on request only.

    $env:HAYAT_LIVE = "1"; $env:HAYAT_REAL_OUT = "D:\AI\.test-runs\real-use\after.jsonl"
    $env:HAYAT_REAL_SETS = "lessons,cold,open,chat"   # default: all four
    .\.venv\Scripts\python.exe -X utf8 -m pytest -s --timeout=0 --basetemp=.test-runs/bt-real tests/test_live_real_use.py

HAYAT's own Ollama must be answering on 127.0.0.1:11435. The conftest redirects every data store and the file tools are confined to
a scratch folder.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="live check: set HAYAT_LIVE=1")
SERVER = os.environ.get("HAYAT_REAL_OLLAMA", "http://127.0.0.1:11435")


def test_real_use_through_the_assistant(tmp_path, monkeypatch):
    import httpx

    monkeypatch.setenv("OLLAMA_BASE_URL", SERVER)
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.evaluation import real_use
    from app.evaluation.exam.runner import ToolLog
    from app.evaluation.pipeline import confine_files
    from app.resource_control import ResourceController
    from app.runtime import build_runtime

    log = real_use.CallLog(monkeypatch)
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    out = Path(os.environ.get("HAYAT_REAL_OUT") or tmp_path / "real-use.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    folder = confine_files(runtime, tmp_path / "files")
    tools = ToolLog(runtime.registry)

    def unload() -> None:
        httpx.post(f"{SERVER}/api/generate", json={"model": runtime.model.model, "prompt": "", "keep_alive": 0}, timeout=60, trust_env=False)

    try:
        runtime.modes.path = tmp_path / "profile.json"
        runtime.modes.set_reasoning(os.environ.get("HAYAT_REAL_MODE", "deep"))
        controller = ResourceController(runtime)
        print("brain:", controller.preload_brain(wait=True), flush=True)
        typing = float(os.environ.get("HAYAT_REAL_TYPING", "0"))
        sets = [name.strip() for name in os.environ.get("HAYAT_REAL_SETS", ",".join(real_use.SETS)).split(",") if name.strip()]
        rows = real_use.run(runtime, sets, log=log, tools=tools, folder=folder, out=out, unload=unload,
                            pause=float(os.environ.get("HAYAT_REAL_PAUSE", "20")), say=lambda line: print(line, flush=True), typing=typing,
                            back=getattr(controller, "ready", None) if typing else None)
    finally:
        runtime.close(reason="the real-use run finished")
    print(json.dumps(real_use.summary(rows), indent=1), flush=True)
    assert rows and not any(row["error"] for row in rows)
