"""The everyday tasks of the exam: right answers count in several wordings, wrong ones do not. HAYAT is not run on them here, nor anywhere before a sealed exam."""
from __future__ import annotations

import csv
import io
import math
import re
from datetime import date, datetime, timedelta

import pytest

from app.evaluation.exam import core
from app.evaluation.exam.everyday import _has_amount

KINDS = ("cooking_for_more", "week_of_shifts", "free_room", "connection", "new_contract", "order_today", "league_table", "back_to_the_shop")
SEEDS = range(24)


def _tasks(kind: str):
    return [core.one_task(f"{kind}-d{number:02d}") for number in SEEDS]


def _right(task: core.Task, reply: str) -> bool:
    return bool(core.grade(task, core.Seen([reply], None, []))["correct"])


def test_they_are_run_only_when_they_are_named():
    assert {task.family for task in core.generate("dev", 1, areas=["everyday"])} == set(KINDS) and len(core.generate("dev", 1, areas=["everyday"])) == 16
    assert not any(task.area == "everyday" for task in core.generate("dev", 1))


@pytest.mark.parametrize("kind", KINDS)
def test_no_answer_and_the_files_read_out_solve_nothing(kind):
    for task in _tasks(kind):
        assert not _right(task, "I couldn't find that.") and not _right(task, task.turns[0])
        assert not _right(task, "\n".join(task.files.values())), (task.id, task.meta)


def test_what_is_missing_for_more_people():
    for task in _tasks("cooking_for_more"):
        need = list(task.meta.items())
        assert _right(task, "You still need:\n" + "\n".join(f"- {name}: {amount}" for name, amount in need)), (task.id, need)
        assert _right(task, "Buy " + ", ".join(f"{amount} of {name}" for name, amount in need[:-1]) + f" and {need[-1][1]} of {need[-1][0]}."), (task.id, need)
        assert _right(task, "| Thing | Needed | There | Missing |\n|---|---|---|---|\n" + "\n".join(f"| {name} | 9999 g | 1 g | {amount} |" for name, amount in need))
        assert not _right(task, "\n".join(f"- {name}: {amount}" for name, amount in need[:-1]))                              # one forgotten
    assert _has_amount("0.3 kg", 300, "g") and _has_amount("300 grams", 300, "g") and _has_amount("1.2 litres", 1200, "ml") and not _has_amount("30 g", 300, "g") and _has_amount("one onion", 1, "")


def test_the_pay_for_a_week_worked_out_a_second_way():
    for task in _tasks("week_of_shifts"):
        rate, night, sunday = (float(found) for found in re.search(r"paid with ([\d.]+)\..*?there are (\d+) %.*?there are (\d+) %", task.files["rules.txt"], re.S).groups())
        total = 0.0
        for row in csv.DictReader(io.StringIO(task.files["shifts.csv"])):
            begin, end = (datetime.fromisoformat(f"{row['date']}T{row[key]}") for key in ("from", "to"))
            end += timedelta(days=int(end <= begin))
            minutes = [begin + timedelta(minutes=at) for at in range(int((end - begin).total_seconds() // 60))]
            late = sum(one.hour >= 22 or one.hour < 6 for one in minutes) if begin.weekday() < 6 else 0
            paid = len(minutes) - int(row["break in minutes"])
            total += rate * paid / 60 * (1 + (sunday / 100 if begin.weekday() == 6 else 0)) + rate * late / 60 * night / 100
        assert abs(total - task.meta["total"]) < .006, (task.id, total, task.meta)
        assert _right(task, f"For the week you get {task.meta['total']:,.2f}.") and not _right(task, f"For the week you get {task.meta['total'] - 4.9:,.2f}.")


def test_the_first_free_room_found_a_second_way():
    for task in _tasks("free_room"):
        people, length = int(task.turns[0].split()[0]), 90 if "hour and a half" in task.turns[0] else 120
        day = datetime.strptime(re.search(r"on \w+, (\d+ \w+ \d{4}),", task.turns[0])[1], "%d %B %Y").date().isoformat()
        fit = [name for name, seats, beamer in re.findall(r"(\w+): (\d+) seats, (with|no) projector", task.files["rooms.txt"]) if int(seats) >= people and beamer == "with"]
        clock = lambda text: int(text[:2]) * 60 + int(text[3:])  # noqa: E731
        taken = [(row["room"], clock(row["from"]), clock(row["to"])) for row in csv.DictReader(io.StringIO(task.files["bookings.csv"])) if row["date"] == day]
        found = min((at, room) for room in fit for at in range(540, 1020 - length + 1, 5) if all(end <= at or begin >= at + length for name, begin, end in taken if name == room))
        assert (core.say_time(found[0], "24"), found[1]) == (task.meta["from"], task.meta["room"]), (task.id, found, task.meta)
        other = next(name for name in fit if name != found[1])
        assert _right(task, f"Take {found[1]}, from {task.meta['from']}.") and _right(task, f"**{found[1]}** from {core.say_time(found[0])}. {other} is only free later.")
        assert _right(task, f"With a projector and enough seats there are {' and '.join(sorted(fit))}.\nThe earliest is {found[1]} at {task.meta['from']}."), task.id
        assert not _right(task, f"{found[1]} is free from {task.meta['from']}.\nBook {other}, it is free from {task.meta['from']} as well.")
        assert not _right(task, f"Take {other}, from {task.meta['from']}.") and not _right(task, f"Take {found[1]}, from {core.say_time(found[0] + 30, '24')}.")


def test_the_earliest_connection_found_a_second_way():
    for task in _tasks("connection"):
        ready, least = re.search(r"at (\d\d:\d\d) at the earliest.*at least (\d+) minutes", task.turns[0]).groups()
        clock = lambda text: int(text[:2]) * 60 + int(text[3:])  # noqa: E731
        legs = [[tuple(map(clock, found)) for found in re.findall(r"(\d\d:\d\d) - (\d\d:\d\d)", part)] for part in task.files["trains.txt"].split("\n\n")]
        ways = [(there, leaves) for leaves, comes in legs[0] if leaves >= clock(ready) for goes, there in legs[1] if goes - comes >= int(least)] + [(there, leaves) for leaves, there in legs[2] if leaves >= clock(ready)]
        there = min(ways)[0]
        assert core.say_time(there, "24") == task.meta["there"] and {core.say_time(leaves, "24") for arrives, leaves in ways if arrives == there} == set(task.meta["start"]), task.id
        assert _right(task, f"You are there at {task.meta['there']}. Start with the {task.meta['start'][0]}.") and not _right(task, f"You are there at {core.say_time(there + 1, '24')}. Start with the {task.meta['start'][0]}.")


def test_what_is_different_in_the_new_contract():
    for task in _tasks("new_contract"):
        old, new = task.files["agreement_old.txt"], task.files["agreement_new.txt"]
        price = [re.search(r"price is (\d+)", text)[1] for text in (old, new)]
        notice = [re.search(r"with (\d+) month", text)[1] for text in (old, new)]
        assert price[0] != price[1] and notice[0] != notice[1] and str(task.meta["price"]) == price[1] and str(task.meta["notice"]) == notice[1]
        rest = f"This is {task.meta['is']}: \"{task.meta['sentence']}\""
        assert _right(task, f"Three things:\n- Price: {price[0]} before, {price[1]} now\n- **Notice period**\n  - old: {notice[0]} months\n  - new: {notice[1]} months\n- {rest}"), task.id
        assert _right(task, f"The monthly price goes up to {price[1]}, the notice period changes from {notice[0]} to {notice[1]} months. {rest}")
        assert not _right(task, f"- Price: {price[0]} before, {price[1]} now\n- Notice: now {notice[1]} months") and not _right(task, f"- Price: {price[0]} before, {price[1]} now\n- {rest}")


def test_what_runs_out_before_a_delivery():
    for task in _tasks("order_today"):
        days, weeks = map(int, re.search(r"takes (\d+) days.*for (\d+) weeks", task.turns[0]).groups())
        packs = {row["item"]: math.ceil(int(row["used a week"]) * weeks / int(row["in a pack"])) for row in csv.DictReader(io.StringIO(task.files["stock.csv"])) if int(row["in stock"]) < int(row["used a week"]) * days / 7}
        assert packs == task.meta, (task.id, packs, task.meta)
        need, lasts = list(packs.items()), next(row["item"] for row in csv.DictReader(io.StringIO(task.files["stock.csv"])) if row["item"] not in packs)
        assert _right(task, "Order today:\n" + "\n".join(f"- {name}: {count} packs" for name, count in need)) and _right(task, "Order " + " and ".join(f"{count} packs of {name}" for name, count in need) + ".")
        assert not _right(task, "\n".join(f"- {name}: {count} packs" for name, count in [*need, (lasts, 3)])) and not _right(task, "\n".join(f"- {name}: {count + 1} packs" for name, count in need))


def test_who_is_second():
    for task in _tasks("league_table"):
        second, points, order = task.meta["second"], task.meta["points"], task.meta["order"]
        for said in (f"{second} is second with {points} points.", f"1. {order[0]} 12\n2. {second} {points}\n3. {order[2]} 3", f"| 1 | {order[0]} | 12 |\n| 2 | {second} | {points} |", f"Second place goes to **{second}**, on {points} points."):
            assert _right(task, said), (task.id, said)
        assert not _right(task, f"{order[2]} is second with {points} points, ahead of {second}.") and not _right(task, f"{second} is second with {points + 1} points.")


def test_until_when_something_may_go_back():
    for task in _tasks("back_to_the_shop"):
        until, sale, dear = task.meta["until"], task.meta["gets"] == "a voucher", task.meta["pays"] == "the shop"
        gets, pays = "You get a voucher, not your money" if sale else "You get your money back, not a voucher", "The shop pays for the parcel" if dear else "You pay for the parcel"
        assert _right(task, f"Until {until}. {gets}. {pays}."), task.id
        assert _right(task, f"- Last day: {until}\n- {'a voucher, since it was in the sale' if sale else 'a refund'}\n- {pays}{'; below that, you would pay' if dear else ''}"), task.id
        why = "it cost more than the limit" if dear else "it cost less than the limit"
        assert _right(task, f"You can send it back until **{until}**, you get {'a **voucher** instead of a refund' if sale else 'your **money** back'}, and {'they cover' if dear else 'you will have to pay'} the parcel, because {why}."), task.id
        assert _right(task, f"Last day: {until}. {'Voucher' if sale else 'Refund'}. Who pays for the parcel: {'the shop does' if dear else 'you do'}, because {why}."), task.id
        assert not _right(task, f"Until {until}. {'You get your money back' if sale else 'You get a voucher'}. {pays}.") and not _right(task, f"Until {until}. {gets}. {'You pay' if dear else 'The shop pays'} for the parcel.")
        # The rule is quoted and applied to something that was in no sale: marked right until 29 December 2026.
        quoted = f"Until {until}.\n\nMoney or voucher: A voucher. The terms say goods from the sale are not refunded \u2014 you get a voucher for them.\n\n{pays}."
        assert _right(task, quoted) is sale, task.id
        said = "Since it's from the sale, you get a voucher, not a refund." if sale else "You get your money back, not a voucher. The terms say sale goods get vouchers, but your order doesn't say that it was one."
        assert _right(task, f"You can send it back until {until}.\n\n{said}\n\nThe parcel cost is on {'the shop' if dear else 'you'}, because {why}."), task.id
        short = "Voucher, not cash, since it was from the sale" if sale else "Cash back, no voucher"
        headed = "A voucher, for it was from the sale" if sale else "You get your money back (full refund). The voucher rule only applies to goods from the sale, and your order doesn't say it was"
        below = "" if dear else " \u2014 it costs less, below the 60.00 threshold where the shop covers shipping"
        assert _right(task, f"Until {until}.\n\n{gets}.\n\n{pays}{below}."), task.id
        assert dear or _right(task, f"Until {until}. {gets}.\n\nYou pay for the return parcel \u2014 the shop only covers shipping for goods above 60.00, and yours is less."), task.id
        assert _right(task, f"Until which day: {until}.\n\nMoney or voucher: {headed}.\n\nWho pays for the parcel: {pays}."), task.id
        assert _right(task, f"- Last day: {until}\n- Refund type: {short}.\n- Parcel cost: {pays}, because {why}."), task.id
        came = datetime.strptime(re.search(r"delivered on (\d+ \w+ \d{4})", task.files["order.txt"])[1], "%d %B %Y").date()
        assert came + timedelta(int(re.search(r"within (\d+) days", task.files["terms.txt"])[1])) == datetime.strptime(until, "%d %B %Y").date() and isinstance(came, date)
