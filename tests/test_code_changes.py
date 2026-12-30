"""A correction holds what the reported fault needs, and nothing that changes what was right (app/code_changes.py)."""
from __future__ import annotations

import pytest

from app.code_changes import asks_for_a_repair, not_needed, take_back
from app.code_examples import Example, examples_in, run

GIVEN = '''def initials(name):
    """The first letters of a name."""
    return "".join(part[:2].upper() for part in name.split())

def shorten(text, most):
    if len(text) > most:
        return text[:most] + "..."
    return text
'''
CALLS = [Example("initials('ada lovelace')", "AL")]


def passes(program: str) -> bool:
    return run(program, CALLS).passed


def test_a_change_the_example_passes_without_is_found_in_the_same_line():
    corrected = GIVEN.replace("part[:2].upper() for part in name.split()", "part[:1].upper() for part in name.strip('.').split()")
    found = not_needed(GIVEN, corrected, passes)
    assert [change.now for change in found] == [".strip('.')"] and found[0].function == "initials"
    assert "`.strip('.')` was added in the line" in take_back(found)


def test_changes_elsewhere_are_found_as_whole_lines_added_and_left_out():
    corrected = GIVEN.replace("[:2]", "[:1]").replace("    if len(text) > most:\n", "    text = text.strip()\n    if len(text) >= most:\n")
    assert [(change.function, change.was, " ".join(change.now.split())) for change in not_needed(GIVEN, corrected, passes)] == [("shorten", "", "text = text.strip()"), ("shorten", ">", ">=")]
    longer = GIVEN + "\ndef both(a, b):\n    a = a.strip()\n    b = b.strip()\n    return a + b\n"
    cut = longer.replace("[:2]", "[:1]").replace("    b = b.strip()\n", "")
    assert [change.was.strip() for change in not_needed(longer, cut, passes)] == ["b = b.strip()"]


@pytest.mark.parametrize("corrected", [
    GIVEN.replace("[:2]", "[:1]"),                                                                                 # one change: the repair itself
    GIVEN.replace("[:2]", "[:1]").replace('"""The first letters of a name."""', '"""The first letter of each part."""'),            # a docstring
    GIVEN.replace("[:2]", "[:1]  # only the first").replace("def shorten(text, most)", "def shorten(text: str, most: int) -> str"),    # a comment and hints
    GIVEN.replace("part[:2].upper() for part in name.split()", "word[0].upper() for word in name.split()"),        # changes that need each other
    "def initials(name):\n    letters = []\n    for piece in name.split():\n        letters.append(piece[0])\n    joined = ''.join(letters)\n    return joined.upper()\n",      # written anew
    "def initials(name:\n",                                                                                        # no program
])
def test_what_is_needed_or_says_nothing_is_left_alone(corrected):
    assert not_needed(GIVEN, corrected, passes) == []


def test_a_failing_test_as_it_is_reported_is_an_example():
    report = "Failing test:\n    initials('ada lovelace')\n    expected: 'AL'\n    got:      'ADLO'\n"
    assert examples_in(report) == CALLS
    assert examples_in("initials('ada lovelace')\n  got: 'ADLO'\n  expected: 'AL'") == CALLS
    assert examples_in("share(3, 0)\n  got: ZeroDivisionError\n  expected: 0") == [Example("share(3, 0)", 0)]
    assert examples_in("share(3, 0)\n  Expected result: ValueError") == [Example("share(3, 0)", raises="ValueError")]
    assert examples_in("initials('ada lovelace')\n  got: 'ADLO'") == []                                            # nobody said what is right


@pytest.mark.parametrize("said, repair", [("A test fails in this module. Find the bug.", True), ("fix this function: total([1, 2]) should give 3", True),
                                           ("write a function that counts vowels, e.g. f('ab') == 1", False)])
def test_which_requests_ask_for_a_repair(said, repair):
    assert asks_for_a_repair(said) is repair


def test_the_brain_sees_the_needless_change_once_and_the_better_version_is_kept(tmp_path):
    from app.agent.conversation import ConversationService
    from app.memory.database import MemoryDatabase
    from app.models.base import ModelProvider, ModelResponse

    asked = f"A test fails in this module:\n\n```python\n{GIVEN}```\n\nFailing test:\n    initials('ada lovelace')\n    expected: 'AL'\n    got:      'ADLO'\n\nFind the bug and return the corrected module."
    wide = "The slice took two letters.\n\n```python\n" + GIVEN.replace("part[:2].upper() for part in name.split()", "part[:1].upper() for part in name.strip('.').split()") + "```"
    lean = "The slice took two letters.\n\n```python\n" + GIVEN.replace("[:2]", "[:1]") + "```"

    class Brain(ModelProvider):
        name, model, takes_tools = "stand-in", "stand-in", False

        def __init__(self, *script):
            self.script, self.prompts = list(script), []

        def list_models(self):
            return [self.model]

        def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None):
            self.prompts.append("\n".join(str(message.content) for message in messages))
            return ModelResponse(self.script.pop(0) if self.script else "OK.", self.model, self.name, finish_reason="stop")

    def talk(name, *script):
        memory = MemoryDatabase(tmp_path / f"{name}.db")
        memory.initialize()
        brain = Brain(*script)
        return ConversationService(brain, memory, "s").reply(asked), brain

    said, brain = talk("a", wide, lean)
    assert "[:1]" in said and ".strip('.')" not in said and "passes just as well without this change" in brain.prompts[1]
    said, brain = talk("b", wide, wide)
    assert ".strip('.')" in said                                                                                    # it stands by it
    said, brain = talk("c", lean)
    assert "[:1]" in said and not any("passes just as well" in prompt for prompt in brain.prompts)

