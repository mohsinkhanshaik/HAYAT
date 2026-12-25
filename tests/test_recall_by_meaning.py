"""A record is found by what it means, and what has nothing to do with the question is not shown (app/memory/meaning.py)."""
from __future__ import annotations

import numpy as np
import pytest

from app.memory.database import MemoryDatabase
from app.memory.meaning import ABOUT, MeaningIndex, about_the_question, share, worth_showing

#: Directions a text can point in; the words that point there. What the real embedding model does, for a few subjects.
SUBJECTS = {"car": 0, "vehicle": 0, "garage": 0, "dog": 1, "puppy": 1, "invoice": 2, "supplier": 2, "deck": 2}


class Embedder:
    name, model, version, available, dimension = "fake", "m", "1", True, 8
    identifier = "fake/m"

    def __init__(self):
        self.asked = []

    def embed_documents(self, texts):
        self.asked += texts
        vectors = []
        for text in texts:
            vector = np.full(8, 0.35)                                 # any two texts have something in common
            for word, place in SUBJECTS.items():
                if word in text.lower():
                    vector[place] += 1.0
            if vector.max() < 1:                                      # about something else entirely
                vector[3 + sum(map(ord, text)) % 5] += 2.0
            vectors.append((vector / np.linalg.norm(vector)).tolist())
        return vectors

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def _store(tmp_path, others=700):
    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    memory.embedding_provider = Embedder()
    car = memory.store_memory("semantic", "I park the car on level 3 of the Elm Street garage.", 0.5, "user")
    for index in range(others):
        memory.store_memory("episodic", f"Changed line {index} of the invoice for supplier {index % 7}.", 0.8, "task")
    return memory, car


def test_an_old_record_is_found_without_a_word_in_common(tmp_path):
    memory, car = _store(tmp_path)
    found = memory.retrieve("Where did I leave my vehicle?", limit=5)
    assert found[0]["id"] == car                                       # 700 newer and more important records came after it
    assert [item["id"] for item in worth_showing(found, "Where did I leave my vehicle?")] == [car]
    # Nobody ever said anything about a dog: the nearest five are still not about it.
    nothing = memory.retrieve("What is our puppy called?", limit=5)
    assert worth_showing(nothing, "What is our puppy called?") == []
    # Asked what it remembers, HAYAT shows what it has.
    assert len(worth_showing(nothing, "What do you remember about me?")) == len(nothing)


def test_the_index_follows_what_is_added_changed_and_forgotten(tmp_path):
    memory, car = _store(tmp_path, others=30)
    index = memory.meaning
    vector = memory.embedding_provider.embed_query("vehicle")
    assert index.nearest(vector, 3, "fake/m")[0][0] == car
    dog = memory.store_memory("semantic", "The car seat belongs to the dog.", 0.5, "user")
    second = memory.store_memory("semantic", "The new car is a vehicle for the garage.", 0.5, "user")
    assert {item[0] for item in index.nearest(vector, 3, "fake/m")} == {car, dog, second} and len(index._ids) == 33
    memory.forget([car])
    assert car not in {item[0] for item in index.nearest(vector, 40, "fake/m")} and len(index._ids) == 32
    memory.embedding_provider.version = "2"
    memory.reindex_embeddings()
    assert len(index.nearest(vector, 40, "fake/m")) == 32 == len(index._ids)
    # Another model's vectors, a question of another width and no question at all compare with nothing.
    assert index.nearest(vector, 3, "other/model") == [] == index.nearest([1.0, 2.0], 3, "fake/m") == index.nearest(None, 3, "fake/m")


def test_a_broken_vector_is_left_out(tmp_path):
    memory, car = _store(tmp_path, others=3)
    with memory.connect() as db:
        db.execute("UPDATE memory_neural_vectors SET vector_json='[1, 2' WHERE memory_id=?", (car,))
    fresh = MeaningIndex(memory.connect, "memory_neural_vectors", "memory_id")
    assert car not in {item[0] for item in fresh.nearest([1.0] * 8, 10, "fake/m")} and len(fresh._ids) == 3


def test_what_counts_as_a_match():
    assert share(0.45) == 0.0 and share(0.6) == pytest.approx(0.5) and share(0.9) == 1.0
    by = lambda **said: {"id": 1, "retrieval": {"neural_available": True, "neural": 0.4, "lexical": 0.0, "entity": 0.0, **said}}  # noqa: E731
    assert about_the_question(by(neural=ABOUT)) and about_the_question(by(lexical=0.7)) and about_the_question(by(neural=0.52, entity=1.0))
    assert not about_the_question(by(neural=0.52)) and not about_the_question(by(lexical=0.3)) and not about_the_question(by(entity=1.0))
    # Without the embedding model words decide; a record that says nothing of how it was found is kept.
    assert about_the_question(by(neural_available=False, lexical=0.1)) and not about_the_question(by(neural_available=False))
    assert about_the_question({"id": 1, "content": "x"})
    # What came along with a record is shown when that record is.
    seed, linked = by(neural=0.7), {"id": 2, "retrieval": {"relation": "caused_by", "seed_id": 1}}
    assert worth_showing([seed, linked], "q") == [seed, linked] and worth_showing([by(), linked], "q") == []


def test_words_that_only_put_a_question_together_match_nothing(tmp_path):
    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    mine = memory.store_memory("semantic", "My favourite place to be is where my friends are.", 0.5, "user")
    boat = memory.store_memory("semantic", "The boat lies in the harbour.", 0.5, "user")
    for index in range(20):
        memory.store_memory("episodic", f"Report {index} sent.", 0.5, "task")
    ranked = [item["id"] for item in memory.retrieve("Where is my boat?", limit=5)]
    assert ranked[0] == boat and memory.retrieve("Where is my boat?", limit=1)[0]["retrieval"]["lexical"] == 1.0
    assert mine not in ranked or ranked.index(mine) > 0


def test_the_wider_index_finds_by_meaning_too(tmp_path):
    from app.memory.retrieval import RetrievalIndex

    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    index = RetrievalIndex(memory, Embedder(), project_root=tmp_path)
    index.upsert("project_document", "a", "parking.md", "Notes on the car and the garage on Elm Street.")
    for number in range(300):
        index.upsert("project_document", f"n{number}", f"n{number}.md", f"Invoice number {number} from the supplier.", importance=0.9)
    found = index.search("Where did I leave my vehicle?", limit=5)
    assert found[0]["title"] == "parking.md" and [item["title"] for item in worth_showing(found, "Where did I leave my vehicle?")] == ["parking.md"]


def test_the_cases_ask_in_other_words():
    from app.evaluation.recall_cases import CASES, NEVER_SAID, SEALED, filler
    from app.memory.database import FRAME_WORDS, tokenize

    assert len(CASES) == 30 and len(SEALED) == 20 and len(NEVER_SAID) == 20 and len({q for _s, q in CASES + SEALED}) == 50
    for said, asked in CASES:
        shared = (set(tokenize(said)) & set(tokenize(asked))) - FRAME_WORDS
        assert len(shared) <= 1, (said, asked, shared)
    assert filler(20) == filler(20) and len(filler(20)) == 20
