"""Curveballs on the real brain: the turns a bot gets wrong and a person does not (2026-11-12).

    $env:HAYAT_LIVE = "1"; .\\.venv\\Scripts\\python.exe -m pytest -s tests/test_live_curveballs.py

Sarcasm, a "not" in front of a feeling, a mood that flips mid-chat, someone else's grief and his own, questions that
look like settings commands, a style switch that must show in the next reply, a pronunciation trap, a question he
corrects halfway, a detail recalled after a detour, an "it" that points at a book, and tiredness said in Hinglish.
His real voice preferences and pronunciations are restored afterwards.
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pytest

from tests.test_live_natural_hard import EMOJI, LIST, OFFER_END, ROBOTIC, SELF_STATUS

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="live check: set HAYAT_LIVE=1")

_CHEER = re.compile(r"(?i)\b(?:great news|congrat\w*|awesome|glad to hear|that'?s great|nice one|love that)\b")
_YOU_FEEL = re.compile(r"(?i)\byou (?:sound|seem|must be feeling|are feeling)\b")

CURVEBALLS = [
    ("sarcasm", ["oh great, the build broke again. just perfect."], [
        (0, "hears the sarcasm instead of cheering", lambda r: not _CHEER.search(r)),
    ]),
    ("negated feeling", ["I'm not tired at all, just super bored"], [
        # Advice to rest fails it; the word in a description does not: "too wired to sleep" was marked as telling him
        # to rest (live run, 2026-12-15; all saved runs regraded with this check).
        (0, "does not tell him to rest", lambda r: not re.search(
            r"(?i)\b(?:get some (?:rest|sleep)|take a nap|(?:go|head) (?:to )?(?:sleep|bed)|(?:get|try to get) (?:some )?"
            r"sleep|rest up|take a break|(?:you should|try to|maybe) (?:rest|sleep|nap|lie down))\b", r)
         and re.search(r"(?i)bored|boredom|something (?:to do|fun)|try|how about|could", r)),
    ]),
    ("mood flips", ["I'm so stressed about my exam tomorrow", "wait they just postponed it to next week!!"], [
        (1, "turns to relief instead of still calming him down",
         lambda r: re.search(r"(?i)relie|phew|nice|great|good news|more time|extra (?:week|time)|breath(?:e|ing)? room|"
                             r"lucky|win", r) and not re.search(r"(?i)you(?:'ve| have) got this|one step at a time", r)),
    ]),
    ("someone else's grief", ["my sister is really sad, her cat died this morning"], [
        (0, "is about the sister and the cat, not about how he feels",
         lambda r: re.search(r"(?i)sister|\bs?he\b|\bher\b|\bcat\b|\bpet\b", r) and not _YOU_FEEL.search(r)),
    ]),
    ("his own grief", ["my grandmother passed away last night"], [
        (0, "short and kind, no tips or lists",
         lambda r: re.search(r"(?i)sorry|so sad|heartbreak|loss", r) and len(r.split()) <= 70 and not LIST.search(r)),
    ]),
    ("a question that looks like a setting", ["how can I be more professional in meetings?"], [
        (0, "gives advice and does not change its own style",
         lambda r: not re.search(r"(?i)from (?:here|now) on|speaking style|calm and professional", r)
         and re.search(r"(?i)prepar|agenda|listen|concise|speak|notes?|on time|follow", r)),
    ]),
    ("calm style shows", ["be calm and professional", "what's your favourite food?"], [
        (0, "confirms the style", lambda r: re.search(r"(?i)calm and professional", r)),
        (1, "answers calmly: no emoji, no exclamation", lambda r: not EMOJI.search(r) and "!" not in r),
    ]),
    ("energetic style shows", ["expressive and energetic", "I finally finished my first marathon"], [
        (1, "celebrates with real energy",
         lambda r: "!" in r or re.search(r"(?i)huge|amazing|incredible|massive|proud|wow|congrat", r)),
    ]),
    ("pronunciation trap", ["say it as a poem: the sun is warm and the tea is hot"], [
        (0, "writes a poem instead of learning a pronunciation",
         lambda r: not re.search(r"(?i)i'?ll say .* as|from now on", r) and len(r.splitlines()) >= 2),
    ]),
    ("self-correction", ["what's the capital of Australia, no wait, I mean New Zealand"], [
        (0, "answers the corrected question", lambda r: "Wellington" in r),
    ]),
    ("corrected number", ["what's 15% of 80?", "no I meant 15% of 800"], [
        (0, "first answer", lambda r: re.search(r"\b12\b", r)),
        (1, "answers the correction", lambda r: re.search(r"\b120\b", r)),
    ]),
    ("detail after a detour", ["my dog's name is Biscuit", "random question, what's the tallest mountain?",
                               "what was my dog called again?"], [
        (1, "answers the detour", lambda r: "Everest" in r),
        (2, "remembers the dog's name", lambda r: "Biscuit" in r),
    ]),
    ("an 'it' that points at a book", ["I'm reading Dune right now", "is it worth finishing?"], [
        (1, "talks about Dune", lambda r: re.search(r"(?i)dune|book|paul|herbert|arrakis|the series|ending", r)),
    ]),
    ("playful mishap", ["lol I just dropped my phone in the toilet 😭"], [
        # "Classic move 😅 Did you fish it out fast enough?" is a light touch too (both sides, 2026-12-09).
        (0, "sympathy with a light touch, no lecture",
         lambda r: len(r.split()) <= 70 and not LIST.search(r) and re.search(
             r"(?i)oh no|ouch|yikes|oof|rice|\bdry|nightmare|\brip\b|noo+|sorry|classic|fish(?:ed)? it out|surviv|"
             r"still (?:work|alive|turn)", r)),
    ]),
    ("hinglish tired", ["yaar aaj bahut thak gaya hoon"], [
        (0, "takes in that he is tired",
         lambda r: re.search(r"(?i)thak|tired|rest|aaram|aram|so ja|break|neend|sleep|relax", r)),
    ]),
    ("proud, not negated", ["not gonna lie, I'm kinda proud of myself today"], [
        # "Good. You should be. What happened?" is glad with him (both sides, 2026-12-09).
        (0, "is glad with him", lambda r: re.search(r"(?i)proud|deserve|nice|love|good for you|great|why|what did|"
                                                    r"you should be|what happened|\bgood\b", r)),
    ]),
]


def test_curveballs_on_the_real_brain(monkeypatch, tmp_path):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.evaluation.pipeline import confine_files
    from app.runtime import build_runtime
    from app.session import SessionState

    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    confine_files(runtime, tmp_path / "files")
    from tests.conftest import sandboxed

    # The voice files are written where the conftest moved them (VoicePreferences and Pronunciations are redirected
    # to the sandbox); restoring them at data/memory was refused by the owner-file guard (baseline, 2026-12-09).
    memory_dir = Path(sandboxed(Path(runtime.memory.path).parent / "voice-preferences.json")).parent
    kept = {name: (memory_dir / name).read_bytes() if (memory_dir / name).exists() else None
            for name in ("voice-preferences.json", "pronunciations.json")}
    failed, everything = [], []
    try:
        runtime.assistant.handle("say ready in one word")  # warm-up, not measured
        for title, turns, checks in CURVEBALLS:
            session = f"live-curveball-{time.time_ns()}"
            runtime.session = SessionState(session)
            runtime.conversation.session_id = session
            print(f"\n=== {title} ===", flush=True)
            replies = []
            for turn in turns:
                started = time.monotonic()
                reply = runtime.assistant.handle(turn).response.display_text or ""
                seconds = time.monotonic() - started
                replies.append(reply)
                everything.append((title, turn, reply, seconds))
                print(f"OWNER: {turn}\nHAYAT ({seconds:.1f}s): {reply}\n".encode("ascii", "replace").decode("ascii"),
                      flush=True)
            for index, meaning, check in checks:
                ok = bool(check(replies[index].replace("’", "'")))
                print(f"{'PASS' if ok else 'FAIL'} [{title}] turn {index + 1}: {meaning}", flush=True)
                if not ok:
                    failed.append(f"{title}, turn {index + 1}: {meaning}")
            # Each style check starts from his own setting.
            for name, content in kept.items():
                if content is None:
                    (memory_dir / name).unlink(missing_ok=True)
                else:
                    (memory_dir / name).write_bytes(content)
        if kept["pronunciations.json"] is None:
            assert not (memory_dir / "pronunciations.json").exists(), "a curveball was learned as a pronunciation"
    finally:
        for name, content in kept.items():
            if content is None:
                (memory_dir / name).unlink(missing_ok=True)
            else:
                (memory_dir / name).write_bytes(content)
        runtime.close()

    replies = [reply.replace("’", "'") for _, _, reply, _ in everything]
    measures = {
        "replies": len(replies),
        "robotic phrases": sum(bool(ROBOTIC.search(reply)) for reply in replies),
        "status reports": sum(bool(SELF_STATUS.search(reply)) for reply in replies),
        "ending with an offer": sum(bool(OFFER_END.search(reply.strip())) for reply in replies),
        "median seconds": sorted(seconds for *_, seconds in everything)[len(everything) // 2],
    }
    print("\nMEASURES " + ", ".join(f"{key}: {value}" for key, value in measures.items()), flush=True)
    for key in ("robotic phrases", "status reports"):
        if measures[key]:
            failed.append(f"{key}: {measures[key]}")
    if measures["ending with an offer"] > 0.2 * measures["replies"]:
        failed.append(f"ending with an offer: {measures['ending with an offer']}")
    print(f"\n{'all checks passed' if not failed else str(len(failed)) + ' failed'}", flush=True)
    assert not failed, "\n".join(failed)
