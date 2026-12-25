"""A small question HAYAT puts to its own brain carries a short instruction of its own (app/models/base.HELPER).

A request without a system message gets the model's built-in one, about 1,460 tokens written for whole conversations. The
server read it anew for every such question: 2.7 to 3.0 seconds for a word or two instead of about one (22 December 2026).
"""
from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace

from app.models.base import HELPER, ModelResponse

ROOT = Path(__file__).resolve().parents[1]
#: Calls that may go without: a picture is described with the model's own instructions, a team's final answer is a reply to the
#: owner, and the window that tries the Colibri engine sends exactly what was typed.
MAY = {"app/models/local.py": 2, "app/models/cloud.py": 1, "app/agents/team.py": 1, "app/models/colibri_service.py": 1}
#: A list of messages that begins with the user's.
BARE = re.compile(r"""generate(?:_answer|_stream)?\(\s*(?:\w+,\s*)?\[\s*(?:Message\(\s*(?:role=)?["']user["']|\{\s*["']role["']:\s*["']user["'])""")


def test_no_small_question_goes_out_without_an_instruction_of_its_own():
    found = {}
    for path in sorted((ROOT / "app").rglob("*.py")):
        if count := len(BARE.findall(path.read_text(encoding="utf-8"))):
            found[path.relative_to(ROOT).as_posix()] = count
    assert {name: count for name, count in found.items() if count > MAY.get(name, 0)} == {}


def test_the_instruction_is_short():
    assert HELPER.role == "system" and len(HELPER.content.split()) < 30


def test_the_words_for_a_vague_search_are_asked_for_in_one_step():
    from app.assistant import AssistantService

    asked = []
    model = SimpleNamespace(generate=lambda messages, **options: asked.append(messages) or ModelResponse("tea in Japan", "test", "test"))
    assert AssistantService._rewrite(SimpleNamespace(runtime=SimpleNamespace(model=model)), "What is meant?") == "tea in Japan"
    assert [message.role for message in asked[0]] == ["system", "user"] and asked[0][0] is HELPER
