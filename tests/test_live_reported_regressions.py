"""Opt-in real-model check of the reported conversation and DEEP paths; no microphone or account reads."""
import os
import re
import time

import pytest


@pytest.mark.skipif(os.environ.get("HAYAT_LIVE_REPORT") != "1", reason="set HAYAT_LIVE_REPORT=1 for the real local model")
def test_real_assistant_follows_math_context_and_deep_request(monkeypatch, tmp_path):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.evaluation.pipeline import confine_files
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    confine_files(runtime, tmp_path / "files")
    original_finish = runtime.conversation._finish

    def checked_finish(response, result, question, *args, **kwargs):
        if "1001" in question:
            print(f"\nPrimality draft for {question!r}: {response!r}".encode(
                "ascii", "backslashreplace").decode("ascii"), flush=True)
        return original_finish(response, result, question, *args, **kwargs)

    monkeypatch.setattr(runtime.conversation, "_finish", checked_finish)
    turns = [
        ("what's twelve times eleven?", r"\b132\b"),
        ("how many minutes are in three and a half hours?", r"\b210\b"),
        ("And in five hours?", r"\b300\b"),
        ("think harder: is 1001 a prime number?", r"(?i)not (?:a )?prime|\bno\b"),
    ]
    try:
        for prompt, expected in turns:
            started = time.monotonic()
            result = runtime.assistant.handle(prompt)
            elapsed = time.monotonic() - started
            answer = result.response.display_text or ""
            print(f"\n{elapsed:.1f}s | {prompt}\n{answer[:1500]}".encode("ascii", "backslashreplace").decode("ascii"), flush=True)
            assert re.search(expected, answer), answer
            assert "could not properly cover" not in answer.lower(), answer
            if prompt == "And in five hours?":
                assert not re.search(r"300\s+minutes[^\n]{0,24}300\s+minutes", answer), answer
            assert elapsed < 240, f"Turn took {elapsed:.1f}s"
            if prompt.startswith("think harder"):
                assert all(re.search(rf"\b{factor}\b", answer) for factor in (7, 11, 13))
                attempts = runtime.conversation.council.last_attempts
                print(f"Second-opinion attempts: {attempts}", flush=True)
                assert attempts, "DEEP did not attempt an advisor"
                assert all(a["status"] == "completed" for a in attempts), attempts
    finally:
        runtime.close()
