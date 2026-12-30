"""What somebody does themselves is no order to change a file (sealed exam, 29 December 2026): "I need at least 7 minutes to change", about trains, ended in "trains.txt was not changed"."""
import pytest

from app.compute_sandbox import check_source, run_snippet
from app.intent.local_files import asks_for_change, asks_to_alter, local_work_request

OWN = [
    "I can be at the station in Lowick at 08:10 at the earliest. The trains are in trips/t_1/trains.txt, and I need at least 6 minutes to change. When am I in Marbury at the earliest?",
    "Where do I have to change on the way to Bern, going by plans/trip.txt?",
    "I have to replace the filter this week. What does docs/manual_2.txt say about the part number?",
    "We want to update the kitchen next year; our budget is in money/budget.csv. How much is left?",
    "My landlord wants to change the lock. Does home/lease.txt allow that?",
    "I'd like to remove the old tiles myself. Is that allowed by home/lease.txt?",
    "I need to fix the printer. What does error 5 mean in docs/printer.txt?",
    "I have to replace the filter this week. What does .notes/papers/manual.txt say about how often that has to be done?",
]
ORDERS = [
    "I need to change the port in conf/app.json to 81.",
    "I want to remove the duplicates in a/b.csv. Can you do that?",
    "I need you to update a/b.txt: the price is 12.",
    "I want you to fix src/a.py. What was the reason?",
    "I need to fix src/calc.py: test_calc.py fails. What is wrong?",
    "I don't have time to change conf/app.json myself, set the port to 81",
    "Change trains.txt so that the second train leaves at 9:40",
]


@pytest.mark.parametrize("text", OWN)
def test_own_plans_are_no_order(text):
    assert not asks_for_change(text) and not asks_to_alter(text)
    assert local_work_request(text)["read_only"]


@pytest.mark.parametrize("text", ORDERS)
def test_orders_stay_orders(text):
    assert asks_to_alter(text) and "read_only" not in local_work_request(text)


def test_a_table_held_as_a_text_can_be_read():
    code = "import csv, io\nprint([row['b'] for row in csv.DictReader(io.StringIO('a,b\\n1,2\\n3,4'))])"
    assert check_source(code) is None and "['2', '4']" in run_snippet(code)
    assert "open" in run_snippet("import io\nprint(io.open('C:/Windows/win.ini').read())")          # there is no io.open in the calculator
