"""The labelled topic conversations on the real embedding model (HAYAT_LIVE=1, HAYAT's brain service running).

Measured 2026-12-16 with nomic-embed-text: the earlier sets stay at 1.0 with meaning; the meaning cases go from 0.81
(words) to 1.0; the meaning hold-out, scored once, from 0.833 to 0.958 (its one miss: a second bash script on the
same photos folder, close in meaning as well as in words).
"""
from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1",
                                reason="needs HAYAT_LIVE=1 and the local embedding model")


@pytest.fixture(scope="module")
def meaning():
    from app.memory.embeddings import OllamaEmbeddingProvider
    from app.topic_meaning import TopicMeaning

    found = TopicMeaning.for_provider(OllamaEmbeddingProvider("http://127.0.0.1:11435", "nomic-embed-text:latest"))
    if found is None:
        pytest.skip("nomic-embed-text is not answering on HAYAT's brain service (127.0.0.1:11435)")
    return found


@pytest.mark.parametrize("name, floor", [("CASES", 1.0), ("HOLDOUT_CASES", 1.0), ("MEANING_CASES", 1.0),
                                         ("MEANING_HOLDOUT", 0.95)])
def test_topic_conversations_with_meaning(meaning, name, floor):
    from app.evaluation import topic_cases

    result = topic_cases.run_benchmark(getattr(topic_cases, name), meaning=meaning)
    assert result["relation_accuracy"] >= floor, result["failures"]
    assert result["relation_accuracy"] >= topic_cases.run_benchmark(getattr(topic_cases, name))["relation_accuracy"]
