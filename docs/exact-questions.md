# Questions with one exact result

"What date is 146 days after 3 Rennokane?" in a calendar you describe, "how many of these are over 40?", "which route is the
cheapest?": such questions are easy to get wrong in the head, and a language model gets them wrong with great confidence. HAYAT's
brain writes a short program instead, the sandbox runs it, and the reply is held to what the program printed.

Updated 24 December 2026. Code: [app/exact_working.py](../app/exact_working.py), [app/compute_sandbox.py](../app/compute_sandbox.py).

## How it works

1. **Code recognises the kind of question:** counting, following steps, dates and rounds, a fewest or cheapest, rates, a logic
   puzzle, a rule behind examples. Everything else is answered as usual.
2. **The brain writes a program.** It may only calculate: no files, no network, no other programs.
3. **The sandbox runs it.** An error goes back with the values behind the failed check.
4. **The reply is written from the printout** and compared with it: the numbers, and the names beside them.
5. In Deep, or when something about the first program was doubtful, **a second program is written from scratch.** Only when two agree
   is the result called checked.

## What was changed in December 2026

| What went wrong | What HAYAT does now |
|---|---|
| Dates were turned into numbers and back, and the count was off by one. | A ready class, `Round`, walks along a calendar, a week or a rota and prints the way. |
| "assert steps == 44": the brain put a guess from its head into the program, and a right result of 42 was thrown away. | A check with a figure nobody stated can't overrule a program. A second program decides. |
| A failed check said only "AssertionError", and the brain sent the same program again. | The values are told, and a program that comes back unchanged is written afresh. |
| "13 Dranokium" in the reply passed for "13 Cornokane". | The names count too. |
| With two calendars in one conversation, the program used the months of the other one. | A program that doesn't know the name the question asks about goes back with the right rules. |
| "assert … or True" switched a failing check off. | Such a program goes back. |
| A follow-up was worked out from nothing. | It starts from the program that settled the question before. |
| "Today is a Friday" was in the question, and the program took the computer's date. | The day the question names counts. A program that asks the clock then goes back. |
| "In 41 days" was worked out with 40 steps: the brain had counted in its head. | A number of steps the question states has to stand in the program. |
| A program could stop before its last step. | A second program has to agree with it. |

## Sums that need no program

These are worked out by plain code in a few thousandths of a second, without the brain:

```text
How many tune-ups at 45 euros do I need for 1500 a month?      34, because 33 bring 1,485
8 walks at 12 euros each, 5 days a week: what is that a month? weeks per month counted right, not as four
I have 340 euros and buy 3 lamps at 45 euros each. How much do I have left?
What's 18% of 2450 dollars?                                    Is 7919 a prime number?
```

A greeting in front ("Hi! What's 18% of 2450 dollars?") changes nothing. As soon as something else plays a part (tax, a discount,
an hourly rate beside the price), the brain and its program take over. Code: [app/price_sums.py](../app/price_sums.py),
[app/calculation.py](../app/calculation.py).

## Two questions in one message

"What's the time in Nairobi and how many people live there?" gets both answers, in the order you asked. HAYAT reads each half on its
own and carries over what the second takes from the first: the place ("there"), a number ("its square root") or a result ("how much is
that in euros?").

- It does so only when both halves can be answered at once: the clock, the calendar, a sum, an official figure, a price, the weather
  or your own books. Everything else stays one message for the brain.
- When one half can't be found out, the reply says so, looks on the web for it and still gives the other.

Before, the whole sentence went to a web search: 24.5 seconds, and neither answer. Now three such messages took 0.1, 0.9 and 1.2
seconds, and 5 to 6 seconds as the very first question after a start. Code:
[app/two_questions.py](../app/two_questions.py).

## Two amounts side by side

Every reply is also checked for sums that don't hold, and since December for two more things:

- A comparison the wrong way round: "Nimbus costs more per gigabyte ($1.17/GB) than Lumo ($2.13/GB)".
- A difference you asked for that isn't there. The reply gets it, or code adds it: "the difference between $2.13 per GB and
  $1.10 per GB is $1.03 per GB".

## Measured

| | Before | After |
|---|---|---|
| Made-up calendars, the same 8 questions | 8 right, 111 s together | 8 right, 37 s together |
| 8 more of them | not run | 8 right, 39 s together |
| Two calendar tasks of the field exam through the whole assistant, two questions each | one right in 110 s, one wrong in 84 s | both right, in 33 s and 28 s |
| Ordinary dates, weekdays and rotas, 30 questions | 27 right, 243 s together | 30 right, 143 s together |

The two checks of amounts were run over 1,205 saved replies: they questioned one, rightly.

Tests: [tests/test_exact_working.py](../tests/test_exact_working.py), [tests/test_sums.py](../tests/test_sums.py),
[tests/test_price_sums.py](../tests/test_price_sums.py), [tests/test_two_questions.py](../tests/test_two_questions.py).
