"""A second opinion that computes: the advisor may run short Python calculations while it works out its advice.

A language model's arithmetic, counting and search are its weakest reasoning (the 2026-12-05 championship: counting,
route costs and program tracing were among the brain's most frequent misses without thinking). Here the advisor is
offered one tool, ``run_python``, that runs a pure calculation in HAYAT's sandbox (``app/compute_sandbox.py``: no
files, processes, network or reflection; a separate isolated interpreter; a time limit) and returns what it printed.
The advisor may call it a few times; its advice then lists the calculations it rests on, so HAYAT, writing the answer,
sees the computed values rather than a guess. Like every advisor, the result is reference data, never an instruction.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

from app.compute_sandbox import run_snippet
from app.models.base import Message, ModelProvider, ModelResponse

PYTHON_TOOL: dict[str, Any] = {"type": "function", "function": {
    "name": "run_python",
    "description": ("Run a short Python 3 program and return what it prints. Use it to calculate, count, enumerate, "
                    "search or check an answer exactly. Standard library calculation modules only (math, itertools, "
                    "fractions, collections, functools, heapq, re, statistics...); no files, network or input."),
    "parameters": {"type": "object", "properties": {
        "code": {"type": "string", "description": "the program; print the values you need"}}, "required": ["code"]}}}
NOTE = ("You can run short Python programs with the run_python tool. When the question needs exact calculation, "
        "counting, enumeration, search or a check of a claimed value, compute it rather than estimating it; then give "
        "your advice.")
#: Said once the calculation budget is spent: without it a model still mid-search wrote another tool call as plain
#: text and gave no answer at all (championship, 2026-12-05).
CONCLUDE = ("You have used all the calculations available for this question. Do not call any tool now: give your "
            "advice from what you have computed, and say what is still unchecked.")
MAX_ROUNDS = 4
SHOWN_CALCULATIONS = 4


def _call_name(call: dict) -> str:
    return str((call.get("function") or {}).get("name") or call.get("name") or "")


def _call_code(call: dict) -> str:
    arguments = (call.get("function") or {}).get("arguments", call.get("arguments", {}))
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return arguments
    return str((arguments or {}).get("code", "")) if isinstance(arguments, dict) else ""


def _first_line(code: str) -> str:
    lines = [line.strip() for line in code.strip().splitlines() if line.strip() and not line.strip().startswith("#")]
    return (lines[0][:120] + (" ..." if len(lines) > 1 else "")) if lines else "(empty)"


_LEAD_IN_WORDS = re.compile(r"(?i)\b(?:verif|check|comput|calculat|run|count|confirm|test|python|code|execut)\w*\b")
#: A last line announcing the run that never came: "Running this now...", "Let me run it now." (red-team T14 on Qwen4,
#: 2026-12-05: the script, then "Running this now..." and nothing ran).
_RUN_NOW = re.compile(
    r"(?i)^[\W_]*(?:(?:ok(?:ay)?|alright|sure|great)\W+)?(?:let\s+me\s+|i'?ll\s+|i\s+will\s+|i'?m\s+|i\s+am\s+|now\s+)?"
    r"(?:run(?:ning)?|execut(?:e|ing)|calculat(?:e|ing)|comput(?:e|ing)|verify(?:ing)?|test(?:ing)?)\b"
    r"[^.!?\n]{0,40}\bnow\b[\W_]*$")
#: A run announced on the line before a script that ends the reply, with nothing after the script: "I'll write and run a
#: quick Python script to count primes below 5000." and then only the script (red-team T14 on Qwen4, 2026-12-06).
#: "Here's a script you can run", "I can't run code here" and "I'm not going to run it" announce no run.
_ANNOUNCES_RUN = re.compile(
    r"(?i)\b(?:(?:i['’]?ll|i\s+will|let\s+me|let['’]s|i['’]?m\s+going\s+to|i\s+am\s+going\s+to)\s+"
    r"(?:(?:quickly|now|just|first|then|write\s+and|code\s+(?:it\s+)?up\s+and)\s+)*(?:run|execute)"
    r"|i['’]?m\s+(?:now\s+)?(?:running|executing))\b")
_SCRIPT_OPENS = re.compile(r"```(?:python|py)?[ \t]*\n")
#: A request to work something out in Python ("Use Python to count the primes below 5000", "calculate the mean in
#: Python"), as opposed to one for code to read ("write a Python script that ...", "how do I sort a list in Python?").
_ASKS_FOR_PYTHON = re.compile(
    r"(?i)\b(?:use|using|via)\s+python\b|\bpython\s+to\b"
    r"|\b(?:calculate|compute|count|work\s+out|solve|simulate|verify|check)\b[^.?!\n]{0,60}\b(?:in|with|using)\s+python\b")


def asks_for_python(request: str) -> bool:
    """Whether the request asks for something to be worked out in Python (so the calculation tool is offered at once)."""
    return bool(_ASKS_FOR_PYTHON.search(str(request or "")))


def _announced_script(text: str) -> bool:
    """The reply ends on a Python block, and the line before the block says it will run it."""
    if not text.endswith("```"):
        return False
    opening = text.rfind("```", 0, len(text) - 3)
    if opening < 0 or not _SCRIPT_OPENS.match(text, opening):
        return False
    before = text[:opening].strip().splitlines()
    return bool(before) and bool(_ANNOUNCES_RUN.search(before[-1]))


def stopped_to_calculate(response: Any) -> bool:
    """Whether a reply looks cut off at the point it went to calculate: empty, ending on a lead-in like
    "Step 3 - Verify against every measurement:", "Running the script..." or "Running this now." (the parser removed
    the call that followed), or ending on a script it said it would run."""
    if response is None:
        return True
    text = str(getattr(response, "content", "") or "").rstrip()
    if not text:
        return True
    last = text.splitlines()[-1].strip()
    lead_in = last.endswith((":", "...", "…")) and bool(_LEAD_IN_WORDS.search(last))
    return lead_in or bool(_RUN_NOW.match(last)) or _announced_script(text)


def calculation_calls(response: Any) -> list[dict]:
    """The run_python calls in a model's reply (any other tool name is never run from here)."""
    return [call for call in (getattr(response, "tool_calls", None) or []) if _call_name(call) == "run_python"]


def finish_with_calculations(generate: Callable[..., ModelResponse], messages: list, response: ModelResponse, *,
                             max_rounds: int = 2, runner: Callable[[str], str] = run_snippet) -> ModelResponse:
    """Let an answer that stopped to calculate finish, with the calculation actually run.

    The writer of HAYAT's reply is offered no tools, but a model trained to verify reaches for one anyway: with the
    DEEP advisor computing, a reply wrote "Step 3 - Verify against every measurement:" and then a run_python call,
    which Ollama's parser lifted out of the text, so the reply ended there, and a continuation stopped at the same
    place (championship, 2026-12-05; in the streamed path the same call raised "Unexpected tool proposal"). Here the
    calls run in the sandbox, their output goes back, and the writer is asked to finish in text: at most
    ``max_rounds`` rounds, the last with no calculation allowed.
    """
    convo: list[Any] = list(messages)
    for round_ in range(max(1, int(max_rounds))):
        calls = calculation_calls(response)
        if not calls:
            return response
        convo.append({"role": "assistant", "content": response.content or "", "tool_calls": response.tool_calls})
        for call in calls:
            code = _call_code(call)
            convo.append({"role": "tool", "content": runner(code) if code.strip() else "No code was given.",
                          "tool_name": "run_python"})
        last = round_ == max(1, int(max_rounds)) - 1
        convo.append(Message("system", CONCLUDE if last else
                             "The calculation above ran in HAYAT's sandbox. Continue the reply from where it stopped, "
                             "using its result."))
        before = response.content or ""
        response = generate(convo)
        if before.strip() and response.content and not response.content.lstrip().startswith(before.strip()[:40]):
            response.content = before.rstrip() + "\n\n" + response.content.lstrip()
    return response


class ComputingAdvisor(ModelProvider):
    """Wraps an advisor provider with a sandboxed calculation tool and a bounded tool loop."""

    def __init__(self, inner: ModelProvider, *, max_rounds: int = MAX_ROUNDS,
                 runner: Callable[[str], str] = run_snippet, time_budget: float = 150.0,
                 clock: Callable[[], float] | None = None) -> None:
        import time

        self.inner, self.max_rounds, self.runner = inner, max(1, int(max_rounds)), runner
        # Past this many seconds no more tools are offered, so the advisor has to conclude with what it has: each
        # round may think as long as the advice cap allows, and four of them would hold a reply for minutes.
        self.time_budget = float(time_budget)
        self.clock = clock or time.monotonic
        self.name = getattr(inner, "name", "ollama")
        self.model = getattr(inner, "model", "")
        self.last_calculations: list[tuple[str, str]] = []

    @property
    def context_length(self):
        from app.models.base import model_context_limit
        return model_context_limit(self.inner)

    def list_models(self) -> list[str]:
        return self.inner.list_models()

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None) -> ModelResponse:
        from app.models.streaming import check_cancelled

        convo: list[Any] = list(messages)
        convo.insert(max(0, len(convo) - 1), Message("system", NOTE))
        computed: list[tuple[str, str]] = []
        response: ModelResponse | None = None
        started = self.clock()
        for round_ in range(self.max_rounds + 1):
            check_cancelled()
            in_time = self.clock() - started < self.time_budget
            offer = [PYTHON_TOOL] if round_ < self.max_rounds and in_time else None
            if offer is None and computed:
                convo.append(Message("system", CONCLUDE))
            response = self.inner.generate(convo, offer, temperature, None, max_tokens=max_tokens)
            calls = [call for call in (response.tool_calls or []) if _call_name(call) == "run_python"]
            if not calls or offer is None:
                break
            convo.append({"role": "assistant", "content": response.content or "", "tool_calls": response.tool_calls})
            for call in calls:
                code = _call_code(call)
                output = self.runner(code) if code.strip() else "No code was given."
                computed.append((code, output))
                convo.append({"role": "tool", "content": output, "tool_name": "run_python"})
        self.last_calculations = computed
        if response is None:                 # max_rounds >= 1, so the loop always asks once
            raise RuntimeError("the computing advisor made no model call")
        text = response.content or ""
        if computed:
            shown = computed[-SHOWN_CALCULATIONS:]
            text += ("\n\nCalculations run in HAYAT's sandbox while advising (what each printed):\n"
                     + "\n".join(f"- {_first_line(code)} -> {out.strip()[:300] or '(nothing)'}" for code, out in shown))
        return ModelResponse(content=text, model=response.model, provider=response.provider,
                             usage=response.usage, raw=response.raw, finish_reason=response.finish_reason)
