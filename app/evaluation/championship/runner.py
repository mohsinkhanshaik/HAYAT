"""Running a candidate model over the championship tasks: an OpenAI-compatible server (llama.cpp's llama-server, LM
Studio) or Ollama's native API. Results go to one JSON line per task and a run can be resumed after a stop."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.evaluation.championship.core import Task, grade
from app import concurrency


@dataclass
class Candidate:
    name: str
    endpoint: str                         # http://127.0.0.1:8090/v1 (openai) or http://127.0.0.1:11435 (ollama)
    model: str = "candidate"
    api: str = "openai"                   # openai | ollama
    params: dict = field(default_factory=dict)
    template: dict = field(default_factory=dict)      # chat_template_kwargs, e.g. {"reasoning_effort": "high"}
    system: str = ""
    timeout: float = 1200.0
    notes: str = ""
    tools: bool = False                   # offer a sandboxed Python tool while answering (OpenAI API only)
    max_tool_rounds: int = 6

    def describe(self) -> dict:
        return {"name": self.name, "model": self.model, "api": self.api, "params": self.params,
                "template": self.template, "system": self.system, "notes": self.notes, "tools": self.tools}


PYTHON_TOOL = {"type": "function", "function": {
    "name": "run_python",
    "description": ("Run a short Python 3 program and return what it prints. Use it to calculate, count, enumerate, "
                    "search or check an answer exactly. Standard library calculation modules only (math, itertools, "
                    "fractions, collections, functools, heapq, re, statistics...); no files, network or input."),
    "parameters": {"type": "object", "properties": {"code": {"type": "string", "description": "the program; print "
                                                                                              "the values you need"}},
                   "required": ["code"]}}}
LAST_ROUND = ("You have used all the calculations you are allowed. Do not call any tool now: give your final answer "
              "from what you have found, in the required format.")


def _local_http(url: str) -> str:
    """Only a model server on this computer, over http(s): the zero-cost rule, and no file: or custom scheme."""
    from urllib.parse import urlparse

    from app.policy.cost import require_local_endpoint

    if urlparse(url).scheme not in ("http", "https"):
        raise ValueError(f"not an http(s) address: {url}")
    require_local_endpoint(url)
    return url


def _post(url: str, body: dict, timeout: float) -> dict:
    _local_http(url)
    data = json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - local model server only
        return json.loads(resp.read().decode("utf-8"))


def ask(candidate: Candidate, prompt: str) -> dict:
    """One completion: the visible reply, any separate reasoning text, token counts and wall time."""
    messages = ([{"role": "system", "content": candidate.system}] if candidate.system else []) + \
        [{"role": "user", "content": prompt}]
    started = time.perf_counter()
    if candidate.api == "ollama":
        options = {k: v for k, v in candidate.params.items() if k not in ("max_tokens", "think")}
        if "max_tokens" in candidate.params:
            options["num_predict"] = candidate.params["max_tokens"]
        body = {"model": candidate.model, "messages": messages, "stream": False, "options": options}
        if "think" in candidate.params:
            body["think"] = candidate.params["think"]
        out = _post(candidate.endpoint.rstrip("/") + "/api/chat", body, candidate.timeout)
        message = out.get("message", {})
        return {"reply": message.get("content", ""), "reasoning": message.get("thinking", "") or "",
                "tokens": out.get("eval_count", 0), "prompt_tokens": out.get("prompt_eval_count", 0),
                "seconds": time.perf_counter() - started, "finish": out.get("done_reason", "")}
    tokens = prompt_tokens = calls = 0
    reasoning = []
    for _round in range(candidate.max_tool_rounds + 1):
        if candidate.tools and calls and _round == candidate.max_tool_rounds:
            # The tool budget is spent. Without this a model still mid-search wrote another tool call as plain text
            # and never answered (championship 2026-12-05, induction tasks, six rounds each).
            messages = messages + [{"role": "user", "content": LAST_ROUND}]
        body = {"model": candidate.model, "messages": messages, "stream": False, **candidate.params}
        if candidate.template:
            body["chat_template_kwargs"] = candidate.template
        if candidate.tools and _round < candidate.max_tool_rounds:
            body["tools"] = [PYTHON_TOOL]
        out = _post(candidate.endpoint.rstrip("/") + "/chat/completions", body, candidate.timeout)
        choice = out["choices"][0]
        message = choice.get("message", {})
        usage = out.get("usage", {})
        tokens += usage.get("completion_tokens", 0)
        prompt_tokens += usage.get("prompt_tokens", 0)
        if message.get("reasoning_content"):
            reasoning.append(message["reasoning_content"])
        tool_calls = message.get("tool_calls") or []
        if not (candidate.tools and tool_calls):
            return {"reply": message.get("content") or "", "reasoning": "\n".join(reasoning), "tokens": tokens,
                    "prompt_tokens": prompt_tokens, "seconds": time.perf_counter() - started,
                    "finish": choice.get("finish_reason", ""), "timings": out.get("timings", {}), "tool_calls": calls}
        from app.evaluation.championship.sandbox import run_snippet

        messages = messages + [{"role": "assistant", "content": message.get("content") or "",
                                "tool_calls": tool_calls}]
        for call in tool_calls:
            calls += 1
            try:
                code = json.loads(call["function"]["arguments"]).get("code", "")
            except (ValueError, KeyError, AttributeError):
                code = ""
            result = run_snippet(code) if code else "No code was given."
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": result})
    return {"reply": "", "reasoning": "\n".join(reasoning), "tokens": tokens, "prompt_tokens": prompt_tokens,
            "seconds": time.perf_counter() - started, "finish": "tool_rounds", "tool_calls": calls}


def _done_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    ids = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            if not row.get("error"):
                ids.add(row["task"])
    return ids


def parse_rows(text: str) -> list[dict]:
    """One row per task from a results file's text: a later row replaces an earlier one unless it is an error."""
    rows: dict[str, dict] = {}
    for line in text.splitlines():
        if line.strip():
            row = json.loads(line)
            if not row.get("error") or row["task"] not in rows:
                rows[row["task"]] = row
    return list(rows.values())


def load_rows(path: Path) -> list[dict]:
    return parse_rows(path.read_text(encoding="utf-8")) if path.exists() else []


def run(candidate: Candidate, tasks: list[Task], out: Path, *, workers: int = 1, keep_text: int = 6000,
        progress=print) -> list[dict]:
    """Ask every task not yet answered in ``out`` and append one graded row per task."""
    out.parent.mkdir(parents=True, exist_ok=True)
    done = _done_ids(out)
    todo = [t for t in tasks if t.id not in done]
    lock = threading.Lock()
    if not (out.parent / "candidate.json").exists():
        (out.parent / "candidate.json").write_text(json.dumps(candidate.describe(), indent=2), encoding="utf-8")

    def one(task: Task) -> dict:
        try:
            answer = ask(candidate, task.prompt)
        except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError) as exc:
            return {"task": task.id, "family": task.family, "error": f"{type(exc).__name__}: {exc}"[:300],
                    "correct": False, "abstained": False, "confidence": None, "seconds": 0.0}
        graded = grade(task, answer["reply"])
        return {"task": task.id, "family": task.family, "language": task.language, **graded,
                "seconds": round(answer["seconds"], 2), "tokens": answer["tokens"],
                "prompt_tokens": answer["prompt_tokens"], "finish": answer["finish"],
                "reasoning_chars": len(answer["reasoning"]), "tool_calls": answer.get("tool_calls", 0),
                "reply": answer["reply"][-keep_text:],
                "reasoning_tail": answer["reasoning"][-1500:], "expected": task.record()["answer"],
                "candidate": candidate.name}

    rows = []
    with concurrency.Pool(max_workers=max(1, workers), context=concurrency.FRESH) as pool:
        futures = {pool.submit(one, t): t for t in todo}
        for k, future in enumerate(as_completed(futures), 1):
            row = future.result()
            with lock, out.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            rows.append(row)
            mark = "ERR" if row.get("error") else ("ok " if row["correct"] else ("abs" if row["abstained"] else "-- "))
            progress(f"[{candidate.name}] {k}/{len(todo)} {mark} {row['task']} {row.get('seconds', 0):.0f}s "
                     f"{row.get('tokens', 0)}t {row.get('why', row.get('error', ''))[:80]}")
    return rows


def summary_line(name: str, rows: list[dict]) -> str:
    from app.evaluation.championship.stats import summarize
    s = summarize(rows)
    lo, hi = s["ci95"]
    cal = f"ECE {s['ece']:.3f} Brier {s['brier']:.3f}" if s["ece"] is not None else "no confidence"
    return (f"{name}: {s['correct']}/{s['tasks']} = {s['accuracy']:.1%} [{lo:.1%}, {hi:.1%}], abstained "
            f"{s['abstained']}, {cal}, median {s['median_seconds']}s, mean {s['mean_tokens']:.0f} tokens")


def info(candidate: Candidate) -> Any:
    """What the server says about itself (llama-server /props), for the record."""
    try:
        base = candidate.endpoint.rstrip("/")
        base = base[:-3] if base.endswith("/v1") else base
        with urllib.request.urlopen(_local_http(base + "/props"), timeout=10) as resp:  # noqa: S310 - local server
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError):
        return None
