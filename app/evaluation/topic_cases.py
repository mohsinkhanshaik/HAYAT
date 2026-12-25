"""Labelled conversations for topic routing: does each message land in the right relation and topic?

Each case is a short conversation built from a failure HAYAT really had, or one the owner described: a follow-up
searched as typed ("predict for nxt year" -> wrestling), an earlier topic that could not be restored, a correction
searched as a new subject, an unrelated thread written into an answer. Every message carries the relation a careful
listener would give it, a group label (messages with the same label belong to the same topic), and for a follow-up
that leans on its topic, words its standalone search query must contain.

``run_benchmark`` measures, on a throwaway database:

* relation accuracy        -- the relation decided for each message
* grouping accuracy        -- pairs of messages put together or apart as the labels say
* reference resolution     -- leaning follow-ups whose query names the topic's subject
* context contamination    -- answers whose history still holds a message from an unrelated topic, out of the
                              recent flow: older than the last few exchanges, or kept after the owner said the subject
                              changed. The last exchanges are always in view (app/topics.RECENT_EXCHANGES, 2026-12-08):
                              hidden on a word-overlap guess, they were the context an answer needed.
* recent context kept      -- answers that kept every one of the last few exchanges (unless the owner changed subject)

and the same for the *baseline* -- the behaviour before topics existed: every message continues one thread,
follow-ups are searched as typed, and the reply sees the whole recent history.
"""
from __future__ import annotations

import tempfile
from datetime import UTC, date, datetime, timedelta
from itertools import combinations
from pathlib import Path
from typing import Any

#: (message, expected relation, topic group, words the anchored query must contain or None, minutes since previous)
Turn = tuple[str, str, str, tuple[str, ...] | None, int]

TODAY = date(2026, 11, 9)

CASES: list[tuple[str, list[Turn]]] = [
    ("economic follow-ups are read in their topic (the WWE NXT failure)", [
        ("What is the GDP growth forecast for India in 2026?", "new_conversation", "econ", None, 0),
        ("Look at the latest and predict for nxt year", "continue", "econ", ("gdp", "2027", "india"), 2),
        ("what about china", "continue", "econ", ("gdp", "china"), 2),
        ("how does inflation affect it?", "continue", "econ", ("gdp", "inflation"), 3),
        ("thanks", "small_talk", "econ", None, 1),
    ]),
    ("an unrelated question in the same chat, then back", [
        ("Which GPU should I buy for running local LLMs with 8GB VRAM?", "new_conversation", "gpu", None, 0),
        ("is the RTX 5060 enough?", "continue", "gpu", None, 2),
        ("btw give me a quick pasta recipe for dinner", "new_topic", "food", None, 4),
        ("can I use whole wheat pasta instead?", "continue", "food", None, 2),
        ("back to the gpu question from earlier", "return", "gpu", None, 5),
        ("and what about the 5070?", "continue", "gpu", None, 2),
    ]),
    ("corrections stay in their topic and are never a new subject", [
        ("search the latest news on NXT", "new_conversation", "nxt", None, 0),
        ("no I meant the stock exchange ticker NXT, not wrestling", "correction", "nxt", None, 1),
        ("these results are irrelevant", "correction", "nxt", None, 1),
        ("that's not what I asked", "correction", "nxt", None, 1),
    ]),
    ("asking about running work goes to the topic that started it", [
        ("Research the best solar inverters for a small home", "new_conversation", "solar", None, 0),
        ("is it done?", "task_status", "solar", None, 3),
        ("any update?", "task_status", "solar", None, 4),
    ]),
    ("information about another person is kept as that person's", [
        ("my brother Omar works as a nurse in Dubai", "new_conversation", "omar", None, 0),
        ("what shifts does he usually work?", "continue", "omar", None, 2),
        ("What's a good laptop for video editing under $1000?", "new_topic", "laptop", None, 3),
    ]),
    ("two topics connected on purpose", [
        ("What is the GDP growth forecast for India in 2026?", "new_conversation", "econ2", None, 0),
        ("Which Nvidia GPU has the best price per VRAM right now?", "new_topic", "gpu2", None, 3),
        ("how does the GPU shortage relate to the india growth outlook?", "connect", "gpu2", None, 2),
    ]),
    ("a misspelt request and its follow-up", [
        ("whats the wether in london tomorow", "new_conversation", "weather", None, 0),
        ("and in paris?", "continue", "weather", ("paris",), 1),
        ("teach me some arabic greetings", "new_topic", "arabic", None, 5),
        ("and how do i say thank you", "continue", "arabic", None, 2),
        ("lets go back to the weather in london from earlier", "return", "weather", None, 6),
    ]),
    ("a long gap starts a new conversation; a greeting is not a topic", [
        ("What is the capital of Australia?", "new_conversation", "aus", None, 0),
        ("hello", "small_talk", "greet", None, 60 * 8),
        ("how do vaccines train the immune system?", "new_topic", "greet", None, 1),
        ("why do some need boosters?", "continue", "greet", None, 2),
    ]),
    ("returning implicitly by naming the old subject", [
        ("Explain how a heat pump works in winter", "new_conversation", "heat", None, 0),
        ("Who won the 2022 FIFA World Cup final?", "new_topic", "football", None, 3),
        ("does a heat pump still work when it is minus 15 outside in winter", "return", "heat", None, 3),
    ]),
    # The live audit and the timed chat of 20/21 December 2026.
    ("a place swapped in a weather question", [
        ("What's the weather in Berlin tomorrow?", "new_conversation", "weather", None, 0),
        ("and in Munich?", "continue", "weather", ("weather", "munich"), 1),
        ("what about the day after?", "continue", "weather", ("weather",), 1),
    ]),
    ("a price asked again for another thing", [
        ("What is the price of silver today?", "new_conversation", "metal", None, 0),
        ("and gold?", "continue", "metal", ("price", "gold"), 1),
        ("was it higher last week?", "continue", "metal", ("gold",), 2),
    ]),
    ("a trip, money between friends, then the trip again", [
        ("I'm planning a weekend in Porto with my sister in March. what should we not miss?", "new_conversation", "porto", None, 0),
        ("she doesn't eat fish. where should we eat then?", "continue", "porto", None, 2),
        ("my friend Lena owes me 240 euros and avoids the subject. how do I bring it up?", "other_person", "lena", None, 3),
        ("make that shorter and friendlier", "continue", "lena", None, 1),
        ("back to Porto: how many days do we need?", "return", "porto", ("porto",), 3),
        ("thanks, that helps", "small_talk", "porto", None, 1),
    ]),
    ("two things explained one after the other", [
        ("explain in simple words how a heat pump warms a house", "new_conversation", "heat", None, 0),
        ("is it still worth it when it is minus 10 outside?", "continue", "heat", ("heat pump",), 2),
        ("what's the difference between a stock and a bond?", "new_topic", "bond", None, 3),
        ("and which one would you put a holiday fund in?", "continue", "bond", None, 2),
        ("is it safe to eat eggs a week after the date?", "new_topic", "eggs", None, 2),
    ]),
    ("asking HAYAT about itself in between", [
        ("How long do lentils need to boil?", "new_conversation", "lentil", None, 0),
        ("which model are you running on, and who made you?", "new_topic", "self", None, 2),
        ("ok back to the lentils: do I need to soak them?", "return", "lentil", ("lentil",), 2),
    ]),
    ("an appointment moved, with other talk in between", [
        ("I have a dentist appointment, it moved from Friday to Tuesday. what date is that?", "new_conversation", "dentist", None, 0),
        ("how do I get a red wine stain out of a white shirt?", "new_topic", "stain", None, 3),
        ("and if it's already dry?", "continue", "stain", ("stain",), 1),
        ("remind me what I said about the dentist", "return", "dentist", None, 2),
    ]),
    ("who holds an office, then another country", [
        ("Who is the president of France?", "new_conversation", "office", None, 0),
        ("and Germany?", "continue", "office", ("president", "germany"), 1),
        ("how old is he?", "continue", "office", None, 1),
    ]),
    ("this year's winner after a question about software", [
        ("What is the latest stable version of PostgreSQL?", "new_conversation", "postgres", None, 0),
        ("who won Wimbledon this year?", "new_topic", "wimbledon", None, 2),
        ("and last year?", "continue", "wimbledon", ("wimbledon",), 1),
    ]),
]


#: Written after the engine was tuned on CASES and scored once, untuned: the honest out-of-sample figure.
HOLDOUT_CASES: list[tuple[str, list[Turn]]] = [
    ("crypto price follow-ups", [
        ("What's the bitcoin price outlook for 2027?", "new_conversation", "btc", None, 0),
        ("and ethereum?", "continue", "btc", ("ethereum",), 1),
        ("compare it with last year", "continue", "btc", ("2025",), 2),
    ]),
    ("job search interrupted by a cooking question", [
        ("Find me remote python developer jobs in Europe", "new_conversation", "jobs", None, 0),
        ("how long should I boil an egg for a soft yolk?", "new_topic", "egg", None, 3),
        ("going back to the python jobs, any in Germany?", "return", "jobs", None, 4),
    ]),
    ("a correction after a misread", [
        ("tell me about mercury", "new_conversation", "mercury", None, 0),
        ("no I meant the planet, not the element", "correction", "mercury", None, 1),
        ("how hot does it get there?", "continue", "mercury", None, 1),
    ]),
    ("a friend's plans are not the owner's", [
        ("What's the weather like in Istanbul this weekend?", "new_conversation", "ist", None, 0),
        ("my friend Yusuf is flying to Tokyo on Friday", "other_person", "yusuf", None, 3),
        ("what should he see there first?", "continue", "yusuf", None, 2),
    ]),
    ("status of running research", [
        ("Look up the newest research on solid state batteries", "new_conversation", "batt", None, 0),
        ("ok", "small_talk", "batt", None, 1),
        ("still working on it?", "task_status", "batt", None, 2),
        ("how close are they to cars?", "continue", "batt", None, 2),
    ]),
]

#: Going back to an earlier topic takes its meaning, not only its words (app/topic_meaning.py, 2026-12-16). In the
#: owner's record, words that only say what kind of request it is ("write a Python function ... add tests, run them",
#: "create an image", "check ... systems") sent four new requests back to older topics that happened to share them.
#: These are made-up conversations built on those four and on the record's right returns (the same question again,
#: "you were working on ..."), plus a return said in other words. The meaning thresholds were set on the record and
#: on these.
MEANING_CASES: list[tuple[str, list[Turn]]] = [
    ("a new coding request is not the earlier one that shares its words", [
        ("Write a Python function longest_palindrome(s) that returns the longest palindromic substring, add tests "
         "and run them", "new_conversation", "pal", None, 0),
        ("open the calculator and work out 1234 times 5678", "new_topic", "calc", None, 3),
        ("Write a Python function that reverses the words in a sentence, add 3 tests, run them and tell me the "
         "result.", "new_topic", "rev", None, 4),
    ]),
    ("making a picture is not reading the earlier one", [
        ("Can you analyze this image? I want to create a poster from it: C:\\Users\\Sam\\Pictures\\draft.png",
         "new_conversation", "poster", None, 0),
        ("what's the tallest building in Europe?", "new_topic", "tower", None, 2),
        ("create an image of a lighthouse at sunset", "new_topic", "lighthouse", None, 3),
    ]),
    ("a check of the systems is not the complaint about them", [
        ("STOP repeating old errors I never asked about. Check your facts and your systems before you answer.",
         "new_conversation", "complaint", None, 0),
        ("What's the boiling point of water at 3000 meters?", "new_topic", "boil", None, 2),
        ("Check that all your systems work.", "new_topic", "check", None, 3),
    ]),
    ("the same question again goes back to its topic", [
        ("what's a good way to learn Rust in a month?", "new_conversation", "rust", None, 0),
        ("what's the difference between a crocodile and an alligator?", "new_topic", "croc", None, 5),
        ("what's a good way to learn Rust in a month?", "return", "rust", None, 3),
    ]),
    ("pointing back at earlier work goes back to it", [
        ("Create a 3d model of a wooden chair", "new_conversation", "chair", None, 0),
        ("how many moons does Jupiter have?", "new_topic", "moons", None, 2),
        ("you were working on the 3d chair model, show me what you made", "return", "chair", None, 3),
    ]),
    ("going back by meaning when the words differ", [
        ("How do I make a sourdough starter from scratch?", "new_conversation", "bread", None, 0),
        ("what's the capital of Canada?", "new_topic", "canada", None, 2),
        ("let's go back to the bread thing - how often do I feed it?", "return", "bread", None, 3),
    ]),
    ("a cue with no subject stays in the current topic", [
        ("How do I make cold brew coffee?", "new_conversation", "coffee", None, 0),
        ("what year did the Berlin Wall fall?", "new_topic", "berlin", None, 2),
        ("as we discussed earlier, why did it happen?", "reference", "berlin", None, 1),
    ]),
]

#: Written before the meaning check was scored on anything, and scored once after it was built.
MEANING_HOLDOUT: list[tuple[str, list[Turn]]] = [
    ("a second shell script is its own task", [
        ("Write a bash script that backs up my photos folder every night", "new_conversation", "backup", None, 0),
        ("who painted the Mona Lisa?", "new_topic", "art", None, 2),
        ("Write a bash script that renames all my photos by date", "new_topic", "rename", None, 3),
    ]),
    ("a different function with the same request words", [
        ("Write a Python function that checks if a number is prime, with tests", "new_conversation", "prime", None, 0),
        ("how long does it take light to reach Mars?", "new_topic", "mars", None, 2),
        ("Write a Python function that checks if a string is a palindrome, with tests", "new_topic", "palin", None, 3),
    ]),
    ("going back to the garden by name", [
        ("My tomato plants have yellow leaves at the bottom, what's wrong?", "new_conversation", "tomato", None, 0),
        ("convert 50 miles to kilometers", "new_topic", "convert", None, 2),
        ("back to my tomatoes - should I remove those yellow leaves?", "return", "tomato", None, 3),
    ]),
    ("the same question after a long break", [
        ("How do I reset my router's admin password?", "new_conversation", "router", None, 0),
        ("recommend a good science fiction book", "new_topic", "book", None, 2),
        ("How do I reset my router's admin password?", "return", "router", None, 400),
    ]),
    ("going back to a trip in other words", [
        ("What should I pack for a week of hiking in Scotland?", "new_conversation", "hike", None, 0),
        ("how do noise cancelling headphones work?", "new_topic", "phones", None, 2),
        ("going back to my Scottish trip, do I need waterproof boots?", "return", "hike", None, 3),
    ]),
    ("a new picture request is not the earlier picture", [
        ("Describe this image and create a caption for it: C:\\Users\\Alex\\Pictures\\beach.jpg",
         "new_conversation", "beach", None, 0),
        ("what's the speed of sound in water?", "new_topic", "sound", None, 2),
        ("create an image of a dragon over the mountains", "new_topic", "dragon", None, 3),
    ]),
    ("the same fault again goes back to it", [
        ("my laptop fan is very loud when I play games", "new_conversation", "fan", None, 0),
        ("give me a recipe for banana bread", "new_topic", "banana", None, 2),
        ("the laptop fan is loud again even when it's idle", "return", "fan", None, 4),
    ]),
    ("a general cue with nothing to go back to", [
        ("Explain how a bill becomes a law in the US", "new_conversation", "law", None, 0),
        ("what's the best way to store fresh basil?", "new_topic", "basil", None, 2),
        ("like I asked before, why is that?", "reference", "basil", None, 1),
    ]),
]


def _run(cases: list[tuple[str, list[Turn]]], *, baseline: bool, meaning: Any = None) -> dict[str, Any]:
    from app.topics import ConversationTopics, recent_start

    relation_total = relation_ok = 0
    pairs_total = pairs_ok = 0
    lean_total = lean_ok = 0
    contamination_turns = contaminated = 0
    recent_turns = recent_kept = 0
    failures: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as folder:
        store = ConversationTopics(Path(folder) / "topics.db")
        store.meaning = meaning
        for index, (name, turns) in enumerate(cases):
            session = f"bench-{index}"
            moment = datetime(2026, 11, 9, 9, 0, tzinfo=UTC)
            placed: list[tuple[str, str, str]] = []  # (group, topic_id, text)
            history: list[dict[str, Any]] = []
            for position, (text, relation, group, query_words, minutes) in enumerate(turns):
                moment += timedelta(minutes=minutes)
                decision = store.decide(session, text, now=moment, today=TODAY)
                decided = ("new_conversation" if position == 0 else "continue") if baseline else decision.relation
                relation_total += 1
                if decided == relation:
                    relation_ok += 1
                else:
                    failures.append({"case": name, "message": text, "expected": relation, "decided": decided,
                                     "reasons": decision.reasons})
                topic_id = "one-thread" if baseline else decision.topic_id
                placed.append((group, topic_id, text))
                if query_words is not None:
                    lean_total += 1
                    query = (text if baseline else (decision.query or text)).lower()
                    if all(word in query for word in query_words):
                        lean_ok += 1
                    else:
                        failures.append({"case": name, "message": text, "expected_query_words": list(query_words),
                                         "query": query})
                history.append({"role": "user", "content": text})
                kept = history if baseline else store.scope_history(session, history, decision)[0]
                if position:
                    groups_by_text = {item[2]: item[0] for item in placed}
                    # The recent flow is context by design, unless the owner said the subject changed.
                    recent = [] if decision.said_new_subject else history[recent_start(history):-1]
                    flow = {id(item) for item in recent}
                    kept_ids = {id(item) for item in kept}
                    recent_turns += 1
                    recent_kept += all(id(item) in kept_ids for item in recent)

                    def unrelated(items: list[dict[str, Any]], current: str = group) -> list[dict[str, Any]]:
                        return [item for item in items if item.get("role") == "user" and id(item) not in flow
                                and groups_by_text.get(item["content"], current) != current]

                    # A connect message is meant to see both topics.
                    if relation != "connect" and unrelated(history[:-1]):
                        contamination_turns += 1
                        contaminated += bool(unrelated(kept[:-1]))
                answer = f"(reply about {decision.title})"
                store.observe_reply(decision, answer, session_id=session, now=moment + timedelta(seconds=20))
                history.append({"role": "assistant", "content": answer})
            for (group_a, topic_a, _), (group_b, topic_b, _) in combinations(placed, 2):
                pairs_total += 1
                pairs_ok += (group_a == group_b) == (topic_a == topic_b)
    return {
        "relation_cases": relation_total, "relation_correct": relation_ok,
        "relation_accuracy": round(relation_ok / relation_total, 3) if relation_total else None,
        "grouping_accuracy": round(pairs_ok / pairs_total, 3) if pairs_total else None,
        "reference_resolution": round(lean_ok / lean_total, 3) if lean_total else None,
        "contamination_rate": round(contaminated / contamination_turns, 3) if contamination_turns else 0.0,
        "contamination_turns": contamination_turns,
        "recent_kept": round(recent_kept / recent_turns, 3) if recent_turns else 1.0, "failures": failures,
    }


def run_benchmark(cases: list[tuple[str, list[Turn]]] | None = None, *, meaning: Any = None) -> dict[str, Any]:
    """The topic engine's measured accuracy on the labelled cases, with the one-thread baseline beside it.

    ``meaning`` is a :class:`app.topic_meaning.TopicMeaning` to decide returns by meaning as well (None: words only).
    """
    cases = cases or CASES
    result = _run(cases, baseline=False, meaning=meaning)
    baseline = _run(cases, baseline=True)
    baseline.pop("failures", None)
    result["baseline"] = baseline
    result["cases"] = len(cases)
    return result
