"""Recall reuses each memory's text features between queries without ever changing what it returns."""
from __future__ import annotations

import sqlite3

import pytest

from app.memory import database
from app.memory.database import MemoryDatabase, clear_feature_cache


@pytest.fixture()
def memory(tmp_path):
    clear_feature_cache()
    store = MemoryDatabase(tmp_path / "memory.db")
    store.initialize()
    for text in ("Project Atlas ships through the Zephyr deployment gate on Fridays.",
                 "Mohsin's sister prefers green tea over coffee.",
                 "The wallet desk keeps a tax pot of twenty percent.",
                 "Arabic lesson seven covers the sun letters and the definite article.",
                 "Bitcoin price alerts fire when the move passes five percent."):
        store.store_memory("semantic", text, 0.7, "test")
    yield store
    clear_feature_cache()


QUERIES = ("Zephyr gate", "what does my sister drink", "tax pot", "sun letters", "bitcoin alert", "Atlas")


def ranked(store, query):
    return [(row["id"], row["relevance"]) for row in store.retrieve(query, limit=5)]


def test_a_warm_cache_returns_exactly_what_a_cold_one_does(memory):
    cold = {query: ranked(memory, query) for query in QUERIES}
    warm = {query: ranked(memory, query) for query in QUERIES}
    clear_feature_cache()
    again = {query: ranked(memory, query) for query in QUERIES}
    assert cold == warm == again
    assert cold["Zephyr gate"] and cold["tax pot"]


def test_each_memory_is_tokenised_once_however_often_it_is_recalled(memory, monkeypatch):
    calls = []
    real = database.tokenize
    monkeypatch.setattr(database, "tokenize", lambda text: calls.append(text) or real(text))
    for _ in range(3):
        for query in QUERIES:
            memory.retrieve(query, limit=5)
    stored = [text for text in calls if len(text) > 40]          # the memories, not the short queries
    assert len(stored) == len(set(stored)) == 5


def test_edited_content_gets_fresh_features_and_tampered_content_stays_out(memory):
    ranked(memory, "green tea")                                  # caches the sister memory's features
    db = sqlite3.connect(memory.path)
    row_id = db.execute("SELECT id FROM memories WHERE content LIKE '%green tea%'").fetchone()[0]
    edited = "Mohsin's sister now drinks matcha every morning."
    db.execute("UPDATE memories SET content=?, content_digest=? WHERE id=?",
               (edited, database._memory_digest(edited), row_id))
    db.commit()
    assert row_id in [item for item, _ in ranked(memory, "matcha morning")]
    db.execute("UPDATE memories SET content=? WHERE id=?", ("planted text about matcha", row_id))   # digest not updated
    db.commit()
    db.close()
    assert row_id not in [item for item, _ in ranked(memory, "matcha morning")]


def test_the_cache_stays_within_its_limits(memory, monkeypatch):
    monkeypatch.setattr(database, "FEATURE_CACHE_LIMIT", 3)
    for query in QUERIES:
        memory.retrieve(query, limit=5)
    assert len(database._FEATURES) <= 3
    clear_feature_cache()
    monkeypatch.setattr(database, "FEATURE_CACHE_LIMIT", 6_000)
    monkeypatch.setattr(database, "FEATURE_WORD_BUDGET", 20)            # about two short memories' worth of words
    for query in QUERIES:
        memory.retrieve(query, limit=5)
    held = sum(len(tokens) for tokens, _names, _vector in database._FEATURES.values())
    assert held == database._held["words"] <= 20 and database._FEATURES
