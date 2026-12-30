"""Practice tasks through the whole assistant; the conversations of those that code graded right are kept as examples for training.

Made-up tasks of the dev split only (never the validation or sealed ones, never anything of the owner's). Hard kinds are practised more often, with more freedom in the
words, so that ways are found the brain would not take by itself. It runs only when asked for:

    HAYAT_LIVE=1 HAYAT_PRACTICE_OUT=<file.jsonl> [HAYAT_PRACTICE_FROM=40] [HAYAT_PRACTICE_SECONDS=3600] pytest -s --timeout=0 tests/test_live_practice.py

    HAYAT_PRACTICE_TEXTS=1 with the same variables: ``test_long_texts`` has it write what stands in scripts/brain_training/long_texts.json (letters, stories, explanations, other languages).
    After a training on short answers alone the brain's long texts were half as long as asked for (29 December 2026).

    HAYAT_PRACTICE_AREAS=office with the same variables: only these areas (the default is all but office); HAYAT_PRACTICE_EACH=8 how many right ones are wanted of every kind;
    HAYAT_PRACTICE_SKIP=notice_day,call_hours leaves these kinds out.
    Two trainings without a single example of office work made the brain careless in it: it gave the price of the machine for that of its filter (29 December 2026).

FROM is the first unit of the split to use: those before it served to find faults. One line per task: {"task", "kind", "seconds", "correct", "wrote", "samples": [{"text": what the server
read and the brain wrote, "tools": bool}], "replies"}. What comes next stands in docs/training.md.
"""
from __future__ import annotations


import json
import os
import random
import time
from collections import Counter, defaultdict
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.environ.get("HAYAT_LIVE") != "1" or not os.environ.get("HAYAT_PRACTICE_OUT"), reason="only when practice is asked for")
BASE = "http://127.0.0.1:11435"
EASY, HARD = 3, 9                                      # how many right ones are wanted of a kind that always works, and of one that does not


def _ends(calls: list[dict]) -> list[dict]:
    """The last call of each conversation that only grew: it holds the earlier steps too."""
    kept: list[dict] = []
    for call in calls:
        if call["skip"] or call["finish"] not in ("stop", "") or not (call["content"].strip() or call["tool_calls"]):
            continue
        kept = [one for one in kept if call["messages"][:len(one["messages"])] != one["messages"] or len(call["messages"]) == len(one["messages"])] + [call]
    return kept


def _kept(calls: list[dict], base: str) -> list[dict]:
    """The conversations of a task as the server read them, with what the brain wrote."""
    from app.models.prompt_cache import _rendered

    samples = []
    for call in _ends(calls):
        payload = {"model": call["model"], "think": False, "options": {"num_ctx": call["num_ctx"]}, **({"tools": call["tools"]} if call["tools"] else {})}
        made = {"role": "assistant", "content": call["content"], **({"tool_calls": call["tool_calls"]} if call["tool_calls"] else {})}
        asked, whole = _rendered(base, {**payload, "messages": call["messages"]}), _rendered(base, {**payload, "messages": [*call["messages"], made]})
        if asked and whole and whole.startswith(asked):
            samples.append({"text": whole + "<|im_end|>", "asked": len(asked), "tools": bool(call["tools"]), "wrote": call["wrote"]})
    return samples


@pytest.mark.skipif(os.environ.get("HAYAT_PRACTICE_TEXTS") != "1", reason="only when long texts are asked for")
def test_long_texts(monkeypatch):
    """Long texts the brain writes itself, for it to learn that they stay long: whole, of the length that was asked for, in one script. A failed one is tried twice more with more freedom."""
    import re

    monkeypatch.setenv("OLLAMA_BASE_URL", BASE)
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.asked_length import wanted
    from app.evaluation.exam import runner
    from app.models.local import OllamaProvider, normalize_messages
    from app.resource_control import ResourceController
    from app.response_constraints import word_count
    from app.runtime import build_runtime
    from app.session import SessionState
    from app.stray_script import put_right, slips

    out, calls, real, freer = Path(os.environ["HAYAT_PRACTICE_OUT"]), [], OllamaProvider.generate, [False]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None, **more):
        if freer[0] and not response_schema and not more.get("likely"):
            temperature = max(.7, temperature or 0)
        response = real(self, messages, tools, temperature, response_schema, max_tokens, **more)
        calls.append({"messages": normalize_messages(messages), "tools": tools, "skip": bool(response_schema or more.get("likely")), "content": response.content or "",
                      "tool_calls": response.tool_calls or [], "finish": response.finish_reason, "wrote": response.usage.get("completion_tokens") or 0, "model": self.model, "num_ctx": self.num_ctx})
        return response

    monkeypatch.setattr(OllamaProvider, "generate", generate)
    out.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(line)["task"] for line in out.read_text(encoding="utf-8").splitlines()} if out.exists() else set()
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    print("resource mode:", ResourceController(runtime).preload_brain(wait=True), flush=True)
    wishes = json.loads((Path(__file__).parents[1] / "scripts/brain_training/long_texts.json").read_text(encoding="utf-8"))
    try:
        for number, asked in enumerate(wishes):
            name = f"text-{number:02d}"
            for attempt in range(3):
                if name in done:
                    break
                freer[0] = attempt > 0
                calls.clear()
                runtime.session = SessionState(f"text-{number}-{attempt}-{time.time_ns()}")
                runtime.conversation.session_id = runtime.session.session_id
                began = time.monotonic()
                reply, searched = runner.ask(runtime, asked)
                parts = lambda said: set(said.casefold().split()) if said.count(" ") > len(said) / 20 else set(said)      # noqa: E731  (Chinese has no blanks)
                told = parts(reply)
                samples = [one for one, call in zip(_kept(calls, BASE), _ends(calls)) if (words := parts(call["content"])) and len(told & words) >= .9 * len(words)
                           and len(words) >= .6 * len(told) and not call["tool_calls"]][-1:]                     # below it may stand a note of HAYAT's own ("Say 'install French' ...")
                raw = next((call["content"] for call in reversed(calls) if samples and call["content"].strip() and samples[0]["text"].rstrip().endswith(call["content"].strip()[-40:] + "<|im_end|>")), "")
                length = wanted(asked)
                why = ("no whole conversation" if not samples else "searched" if searched else "cut off" if not re.search(r"[.!?…»\"”’)\]*`।۔。！？؟|]\W*$", raw.strip()) and "```" not in raw[-8:]
                       else f"{word_count(raw)} words" if length and length.off(raw) else "letters of another script" if put_right(raw) != raw or slips(raw, "") else "could not cover" if "properly cover" in reply else "")
                row = {"task": name, "kind": f"text/{number:02d}", "family": "long text", "seconds": round(time.monotonic() - began, 1), "correct": not why, "why": why, "freer": freer[0],
                       "wrote": samples[0]["wrote"] if samples else 0, "calls": len(calls), "samples": [] if why else samples, "wrong": samples if why else [], "replies": [reply]}
                print(f"{name} {'ok ' if not why else '-- '} {row['seconds']:.0f}s {word_count(raw)} words {why} | {asked[:70]}", flush=True)
                if not why or attempt == 2:
                    with out.open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                    break
    finally:
        runtime.close(reason="texts recorded")


def test_practice(monkeypatch):
    monkeypatch.setenv("OLLAMA_BASE_URL", BASE)
    monkeypatch.setenv("HAYAT_DISABLE_BACKGROUND", "1")
    from app.evaluation.exam import core, runner
    from app.evaluation.pipeline import confine_files
    from app.models.local import OllamaProvider, normalize_messages
    from app.resource_control import ResourceController
    from app.runtime import build_runtime

    out, first = Path(os.environ["HAYAT_PRACTICE_OUT"]), int(os.environ.get("HAYAT_PRACTICE_FROM", "40"))
    until = time.monotonic() + float(os.environ.get("HAYAT_PRACTICE_SECONDS", "3600"))
    calls, real, freer = [], OllamaProvider.generate, [False]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None, **more):
        if freer[0] and not response_schema and not more.get("likely"):
            temperature = max(.7, temperature or 0)
        response = real(self, messages, tools, temperature, response_schema, max_tokens, **more)
        calls.append({"messages": normalize_messages(messages), "tools": tools, "skip": bool(response_schema or more.get("likely")), "content": response.content or "",
                      "tool_calls": response.tool_calls or [], "finish": response.finish_reason, "wrote": response.usage.get("completion_tokens") or 0, "model": self.model, "num_ctx": self.num_ctx})
        return response

    monkeypatch.setattr(OllamaProvider, "generate", generate)
    out.parent.mkdir(parents=True, exist_ok=True)
    seen = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()] if out.exists() else []
    areas = [area.strip() for area in os.environ.get("HAYAT_PRACTICE_AREAS", "").split(",") if area.strip()]
    units = {area: core.generate("dev", 1, areas=[area]) for area in areas} or {None: core.generate("dev", 1), "discovery": core.generate("dev", 1, areas=["discovery"])}
    each = int(os.environ.get("HAYAT_PRACTICE_EACH", "0"))
    # "reasoning" is eighteen kinds in one family: told apart by their place in the unit.
    size = {area: Counter(task.family for task in tasks) for area, tasks in units.items()}

    def kind_of(task) -> str:
        number, count = int(task.id.rsplit("-d", 1)[1]), next(sizes[task.family] for sizes in size.values() if task.family in sizes)
        return f"reasoning/{number % count}" if task.family == "reasoning" else task.family

    waiting: dict[str, list] = defaultdict(list)
    for sizes in size.values():
        for family, count in sizes.items():
            for number in range(first * count, (first + 14) * count):
                task = core.one_task(f"{family}-d{number:02d}")
                waiting[kind_of(task)].append(task)
    for kind in filter(None, os.environ.get("HAYAT_PRACTICE_SKIP", "").split(",")):
        waiting.pop(kind.strip(), None)
    right, tried = Counter(), Counter()
    for row in seen:
        right[row["kind"]] += row["correct"]
        tried[row["kind"]] += 1
        if row["kind"] in waiting:
            waiting[row["kind"]] = [task for task in waiting[row["kind"]] if task.id != row["task"]]
    print(len(waiting), "kinds,", sum(map(len, waiting.values())), "tasks to choose from,", len(seen), "done before", flush=True)
    runtime = build_runtime(interactive_approvals=False, use_model=True, start_background_services=False)
    print("resource mode:", ResourceController(runtime).preload_brain(wait=True), flush=True)
    root, tools = confine_files(runtime, out.parent / "files"), runner.ToolLog(runtime.registry)
    dice = random.Random(20261228)
    try:
        while time.monotonic() < until:
            def need(kind: str) -> float:
                hard = tried[kind] and right[kind] < tried[kind]
                return max(each, HARD if hard else EASY) - right[kind] - .25 * max(0, tried[kind] - 12) + dice.random()

            open_kinds = [kind for kind in waiting if waiting[kind] and need(kind) > .999]
            if not open_kinds:
                break
            kind = max(open_kinds, key=need)
            task = waiting[kind].pop(0)
            freer[0] = bool(tried[kind] and right[kind] < tried[kind])
            calls.clear()
            row = runner.run_task(runtime, task, root, tools, wait=60, sleep=time.sleep)
            good, tried[kind], right[kind] = bool(row["correct"]), tried[kind] + 1, right[kind] + bool(row["correct"])
            samples = _kept(calls, BASE)                                               # of a wrong answer too: to try whether a second look finds the mistake; never learned
            with out.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"task": task.id, "kind": kind, "family": task.family, "seconds": row["seconds"], "correct": good, "why": row["why"][:200], "freer": freer[0],
                                         "wrote": sum(call["wrote"] for call in calls), "calls": len(calls), "samples": samples if good else [], "wrong": [] if good else samples, "replies": row.get("replies") or []}, ensure_ascii=False) + "\n")
            print(f"{sum(tried.values())} {'ok ' if good else '-- '} {task.id} {row['seconds']:.0f}s {len(calls)} calls, wrote {sum(call['wrote'] for call in calls)}, {len(samples)} kept"
                  f"{' (freer)' if freer[0] else ''}  ({sum(right.values())} right; {kind} {right[kind]}/{tried[kind]})", flush=True)
    finally:
        runtime.close(reason="practice recorded")
