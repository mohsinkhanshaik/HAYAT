"""Named users of what was asked about stay in a reply only when HAYAT holds something that says so.

The case that started it (hard probe, 2026-12-15): the Merkle mountain range answer was right about the structure and
named users it does not have ("projects like Sia Skynet, Monero's confidential transaction commitments", "(e.g.,
Monero's output commitment scheme, CKB's cell inventory)"). Every other reply here is made up for the test.
"""
from __future__ import annotations

import time

import pytest

from app.named_examples import OFFER, asks_for_examples, check, subject_of, together

MMR_QUESTION = "Explain what a Merkle mountain range is and when you'd use one instead of a Merkle tree."
#: The 2026-12-15 answer, shortened: its structure part, its "Use an MMR when" list and its "Real-World Context".
MMR_ANSWER = """What a Merkle Mountain Range (MMR) Is

A Merkle Mountain Range is an append-only data structure that combines the properties of a hash tree with the ability to grow dynamically without needing to know the final size in advance. Think of it as a forest of perfect binary trees ("mountains") rather than one single tree.

How It Works:
1. The "Mountains": When you append items, they form complete binary subtrees.
2. No Rebalancing: Unlike a standard Merkle tree, MMRs allow you to simply stack new trees next to existing ones.

✅ Use an MMR when:

1. You have an append-only log: You are constantly adding new transactions, blocks, or records and never deleting old ones (e.g., Monero's output commitment scheme, CKB's cell inventory).
2. The dataset size is unknown upfront: You want to start hashing immediately without pre-allocating space.
4. You want forward-security properties: Older peaks don't change when new data arrives. This property is closely related to polynomial commitment schemes (e.g., Kate-Zaverucha-Goldberg) used in many protocols.

❌ Stick with a Standard Merkle Tree when:

2. You need frequent deletions/modifications: a standard tree (or authenticated dictionary like a Merkle Patricia Trie) handles this better. Note that Ethereum uses Merkle Patricia Tries for storage proofs.

Real-World Context

MMRs gained prominence through projects like Sia Skynet, Monero's confidential transaction commitments, and various blockchain scalability efforts because they solve the "growing accumulator" problem elegantly. Bitcoin uses standard Merkle trees for SPV transaction inclusion proofs; it does not use MMRs directly, though the concept appears in related blockchain designs such as CKB. Verkle trees represent a different cryptographic construction entirely.

If your use case involves streaming data that only grows, choose MMR."""


def nothing(names, terms):
    """A knowledge store that backs nothing: the sandbox's, and a new installation's."""
    return set()


def backing(*names):
    def support(asked, terms):
        return {name for name in asked if name in names}
    return support


# ------------------------------------------------------------------------------------------ the 2026-12-15 answer


def test_the_merkle_mountain_range_answer_no_longer_names_users_nothing_backs():
    result = check(MMR_ANSWER, MMR_QUESTION, nothing)
    assert result.subject == "Merkle mountain range"
    assert set(result.left_out) == {"Monero", "Sia Skynet", "CKB"}
    for name in ("Monero", "Sia Skynet", "Skynet", "CKB"):
        assert name not in result.text
    # The explanation itself is all still there.
    for kept in ("A Merkle Mountain Range is an append-only data structure", "No Rebalancing",
                 "You have an append-only log: You are constantly adding new transactions, blocks, or records and "
                 "never deleting old ones.",
                 "Bitcoin uses standard Merkle trees for SPV transaction inclusion proofs; it does not use MMRs "
                 "directly, though the concept appears in related blockchain designs.",
                 "Note that Ethereum uses Merkle Patricia Tries", "Verkle trees represent",
                 "Real-World Context", "If your use case involves streaming data that only grows, choose MMR."):
        assert kept in result.text, kept
    assert "gained prominence" not in result.text
    # One plain line says so and offers the search; "yes" asks who uses it.
    assert result.text.endswith("I've left out the examples I'd have given of who uses a Merkle mountain range: "
                                "nothing I've read backs them up. " + OFFER)
    assert result.search == "Which projects use a Merkle mountain range?"


def test_a_claimed_link_between_two_concepts_is_not_a_named_user_and_stays():
    # Known limit: "closely related to polynomial commitment schemes (e.g., Kate-Zaverucha-Goldberg)" names an
    # instance of a kind of scheme, not a user of the subject, so this check leaves it alone.
    result = check(MMR_ANSWER, MMR_QUESTION, nothing)
    assert "polynomial commitment schemes (e.g., Kate-Zaverucha-Goldberg)" in result.text


def test_users_the_knowledge_store_backs_stay_and_only_the_others_go():
    answer = ("A Merkle mountain range (MMR) is an append-only accumulator. Grin and Monero use MMRs to commit to "
              "every output. MMRs are used in Grin, Beam and Monero. It suits logs that only grow (e.g., Grin's "
              "output set, Monero's ring signatures).")
    result = check(answer, "What is a Merkle mountain range?", backing("Grin", "Beam"))
    assert result.kept == ["Grin", "Beam"] and result.left_out == ["Monero"]
    assert "Grin uses MMRs to commit to every output." in result.text
    assert "MMRs are used in Grin and Beam." in result.text
    assert "(e.g., Grin's output set)" in result.text
    assert "Monero" not in result.text
    assert result.text.endswith("I've left out other examples I'd have given: nothing I've read backs them up. "
                                + OFFER)


def test_the_users_the_live_probe_of_16_december_invented_are_left_out_too():
    # Asked the same question again on 16 December, the brain named another user it does not have: EIP-4844 uses KZG
    # commitments, not a Merkle mountain range.
    answer = ("A Merkle Mountain Range (MMR) is a cryptographic accumulator built from complete binary trees.\n\n"
              "Use an MMR when:\n\n"
              "✅ Blockchain transaction logs — Some blockchain systems use MMRs to commit to all transactions in a "
              "block. For example, certain Ethereum clients have adopted MMR-like structures (e.g., with EIP-4844 "
              "blob transactions), though Ethereum historically used Merkle Patricia Tries and Bitcoin uses standard "
              "binary Merkle trees for its block headers.\n\n"
              "✅ Certificate transparency logs — Append-only audit trails.")
    result = check(answer, MMR_QUESTION, nothing)
    assert result.left_out == ["Ethereum"]
    assert "Some blockchain systems use MMRs to commit to all transactions in a block." in result.text
    assert "EIP-4844" not in result.text and "Ethereum" not in result.text
    assert "✅ Certificate transparency logs — Append-only audit trails." in result.text


def test_a_bracket_of_names_under_common_uses_loses_the_unbacked_ones():
    # "What is a Bloom filter?" (live probe, 2026-12-16): "Network protocols (BGP, Bitcoin - ...)" under "Common uses:".
    answer = ("A Bloom filter is a space-efficient probabilistic data structure.\n\n"
              "Common uses:\n"
              "- Database caching (avoid disk lookups for missing keys)\n"
              "- Network protocols (BGP, Bitcoin - avoid querying peers for unknown transactions)\n"
              "- Spell checkers")
    result = check(answer, "What is a Bloom filter?", nothing)
    assert result.left_out == ["Bitcoin"]
    assert "- Network protocols (BGP - avoid querying peers for unknown transactions)" in result.text
    assert "- Database caching (avoid disk lookups for missing keys)" in result.text
    assert check(answer, "What is a Bloom filter?", backing("Bitcoin")).text == answer


def test_common_uses_run_into_the_line_before_still_lead_the_list():
    # The quick reply of 16 December ran its lines together: "Common uses:" ended a numbered step.
    answer = ("A Bloom filter is a space-efficient probabilistic data structure. How it works:\n"
              "1. You have a bit array of size m\n"
              "2. To check membership: verify all k bit positions are 1 Common uses:\n"
              "- Database caching (avoid disk lookups for missing keys)\n"
              "- Network protocols (BGP, Bitcoin - avoid querying peers for unknown transactions)\n"
              "- Spell checkers")
    result = check(answer, "What is a Bloom filter?", nothing)
    assert result.left_out == ["Bitcoin"] and "Bitcoin" not in result.text


def test_a_name_before_what_of_it_uses_the_subject_keeps_the_verb_as_it_was():
    answer = ("A Merkle mountain range (MMR) is an append-only accumulator. Grin and Monero wallets have adopted MMRs "
              "for syncing.")
    result = check(answer, "What is a Merkle mountain range?", backing("Grin"))
    assert "Grin wallets have adopted MMRs for syncing." in result.text


def test_nothing_changes_when_every_named_user_is_backed():
    answer = "A Merkle mountain range (MMR) is an append-only accumulator. Grin uses an MMR for its output set."
    result = check(answer, "What is a Merkle mountain range?", backing("Grin"))
    assert result.text == answer and result.kept == ["Grin"] and not result.changed


# ------------------------------------------------------------------------------------- how the names are left out


@pytest.mark.parametrize("sentence, after", [
    ("Several blockchains, including Grin and Beam, use MMRs for their output sets.",
     "Several blockchains use MMRs for their output sets."),
    ("The idea also shows up in light-client designs such as Nervos CKB.",
     "The idea also shows up in light-client designs."),
    ("An MMR keeps every leaf (used by chains such as Grin).", "An MMR keeps every leaf."),
])
def test_a_list_or_an_aside_goes_and_its_sentence_stays(sentence, after):
    answer = "A Merkle mountain range (MMR) is an append-only accumulator of hashes. " + sentence
    result = check(answer, "What is a Merkle mountain range?", nothing)
    assert after in result.text and result.left_out


def test_a_sentence_that_only_says_who_uses_it_goes_with_the_one_leaning_on_it():
    answer = ("A Merkle mountain range (MMR) is an append-only accumulator of hashes.\n\n"
              "Monero stores its outputs in an MMR. This lets its wallets sync faster. Appends never touch old peaks.")
    result = check(answer, "What is a Merkle mountain range?", nothing)
    assert "Monero" not in result.text and "This lets its wallets" not in result.text
    assert "Appends never touch old peaks." in result.text


def test_a_list_of_users_under_a_line_about_them_loses_its_unbacked_items():
    answer = ("A skip list is a layered linked list with fast search.\n\n"
              "Notable projects that use skip lists:\n"
              "- Redis: sorted sets are skip lists.\n"
              "- Kestrel DB: keeps its index in one.\n\n"
              "They are simpler to write than balanced trees.")
    result = check(answer, "What is a skip list?", backing("Redis"))
    assert "- Redis: sorted sets are skip lists." in result.text
    assert "Kestrel" not in result.text and "Notable projects that use skip lists:" in result.text


def test_a_lead_line_goes_when_every_item_under_it_went():
    answer = ("A skip list is a layered linked list with fast search.\n\n"
              "Notable projects that use skip lists:\n"
              "- Kestrel DB: keeps its index in one.\n"
              "- Lumen Cache: orders keys with one.\n\n"
              "They are simpler to write than balanced trees.")
    result = check(answer, "What is a skip list?", nothing)
    assert "Notable projects" not in result.text and "Kestrel" not in result.text
    assert "They are simpler to write than balanced trees." in result.text


# ------------------------------------------------------------------------------------- what is never touched


@pytest.mark.parametrize("question, answer", [
    # A comparison's other side, a non-user and a contrast are not users of the subject.
    ("What is a Merkle mountain range?",
     "A Merkle mountain range (MMR) is an append-only accumulator. Bitcoin uses standard Merkle trees, and it does not "
     "use MMRs. Unlike Monero, which never used them, light clients benefit."),
    # Instances of a kind, written as a concept's name.
    ("What is a hash function?",
     "A hash function maps data to a fixed-size digest. Hash functions such as SHA-256 and BLAKE3 are fast, and "
     "Bloom filters and Verkle trees are built from them."),
    # A sentence that is not about the subject: recommendations, tools for something else.
    ("What is a Merkle mountain range?",
     "A Merkle mountain range (MMR) is an append-only accumulator. To learn more, read tutorials on platforms like "
     "Coursera or Udemy."),
    # A capital at the start of a sentence proves nothing: "Developers" are not a project.
    ("What is a Merkle mountain range?",
     "A Merkle mountain range (MMR) is an append-only accumulator. Developers use MMRs when a log only grows."),
    # Code is code.
    ("How does Rust's Pin work?",
     "Pin keeps a value from moving.\n\n```rust\n// Tokio uses Pin here\nlet fut = Box::pin(work());\n```"),
])
def test_ordinary_replies_are_left_as_they_are(question, answer):
    calls = []

    def support(names, terms):
        calls.append(names)
        return set()

    result = check(answer, question, support)
    assert result.text == answer and not result.changed
    assert not calls, "nothing to look up, so nothing is looked up"


def test_the_direct_answer_and_a_definition_never_go_whole():
    first = check("Monero stores its outputs in an MMR, an append-only accumulator of hashes. Peaks never change.",
                  "What is an MMR?", nothing)
    assert first.text.startswith("Monero stores its outputs in an MMR, an append-only accumulator of hashes.")
    assert not first.left_out                     # it stays, so it is not reported as left out
    defined = ("A decorator wraps a function to add behaviour.\n\nIn Python, a decorator is a function that takes a "
               "function. Flask uses decorators for its routes.")
    result = check(defined, "What is a decorator?", nothing)
    assert "In Python, a decorator is a function that takes a function." in result.text
    assert "Flask" not in result.text and result.left_out == ["Flask"]


def test_a_note_in_brackets_is_not_a_list_of_users():
    # From the replay over stored replies: "(Estimated)" and a laptop's name in brackets, under a line naming the
    # subject, were read as users. Made up here in the same shape.
    answer = ("Peak throughput is the most work a system can finish per second.\n\n"
              "Peak throughput by machine:\n"
              "- Desktop (Estimated): about 40 requests per second.\n"
              "- On this laptop (Ryzen 7 Laptop CPU) peak throughput is lower.")
    assert check(answer, "What is peak throughput?", nothing).text == answer


def test_half_a_name_is_not_the_subject():
    """"What is the Rosetta Stone?" ended "I've left out the examples I'd have given of who uses the Rosetta" (22 December 2026)."""
    reply = "A stele inscribed in 196 BC, found at Rosetta by French soldiers. The Rosetta is used by companies like Pearson."
    assert subject_of("What is the Rosetta Stone?", reply) is None and subject_of("what is the rosetta stone?", reply) is None
    assert check(reply, "What is the Rosetta Stone?", lambda names, terms: []).text == reply
    assert subject_of("How does Kafka guarantee the order?", "Kafka keeps the order within a partition.").phrase == "Kafka"
    assert subject_of("what is recursion in programming?", "Recursion is a function calling itself.").phrase == "recursion"
    assert subject_of("When would you use Redis Streams?", "Redis is fast.") is None


@pytest.mark.parametrize("question", [
    "plan a picnic in a park for 6 people",
    "What's 15% of 80?",
    "how do I start freelancing with $300?",
    "Take a screenshot and tell me what is on my screen.",
    "explain about what you learned and how it aligns with our previous chat",
    "Can you check my calendar for tomorrow?",
])
def test_requests_that_explain_no_one_subject_are_not_read(question):
    answer = "Use platforms like Upwork or Fiverr, and tools like Notion (e.g., Acme Corp's planner)."
    assert check(answer, question, nothing).text == answer


def test_names_the_owner_brought_up_are_his_not_the_brains():
    answer = ("A Merkle mountain range (MMR) is an append-only accumulator. Grin uses MMRs for its outputs, and "
              "Acme Ledger uses MMRs too.")
    result = check(answer, "What is a Merkle mountain range, and is it what Grin uses?", nothing,
                   context="I read that Acme Ledger switched to one last year.")
    assert result.text == answer and not result.changed


def test_names_asked_for_are_kept_and_marked_plainly():
    question = "Which projects use Merkle mountain ranges?"
    answer = "Merkle mountain ranges (MMRs) are used by Grin, Beam and Monero for their output commitments."
    assert asks_for_examples(question)
    result = check(answer, "What are Merkle mountain ranges, and which projects use them?", backing("Grin"))
    assert result.marked == ["Beam", "Monero"] and not result.left_out
    assert result.text.startswith("Nothing I've read backs these names up, so treat them as unverified: Beam and "
                                  "Monero.")
    assert answer in result.text and result.text.endswith(OFFER)


def test_a_failed_lookup_never_costs_the_reply():
    def broken(names, terms):
        raise RuntimeError("store locked")

    result = check(MMR_ANSWER, MMR_QUESTION, broken)
    assert result.text == MMR_ANSWER and not result.changed


# ---------------------------------------------------------------------------------------------------- the subject


@pytest.mark.parametrize("question, answer, subject, terms", [
    (MMR_QUESTION, MMR_ANSWER, "Merkle mountain range", {"merkle mountain ranges", "mmr", "mmrs"}),
    ("How does a Bloom filter avoid false negatives?", "A Bloom filter sets k bits per item.", "Bloom filter",
     {"bloom filters"}),
    ("How does Rust's Pin work and why do async futures need it?", "A `Pin<P>` wraps a pointer. Pin stops moves.",
     "Rust's Pin", {"pin", "pins"}),
    ("what is an MMR?", "A Merkle Mountain Range (MMR) is a list of perfect trees.", "MMR",
     {"merkle mountain range"}),
    ("Can you explain CRDTs?", "CRDTs are data types that merge without conflicts.", "CRDTs", {"crdt"}),
])
def test_the_subject_is_what_the_question_asks_about_as_the_answer_says_it(question, answer, subject, terms):
    found = subject_of(question, answer)
    assert found is not None and found.phrase == subject
    assert terms <= set(found.terms)


def test_a_subject_the_answer_never_names_is_no_subject():
    assert subject_of("What is a quokka-tree?", "It's a structure for logs.") is None


# --------------------------------------------------------------------------------------------- what backs a name


def test_a_name_is_backed_by_a_sentence_that_says_it_with_the_subject_and_not_as_a_contrast():
    text = ("Grin keeps every output in a Merkle Mountain Range. Monero is a privacy coin. Unlike Monero, Beam also "
            "uses an MMR. Polkadot does not use MMRs for storage. The Sia network stores files; Skynet ran on Sia.")
    found = together(text, ["Grin", "Monero", "Beam", "Polkadot", "Sia Skynet"],
                     ["merkle mountain range", "mmr", "mmrs"])
    assert found == {"Grin", "Beam"}


def test_a_name_of_several_words_is_backed_when_its_words_are_said_with_the_subject():
    assert together("Open Timestamps anchors its MMR peaks in Bitcoin.", ["Open Timestamps"], ["mmr"]) == {
        "Open Timestamps"}


def test_the_knowledge_store_backs_a_name_from_any_of_its_records(tmp_path):
    from app.research.knowledge import KnowledgeStore

    store = KnowledgeStore(tmp_path / "knowledge.db")
    store.initialize()
    with store.connect() as db:
        db.execute("INSERT INTO research_runs(id,query,started_at,completed_at,level,complete,stop_reason,confidence,"
                   "answer,metrics_json,errors_json) VALUES('r1','mmr','t','t','normal',1,'done',0.9,'','{}','[]')")
        db.execute("INSERT INTO claims(id,claim_text,claim_type,confidence,status,created_at,updated_at,topic,"
                   "entities_json,keywords_json,scope,run_id,vector_json) VALUES('c1','Grin commits to outputs with "
                   "a Merkle mountain range.','fact',0.9,'SUPPORTED','t','t','mmr','[]','[]','','r1','[]')")
        db.execute("INSERT INTO claims(id,claim_text,claim_type,confidence,status,created_at,updated_at,topic,"
                   "entities_json,keywords_json,scope,run_id,vector_json) VALUES('c2','Monero uses a Merkle "
                   "mountain range.','fact',0.2,'UNVERIFIED','t','t','mmr','[]','[]','','r1','[]')")
        db.execute("INSERT INTO sources(canonical_url,final_url,title,domain,retrieved_at,content_hash,content_type,"
                   "quality,metadata_json,excerpt) VALUES('u','u','Beam docs','example.org','t','h','text/html',0.8,"
                   "'{}','Beam stores its kernels in an MMR so that light clients can sync quickly.')")
    found = store.names_near(["Grin", "Beam", "Monero", "Sia Skynet"], ["merkle mountain range", "mmr"])
    assert found == {"Grin", "Beam"}             # an unverified claim backs nothing
    assert store.names_near([], ["mmr"]) == set() and store.names_near(["Grin"], []) == set()


def test_a_page_title_backs_the_name_it_carries(tmp_path):
    from app.research.knowledge import KnowledgeStore

    store = KnowledgeStore(tmp_path / "knowledge.db")
    store.initialize()
    with store.connect() as db:
        db.execute("INSERT INTO sources(canonical_url,final_url,title,domain,retrieved_at,content_hash,content_type,"
                   "quality,metadata_json,excerpt) VALUES('u','u','Merkle Mountain Ranges | Herodotus Docs',"
                   "'example.org','t','h','text/html',0.8,'{}','An accumulator of block hashes for light clients.')")
    assert store.names_near(["Herodotus", "Monero"], ["merkle mountain ranges", "mmr"]) == {"Herodotus"}


def test_a_store_without_the_tables_backs_nothing_and_does_not_fail(tmp_path):
    from app.research.knowledge import KnowledgeStore

    assert KnowledgeStore(tmp_path / "empty.db").names_near(["Grin"], ["mmr"]) == set()


# ------------------------------------------------------------------------------------------------------- speed


def test_the_check_takes_milliseconds_and_a_reply_without_examples_looks_nothing_up():
    long_answer = (MMR_ANSWER + "\n\n") * 12           # about 6,000 words
    started = time.perf_counter()
    check(long_answer, MMR_QUESTION, nothing)
    assert time.perf_counter() - started < 1.0
    calls = []
    plain = "A Merkle mountain range (MMR) is an append-only accumulator. " * 40
    check(plain, MMR_QUESTION, lambda names, terms: calls.append(names) or set())
    assert not calls


# ---------------------------------------------------------------------------------- in the conversation service


class _SameAnswer:
    """A brain that answers every call with the same text."""
    name, model = "test", "fixture"

    def __init__(self, text):
        self.text = text
        self.calls = 0

    def generate(self, messages, **kwargs):
        from app.models.base import ModelResponse

        self.calls += 1
        return ModelResponse(self.text, self.model, self.name)


def _service(tmp_path, answer):
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase

    memory = MemoryDatabase(tmp_path / "chat.db")
    memory.initialize()
    chat = ConversationService(_SameAnswer(answer), memory, "examples")
    chat.example_support = nothing
    return chat, memory


def test_the_reply_shown_and_kept_has_the_unbacked_users_left_out(tmp_path):
    chat, memory = _service(tmp_path, MMR_ANSWER)
    reply = chat.reply(MMR_QUESTION)
    assert "Monero" not in reply and "Sia Skynet" not in reply and reply.endswith(OFFER)
    assert chat.last_examples is not None and chat.last_examples.search == "Which projects use a Merkle mountain range?"
    row = memory.conversation_history("examples", 2)[-1]
    assert row["content"] == reply                     # the next turn reads what was shown
    import json

    metadata = row.get("metadata") or {}
    metadata = json.loads(metadata) if isinstance(metadata, str) else metadata
    assert set(metadata["named_examples"]["left_out"]) == {"Monero", "Sia Skynet", "CKB"}


def test_a_coding_request_is_not_read(tmp_path):
    chat, _ = _service(tmp_path, MMR_ANSWER)
    assert "Monero" in chat.reply(MMR_QUESTION, capability="coding")
    assert chat.last_examples is None


def test_a_short_question_answered_at_quick_speed_is_read(tmp_path):
    # "What is a Bloom filter?" is quick by its length, and its answer named users (live probe, 2026-12-16).
    answer = ("A Bloom filter is a space-efficient probabilistic data structure.\n\nCommon uses:\n"
              "- Network protocols (BGP, Bitcoin - avoid querying peers for unknown transactions)")
    chat, _ = _service(tmp_path, answer)
    reply = chat.reply("What is a Bloom filter?", ["FAST"])
    assert "Bitcoin" not in reply and chat.last_examples.left_out == ["Bitcoin"]


def test_yes_to_the_offer_searches_who_uses_the_subject():
    from types import SimpleNamespace

    from app.assistant import AssistantService
    from app.named_examples import ExampleCheck

    session = SimpleNamespace(pending_offer=None)
    examples = ExampleCheck("...", subject="Merkle mountain range", left_out=["Monero"],
                            search="Which projects use a Merkle mountain range?")
    service = SimpleNamespace(runtime=SimpleNamespace(session=session, conversation=SimpleNamespace(
        last_examples=examples)), _OFFERS_SEARCH=AssistantService._OFFERS_SEARCH)
    AssistantService._note_search_offer(service, MMR_QUESTION, "... nothing I've read backs them up. " + OFFER)
    assert session.pending_offer == {"kind": "research", "asked": "Which projects use a Merkle mountain range?"}
    examples.left_out = []
    AssistantService._note_search_offer(service, "Is it raining?", "Want me to search for it?")
    assert session.pending_offer == {"kind": "research", "asked": "Is it raining?"}
