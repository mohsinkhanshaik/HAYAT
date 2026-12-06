from datetime import UTC, datetime
import json
import os
from pathlib import Path

import pytest

from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.investigation import investigation_request, parse_window


ORIGINAL = "MAKE A REASEARCH ON TAX AND IMMIGRATION AND ALL IN DEEP"
TAX = "Explain current US federal and California tax obligations, relevant tax years, filing requirements, and recent changes with official sources."
IMMIGRATION = "Research F-1, OPT, STEM OPT, H-1B, O-1 and employment-based permanent residence pathways, with current official sources and eligibility details."
COMBINED = "Research US taxation and immigration in depth using current official sources."


@pytest.mark.parametrize("request_text", [ORIGINAL, TAX, IMMIGRATION, COMBINED])
def test_research_uses_the_evidence_path(request_text):
    assert IntentRouter().route(request_text).intent is IntentKind.RESEARCH
    assert IntentRouter().route(ORIGINAL).entities["query"].casefold() == "tax and immigration"


def test_investigation_honors_the_exact_utc_range():
    question = "Investigate message #330 from 2026-11-20T06:43:00Z through 2026-11-20T06:47:00Z"
    assert investigation_request(question)
    assert parse_window(question) == (datetime(2026, 11, 20, 6, 43, tzinfo=UTC),
                                      datetime(2026, 11, 20, 6, 47, tzinfo=UTC))


def test_authoritative_passages_keep_pdf_wrapping_and_filing_conditions_intact():
    from types import SimpleNamespace
    from app.research.us_authorities import source_passages
    pdf = SimpleNamespace(content_type="application/pdf", metadata={"pdf_pages": [
        {"text": "A student must complete a full\ncourse of study. The U.S. agency publishes the rule."}]})
    assert list(source_passages(pdf)) == [
        "A student must complete a full course of study.", "The U.S. agency publishes the rule."]
    filing = SimpleNamespace(content_type="text/html", final_url="https://www.ftb.ca.gov/file/personal/do-you-need-to-file.html",
                            text="Generally, you must file if:\nFirst condition\nSecond condition\nThird condition")
    assert next(source_passages(filing)) == "Generally, you must file if: First condition Second condition Third condition"
    pdf.metadata["pdf_pages"][0]["text"] = "The eligibility rule applies at the time the petition was filed.57 DHS referenced a later proceeding."
    assert list(source_passages(pdf)) == ["The eligibility rule applies at the time the petition was filed.",
                                         "DHS referenced a later proceeding."]


def test_desktop_delivery_obeys_session_target_and_reports_disconnect():
    from fastapi.testclient import TestClient
    from tests.test_web import _runtime, TOKEN
    from app.web.server import create_app
    from types import SimpleNamespace

    shown = []
    runtime = _runtime({})
    runtime.gui = SimpleNamespace(_closed=False, display_remote_reply=lambda q, a: shown.append((q, a)) or "displayed")
    app = create_app(runtime, TOKEN)
    with TestClient(app) as phone, TestClient(app) as other:
        for client in (phone, other):
            assert client.post("/api/login", json={"token": TOKEN}).is_success
        assert phone.post("/api/chat", json={"message": "Show your next reply on my laptop."}).is_success
        assert other.post("/api/chat", json={"message": "Do not mirror me"}).is_success
        assert not shown
        assert phone.post("/api/chat", json={"message": "Mirror me"}).json()["desktop_delivery"] == "displayed"
        assert shown == [("Mirror me", "echo: Mirror me")]
        runtime.gui._closed = True
        response = phone.post("/api/chat", json={"message": "Try again", "output": "both"}).json()
        assert response["desktop_delivery"] == "disconnected"


def test_an_explicit_research_request_cannot_start_when_web_reads_are_denied(monkeypatch):
    from app.runtime import build_runtime
    runtime = build_runtime(use_model=False, start_background_services=False, safe_mode=True)
    try:
        monkeypatch.setitem(runtime.registry.permissions.policies, "public_web_read", "DENY")
        reply = runtime.assistant.handle(ORIGINAL, source="gui")
        assert reply.complete is False and reply.task_id is None
        assert "access was blocked" in reply.display_response
        assert not runtime.research_jobs.recent()
    finally:
        runtime.close()


@pytest.mark.parametrize(("name", "question"), [("tax", TAX), ("immigration", IMMIGRATION), ("combined", COMBINED)])
@pytest.mark.skipif(os.getenv("HAYAT_LIVE_RESEARCH_REPAIR") != "1", reason="uses authorized public sources")
def test_official_documents_through_assistant(name, question):
    from app.runtime import build_runtime

    output = Path(".test-runs/unified-repair")
    output.mkdir(parents=True, exist_ok=True)
    runtime = build_runtime(use_model=False, start_background_services=False, safe_mode=True)
    try:
        reply = runtime.assistant.handle(question, source="gui")
        assert reply.task_id, reply.display_response
        job = next(job for job in runtime.research_jobs.recent() if job.job_id == reply.task_id)
        assert job._done.wait(320), job.job_id
        result = job.result
        assert result is not None, job.error
        (output / f"{name}.json").write_text(json.dumps(result.to_dict(), indent=2, default=str), encoding="utf-8")
        assert result.citations and result.claims, job.error
        official = [source for source in result.sources if source.primary and source.content_hash]
        assert official, result.errors
    finally:
        runtime.close()


@pytest.mark.skipif(os.getenv("HAYAT_MULTIMODAL_ACCEPTANCE") != "1", reason="requires the desktop renderer")
def test_authenticated_websocket_controls_the_desktop_face():
    import time
    from concurrent.futures import ThreadPoolExecutor
    from fastapi.testclient import TestClient
    from PIL import ImageTk
    from app.avatar.director import DIRECTOR
    from app.gui import HayatGUI
    from app.runtime import build_runtime
    from app.web.server import create_app
    from pytest import MonkeyPatch

    output = Path(".test-runs/unified-repair")
    output.mkdir(parents=True, exist_ok=True)
    runtime = build_runtime(use_model=False, start_background_services=False, safe_mode=True)
    runtime.voice.config["enabled"] = False
    with MonkeyPatch.context() as settings:
        settings.setenv("HAYAT_FACE_IN_TESTS", "1")
        gui = HayatGUI(runtime)
        app = create_app(runtime, "local-acceptance-test")

        def ask(words):
            with TestClient(app) as phone:
                assert phone.post("/api/login", json={"token": "local-acceptance-test"}).is_success
                with phone.websocket_connect("/ws") as socket:
                    assert socket.receive_json()["protocol"] == 2
                    socket.send_json({"message": words, "output": "both"})
                    chunks = []
                    while True:
                        event = socket.receive_json()
                        if event["type"] == "chunk":
                            chunks.append(event["text"])
                        elif event["type"] == "done":
                            return event, "".join(chunks)
                        elif event["type"] == "error":
                            pytest.fail(str(event))

        def send_and_paint(executor, words):
            start = time.monotonic()
            future = executor.submit(ask, words)
            while not future.done() and time.monotonic() - start < 20:
                gui.root.update()
                time.sleep(.01)
            return future.result(timeout=1)

        try:
            gui.root.update()
            records = []
            with ThreadPoolExecutor(1) as executor:
                for words, pose in [("Smile", "Happy"), ("Smile more", "Happy"), ("Show teeth", "Toothy smile"),
                                    ("Stop smiling", None), ("Look surprised", "Surprised"), ("Blink", "Surprised"),
                                    ("Talk while smiling on my laptop", "Happy")]:
                    start = time.monotonic()
                    event, answer = send_and_paint(executor, words)
                    state = DIRECTOR.state()
                    assert event["complete"] and event["desktop_delivery"] == "displayed", answer
                    assert "confirmed a frame" in answer
                    assert (state["held"][0] if state["held"] else None) == pose
                    assert state["displayed"][0] == state["revision"]
                    assert words in gui.chat.get("1.0", "end")
                    view = gui._face_window.view
                    frame = view._shown
                    while view._shown < frame + 6:
                        gui.root.update()
                        time.sleep(.01)
                    ImageTk.getimage(view._photo).save(output / (words.replace(" ", "-") + ".png"))
                    records.append({"command": words, "wall_seconds": time.monotonic() - start,
                                    "render_receipt": state["displayed"], "message_id": event["message_id"]})
                runtime.gui = None
                event, answer = executor.submit(ask, "Smile").result(timeout=20)
                assert not event["complete"] and "disconnected" in answer.casefold()
                runtime.gui = gui
                previous_revision = DIRECTOR.state()["revision"]
                gui.root.withdraw()
                event, answer = send_and_paint(executor, "Smile")
                assert not event["complete"] and "hidden" in answer.casefold()
                assert DIRECTOR.state()["revision"] == previous_revision
                gui.root.deiconify()
                event, answer = send_and_paint(executor, "Smile")
                assert event["complete"] and event["desktop_delivery"] == "displayed", answer
                assert DIRECTOR.state()["revision"] == previous_revision + 1
            (output / "websocket-avatar.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
        finally:
            runtime.gui = gui
            DIRECTOR.release()
            gui.close()
            runtime.close()


@pytest.mark.skipif(os.getenv("HAYAT_MULTIMODAL_ACCEPTANCE") != "1", reason="requires Chromium and the desktop renderer")
def test_mobile_browser_targets_live_desktop_chat(monkeypatch, tmp_path):
    import time
    from concurrent.futures import ThreadPoolExecutor
    from playwright.sync_api import sync_playwright
    from app.gui import HayatGUI
    from app.runtime import build_runtime
    from app.web.server import WebServer

    output = Path(".test-runs/unified-repair").resolve()
    output.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HAYAT_FACE_IN_TESTS", "1")
    runtime = build_runtime(use_model=False, start_background_services=False, safe_mode=True)
    runtime.voice.config["enabled"] = False
    gui = HayatGUI(runtime)
    from app.web import server as web
    from app.security.intrusion import IntrusionShield
    monkeypatch.setattr(web, "_build_shield", lambda _, policy: IntrusionShield(
        tmp_path / "bans.json", trusted_networks=policy.networks))
    server = WebServer(runtime, token="local-browser-acceptance", port=0)

    def browse(url):
        with sync_playwright() as driver:
            browser = driver.chromium.launch()
            try:
                page = browser.new_page(**driver.devices["Pixel 7"])
                page.goto(url)
                page.locator("#pass").fill("local-browser-acceptance")
                page.get_by_role("button", name="Unlock").click()
                page.locator("#target").select_option("both")
                page.locator("#in").fill("Show your teeth")
                page.get_by_role("button", name="Send").click()
                page.get_by_text("The desktop renderer confirmed a frame.", exact=False).wait_for(timeout=20000)
                page.screenshot(path=output / "mobile-browser.png")
                assert page.request.get(url + "/api/status").json()["desktop_connected"] is True
            finally:
                browser.close()

    try:
        server.start()
        port = server._server.servers[0].sockets[0].getsockname()[1]
        with ThreadPoolExecutor(1) as executor:
            task = executor.submit(browse, f"http://127.0.0.1:{port}")
            deadline = time.monotonic() + 30
            while not task.done() and time.monotonic() < deadline:
                gui.root.update()
                time.sleep(.01)
            task.result(timeout=1)
        transcript = gui.chat.get("1.0", "end")
        assert "You · web" in transcript and "\nShow your teeth\n" in transcript
        assert "The desktop renderer confirmed a frame." in transcript
    finally:
        server.stop()
        gui.close()
        runtime.close()


@pytest.mark.skipif(os.getenv("HAYAT_LIVE_FACE") != "1", reason="requires installed speech engines")
def test_real_local_speech_recognition_drives_shared_expression(monkeypatch):
    import time
    from math import gcd
    from scipy.signal import resample_poly
    from app.avatar.director import DIRECTOR
    from app.avatar_speech import ANIMATION
    from app.runtime import build_runtime
    from app.voice.models import AudioData

    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    runtime = build_runtime(use_model=False, start_background_services=False, safe_mode=True)
    try:
        tts = runtime.voice.tts
        audio, rate = tts._render("Smile.", 1.0)[:2]
        divisor = gcd(rate, 16000)
        samples = resample_poly(audio, 16000 // divisor, rate // divisor)
        start = time.monotonic()
        recognized = runtime.voice.transcribe(AudioData(samples, 16000))
        recognized_in = time.monotonic() - start
        voice_reply = runtime.voice.process_transcript(recognized.text)
        assert voice_reply.complete and DIRECTOR.state()["held"][0] == "Happy", recognized.text
        gui_reply = runtime.assistant.handle("More", source="gui")
        assert gui_reply.complete and DIRECTOR.state()["held"][1] == .9
        tts.speak("I am testing the desktop speech output and how quickly this sentence can be interrupted.", wait=False)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not ANIMATION.snapshot()["playing"]:
            ANIMATION.touch()
            time.sleep(.02)
        playing = ANIMATION.snapshot()
        assert playing["playing"]
        stopped_at = time.monotonic()
        stop = runtime.assistant.handle("Stop speaking", source="gui")
        stop_seconds = time.monotonic() - stopped_at
        assert stop.display_response == "Speech stopped." and not ANIMATION.snapshot()["playing"]
        assert runtime.assistant.handle("Stop speaking", source="gui").display_response == "There is no speech playing."
        output = Path(".test-runs/unified-repair")
        output.mkdir(parents=True, exist_ok=True)
        (output / "voice-input.json").write_text(json.dumps({
            "sample_seconds": len(samples) / 16000, "recognized": recognized.text,
            "recognition_wall_seconds": recognized_in, "voice_to_chat_pose": DIRECTOR.state()["held"],
            "playback_track": playing["alignment"], "interruption_seconds": stop_seconds,
        }, indent=2), encoding="utf-8")
    finally:
        DIRECTOR.release()
        runtime.close()


@pytest.mark.skipif(os.getenv("HAYAT_LIVE_VISION") != "1", reason="requires installed local vision model")
def test_local_vision_tool_inspects_actual_generated_image(monkeypatch):
    import time
    from app import portable
    from app.runtime import build_runtime
    from app.supervisor import OllamaService

    evidence = Path(".test-runs/resume-audit-20261119/live/images.json").resolve()
    if not evidence.is_file():
        pytest.skip("run the opt-in image generation acceptance before the vision check")
    image = json.loads(evidence.read_text(encoding="utf-8"))[0]["path"]
    for key, value in portable.environment().items():
        monkeypatch.setenv(key, value)
    service = OllamaService(portable.base_url(), "hayat:latest", start_timeout=30)
    runtime = None
    try:
        ready, detail = service.start()
        assert ready, detail
        runtime = build_runtime(use_model=True, start_background_services=False, safe_mode=True)
        start = time.monotonic()
        seen = runtime.registry.execute("describe_image", {
            "path": image, "prompt": "Identify the main structure, its dominant color, and the setting in one sentence."})
        artifact = {"elapsed_seconds": time.monotonic() - start, "result": seen.to_dict()}
        output = Path(".test-runs/unified-repair")
        output.mkdir(parents=True, exist_ok=True)
        (output / "vision.json").write_text(json.dumps(artifact, indent=2, default=str), encoding="utf-8")
        assert seen.success, seen.error
        assert "lighthouse" in str(seen.output).casefold()
        assert "red" in str(seen.output).casefold()
    finally:
        if runtime is not None:
            runtime.close()
        if service.record.ownership.value == "STARTED_BY_AI":
            service.stop()
