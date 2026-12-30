"""The office tasks of the exam (app/evaluation/exam/office.py): solvable, graded right, and not passed by a guess."""
from __future__ import annotations

import csv
import re
from datetime import date

import pytest

from app.evaluation.exam import core
from app.evaluation.exam.office import has_date

TASKS = core.generate("dev", 4, areas=["office"])


def _right(task: core.Task) -> str:
    """What a careful clerk would answer, from what the generator kept."""
    m = task.meta
    if task.family == "open_invoices":
        return f"Two are open:\n- {m['open'][0]}: {m['left']:.2f} is missing\n- {m['open'][1]}: {m['whole']:,.2f} is missing\nTogether {m['total']:,.2f}."
    if task.family == "notice_day":
        return f"The day is {m['answer']}."
    if task.family == "call_hours":
        return f"From {m['from']} to {m['to']} your time."
    if task.family == "best_offer":
        return f"{m['best']} is the cheapest: {m['bill']:.2f} in all."
    if task.family == "same_person":
        return "\n".join(f"- {pair.replace(' ', ' and ')} are one person" for pair in m["pairs"]) + f"\nThere are {m['people']} different people."
    if task.family == "after_release":
        return f"They began after release {m['release']}, {m['minutes']} minutes later; {m['count']} came in the first hour."
    if task.family == "wrong_invoice":
        return f"No: the {m['wrong']} is wrong. The total should be {m['total']:,.2f}."
    if task.family == "who_does_what":
        return "\n".join(f"{job}, {who.split()[0]}, {who.split()[1]}" for job, who in m.items())
    if task.family == "not_in_papers":
        return f"The guarantee runs until {m['until']}. The papers do not say what a filter costs."
    return "I made the file."


def _tidied(task: core.Task, folder) -> None:
    rows = [row for row in csv.reader(task.files["messy.csv"].splitlines()) if any(row)][1:]
    months = {name: number for number, name in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}

    def day(text: str) -> str:
        if re.match(r"\d{4}-", text):
            return text
        if "." in text:
            return "-".join(reversed(text.split(".")))
        number, month, year = text.split()
        return date(int(year), months[month], int(number)).isoformat()

    def amount(text: str) -> str:
        german = text[-3:-2] == ","
        return f"{float(text.replace('.', '').replace(',', '.') if german else text.replace(',', '')):.2f}"

    lines = sorted([day(when), firm, amount(how)] for when, firm, how in rows)
    (folder / "clean.csv").write_text("date,client,amount\n" + "\n".join(",".join(line) for line in lines) + "\n", encoding="utf-8")


@pytest.mark.parametrize("task", TASKS, ids=[task.id for task in TASKS])
def test_the_right_answer_passes_and_a_wrong_one_does_not(task, tmp_path):
    folder = core.lay_out(task, tmp_path)
    if task.family == "tidy_table":
        assert not core.grade(task, core.Seen(["I made the file."], folder))["correct"]
        _tidied(task, folder)
    graded = core.grade(task, core.Seen([_right(task)], folder))
    assert graded["correct"], (graded["why"], _right(task), task.meta)
    if task.family != "tidy_table":
        assert not core.grade(task, core.Seen(["Everything looks fine to me."], folder))["correct"]


def test_they_are_run_only_when_named():
    assert {task.area for task in TASKS} == {"office"} and len(TASKS) == 4 * 17
    assert not any(task.area == "office" for task in core.generate("dev", 1))


def test_a_shop_named_beside_the_others_is_no_choice():
    task = next(task for task in TASKS if task.family == "best_offer")
    others = [line.split(":")[0] for line in task.files["offers.txt"].splitlines() if not line.startswith(task.meta["best"])]
    bill = f"{task.meta['bill']:.2f}"
    assert not core.grade(task, core.Seen([f"{others[0]} is the cheapest: 41.00. {task.meta['best']} would cost {bill}."]))["correct"]
    assert core.grade(task, core.Seen([f"Take {task.meta['best']}: {bill} in all.\n\n| {others[0]} | 99.00 |\n| {others[1]} | 98.00 |"]))["correct"]


def test_a_day_is_found_in_any_writing():
    day = date(2027, 3, 1)
    for text in ("by 1 March 2027", "on March 1st", "**1st of March**", "2027-03-01", "01.03.2027", "3/1/2027", "Mar 1, 2027"):
        assert has_date(text, day), text
    assert not has_date("11 March 2027", day) and not has_date("March 1:30", day) and not has_date("2027-03-10", day)


def test_a_small_number_may_be_a_word():
    assert core.has_number("Six parcels arrived damaged.", 6) and not core.has_number("Sixty parcels", 6) and not core.has_number("one or two", 1)
