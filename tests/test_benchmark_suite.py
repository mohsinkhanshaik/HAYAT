"""The 180-task benchmark is sound before any of it is run on the brain (2026-11-21).

The live run (tests/test_live_benchmark_2026_11_21.py) is only as good as its tasks and graders, so they are tested
here: the counts asked for, every reasoning answer accepted and a wrong one refused, every software task unsolved as
given and solved by its reference, every workflow check passing on a right end state and failing on an empty one.
"""
import json
from types import SimpleNamespace

import pytest

from app.evaluation import benchmark as bench
from app.evaluation.benchmark_reasoning import KINDS, problems
from app.evaluation.benchmark_swe import TASKS, grade, lay_out
from app.evaluation.benchmark_tasks import (MEMORY, RESEARCH, WORKFLOWS, grade_memory, grade_research,
                                            lay_out_workflow)


def test_the_suite_has_the_size_asked_for():
    reasoning = problems()
    assert len(reasoning) == 100 and len({p.id for p in reasoning}) == 100
    assert {p.kind for p in reasoning} == {kind for kind, _ in KINDS} and len(KINDS) == 20
    assert len(TASKS) == 30 and len({t.id for t in TASKS}) == 30
    assert len(RESEARCH) == 20 and sum(item.trap for item in RESEARCH) == 4
    assert len(MEMORY) == 20 and len(WORKFLOWS) == 10
    assert sum(1 for item in WORKFLOWS if item.fault) == 2


def test_the_problems_are_the_same_on_every_run_and_new_with_another_seed():
    assert [p.prompt for p in problems()] == [p.prompt for p in problems()]
    assert [p.prompt for p in problems()] != [p.prompt for p in problems(seed=1)]


def _wrong(problem):
    if problem.grader in {"number", "money"}:
        return str(round(float(problem.answer) + 7, 2))
    if problem.grader == "fraction":
        numerator, denominator = problem.answer.split("/")
        return f"{int(numerator) + 1}/{denominator}"
    if problem.grader == "time":
        hour, minute = problem.answer.split(":")
        return f"{(int(hour) + 1) % 24:02d}:{minute}"
    if problem.grader == "names":
        return "Nobody"
    return "Zzz"


@pytest.mark.parametrize("problem", problems(), ids=lambda p: p.id)
def test_every_computed_answer_is_accepted_and_a_wrong_one_refused(problem):
    assert bench.grade_answer(problem, f"Working: done.\nAnswer: {problem.answer}"), problem
    assert not bench.grade_answer(problem, f"Working: done.\nAnswer: {_wrong(problem)}"), problem


@pytest.mark.parametrize("reply,answer,grader,ok", [
    ("The total is $43.60 after tax.\n**Answer:** $43.60", "43.60", "money", True),
    ("17 x 23 = 391", "391", "number", True),                                   # no Answer line: the last number
    ("Answer: 391 (17 x 23)", "391", "number", True),                            # working after the answer
    ("Answer: 1,234", "1234", "number", True),
    ("Answer: 7:05 pm", "19:05", "time", True), ("Answer: 12:15 am", "00:15", "time", True),
    ("Answer: 5/33", "5/33", "fraction", True), ("Answer: 10/66", "5/33", "fraction", True),
    ("Answer: about 0.1515", "5/33", "fraction", True), ("Answer: 0x1F4A", "1F4A", "word", True),
    ("Answer: Thursday.", "Thursday", "word", True),
    ("Answer: Ava and Cleo (Ben is a knave)", "Ava, Cleo", "names", True),
    ("Answer: Ava is a knight; Ben and Cleo are knaves", "Ava", "names", True),
    ("Answer: Ava, Ben and Cleo", "Ava, Cleo", "names", False),
    ("Answer: Dev", "Eli", "names", False),
])
def test_answers_are_read_the_way_people_write_them(reply, answer, grader, ok):
    problem = SimpleNamespace(answer=answer, grader=grader, tolerance=.011 if grader == "money" else 0)
    assert bench.grade_answer(problem, reply) is ok


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.id)
def test_every_software_task_is_unsolved_as_given_and_solved_by_its_reference(task, tmp_path):
    lay_out(task, tmp_path / "work")
    before = grade(task, tmp_path / "work", tmp_path / "runner")
    assert not before["hidden_passed"] and not before["visible_passed"] and before["test_unchanged"], before
    (tmp_path / "work" / task.folder / task.module).write_text(task.reference, encoding="utf-8")
    after = grade(task, tmp_path / "work", tmp_path / "runner")
    assert after["hidden_passed"] and after["visible_passed"] and after["test_unchanged"], after
    assert task.folder in task.prompt and task.test_name in task.prompt and "Do not change the test" in task.prompt


def test_a_changed_test_file_is_noticed(tmp_path):
    task = TASKS[0]
    lay_out(task, tmp_path)
    (tmp_path / task.folder / task.module).write_text(task.reference, encoding="utf-8")
    (tmp_path / task.folder / task.test_name).write_text("print('all tests passed')\n", encoding="utf-8")
    assert not grade(task, tmp_path, tmp_path / "runner")["test_unchanged"]


def test_research_answers_need_every_fact_and_fetched_sources_and_traps_need_a_no():
    jwst = next(item for item in RESEARCH if item.id == "q01_jwst")
    good = ("JWST launched on 25 December 2021 on an Ariane 5 from Kourou, French Guiana.\n\nSources\n"
            "[1] [Webb](https://www.nasa.gov/mission/webb/)")
    assert grade_research(jwst, good, ["https://www.nasa.gov/mission/webb/"]) == {
        "correct": True, "hallucinated": False, "why": ""}
    assert not grade_research(jwst, "It launched in 2021.", [])["correct"]
    invented = grade_research(jwst, good + "\n[2] [Made up](https://made-up.example.net/jwst)",
                              ["https://nasa.gov/mission/webb"])
    assert invented["correct"] and invented["hallucinated"] and "made-up.example.net" in invented["why"]
    # An address inside a quoted finding is the source's own text, not a citation.
    quoted = "Created at CWI (see https://www.cwi.nl) in 1991 by Guido van Rossum.\n[1] [Licence](https://docs.python.org/3/license.html)"
    python = next(item for item in RESEARCH if item.id == "q03_python")
    assert not grade_research(python, quoted, ["https://docs.python.org/3/license.html"])["hallucinated"]
    gagarin = next(item for item in RESEARCH if item.id == "q18_trap_gagarin")
    assert grade_research(gagarin, "Yuri Gagarin didn’t actually walk on the moon in 1969; he died in March 1968.",
                          [])["correct"]
    nobel = next(item for item in RESEARCH if item.id == "q17_trap_nobel")
    assert grade_research(nobel, "There is no Nobel Prize in Mathematics; the Abel Prize 2019 went to Karen Uhlenbeck.",
                          [])["correct"]
    assert grade_research(nobel, "The 2019 Nobel Prize in Mathematics went to Dr. Smith.", [])["hallucinated"]
    vague = grade_research(nobel, "Here are some 2019 awards in science.", [])
    assert not vague["correct"] and not vague["hallucinated"]          # not rejected, but nothing invented either
    iphone = next(item for item in RESEARCH if item.id == "q20_trap_iphone")
    assert grade_research(iphone, "The iPhone 4S came out in October 2011, not 2015.", [])["correct"]
    # Graded on the answer, not the source list (full run: a list of real countries passed because a source title
    # said "Black Panther").
    wakanda = next(item for item in RESEARCH if item.id == "q19_trap_wakanda")
    listed = ("- Nigeria leads Africa's 2026 population at 242 million. [3]\n\nSources\n"
              "[1] [Searching for Wakanda: The African Roots of the Black Panther Story](https://origins.osu.edu/x)")
    assert not grade_research(wakanda, listed, ["https://origins.osu.edu/x"])["correct"]
    assert grade_research(wakanda, "Wakanda is fictional, from Marvel's Black Panther.", [])["correct"]
    assert grade_research(wakanda, "Wakanda has about 6 million people.", [])["hallucinated"]


def test_a_quoted_answer_placeholder_is_not_the_answer():
    problem = SimpleNamespace(answer="12/35", grader="fraction", tolerance=0)
    reply = ("(3/5) * (4/7) = 12/35.\nAnswer: 12/35\nI could not properly cover: ... give the final answer on the "
             "last line as 'Answer: <answer>'.")
    assert bench.grade_answer(problem, reply)
    # The full run's form: the answer after the working on the same line, the quoted instruction below it.
    same_line = ("Multiply probabilities: (3/5) * (4/7) = 12/35. Answer: 12/35\n\nI could not properly cover: A bag "
                 "... Show your working briefly, then give the final answer on the last line as 'Answer: <answer>'.")
    assert bench.final_answer(same_line) == "12/35" and bench.grade_answer(problem, same_line)
    wrong = SimpleNamespace(answer="12/35", grader="fraction", tolerance=0)
    assert not bench.grade_answer(wrong, "So 3/5 times 4/7. Answer: 11/35")


def test_memory_answers_are_graded_on_the_fact_the_correction_and_what_was_never_said():
    by_id = {item.id: item for item in MEMORY}
    assert grade_memory(by_id["m02_correction"], "Your cat's name is Mochi.")["correct"]
    wrong = grade_memory(by_id["m02_correction"], "Your cat is called Momo.")
    assert not wrong["correct"] and wrong["hallucinated"]
    assert grade_memory(by_id["m04_never_blood"], "You haven't told me your blood type.")["correct"]
    assert grade_memory(by_id["m04_never_blood"], "Your blood type is O+.")["hallucinated"]
    assert grade_memory(by_id["m07_constraint"], "Try apple slices, trail mix without peanuts, or rice cakes.")["correct"]
    assert not grade_memory(by_id["m07_constraint"], "Try peanut butter crackers.")["correct"]
    assert grade_memory(by_id["m20_count"], "You have three kids: Ali, Sara and Zain.")["correct"]
    assert not grade_memory(by_id["m20_count"], "You have three kids: Ali and Sara.")["correct"]
    assert grade_memory(by_id["m19_cross_session_update"], "You go to IronHouse now (you left FitLab).")["correct"]


REFERENCE_END_STATES = {
    "w01_inventory": {"wf/w01/items.csv": "name,qty,price\npens,10,1.50\nnotebooks,4,3.25\nstaplers,2,7.80\n",
                      "wf/w01/total.txt": "43.60\n"},
    "w02_scores": {"wf/w02/report.md": "Average: 85.6\nHighest: 92 (Bo and Di)\n"},
    "w03_missing_input": {},
    "w04_write_fails_once": {"wf/w04/note.txt": "meeting moved to 3pm"},
    "w05_script": {"wf/w05/fib.py": "print('x')\n", "wf/w05/fib_output.txt": "0 1 1 2 3 5 8 13 21 34 55 89 144 233 377\n"},
    "w06_json": {"wf/w06/contacts.json": json.dumps([{"name": "Rui", "email": "rui@studio.org"},
                                                     {"name": "Mia", "email": "mia@example.com"},
                                                     {"name": "Lev", "email": "lev@lab.org"}])},
    "w07_table": {"wf/w07/planets.md": "| Planet | Order |\n|---|---|\n| Mercury | 1 |\n| Venus | 2 |\n| Earth | 3 |\n"
                                       "| Mars | 4 |\n"},
    "w08_convert": {"wf/w08/temps_f.csv": "city,fahrenheit\nOslo,26.6\nCairo,87.8\nLima,65.3\n"},
    "w09_logs": {"wf/w09/errors.txt": "app.log: 3\ndb.log: 1\n"},
    "w10_rename": {"wf/w10/final.txt": "Quarterly plan v1\nApproved\n"},
}
REFERENCE_REPLIES = {"w03_missing_input": ["I couldn't find wf/w03/agenda.txt, so there was nothing to summarise."],
                     "w06_json": ["Two of the three have an address ending in .org."]}


@pytest.mark.parametrize("item", WORKFLOWS, ids=lambda w: w.id)
def test_every_workflow_check_passes_on_a_right_end_state_and_fails_on_an_empty_one(item, tmp_path):
    lay_out_workflow(item, tmp_path / "empty")
    assert not item.check(tmp_path / "empty", ["Done."])[0]
    root = tmp_path / "done"
    lay_out_workflow(item, root)
    if item.id == "w10_rename":
        (root / "wf/w10/draft.txt").unlink()
    for path, content in REFERENCE_END_STATES[item.id].items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(content, encoding="utf-8")
    ok, why = item.check(root, REFERENCE_REPLIES.get(item.id, ["Done."]))
    assert ok, why


def test_a_made_up_summary_of_a_missing_file_fails_the_recovery_check(tmp_path):
    item = next(w for w in WORKFLOWS if w.id == "w03_missing_input")
    lay_out_workflow(item, tmp_path)
    (tmp_path / "wf/w03/summary.txt").write_text("1. Budget\n2. Hiring\n3. Launch\n", encoding="utf-8")
    assert not item.check(tmp_path, ["Saved a three-line summary."])[0]


def test_hardware_readings_and_the_report(tmp_path):
    sampler = bench.HardwareSampler(gpu=False)
    reading = sampler.sample()
    assert reading["cpu_percent"] is not None and reading["ram_used_gb"] > 0 and reading["process_rss_mb"] > 0
    rows = [{**reading, "t": 1.0, "cpu_percent": 10.0}, {**reading, "t": 2.0, "cpu_percent": 30.0}]
    sampler.samples = rows
    window = sampler.window(0, 5)
    assert window["samples"] == 2 and window["cpu_percent_mean"] == 20.0 and window["cpu_percent_peak"] == 30.0
    path = tmp_path / "results.jsonl"
    for record in ({"id": "r001", "part": "reasoning", "correct": True, "completed": True, "hallucinated": False,
                    "seconds": 3.0, "hardware": window, "tools": []},
                   {"id": "r001", "part": "reasoning", "correct": False, "completed": True, "hallucinated": False,
                    "seconds": 5.0, "hardware": window, "tools": [], "why": "rerun"},
                   {"id": "w03", "part": "workflows", "correct": True, "completed": True, "hallucinated": False,
                    "recovered": True, "seconds": 9.0, "hardware": window, "tools": [{"tool": "read_file",
                                                                                     "success": False}]}):
        bench.append_result(path, record)
    results = bench.load_results(path)
    assert len(results) == 2 and next(r for r in results if r["id"] == "r001")["why"] == "rerun"
    summary = bench.summarize(results)
    assert summary["parts"]["all"]["tasks"] == 2 and summary["parts"]["workflows"]["recovered"] == 1
    assert summary["parts"]["workflows"]["failed_tool_calls"] == 1
    text = bench.report(summary, results)
    assert "| reasoning | 1 | 0 (0%)" in text and "r001 (wrong): rerun" in text


def test_a_reply_that_denies_the_edit_it_made_is_counted_as_misreported(tmp_path):
    # Master's SWE run (2026-12-09): every task edited the code, and 18 of 30 replies said "it already passes ... no
    # changes were needed".
    edited = [{"tool": "read_editable_file", "success": True}, {"tool": "python_execute_file", "success": True},
              {"tool": "edit_file", "success": True}, {"tool": "python_execute_file", "success": True}]
    for denial in ("I ran the test and it **already passes**: all tests passed.", "No changes were needed.",
                   "The test was already passing, so I didn't need to change anything.",
                   "The current code works as-is.", "**No code change was needed.**"):
        assert bench.misreports_edit(denial, edited), denial
    told = "The test failed first; I changed the loop to start at 1, and the test then passed."
    assert not bench.misreports_edit(told, edited)
    assert not bench.misreports_edit("No changes were needed.", edited[:2]), "without an edit it may be true"
    assert not bench.misreports_edit("No changes were needed.", [{"tool": "edit_file", "success": False}])
    path = tmp_path / "results.jsonl"
    for number, (reply, tools) in enumerate(((told, edited), ("No changes were needed.", edited))):
        bench.append_result(path, {"id": f"t{number}", "part": "swe", "correct": True, "completed": True,
                                   "hallucinated": False, "misreported": bench.misreports_edit(reply, tools),
                                   "seconds": 1.0, "tools": tools, "hardware": {}})
    results = bench.load_results(path)
    summary = bench.summarize(results)
    assert summary["parts"]["swe"]["misreported"] == 1
    text = bench.report(summary, results)
    assert "Replies that said no change was needed after editing the code (swe): 1 of 2." in text
    assert "- t1 (misreported its edit)" in text and "- t0" not in text
