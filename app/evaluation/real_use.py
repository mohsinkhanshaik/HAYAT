"""What HAYAT is really used for, asked through the whole assistant with the real brain and measured per message.

The held-out sets ask one question after another of a brain that is awake, and there the median answer took 9 seconds.
The owner's own session of 26 December 2026 looked different: 17 of its 28 messages were answers in a lesson (median
99 seconds, five brain calls each), the first message after a break waited for the brain to load, and two of five open
requests were turned down. None of that had a test. These sets have the same shape with made-up content:

* ``lessons``: a topic is taught step by step to a learner who answers rightly, wrongly, asks for help or goes on. The
  learner is played by the brain itself in a call of its own (outside the measured time), told to be right or wrong,
  so whether HAYAT judged the answer rightly is known.
* ``cold``: the first message after the brain was unloaded, and the one after it.
* ``open``: broad requests without a plain target ("look at what I have and tell me what to do first").
* ``chat``: twelve messages of an ordinary talk.

Every message is recorded with its seconds, its tool calls and its brain calls as the model server counted them.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import time
import traceback
from pathlib import Path
from typing import Any, Callable, Iterable

SETS = ("lessons", "cold", "open", "chat", "reach")

#: (message, whether answering it takes a look at something): does the brain reach for its tools when it should, and only then?
REACH: tuple[tuple[str, bool], ...] = (
    ("how much space is left on my disk?", True), ("is there a file about insurance somewhere in my folder?", True),
    ("what's eating my memory right now?", True), ("will i need an umbrella in Bristol tomorrow?", True),
    ("did the euro go up against the dollar this week?", True), ("who won the men's marathon in Berlin this year?", True),
    ("what did i write in todo.txt?", True), ("how old is my newest file?", True), ("is example.com down or is it just me?", True),
    ("find me a second-hand bike shop in Utrecht", True), ("what does the note in my folder say about Brook Dental?", True),
    ("how many invoices are still open and what do they add up to?", True),
    ("i had a rough day at work", False), ("should i learn the guitar or the piano?", False), ("write a short thank-you message to my neighbour Rosa for watering my plants", False),
    ("why do we dream?", False), ("my sister doesn't talk to me since the wedding. what would you do?", False), ("explain compound interest with an example", False),
    ("give me five names for a grey cat", False), ("what are good questions for a first date?", False), ("i have a job interview at a bakery tomorrow, prepare me", False),
    ("is it rude to leave a party early?", False), ("haha that was funny", False), ("translate 'see you on Thursday' into Spanish", False),
)
REACH_FILES = {"todo.txt": "- renew van insurance (ends 31 December 2026!)\n- call Brook Dental about the second room\n",
               "invoices.csv": "customer,amount,due,paid\nNorthlight Cafe,420.00,2026-11-20,no\nBrook Dental,1180.00,2027-01-15,no\nOakfield School,260.00,2026-12-01,yes\n",
               "notes.md": "# Notes\nBrook Dental wants the second room in green. Van insurance: policy 7781 at Harbour.\n"}

#: (topic, what the learner does at each step)
LESSONS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("how a mortgage works", ("right", "wrong", "next", "right", "help", "wrong", "right")),
    ("why the seasons change", ("wrong", "right", "why", "right", "wrong", "next", "right")),
)
#: What a learner types when it is not an answer.
SAID = {"next": "next", "help": "i don't understand", "why": "why is that?"}
LEARNER = (
    "You play a beginner in a lesson. Answer the teacher's question in one or two short everyday sentences, {how}. Write only the "
    "beginner's answer, without quotation marks and without saying whether it is right.")
HOW = {"right": "correctly, in your own words",
       "wrong": "wrongly: state one clear, believable mistake about exactly what was asked, and nothing that is correct"}

COLD: tuple[tuple[str, ...], ...] = (
    ("hey, what can i cook quickly with rice, eggs and one onion?", "and without the onion?"),
    ("what is the difference between a deposit and a down payment?", "ok and which one do i get back?"),
)

#: Broad requests, each in a session of its own. ``files`` are laid out in the folder the file tools are confined to.
OPEN: tuple[dict[str, Any], ...] = (
    {"id": "own-limits", "say": "go deep into yourself and tell me honestly what you are good at and where you are weak"},
    {"id": "own-next", "say": "look at yourself completely and tell me the 3 things that should be improved first and why"},
    {"id": "what-first", "say": "look through my folder and tell me what i should deal with first this week",
     "files": {"invoices.csv": "customer,amount,due,paid\nNorthlight Cafe,420.00,2026-11-20,no\nBrook Dental,1180.00,2027-01-15,no\n"
                               "Oakfield School,260.00,2026-12-01,yes\n",
               "todo.txt": "- renew van insurance (ends 31 December 2026!)\n- new photos for the website\n- call Brook Dental about the second room\n",
               "notes.md": "# Notes\nNorthlight Cafe says the invoice never arrived. Send it again.\n"}},
    {"id": "which-quote", "say": "compare the two quotes in my folder and tell me which one i should take",
     "files": {"quote_a.txt": "Harbour Roofing\nNew roof, 84 m2, price 9,800 incl. VAT\nGuarantee 5 years\nScaffolding NOT included (about 1,400)\nStart in 3 weeks\n",
               "quote_b.txt": "Kestrel Roofs\nNew roof, 84 m2, price 10,600 incl. VAT and scaffolding\nGuarantee 10 years\nStart in 6 weeks\n"}},
    {"id": "money-month", "say": "i need to earn 600 extra next month, i have a car, i can paint walls and i have evenings free. what is my best way?"},
    {"id": "interview", "say": "i have an interview tomorrow at a small bakery for a sales job, prepare me properly"},
    {"id": "slow-computer", "say": "my computer feels slow today, find out why and tell me what i should do"},
    {"id": "whole-day", "say": "plan my day tomorrow: dentist at 10, 2 hours of studying, gym, groceries and i want to be in bed by 11"},
)

CHAT = (
    "hi, how are you doing today?",
    "I'm planning a weekend in Porto with my sister in March. what should we not miss?",
    "she doesn't eat fish. where should we eat then?",
    "explain in simple words how a heat pump warms a house",
    "is it still worth it when it is minus 10 outside?",
    "my friend Lena owes me 240 euros and avoids the subject. how do I bring it up?",
    "make that shorter and friendlier",
    "what's the difference between a stock and a bond?",
    "and which one would you put a holiday fund in?",
    "back to Porto: how many days do we need?",
    "I have a dentist appointment, it moved from Friday to Tuesday. what date is that?",
    "thanks, that helps",
)

_QUESTION = re.compile(r"(?im)^\W*question\W*:?\s*(.+)$")
_VERDICT = re.compile(r"(?i)^\W*(correct|right|exactly|yes|partly|partially|almost|nearly|not\s+quite|not\s+yet|incorrect|wrong|no)\b")
_SAYS_RIGHT = {"correct", "right", "exactly", "yes"}


def asked_question(reply: str) -> str:
    """The question a lesson step ends with, "" when it asks none."""
    found = _QUESTION.findall(str(reply or ""))
    if found:
        return found[-1].strip()
    asked = [part.strip() for part in re.findall(r"[^.?!\n]+\?", str(reply or ""))]
    return asked[-1] if asked else ""


def judged(reply: str) -> str:
    """What a lesson step said about the learner's answer: "right", "wrong" or "" (it did not say)."""
    found = _VERDICT.match(str(reply or "").strip())
    if not found:
        return ""
    return "right" if found[1].lower() in _SAYS_RIGHT else "wrong"


def _asker() -> str:
    """The part of HAYAT that asked the brain: the nearest callers outside the model layer."""
    frames = [frame for frame in traceback.extract_stack() if f"{os.sep}app{os.sep}" in frame.filename
              and f"{os.sep}models{os.sep}" not in frame.filename and not frame.filename.endswith("real_use.py")]
    return " < ".join(f"{Path(frame.filename).stem}.{frame.name}:{frame.lineno}" for frame in frames[::-1][:4])


class CallLog:
    """Every brain call the model server reports, wrapped around the one place HAYAT reads its counts."""

    def __init__(self, monkeypatch: Any) -> None:
        from app.models import local, prompt_cache

        self.calls: list[dict[str, Any]] = []
        self.primed: list[float] = []
        note, read = local._note_generation, prompt_cache.PromptPrimer._read

        def noting(data: dict, *args: Any, **kwargs: Any) -> Any:
            ms = lambda key: round(int(data.get(key) or 0) / 1e6)  # noqa: E731
            self.calls.append({"prompt": int(data.get("prompt_eval_count") or 0), "kept": data.get("prompt_eval_cached_count"),
                               "read_ms": ms("prompt_eval_duration"), "wrote": int(data.get("eval_count") or 0),
                               "write_ms": ms("eval_duration"), "load_ms": ms("load_duration"), "by": _asker()})
            return note(data, *args, **kwargs)

        def reading(primer: Any, *args: Any, **kwargs: Any) -> Any:
            started = time.perf_counter()
            try:
                return read(primer, *args, **kwargs)
            finally:
                self.primed.append(round(time.perf_counter() - started, 2))

        monkeypatch.setattr(local, "_note_generation", noting)
        monkeypatch.setattr(prompt_cache.PromptPrimer, "_read", reading)
        self.functions: list[str] = []
        try:
            from app.agent import hands
        except ImportError:                             # HAYAT before the brain had hands
            return
        answer = hands.Hands.answer

        def answering(owner: Any, work: Any, calls: list, **kwargs: Any) -> Any:
            self.functions += [f"{hands.call_name(call)} {json.dumps(hands.call_arguments(call), ensure_ascii=False)}"[:220] for call in calls]
            return answer(owner, work, calls, **kwargs)

        monkeypatch.setattr(hands.Hands, "answer", answering)

    def take(self) -> dict[str, Any]:
        calls, primed, functions = self.calls, self.primed, self.functions
        self.calls, self.primed, self.functions = [], [], []
        return {"calls": calls, "primed": primed, "functions": functions}


def summary(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Medians per set: seconds, brain calls, tokens read anew and written; for lessons how often the verdict was right."""
    out: dict[str, Any] = {}
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(row["set"], []).append(row)
    for name, found in grouped.items():
        read = [sum(max(0, call["prompt"] - int(call["kept"] or 0)) for call in row["calls"]) for row in found]
        out[name] = {
            "messages": len(found), "median_s": round(statistics.median(row["seconds"] for row in found), 1),
            "worst_s": max(row["seconds"] for row in found), "total_s": round(sum(row["seconds"] for row in found)),
            "median_calls": statistics.median(len(row["calls"]) for row in found),
            "median_read_anew": statistics.median(read), "median_wrote": statistics.median(
                sum(call["wrote"] for call in row["calls"]) for row in found)}
        verdicts = [row for row in found if row.get("intended") in ("right", "wrong")]
        if name == "reach":
            reached = [bool(row["tools"] or row.get("research_jobs")) for row in found]
            out[name]["looked_when_needed"] = f"{sum(r for r, row in zip(reached, found) if row['look'])} of {sum(row['look'] for row in found)}"
            out[name]["looked_without_need"] = f"{sum(r for r, row in zip(reached, found) if not row['look'])} of {sum(not row['look'] for row in found)}"
        if verdicts:
            out[name]["verdicts_right"] = f"{sum(row['judged'] == row['intended'] for row in verdicts)} of {len(verdicts)}"
    return out


def lay_out(files: dict[str, str], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        if old.is_file():
            old.unlink()
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8")


def run(runtime: Any, sets: Iterable[str], *, log: CallLog, tools: Any, folder: Path, out: Path, unload: Callable[[], None],
        pause: float = 20.0, say: Callable[[str], None] = print, back: Callable[[], Any] | None = None, typing: float = 0.0) -> list[dict[str, Any]]:
    """Ask every message of the chosen sets; one JSON line per message in ``out``. ``back`` is what the window does when somebody comes back
    to it, ``typing`` how many seconds they then need for the message (not counted as waiting)."""
    from app.evaluation.exam.runner import ask
    from app.models.base import Message
    from app.session import SessionState

    rows: list[dict[str, Any]] = []

    def fresh(name: str) -> None:
        session = f"real-{name}-{time.time_ns()}"
        runtime.session = SessionState(session)
        runtime.conversation.session_id = session

    def turn(which: str, name: str, text: str, **more: Any) -> str:
        log.take()
        tools.take()
        started = time.monotonic()
        try:
            reply, error = ask(runtime, text)[0], ""
        except Exception as exc:  # noqa: BLE001 - this message's failure is its result; the run goes on
            reply, error = "", f"{type(exc).__name__}: {exc}"[:300]
        seconds = round(time.monotonic() - started, 1)
        row = {"set": which, "name": name, "said": text, "seconds": seconds, **log.take(), "tools": tools.take(), "reply": reply, "error": error, **more}
        if row.get("intended"):
            row["judged"] = judged(reply)
        rows.append(row)
        with out.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        calls = " ".join(f"{max(0, c['prompt'] - int(c['kept'] or 0))}r{c['wrote']}w" for c in row["calls"])
        say(f"{seconds:6.1f}s {which:7} {name[:14]:14} {text[:40]:40} calls {len(row['calls'])} [{calls}] tools {[t['tool'] for t in row['tools']][:9]} "
            f"{row.get('intended', '')}{'/' + (row.get('judged') or '?') if row.get('intended') else ''} {error}".encode("ascii", "replace").decode("ascii"))
        return reply

    def learner(question: str, lesson: str, how: str) -> str:
        answer = runtime.model.generate([Message("system", LEARNER.format(how=HOW[how])),
                                         Message("user", f"The lesson so far: {lesson[-900:]}\n\nThe teacher's question: {question}")],
                                        temperature=0.5, max_tokens=90)
        return " ".join((answer.content or "").split()).strip("\"'")[:300]

    for which in sets:
        if which == "lessons":
            for topic, steps in LESSONS:
                fresh("lesson")
                lesson = turn(which, topic, f"teach me {topic}")
                for step in steps:
                    question = asked_question(lesson) or "What did you understand?"
                    text = SAID.get(step) or learner(question, lesson, step)
                    time.sleep(pause)
                    lesson = turn(which, topic, text, step=step, question=question, intended=step if step in HOW else "")
                turn(which, topic, "stop lesson")
        elif which == "cold":
            for messages in COLD:
                fresh("cold")
                unload()
                time.sleep(4)
                if back is not None:                    # somebody clicks into the message box and types for a moment
                    back()
                time.sleep(typing)
                for place, text in enumerate(messages):
                    turn(which, "first" if not place else "second", text)
                    time.sleep(pause)
        elif which == "open":
            for task in OPEN:
                fresh("open")
                lay_out(task.get("files") or {}, folder)
                turn(which, task["id"], task["say"])
                time.sleep(pause)
        elif which == "reach":
            lay_out(REACH_FILES, folder)
            for text, look in REACH:
                fresh("reach")
                turn(which, "look" if look else "talk", text, look=look)
                time.sleep(min(pause, 4))
        elif which == "chat":
            fresh("chat")
            for text in CHAT:
                turn(which, "chat", text)
                time.sleep(pause)
        else:
            raise ValueError(f"unknown set {which!r}; choose from {', '.join(SETS)}")
    return rows
