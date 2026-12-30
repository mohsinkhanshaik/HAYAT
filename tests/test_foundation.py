"""Any build of HAYAT's foundation will do (app/models/foundation.py)."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from app import portable
from app.models.foundation import BUILDS, standing_in
from app.models.router import ModelRouter

ROOT = Path(__file__).resolve().parents[1]


def test_the_build_that_is_there_stands_in_for_the_other():
    first, second = BUILDS
    assert standing_in(first, [second, "nomic-embed-text:latest"]) == second and standing_in(second, [first]) == first
    assert standing_in(first, [first, second]) == first and standing_in(second, [first, second]) == second
    assert standing_in(first, []) == first and standing_in("llama3:8b", [second]) == "llama3:8b"


def test_every_place_names_the_same_build():
    models = yaml.safe_load((ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    assert {models["vision_model"]["model"], models["escalation_model"]["model"], models["identity_model"]["base_model"], portable.MODELS[1]} == {BUILDS[0]}
    assert json.loads((ROOT / "models/hayat/manifest.json").read_text(encoding="utf-8"))["base_model"] == BUILDS[0]
    assert re.search(r"(?m)^FROM (\S+)", (ROOT / "models/hayat/Modelfile").read_text(encoding="utf-8"))[1] == BUILDS[0]


@pytest.mark.parametrize("there", BUILDS)
def test_a_folder_with_either_build_is_complete(tmp_path, there):
    """After an update the settings name the new build and the folder holds the old one: HAYAT's own server still has to start."""
    for name in ("hayat:latest", there, "nomic-embed-text:latest"):
        place = portable.manifest_candidates(portable.models_dir(tmp_path), name)[0]
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(json.dumps({"layers": []}), encoding="utf-8")
    gaps = portable.missing(tmp_path)
    assert not [gap for gap in gaps if gap.startswith("model ")]
    portable.manifest_candidates(portable.models_dir(tmp_path), there)[0].unlink()
    assert [gap for gap in portable.missing(tmp_path) if gap.startswith("model ")] == [f"model {BUILDS[0]}"]


def test_pictures_are_looked_at_with_the_build_that_is_there(monkeypatch):
    router = ModelRouter()
    for there in BUILDS:
        monkeypatch.setattr(router, "available", lambda refresh=False, there=there: {"ollama": ["hayat:latest", there]})
        monkeypatch.delenv("AI_VISION_PROVIDER", raising=False)
        assert router.get("vision_model").model == there and router.get("escalation_model").model == there
    monkeypatch.setattr(router, "available", lambda refresh=False: {"ollama": ["hayat:latest"]})
    assert router.get("vision_model") is None


def test_what_was_measured_for_one_build_counts_for_the_others_until_they_are_measured(tmp_path):
    from app.models.intelligent_router import IntelligentModelRouter

    router = IntelligentModelRouter.__new__(IntelligentModelRouter)
    router._inventory_cache, router.identity_model, router.identity_base_model = None, "hayat:latest", BUILDS[0]
    rows = [{"model": "hayat:latest"}, {"model": BUILDS[1], "benchmark_score": {"reasoning": 0.9}}, {"model": BUILDS[0]}]
    router.storage = type("Storage", (), {"model_inventory": lambda self: {"models": rows}})()
    identity = next(row for row in router._inventory() if row["model"] == "hayat:latest")
    assert identity["benchmark_score"]["reasoning"] == 0.9 and identity["benchmark_score"]["inherited_from"] == BUILDS[1]


def test_asked_which_model_answers_it_names_the_foundation():
    from types import SimpleNamespace

    from app import self_knowledge

    config = yaml.safe_load((ROOT / "config/models.yaml").read_text(encoding="utf-8"))
    said = self_knowledge.model_answer(SimpleNamespace(router=SimpleNamespace(config=config), state=SimpleNamespace(snapshot=lambda: {"provider": "ollama"})), "which model are you running on?")
    assert BUILDS[0] in said and "trained" not in said
