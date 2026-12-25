"""Recall in other words, measured with the real embedding model (app/evaluation/recall_cases.py).

    $env:HAYAT_LIVE = 1; $env:OLLAMA_BASE_URL = "http://127.0.0.1:11435"
    pytest -s tests/test_live_recall.py            # HAYAT_RECALL_SET=dev|sealed, HAYAT_RECALL_OTHERS=600

It fills a store of its own; the owner's memory is not read."""
from __future__ import annotations

import json
import os
import time

import pytest

from app.evaluation import recall_cases

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="needs the running embedding model (HAYAT_LIVE=1)")


def test_what_was_said_is_found_when_asked_in_other_words(tmp_path):
    from app.memory.database import MemoryDatabase
    from app.memory.embeddings import OllamaEmbeddingProvider

    which = os.environ.get("HAYAT_RECALL_SET", "dev")
    cases = recall_cases.SEALED if which == "sealed" else recall_cases.CASES
    provider = OllamaEmbeddingProvider(os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"), "nomic-embed-text")
    if not provider.available:
        pytest.skip("nomic-embed-text is not installed")
    memory = MemoryDatabase(tmp_path / "recall.db")
    memory.initialize()
    memory.embedding_provider = provider
    started = time.perf_counter()
    ids = recall_cases.fill(memory, cases, int(os.environ.get("HAYAT_RECALL_OTHERS", "600")))
    filled = time.perf_counter() - started
    memory.reindex_embeddings()
    from app.memory.meaning import worth_showing

    report = recall_cases.measure(lambda question, limit: worth_showing(memory.retrieve(question, limit=limit), question), ids, cases)
    print("\n[recall]", which, json.dumps({**report, "filled_in_s": round(filled, 1)}, indent=1))
    assert report["questions"] == len(cases)
