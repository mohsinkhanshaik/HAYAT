""""Find a smaller AI model for coding" (app/models/model_search.py): from Hugging Face's own list, never from the brain's memory."""
from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from app.intent.router import IntentRouter
from app.models.model_search import ModelSearch, model_search_request, report_lines
from app.session import SessionState

GB = 1 << 30


@pytest.mark.parametrize(("text", "arguments"), [
    ("Find a smaller AI model for coding", {"purpose": "coding", "small": True}), ("which local model is best for looking at pictures?", {"purpose": "looking at pictures"}), ("recommend an open source model for Arabic", {"purpose": "arabic"}),
    ("find me an uncensored model", {"purpose": "answering without refusals"}), ("what are the best local LLMs for maths?", {"purpose": "maths"}), ("suggest a vision model that fits my graphics card", {"purpose": "looking at pictures", "small": True}),
    ("find an AI model for legal contracts", {"purpose": "legal contracts"}), ("hey hayat, can you find a fast ai model for writing stories?", {"purpose": "writing", "small": True}),
])
def test_how_people_ask(text, arguments):
    assert model_search_request(text) == arguments
    assert IntentRouter(None).route(text, SessionState()).entities["plain_steps"] == [("find_models_for", arguments)]


@pytest.mark.parametrize("text", ["find a model for my bathroom", "install qwen2.5-coder:7b", "which model are you?", "find the model qwen2.5-coder 7b", "what is a language model?", "show me the business model of Netflix", "which model of car is best for snow?",
                                  "find a role model for kids", "is there a new AI model?"])
def test_other_models(text):
    assert model_search_request(text) is None


def _row(name: str, weights: float, downloads: int, *tags: str, **more) -> dict:
    return {"id": name, "gguf": {"total": weights, "context_length": 32768}, "downloads": downloads, "lastModified": "2026-11-20T10:00:00Z", "tags": list(tags), "gated": False, **more}


ROWS = [_row("unsloth/Coder-7B-Instruct-GGUF", 7.6e9, 400_000, "base_model:quantized:Qwen/Coder-7B-Instruct", "license:apache-2.0"), _row("bartowski/Coder-7B-Instruct-GGUF", 7.6e9, 300_000, "base_model:quantized:Qwen/Coder-7B-Instruct", "license:apache-2.0"),
        _row("someone/Coder-7B-Instruct-abliterated-GGUF", 7.6e9, 50_000, "base_model:quantized:Qwen/Coder-7B-Instruct"), _row("maker/Big-Coder-35B-GGUF", 1e9, 900_000, "license:mit"),
        _row("maker/Huge-Coder-480B-GGUF", 480e9, 999_999), _row("maker/Closed-1B-GGUF", 1e9, 999_999, gated="auto"), {"id": "maker/no-numbers"}]


def _search(rows=ROWS, card=8 * GB, main=40 * GB):
    asked: list[str] = []
    return ModelSearch(lambda url: asked.append(url) or rows, memory=lambda: (card, main)), asked


def test_copies_of_one_model_are_one_and_what_does_not_fit_is_left_out():
    search, asked = _search()
    found = search.find("coding", small=True)
    query = parse_qs(urlsplit(asked[0]).query)
    assert query["search"] == ["coder"] and query["filter"] == ["gguf"] and query["pipeline_tag"] == ["text-generation"] and query["sort"] == ["downloads"]
    assert [(row["name"], row["downloads_30_days"]) for row in found["models"]] == [("Coder-7B-Instruct", 700_000), ("Coder-7B-Instruct-abliterated", 50_000)]        # the altered one is a model of its own
    assert found["models"][0] == {**found["models"][0], "maker": "Qwen", "copy": "unsloth/Coder-7B-Instruct-GGUF", "size_gb": 4.7, "licence": "apache-2.0", "fits": "graphics card"}


def test_a_size_in_the_name_wins_over_a_helper_file():
    models = {row["name"]: row for row in _search()[0].find("coding")["models"]}
    assert models["Big-Coder-35B"]["size_gb"] == 21.5 and models["Big-Coder-35B"]["fits"] != "graphics card" and "Huge-Coder-480B" not in models


def test_a_language_and_an_unknown_purpose():
    search, asked = _search()
    search.find("arabic")
    search.find("legal contracts")
    assert parse_qs(urlsplit(asked[0]).query)["search"] == ["arabic"] and parse_qs(urlsplit(asked[1]).query)["search"] == ["instruct"]


def test_the_reply_says_what_is_known_and_what_is_not():
    text = report_lines(_search()[0].find("coding", small=True))
    assert text.startswith("Small models for coding that fit on your graphics card (it has 9 GB), the most used first:\n\n1. **Coder-7B-Instruct** by Qwen: about 4.7 GB, licence apache-2.0, 700,000 downloads in 30 days, last changed 2026-11-20")
    assert "Many downloads don't prove that a model is good: I haven't tested these here." in text and "ask before anything is downloaded" in text and "hf.co/unsloth/Coder-7B-Instruct-GGUF" in text
    assert "no licence named" in text and text.endswith("Source: https://huggingface.co/models?library=gguf")
    assert report_lines(_search(rows=[])[0].find("maths")) == "I found no model for maths on Hugging Face that fits this computer."


def test_an_answer_that_is_no_list_is_an_error():
    with pytest.raises(ValueError, match="no list of models"):
        _search(rows={"error": "x"})[0].find("coding")


def test_in_the_chat():
    from app.models.model_search import register_model_search_tools
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        runtime.registry._tools.pop("find_models_for")
        register_model_search_tools(runtime.registry, _search()[0])
        assert runtime.assistant.handle("Find a smaller AI model for coding").response.display_text.startswith("Small models for coding that fit on your graphics card")
    finally:
        runtime.close()
