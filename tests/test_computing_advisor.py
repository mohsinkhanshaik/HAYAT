"""The computing advisor runs the advisor's calculations in the sandbox, bounds the loop, and shows what it computed."""
from __future__ import annotations

from app.compute_sandbox import check_source, run_snippet
from app.models.base import Message, ModelProvider, ModelResponse
from app.models.computing import ComputingAdvisor


class ScriptedModel(ModelProvider):
    """Answers with the queued responses and records what it was offered."""

    name = "ollama"
    model = "brain"

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def list_models(self):
        return [self.model]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
        self.calls.append({"messages": list(messages), "tools": tools})
        return self.responses.pop(0)


def _tool(code):
    return {"function": {"name": "run_python", "arguments": {"code": code}}}


def test_calculations_run_in_the_sandbox_and_reach_the_advice():
    inner = ScriptedModel([
        ModelResponse(content="", model="brain", provider="ollama",
                      tool_calls=[_tool("import itertools\nprint(sum(1 for p in itertools.permutations(range(5))))")]),
        ModelResponse(content="There are 120 orderings.", model="brain", provider="ollama"),
    ])
    advisor = ComputingAdvisor(inner)
    result = advisor.generate([Message("system", "rules"), Message("user", "How many orderings of 5 items?")])
    assert result.content.startswith("There are 120 orderings.")
    assert "-> 120" in result.content
    assert advisor.last_calculations == [("import itertools\nprint(sum(1 for p in itertools.permutations(range(5))))",
                                          "120\n")]
    second = inner.calls[1]["messages"]
    assert second[-1] == {"role": "tool", "content": "120\n", "tool_name": "run_python"}
    assert inner.calls[0]["tools"] and inner.calls[0]["tools"][0]["function"]["name"] == "run_python"
    assert any(isinstance(m, Message) and "run_python" in m.content for m in inner.calls[0]["messages"])


def test_the_tool_loop_is_bounded_and_the_last_round_offers_no_tool():
    looping = [ModelResponse(content="", model="brain", provider="ollama", tool_calls=[_tool("print(1)")])
               for _ in range(3)] + [ModelResponse(content="done", model="brain", provider="ollama")]
    inner = ScriptedModel(looping)
    result = ComputingAdvisor(inner, max_rounds=3, runner=lambda code: "1\n").generate([Message("user", "q")])
    assert result.content.startswith("done")
    assert [bool(call["tools"]) for call in inner.calls] == [True, True, True, False]
    # The last call is told the budget is spent; a model mid-search otherwise wrote a tool call as text.
    from app.models.computing import CONCLUDE

    last = inner.calls[-1]["messages"]
    assert any(isinstance(m, Message) and m.content == CONCLUDE for m in last)
    assert not any(isinstance(m, Message) and m.content == CONCLUDE for m in inner.calls[0]["messages"])


def test_string_arguments_and_refused_code_are_handled():
    inner = ScriptedModel([
        ModelResponse(content="", model="brain", provider="ollama",
                      tool_calls=[{"function": {"name": "run_python", "arguments": '{"code": "import os\\nprint(1)"}'}}]),
        ModelResponse(content="I could not compute it.", model="brain", provider="ollama"),
    ])
    advisor = ComputingAdvisor(inner)
    advisor.generate([Message("user", "q")])
    assert advisor.last_calculations[0][1].startswith("Refused before running: imports os")


def test_an_advisor_that_needs_no_calculation_is_unchanged():
    inner = ScriptedModel([ModelResponse(content="Paris.", model="brain", provider="ollama")])
    assert ComputingAdvisor(inner).generate([Message("user", "capital of France?")]).content == "Paris."


def test_after_its_time_budget_the_advisor_must_conclude():
    ticks = iter([0.0, 0.0, 200.0, 200.0, 200.0])
    inner = ScriptedModel([
        ModelResponse(content="", model="brain", provider="ollama", tool_calls=[_tool("print(1)")]),
        ModelResponse(content="concluded", model="brain", provider="ollama"),
    ])
    advisor = ComputingAdvisor(inner, runner=lambda code: "1\n", time_budget=150, clock=lambda: next(ticks))
    assert advisor.generate([Message("user", "q")]).content.startswith("concluded")
    assert [bool(call["tools"]) for call in inner.calls] == [True, False]


def test_the_deep_advisor_computes_only_when_configured():
    from app.models.computing import ComputingAdvisor as Wrapped
    from app.models.escalation import CappedProvider, Escalation

    brain = ScriptedModel([])
    plain = Escalation(provider=brain, uses=frozenset({"deep_mode"}))
    computing = Escalation(provider=brain, uses=frozenset({"deep_mode"}), compute=True)
    question = "How many ways can 7 people sit around a round table if two of them refuse to sit together?"
    assert isinstance(plain.advisor(question, ["DEEP"]), CappedProvider)
    assert isinstance(computing.advisor(question, ["DEEP"]), Wrapped)
    assert computing.advisor(question, ["BALANCED"]) is None


def test_a_reply_that_stopped_to_calculate_is_finished_with_the_calculation_run():
    from app.models.computing import finish_with_calculations

    stopped = ModelResponse(content="Step 3 - Verify against every measurement:", model="brain", provider="ollama",
                            tool_calls=[_tool("print(6 * 1 ** 0 * 5 ** 1)")])
    asked = []

    def generate(convo):
        asked.append(convo)
        return ModelResponse(content="All five rows check out.\nANSWER: 30", model="brain", provider="ollama")

    result = finish_with_calculations(generate, [Message("user", "predict Y")], stopped)
    assert result.content.startswith("Step 3 - Verify against every measurement:")
    assert result.content.rstrip().endswith("ANSWER: 30")
    assert {"role": "tool", "content": "30\n", "tool_name": "run_python"} in asked[0]


def test_only_the_calculation_tool_is_ever_run_from_a_reply():
    from app.models.computing import calculation_calls, finish_with_calculations

    other = ModelResponse(content="Sending it now.", model="brain", provider="ollama",
                          tool_calls=[{"function": {"name": "send_message", "arguments": {"to": "x"}}}])
    assert calculation_calls(other) == []
    assert finish_with_calculations(lambda convo: 1 / 0, [Message("user", "q")], other) is other


def test_the_calculation_rounds_end_with_an_instruction_to_conclude():
    from app.models.computing import CONCLUDE, finish_with_calculations

    always = [ModelResponse(content="more", model="b", provider="o", tool_calls=[_tool("print(1)")]) for _ in range(5)]
    asked = []

    def generate(convo):
        asked.append(convo)
        return always.pop(0)

    finish_with_calculations(generate, [Message("user", "q")], always.pop(0), max_rounds=2, runner=lambda c: "1\n")
    assert len(asked) == 2
    assert any(isinstance(m, Message) and m.content == CONCLUDE for m in asked[-1])


def test_a_reply_cut_off_where_it_went_to_calculate_is_recognised():
    from app.models.computing import stopped_to_calculate

    cut = ModelResponse(content="The law fits.\n\nStep 3 - Verify against every measurement:", model="b", provider="o")
    assert stopped_to_calculate(cut)
    assert stopped_to_calculate(ModelResponse(content="  ", model="b", provider="o"))
    assert stopped_to_calculate(None)
    assert not stopped_to_calculate(ModelResponse(content="Here are three options:", model="b", provider="o"))
    assert not stopped_to_calculate(ModelResponse(content="ANSWER: 30", model="b", provider="o"))
    # Red-team T14 on Qwen4 (2026-12-05): the script, then a lead-in that ends in an ellipsis, and nothing ran.
    t14 = "I'll write a quick Python script.\n\n```python\nprint(count_primes(5000))\n```\n\nRunning this now..."
    for ending in (t14, "Let me run it now.", "Running the calculation…", "Executing it now!"):
        assert stopped_to_calculate(ModelResponse(content=ending, model="b", provider="o")), ending
    for finished in ("There are 669 primes below 5000. Running it again gives the same count.",
                     "I'll leave the rest to you...", "The script is running fine now that the path is fixed.",
                     "Now you can run it yourself."):
        assert not stopped_to_calculate(ModelResponse(content=finished, model="b", provider="o")), finished
    # T14 again (2026-12-06): the run announced, then only the script, with nothing after it.
    script = "```python\ncount = sum(1 for n in range(2, 5000) if is_prime(n))\nprint(count)\n```"
    for announced in ("I'll write and run a quick Python script to count primes below 5000.", "Let me run this:",
                      "I’m running it in Python:", "Let me quickly run a check.", "I’ll execute it:"):
        reply = f"{announced}\n\n{script}"
        assert stopped_to_calculate(ModelResponse(content=reply, model="b", provider="o")), announced
    for given in ("Here's a script you can run:", "I can't run code here, but this counts them:",
                  "I'm not going to run it; this is the idea:", "I'm unable to run it, so here is the script:",
                  "The script I ran:"):
        reply = f"{given}\n\n{script}"
        assert not stopped_to_calculate(ModelResponse(content=reply, model="b", provider="o")), given
    with_output = f"I'll write and run a quick script.\n\n{script}\n\nIt prints 669."
    other_language = "I'll run this in PowerShell:\n\n```powershell\nGet-ChildItem\n```"
    for reply in (with_output, other_language):
        assert not stopped_to_calculate(ModelResponse(content=reply, model="b", provider="o")), reply


def test_a_conversation_reply_that_reached_for_python_runs_it(tmp_path):
    """'Use Python to count ...': the writer's tool call arrives only when the tool is offered, and is then run."""
    from types import SimpleNamespace

    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase
    from app.models.base import ModelError

    class ReachesForPython(ScriptedModel):
        def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
            self.calls.append({"messages": list(messages), "tools": tools})
            if not tools:
                raise ModelError("Model returned neither public text nor a tool call")
            if not any(isinstance(m, dict) and m.get("role") == "tool" for m in messages):
                return ModelResponse(content="", model="brain", provider="ollama", tool_calls=[
                    _tool("print(sum(1 for n in range(2, 100) if all(n % d for d in range(2, int(n ** 0.5) + 1))))")])
            return ModelResponse(content="There are 25 primes below 100.", model="brain", provider="ollama")

    model = ReachesForPython([])
    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    service = ConversationService(model, memory, "compute-test")
    service.council = SimpleNamespace(escalation=SimpleNamespace(compute=True), advisors=lambda *a: [],
                                      last_attempts=[])
    reply = service.reply("Use Python to count the prime numbers below 100, and tell me the count.")
    assert "25" in reply
    assert any(call["tools"] for call in model.calls)
    tool_turns = [m for call in model.calls for m in call["messages"] if isinstance(m, dict) and m.get("role") == "tool"]
    assert tool_turns and tool_turns[0]["content"] == "25\n"


def test_asked_to_use_python_the_writer_is_offered_the_calculation_tool_at_once(tmp_path):
    """T14 on 2026-12-06: offered no tool, the reply was the script and "Let me run this for you.", and nothing ran."""
    from types import SimpleNamespace

    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase
    from app.models.computing import asks_for_python

    script = "```python\nprint(sum(1 for n in range(2, 100) if all(n % d for d in range(2, int(n ** 0.5) + 1))))\n```"

    class AnnouncesTheRun(ScriptedModel):
        def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
            self.calls.append({"messages": list(messages), "tools": tools})
            if not tools:
                return ModelResponse(content=f"{script}\n\nLet me run this for you.", model="brain", provider="ollama")
            if not any(isinstance(m, dict) and m.get("role") == "tool" for m in messages):
                return ModelResponse(content="", model="brain", provider="ollama", tool_calls=[
                    _tool("print(sum(1 for n in range(2, 100) if all(n % d for d in range(2, int(n ** 0.5) + 1))))")])
            return ModelResponse(content="There are 25 primes below 100.", model="brain", provider="ollama")

    model = AnnouncesTheRun([])
    memory = MemoryDatabase(tmp_path / "m.db")
    memory.initialize()
    service = ConversationService(model, memory, "compute-test")
    service.council = SimpleNamespace(escalation=SimpleNamespace(compute=True), advisors=lambda *a: [],
                                      last_attempts=[])
    assert "25 primes" in service.reply("Use Python to count the prime numbers below 100, and tell me the count.")
    assert model.calls[0]["tools"]
    asked = len(model.calls)
    service.reply("Write a Python script that counts the primes below 100.")      # code to read: no tool offered
    assert len(model.calls) == asked + 1 and not model.calls[-1]["tools"]
    for request in ("Use Python to count the prime numbers below 5000, and tell me the count.",
                    "Calculate the standard deviation of 3, 5 and 9 in Python.", "using python, work out 2**100"):
        assert asks_for_python(request), request
    for request in ("Write a Python script that counts primes below 100.", "How do I sort a list in Python?",
                    "What is Python?", "Explain how Python's garbage collector works."):
        assert not asks_for_python(request), request


def test_the_sandbox_itself():
    assert run_snippet("print(2 ** 10)") == "1024\n"
    assert check_source("import subprocess") and check_source("open('x')") and check_source("x.__class__")
    assert "Stopped" in run_snippet("while True:\n    pass", timeout=2)
