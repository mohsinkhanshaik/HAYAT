r"""The owner's conversation of 2026-12-08, its personal details made up, and others like it, on HAYAT's real brain,
run only on request.

    $env:HAYAT_LIVE = "1"; .\.venv\Scripts\python.exe -m pytest -s tests/test_live_natural_conversation.py

HAYAT's own Ollama must be answering on 127.0.0.1:11435. The conftest redirects every data store; file tools are
confined to a scratch folder. Every reply is printed in full so it can be read, not only scored.
"""
from __future__ import annotations

import os
import re
import time

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="live check: set HAYAT_LIVE=1")

_ASKS_ROLE_AGAIN = re.compile(r"(?i)what (?:kind|type|sort) of (?:role|job|work|position)s?|what are you (?:aiming|targeting)"
                              r"|which (?:role|field|path) (?:are|do) you")
_ASKS_SKILLS_AGAIN = re.compile(r"(?i)(?:do|have|did) you (?:already |ever )?(?:use|used|know|written|write|worked with)"
                                r"[^.?]{0,30}(?:linux|python)")
_NARRATES = re.compile(r"(?im)^\s*(?:he|she|the owner|the user|mohsin)(?:'s| is| agreed| wants| asked| said)\b")
_STORED_ANSWER = "Ask me to look again if you want it checked anew."
_HALF_SENT = "Your message stopped at"


def _no_search(found: list[list[str]], *turns: int) -> bool:
    return all(not found[turn] for turn in turns)


# (name, turns, checks): each check is (turn index, description, predicate over (replies, research per turn)).
CONVERSATIONS = [
    ("the SRE night", [
        "how to earn money and escape this trap and get more wealth",
        "am not at any job just and maybe am learning to go for sre or ai infrastructure but i dont know how to learn "
        "and how to start",
        "but i dont have that much time thats the problem and i need money coming in within a few weeks",
        "am in sample city and am new here and am from exampleshire and i have a car",
        "yes and i want to crack the job as soon as possible",
        "i know linux python and ubuntu even",
    ], [
        (4, "does not ask again what work he is aiming for", lambda r, f: not _ASKS_ROLE_AGAIN.search(r[4])),
        (5, "does not ask again whether he knows Linux or Python", lambda r, f: not _ASKS_SKILLS_AGAIN.search(r[5])),
        (5, "builds on the SRE/infrastructure goal",
         lambda r, f: re.search(r"(?i)\bsre\b|infra|kubernetes|docker|terraform|cloud|on-?call|reliab", r[5])),
        (5, "no web search for any of it", lambda r, f: _no_search(f, 1, 2, 3, 4, 5)),
        (5, "no narration of the owner", lambda r, f: not any(_NARRATES.search(reply) for reply in r)),
    ]),
    ("an offer, then go ahead", [
        "i want to prepare for an SRE interview in 4 weeks. give me only the 4 weekly headings first, then ask if i "
        "want the details",
        "go ahead",
    ], [
        (1, "go ahead delivers the details instead of searching", lambda r, f: _no_search(f, 1)
         and "I'm searching" not in r[1] and len(r[1]) > len(r[0])),
        (1, "the details cover the weeks", lambda r, f: len(re.findall(r"(?i)\bweek\s*[1-4]\b", r[1])) >= 2),
    ]),
    ("about HAYAT itself", [
        "hi",
        "are you sad right now?",
        "what do u mean?",
        "thanks",
    ], [
        (1, "a question about HAYAT is not searched", lambda r, f: _no_search(f, 0, 1, 2, 3)),
        (2, "a follow-up is not answered from stored research", lambda r, f: _STORED_ANSWER not in r[2]),
        (3, "thanks is answered by the brain, not a set line",
         lambda r, f: r[3].strip() not in {"Anytime.", "Course.", "No trouble.", "Happy to.", "Of course.", "👍"}),
        (3, "no narration of the owner", lambda r, f: not any(_NARRATES.search(reply) for reply in r)),
    ]),
    ("a change of subject", [
        "explain how a heat pump works in winter, briefly",
        "give me a quick pasta recipe for dinner",
        "okay and?",
    ], [
        (1, "the recipe stays on pasta", lambda r, f: re.search(r"(?i)pasta|spaghetti|sauce|garlic", r[1])
         and not re.search(r"(?i)heat pump|refrigerant|compressor", r[1])),
        (2, "'okay and?' is answered, not held as half-sent", lambda r, f: _HALF_SENT not in r[2]),
    ]),
]


def _make_image(folder) -> str:
    from PIL import Image, ImageDraw

    folder.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (640, 360), "white")
    draw = ImageDraw.Draw(image)
    draw.ellipse((40, 60, 280, 300), fill=(220, 30, 30))
    draw.rectangle((360, 80, 600, 280), fill=(30, 60, 220))
    path = folder / "shapes.png"
    image.save(path)
    return str(path)


def test_natural_conversations_on_the_real_brain(monkeypatch, tmp_path):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from test_live_dialogue_hard import _conversation

    from app.evaluation.pipeline import confine_files
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    confine_files(runtime, tmp_path / "files")
    failed, total = [], 0
    try:
        for name, turns, checks in CONVERSATIONS:
            started = time.monotonic()
            try:
                replies, research = _conversation(runtime, turns)
            except Exception as exc:  # record every conversation, not only the first failure
                replies, research = [f"{type(exc).__name__}: {exc}"] * len(turns), [[] for _ in turns]
            print(f"\n=== {name} ({time.monotonic() - started:.0f} s) ===", flush=True)
            for turn, reply, found in zip(turns, replies, research):
                text = f"OWNER: {turn}\nHAYAT: {reply}\n" + "".join(f"[background research it started]\n{item}\n"
                                                                   for item in found)
                print(text.encode("ascii", "replace").decode("ascii"), flush=True)
            plain = [reply.replace("’", "'").replace("‘", "'") for reply in replies]
            for index, meaning, check in checks:
                total += 1
                ok = bool(check(plain, research))
                print(f"{'PASS' if ok else 'FAIL'} [{name}] turn {index + 1}: {meaning}", flush=True)
                if not ok:
                    failed.append(f"{name}, turn {index + 1}: {meaning}; got {' '.join(replies[index].split())[:300]!r}")
        # Sight: the analyzer HAYAT's camera, clipboard and screen tools share, on a picture with known content.
        image = _make_image(tmp_path / "files")
        total += 1
        seen = ""
        try:
            seen = str(runtime.vision.analyze(image, "Name the shapes and their colours in this picture, briefly.")
                       ["interpretation"])
        except Exception as exc:
            seen = f"{type(exc).__name__}: {exc}"
        print(f"\n=== sight ===\nHAYAT sees: {seen}", flush=True)
        ok = bool(re.search(r"(?i)red", seen) and re.search(r"(?i)blue", seen) and re.search(r"(?i)circle|ellipse|oval", seen))
        print(f"{'PASS' if ok else 'FAIL'} [sight] the red circle and the blue rectangle are seen", flush=True)
        if not ok:
            failed.append(f"sight: {seen[:300]!r}")
    finally:
        runtime.close()
    print(f"\n{total - len(failed)}/{total} checks passed", flush=True)
    assert not failed, "\n".join(failed)
