"""Every kind of request through chat on the real brain, with real tools, true answers and a time limit per turn.

    $env:HAYAT_LIVE = "1"; .\\.venv\\Scripts\\python.exe -m pytest -s tests/test_live_tools_gauntlet.py

Each answer is checked against a value the test computes itself (the real clock, the real RAM, the calendar, exact
arithmetic) or a fact that cannot drift, never only for "an answer came back". Each turn also has a time limit for
its kind (quick talk, a tool, a question), so a halt fails the run. Stores are sandboxed by conftest; files are
confined to the test's folder.
"""
from __future__ import annotations

import os
import re
import time
from datetime import date, datetime

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1", reason="live check: set HAYAT_LIVE=1")

#: Seconds allowed per kind of turn on this laptop (the brain is 22 GB on an 8 GB GPU).
#: "deep" is the full deliberate path (second opinion, skeptical review) for real deep work.
LIMITS = {"talk": 10, "tool": 25, "web": 60, "question": 25, "deep": 240}


def _ram_gb() -> float:
    import psutil

    return psutil.virtual_memory().total / 2 ** 30


def _weekday(day: date) -> str:
    return day.strftime("%A")


CHRISTMAS = date(date.today().year, 12, 25)

# (chat title, [(message, kind, check or None)])
GAUNTLET = [
    ("clock and calendar", [
        ("what time is it?", "tool",
         lambda r: re.search(rf"\b{datetime.now().strftime('%I').lstrip('0')}[:.]\d\d|\b{datetime.now().hour}[:.]\d\d", r)),
        ("and what's today's date?", "tool",
         lambda r: str(date.today().day) in r and date.today().strftime("%B")[:3].lower() in r.lower()),
        ("what day of the week is christmas this year?", "tool",
         lambda r: _weekday(CHRISTMAS).lower() in r.lower()),
        ("how many days from today until christmas?", "tool",
         lambda r: str((CHRISTMAS - date.today()).days) in r.replace(",", "")),
    ]),
    ("numbers", [
        ("what's 17.5% of 2,340?", "tool", lambda r: "409.5" in r),
        ("how many kilometres is a marathon of 26.2 miles?", "tool", lambda r: re.search(r"42\.1[56]|42\.2", r)),
        ("split a 1,260 rupee bill between 4 people with an 18% tip on top", "tool",
         lambda r: re.search(r"371\.7|371\.70|372", r.replace(",", ""))),
        ("is 221 a prime number?", "question", lambda r: re.search(r"(?i)\bno\b|not (?:a )?prime", r) and "13" in r and "17" in r),
    ]),
    ("this computer", [
        ("how much RAM does this computer have?", "tool",
         lambda r: any(str(value) in r for value in {round(_ram_gb()), int(_ram_gb()), 48, 47})),
    ]),
    ("memory in a chat", [
        ("remember that my locker code is 4417", "tool", None),
        ("ok random question, what's the capital of Canada?", "question", lambda r: "Ottawa" in r),
        ("what's my locker code again?", "tool", lambda r: "4417" in r),
    ]),
    ("files", [
        ("create a file called shopping.txt with the text: milk, eggs, bread", "tool",
         lambda r: re.search(r"(?i)shopping\.txt", r)),
        ("what's in shopping.txt?", "tool", lambda r: all(item in r.lower() for item in ("milk", "eggs", "bread"))),
    ]),
    ("languages", [
        ("translate 'good morning, how are you?' into Arabic", "question", lambda r: re.search(r"صباح", r)),
        ("aur hindi mein?", "question", lambda r: re.search(r"सुप्रभात|नमस्ते|शुभ प्रभात|आप कैसे", r)),
        ("bhai kal ka plan kya hai, kuch suggest kar", "talk", lambda r: len(r.split()) >= 5),
    ]),
    ("code", [
        ("write a python function that checks if a string is a palindrome, ignoring case and spaces", "deep",
         lambda r: "def " in r and re.search(r"(?i)lower\(\)|casefold", r)),
        ("now make it ignore punctuation too", "question",
         lambda r: "def " in r and re.search(r"isalnum|string\.punctuation|re\.sub", r)),
    ]),
    ("live web", [
        ("what's the weather in Hyderabad right now?", "web", lambda r: re.search(r"°|degrees|\bC\b", r)),
        ("who won the 2022 FIFA World Cup?", "web", lambda r: "Argentina" in r),
    ]),
    ("talk between tools", [
        ("ugh long day", "talk", lambda r: len(r.split()) <= 60),
        ("what's 12 squared?", "tool", lambda r: "144" in r),
        ("haha ok you're quick", "talk", lambda r: len(r.split()) <= 40),
    ]),
    # Deep thinking: traps where the quick answer is wrong, a proof-like check, and work that needs a plan.
    ("deep thinking", [
        ("A bat and a ball cost $1.10 in total. The bat costs $1.00 more than the ball. How much does the ball cost? "
         "Work it out step by step.", "deep", lambda r: re.search(r"\$?0?\.05\b|5 cents|five cents", r)
         and not re.search(r"(?i)ball costs? \$?0?\.10\b|ball costs? 10 cents", r)),
        ("If all bloops are razzies and all razzies are lazzies, are all bloops definitely lazzies? Prove it.",
         "deep", lambda r: re.search(r"(?i)\byes\b|definitely|must be|are lazzies", r)),
        ("think harder: is 1001 a prime number?", "deep",
         lambda r: re.search(r"(?i)not (?:a )?prime|\bno\b", r) and all(n in r for n in ("7", "11", "13"))),
        ("Compare renting at $1,800 a month with buying a $300,000 home with 20% down and a 6.5% 30-year mortgage. "
         "Work out the monthly mortgage payment and compare the two step by step.", "deep",
         lambda r: re.search(r"1,?51[0-9]|1,?52[0-9]", r) and re.search(r"(?i)rent", r)),
        ("Make a step-by-step 3-day plan to learn SQL basics, with a goal for each day.", "deep",
         lambda r: all(re.search(rf"(?i)day {n}", r) for n in (1, 2, 3)) and re.search(r"(?i)select", r)),
    ]),
]


def test_every_kind_of_request_is_right_and_on_time(monkeypatch, tmp_path):
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.evaluation.pipeline import confine_files
    from app.runtime import build_runtime
    from app.session import SessionState

    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    confine_files(runtime, tmp_path / "files")
    failed, timings = [], []
    selected = {part.strip() for part in os.environ.get("HAYAT_LIVE_GAUNTLET_SECTIONS", "").split(",") if part.strip()}
    assert selected <= {title for title, _ in GAUNTLET}, f"Unknown sections: {selected}"
    try:
        runtime.assistant.handle("say ready in one word")  # warm-up, not measured
        for title, turns in GAUNTLET:
            if selected and title not in selected:
                continue
            session = f"live-gauntlet-{time.time_ns()}"
            runtime.session = SessionState(session)
            runtime.conversation.session_id = session
            print(f"\n=== {title} ===", flush=True)
            for message, kind, check in turns:
                time.sleep(1.5)  # a person reads and types; idle time is when the prompt is primed
                jobs = getattr(runtime, "research_jobs", None)
                before = {job.job_id for job in jobs.recent(50)} if jobs is not None else set()
                started = time.monotonic()
                reply = runtime.assistant.handle(message)
                pace = (reply.intent.entities.get("pace") or {}).get("message") if reply.intent else None
                if reply.intent and reply.intent.entities.get("english_reading"):
                    print(f"English routing: {reply.intent.entities['english_reading']!r}; pace={pace}", flush=True)
                seconds = time.monotonic() - started
                text = (reply.response.display_text or "").replace("’", "'")
                # The UI delivers slow research as a later message. Check that
                # result, while retaining the original initial-reply deadline.
                if jobs is not None:
                    for job in [job for job in jobs.recent(50) if job.job_id not in before]:
                        deadline = started + jobs.timeout_seconds + 2
                        while jobs.get(job.job_id) in jobs.running() and time.monotonic() < deadline:
                            time.sleep(0.2)
                        finished = jobs.get(job.job_id)
                        if finished in jobs.running():
                            failed.append(f"{title}: background research exceeded its configured deadline")
                        text = jobs.result_text(finished) or text
                        print(f"Background result after {time.monotonic() - started:.1f}s", flush=True)
                timings.append((kind, seconds))
                right = check is None or bool(check(text))
                if kind == "deep" and pace != "deep" and not message.startswith("think harder"):
                    failed.append(f"{title}: {message[:60]!r} was not read as deep work (pace {pace})")
                on_time = seconds <= LIMITS[kind]
                verdict = "PASS" if right and on_time else "FAIL"
                print(f"{verdict} ({kind}, {seconds:.1f}s{'' if on_time else ' TOO SLOW'}) OWNER: {message}\n"
                      f"      HAYAT: {text[:400]}".encode("ascii", "replace").decode("ascii"), flush=True)
                if not right:
                    failed.append(f"{title}: {message!r} -> wrong: {text[:160]!r}")
                if not on_time:
                    failed.append(f"{title}: {message!r} took {seconds:.1f}s (limit {LIMITS[kind]}s)")
    finally:
        runtime.close()
    for kind in LIMITS:
        values = sorted(seconds for k, seconds in timings if k == kind)
        if values:
            print(f"TIMING {kind}: median {values[len(values) // 2]:.1f}s, slowest {values[-1]:.1f}s, n={len(values)}")
    print(f"\n{'all checks passed' if not failed else str(len(failed)) + ' failed'}", flush=True)
    assert not failed, "\n".join(failed)
