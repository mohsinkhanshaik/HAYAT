"""A runaway reply is cut; an answer that repeats on purpose is not.

Measured on 2026-12-09 over 683 raw answers the brain gave to worked problems: the old guard cut 192 of them, 152 of
those correct, and an eleven-day schedule came out empty.
"""
from __future__ import annotations

import pytest

from app.answers import looks_degenerate, stop_at_first_repeat
from app.repetition import loop_start, spiral_start

JAVASCRIPT = """Here is the module:

```javascript
function add(a, b) {
  if (a > 0) {
    if (b > 0) {
      return a + b;
    }
  }
  return null;
}

function sub(a, b) {
  if (a > 0) {
    if (b > 0) {
      return a - b;
    }
  }
  return null;
}

module.exports = { add, sub };
```

Run it with node."""

# The table that was cut after "| Maren | rugs" (field exam, 2026-12-09).
ORDERS = """Let me work through the order log:

| Customer | Item | Quantity | Unit Price | Name starts A-M? | Lamp order? | Revenue |
|----------|------|----------|------------|------------------|-------------|---------|
| Umar | vases | 7 | 59 | U (no) | no | — |
| Maren | rugs | 7 | 43 | M (yes) | no | — |
| Halia | chairs | 9 | 10 | H (yes) | no | — |
| Idris | mirrors | 9 | 66 | I (yes) | no | — |
| Esme | mirrors | 7 | 31 | E (yes) | no | — |
| Dax | lamps | 3 | 50 | D (yes) | yes | 150 |
| Viggo | lamps | 4 | 20 | V (no) | yes | — |

Only Dax counts, so the total is 150 euros.

Answer: 150"""

ON_PURPOSE = {
    "braces in code": JAVASCRIPT,
    "equal lines in code": "```python\n" + "\n".join(
        f"def f{i}(x):\n    if x is None:\n        return None\n    return x + {i}\n" for i in range(8)) + "```\n\nEach "
        "one returns None for None.",
    "a code block per step": "\n\n".join(f"Step {i}: run this.\n\n```\necho {i}\n```" for i in range(1, 8))
                             + "\n\nThat is all seven steps.",
    "rest after every exercise": "Here's a 20-minute circuit:\n\n" + "\n".join(
        f"{i}. {name}: 40 seconds\nRest 20 seconds." for i, name in enumerate(
            ["Squats", "Push-ups", "Lunges", "Plank", "Burpees", "Crunches"], 1)) + "\n\nStretch at the end.",
    "a quiz": "\n".join(f"{i}. Is {n} prime?\nNo." for i, n in enumerate([4, 6, 8, 9, 10, 12], 1))
              + "\n\nAll six are composite.",
    "a schedule": "Here is the schedule:\n\n" + "\n".join(
        f"- Day {d}: 30 min reading, 30 min writing, 30 min listening, 30 min speaking" for d in range(1, 12))
        + "\n\nGood luck!",
    "a page of rows": "```html\n<table>\n" + "\n".join(f"  <tr>\n    <td>{i}</td>\n  </tr>" for i in range(6))
                      + "\n</table>\n```\nOpen it in a browser.",
    "inserts": "```sql\n" + "\n".join(f"INSERT INTO t VALUES ({i}, 'x');" for i in range(30)) + "\n```\nDone.",
    "a long table": "| A | B | C |\n|---|---|---|\n" + "\n".join(f"| {i} | yes | no |" for i in range(25))
                    + "\n\nNone of them has C.",
    "the order log": ORDERS,
    "a chorus": "\n\n".join([
        "We packed the van at half past four\nand left the key behind the door",
        "Roll on, roll on, the road is long\nroll on until the morning comes\nwe only know the one old song",
        "The radio was out of range\nthe towns we passed were small and strange",
        "Roll on, roll on, the road is long\nroll on until the morning comes\nwe only know the one old song"]),
    "a grid of zeros": "The start board:\n" + "\n".join(["0 0 0 0 0 0 0 0"] * 8) + "\n\nEvery cell is empty.",
}


@pytest.mark.parametrize("name", ON_PURPOSE)
def test_an_answer_that_repeats_on_purpose_is_left_whole(name):
    text = ON_PURPOSE[name]
    assert stop_at_first_repeat(text) == text
    assert not looks_degenerate(text)


def test_one_sentence_over_and_over_is_cut_after_the_first():
    wall = "I have been waiting for you all day. I hope everything is okay. " + "I miss you. " * 200
    assert stop_at_first_repeat(wall) == "I have been waiting for you all day. I hope everything is okay. I miss you."
    assert looks_degenerate(wall)
    # Two sentences taking turns, and a stutter on one line.
    assert stop_at_first_repeat("Hello there! How are you today? " * 12) == "Hello there! How are you today?"
    assert stop_at_first_repeat("It depends. No. No. No. No. No.") == "It depends. No."


def test_the_same_block_under_a_new_number_is_cut_before_its_number():
    block = ("Gather the data from every source you have, clean it, store it, and then check it again for errors "
             "before you move on.")
    loop = "\n\n".join(f"{i}. Data Stage\n\n{block}" for i in range(1, 16))
    assert stop_at_first_repeat(loop) == f"1. Data Stage\n\n{block}"
    titled = "\n\n".join(f"{i}. {name}\n\n{block}" for i, name in enumerate(
        ["Data Collection", "Data Cleaning", "Data Storage", "Data Review", "Data Export"], 1))
    assert stop_at_first_repeat(titled) == f"1. Data Collection\n\n{block}"


def test_the_whole_answer_twice_is_one_answer():
    answer = ("A budget starts with what comes in each month after tax. Then list what has to be paid, and see what is "
              "left for everything else.")
    assert stop_at_first_repeat(f"{answer}\n\n{answer}") == answer


def test_a_repeat_that_ends_on_something_new_is_no_runaway():
    steps = "To reset it:\n" + "\n".join(f"{i}. Press the button.\n   Wait 5 seconds." for i in range(1, 7))
    assert stop_at_first_repeat(steps + "\n\nThe light turns green.") == steps + "\n\nThe light turns green."


def test_a_spiral_of_words_is_cut_and_the_answer_before_it_stays():
    good = "Register the company first, then open an account for it and get insured before the first sale."
    spiral = "systematically organised methodologically structured logically sequenced " * 40
    assert stop_at_first_repeat(f"{good} {spiral}") == good
    assert spiral_start(good) is None and loop_start(good) is None
    # Nothing but the spiral: one pass of it is kept rather than an empty reply.
    assert stop_at_first_repeat(spiral) == spiral[:72].strip()


def test_equal_lines_without_end_are_a_loop_in_code_too():
    runaway = "```python\nvalues = [\n" + "    next_value(),\n" * 400
    assert len(stop_at_first_repeat(runaway)) < 80
    assert stop_at_first_repeat("```python\n" + "    0, 0, 0, 0,\n" * 20 + "```") == (
        "```python\n" + "    0, 0, 0, 0,\n" * 20 + "```")
