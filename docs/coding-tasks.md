# Changing code: test, mend, report

"Add an optional `not_before` to `starts()` and make test_plan.py pass", "find the bug in calc.py and fix it": HAYAT changes the
files, runs the test, corrects itself while the test fails, and then tells you what changed and how the last run ended.

Added 23 December 2026. Code: [app/agent/repair.py](../app/agent/repair.py) (what a failure means for the next step),
[app/work_report.py](../app/work_report.py) (the report), [app/agent/planner.py](../app/agent/planner.py) (the plans).

## Why

HAYAT gave up after the first failing test. The brain did plan a correction, and began it by reading its two files again.
HAYAT dropped those steps as "already done", although it had changed the files since, so the plan was empty and the task ended.
The reply was then a listing of all the files, a made-up tool call, or simply wrong: "I ran the test again and it passed".
None of that had happened.

## How it works

1. **A failure stands until that very test passes.** A small program HAYAT writes to look into the cause can end well; that
   doesn't count as the test.
2. **The next plan gets the facts:** the error in full, and the changed files as they are now, with the hint not to read them
   again. A test that was there before is what the code is held to, so it stays as it is.
3. **Rounds go on while something moves.** After two corrections that leave the same error, HAYAT stops and says so.
4. **Python files are compiled before they are saved.** A syntax error goes back to the brain with the line it is on.
5. **Only what you asked to change is changed.** "Run test_plan.py and tell me the result" reports the failure and leaves the
   code alone.
6. **Tests that HAYAT writes are short, and your request decides.** Six to ten cases whose results you can see from the words of
   the request; a second, simple calculation to compare with only where nobody can see the result at a glance. When a test fails,
   the request says whether the code or the test is wrong, never the test itself. On 24 December "merge overlapping intervals"
   took seven minutes and ended with a function that also merged `[1, 2]` and `[3, 4]`, because HAYAT had believed its own check.

## The report

It is written from the record: the lines that changed (as a comparison of before and after) and the output of the last run.
Code then reads it once more. A sentence that says a failing test passed is taken out, and a failure that was left out is added.
When the brain's text is empty or a made-up tool call, you get the bare record: which files changed by how many lines, and how
the last run ended.

If the test still fails, HAYAT asks "Shall I keep working on it?" A "yes" or "go on" continues with the same request.

## Faster rounds

What never changes in a task (the tools, the rules) now stands at the start of the planning prompt, and what grows (the steps
so far) at its end. The model server keeps what it has read up to the first difference.

Questions that one short program can settle are described in [exact questions](exact-questions.md).
