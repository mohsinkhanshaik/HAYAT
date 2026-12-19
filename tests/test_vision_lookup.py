"""HAYAT's sight finds its model when the model service lists it, not only at start (2026-12-08).

The runtime looked the vision model up once, while building: when HAYAT's Ollama was still starting (it lists no models
for its first seconds) or down, there was no analyzer for the whole session, and every camera look said "No local
vision model is configured" though the model (the brain's own foundation) was installed and answering.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.perception.vision import VisionAnalyzer


def test_vision_finds_its_model_once_the_service_lists_it(tmp_path):
    image = tmp_path / "frame.png"
    image.write_bytes(b"\x89PNG\r\n\x1a\n")
    listed: list[bool] = []
    provider = SimpleNamespace(generate_vision=lambda prompt, path, temperature: SimpleNamespace(
        content="a person at a desk", provider="ollama", model="foundation"))
    analyzer = VisionAnalyzer(None, SimpleNamespace(validate_project_path=Path),
                              resolve=lambda: provider if listed else None)
    with pytest.raises(RuntimeError, match="not available yet"):
        analyzer.analyze(str(image))
    listed.append(True)  # the service has started and lists the model
    assert analyzer.analyze(str(image))["interpretation"] == "a person at a desk"


def test_a_configured_vision_model_gets_an_analyzer_even_before_the_service_lists_it(monkeypatch):
    from app.models.router import ModelRouter
    from app.runtime import build_runtime

    monkeypatch.setattr(ModelRouter, "get", lambda self, role: None)  # the service lists nothing yet
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")  # and nothing answers: no test reaches a real service
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    runtime = build_runtime(use_model=True, start_background_services=False)
    try:
        assert runtime.vision is not None and runtime.vision.provider is None
    finally:
        runtime.close()
