"""Once a month HAYAT looks for a better brain and for what is new for its own; it tells, and downloads nothing (app/models/model_watch.py)."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from app.models.model_watch import ModelWatch, family, told
from tests.test_capabilities import runtime as runtime  # noqa: F401 (the fixture)

NOW = datetime(2026, 12, 28, 12, tzinfo=UTC)


def _row(name, days, downloads, *tags, weights=35e9, **more):
    return {"id": name, "createdAt": (NOW - timedelta(days=days)).isoformat(), "downloads": downloads, "tags": list(tags), "gguf": {"total": weights}, **more}


MINE = [_row("gufo/Qwen4-35B-A3B-DFlash2-GGUF", 5, 900, "license:mit"), _row("other/Qwen4-35B-A3B-DFlash2-GGUF", 4, 90, "license:mit"),
        _row("lab/Qwen4-35B-A3B-GSQ-RCO-GGUF", 9, 40_000, "license:apache-2.0"), _row("lab/Qwen4-35B-A3B-GGUF", 9, 90_000), _row("old/Qwen4-35B-A3B-IQ2-GGUF", 80, 5)]
NEW = [_row("unsloth/Nova-12B-GGUF", 6, 70_000, "license:apache-2.0", "base_model:quantized:nova/Nova-12B", weights=12e9),
       _row("bartowski/Nova-12B-GGUF", 5, 30_000, "license:apache-2.0", "base_model:quantized:nova/Nova-12B", weights=12e9),
       _row("big/Giant-400B-GGUF", 3, 1, "license:mit", weights=400e9), _row("shop/Closed-9B-GGUF", 3, 1, "license:other", weights=9e9),
       _row("gate/Secret-9B-GGUF", 3, 1, "license:mit", weights=9e9, gated="manual"), _row("lab/Qwen4-35B-A3B-Coder-GGUF", 3, 1, "license:mit")]


@pytest.fixture
def watch(tmp_path):
    asked = []

    def lists(url):
        query = {key: values[0] for key, values in parse_qs(urlparse(url).query).items()}
        asked.append(query)
        return MINE if query.get("search") else NEW

    made = ModelWatch(lists, tmp_path / "watch.db", lambda: "qwen4-35b-a3b-abliterated:ud-q4_k_xl", memory=lambda: (8 * 10**9, 40 * 10**9))
    made.asked = asked
    return made


def test_it_finds_what_is_new_for_its_brain_and_new_models_that_fit_and_are_free(watch):
    assert watch.due(NOW) and watch.last() is None
    found = watch.look(NOW)
    assert watch.asked[0]["search"] == "Qwen4-35B-A3B"
    assert [(entry["id"], entry["what"]) for entry in found["for_my_brain"]] == [
        ("lab/Qwen4-35B-A3B-GSQ-RCO-GGUF", "a smaller form of it"), ("gufo/Qwen4-35B-A3B-DFlash2-GGUF", "a helper that drafts its words, for faster answers")]
    assert [(entry["id"], entry["size_gb"], entry["downloads"]) for entry in found["new_models"]] == [("nova/Nova-12B", 7.4, 100_000)]       # not the giant, the closed, the gated or its own family


def test_nothing_is_told_twice_and_the_next_look_is_in_a_month(watch):
    watch.look(NOW)
    assert not watch.due(NOW + timedelta(days=29)) and watch.due(NOW + timedelta(days=30))
    again = watch.look(NOW + timedelta(days=30))
    assert again["for_my_brain"] == [] and again["new_models"] == [] and told(again).startswith("Nothing new since the last look")


def test_it_says_plainly_that_nothing_was_tested_or_downloaded(watch):
    said = told(watch.look(NOW))
    assert "about 7.4 GB, licence apache-2.0, 100,000 downloads" in said and "I have tested none of these" in said and "ask before anything is downloaded" in said


@pytest.mark.parametrize("name, meant", [("qwen4-35b-a3b-abliterated:ud-q4_k_xl", "Qwen4-35B-A3B"), ("hf.co/JonathanColetti/Qwen3.8-27B-Uncensored-GGUF:Q4_K_M", "Qwen3.8-27B"),
                                         ("gemma-4-26b-a4b", "Gemma-4-26B-A4B"), ("hayat:latest", "")])
def test_the_family_of_a_local_model_is_read_from_its_name(name, meant):
    assert family(name) == meant


def test_it_is_told_after_an_absence_and_when_asked(runtime, monkeypatch, watch):  # noqa: F811
    from app.away import happenings

    assert runtime.model_watch.brain().startswith("qwen4-35b-a3b") and "model_news" in runtime.registry.names()
    watch.look(NOW)
    monkeypatch.setattr(runtime, "model_watch", watch)
    assert any("monthly look for new AI models and found 3" in line for line in happenings(runtime, NOW - timedelta(hours=8)))
    assert not any("monthly look" in line for line in happenings(runtime, NOW + timedelta(hours=8)))
