"""The rule behind a few examples, found by trying every short sequence of ordinary operations (app/rule_search.py)."""
from __future__ import annotations

import ast
import inspect

import pytest

from app import rule_search
from app.compute_sandbox import run_snippet
from app.rule_search import search


@pytest.mark.parametrize("pairs, asked, answer", [
    ([([6, 6, 5, 6, 0], [6, 5, 0]), ([8, 1, 1, 2, 9, 8, 7], [1, 2, 9, 8, 7]), ([8, 3, 8, 6, 5], [3, 8, 6, 5])],
     [9, 0, 6, 9, 1, 9, 8, 8], [0, 6, 9, 1, 8]),
    ([([3, 1, 2], [3, 2, 1]), ([5, 9, 7, 7], [9, 7, 7, 5]), ([0, 4], [4, 0])], [2, 8, 5], [8, 5, 2]),
    ([([1, 2, 3], [6, 3, 2, 1]), ([4, 5], [9, 5, 4]), ([7, 4, 2], [13, 2, 4, 7])], [2, 2, 9], [13, 9, 2, 2]),
    ([([4, 7, 2, 9], [5, 3]), ([8, 1, 6], [9, 7]), ([3, 5, 0, 2, 2], [1, 3, 3])], [1, 6, 8], [7, 9]),   # evens, +1
    ([("cat", "tac"), ("stone", "enots")], "lamp", "pmal"),
    ([("walk", "walking"), ("sing", "singing"), ("read", "reading")], "jump", "jumping"),
    ([("abc", "bcd"), ("xyz", "yza"), ("Hat", "Ibu")], "dog", "eph"),
    ([("red blue", "blue red"), ("one two three", "three two one")], "salt and pepper", "pepper and salt"),
    ([(3, 115), (5, 189), (7, 263)], 12, 448),                                              # 37n + 4
    ([(3, 10), (5, 26), (7, 50)], 10, 101),
    ([([3, 9, 4], 9), ([1, 7, 7, 2], 7), ([5], 5)], [6, 0, 8], 8),
    ([([[1, 2], [3]], [[3], [1, 2]]), ([[4], [5], [6, 7]], [[6, 7], [5], [4]])], [[8], [9, 9]], [[9, 9], [8]]),
    ([(["b", "a", "b"], ["b", "a"]), (["x", "y", "y"], ["x", "y"]), (["q", "q"], ["q"])], ["m", "n", "m"], ["m", "n"]),
])
def test_a_rule_of_ordinary_steps_is_found(pairs, asked, answer):
    found = search(pairs, asked)
    assert found and found[0]["answer"] == answer
    for (given, out), path in zip(pairs, found[0]["shown"]):
        assert path[0] == given and path[-1] == out                       # it does fit every example
    assert found[0]["shown"][-1][0] == asked and found[0]["shown"][-1][-1] == answer


def test_the_shortest_rule_comes_first_and_another_that_fits_is_named():
    found = search([(3, 9), (5, 25)], 12)
    assert [rule["steps"] for rule in found] == [["square it"], ["add up the squares of its digits"]]
    assert [rule["answer"] for rule in found] == [144, 5]


def test_nothing_is_made_up_when_no_short_rule_fits():
    assert search([([1, 2, 3], [3, 3, 5]), ([4, 6, 8], [4, 3, 5]), ([7, 10, 9], [5, 3, 4])], [5, 3]) == []
    assert search([(3, 9)], 4) == []                                      # one example proves no rule
    assert search([([1, 2], [1, 2]), ([3], [3])], [5]) == []              # nothing changes: there is no rule to find
    assert search([({1: 2}, 3), ({2: 2}, 4)], {3: 3}) == []               # a kind of value it knows no operations for


def test_two_points_are_not_taken_for_a_line():
    assert all("then add" not in " ".join(rule["steps"]) or "multiply by" not in rule["steps"][0]
               for rule in search([(2, 11), (3, 30)], 4))


def test_the_same_question_gets_the_same_answer_and_a_long_search_stops():
    pairs = [([5, 1, 4, 2], [9, 9, 1]), ([2, 2, 8, 0], [4, 0, 7]), ([6, 3, 3, 1], [8, 8, 8])]
    assert search(pairs, [1, 2, 3]) == search(pairs, [1, 2, 3]) == []
    assert search(pairs, [1, 2, 3], limit=1000) == []


def test_it_runs_in_the_calculation_sandbox():
    call = "search([('cat', 'tac'), ('stone', 'enots')], 'lamp')"
    printed = run_snippet(f"{inspect.getsource(rule_search)}\n\nprint({call})")
    assert ast.literal_eval(printed)[0]["answer"] == "pmal"


@pytest.mark.parametrize("table", ["LISTS", "NUMBER_LISTS", "NUMBERS", "TEXTS"])
def test_every_operation_has_its_own_words_and_leaves_its_input_alone(table):
    operations = getattr(rule_search, table)
    assert len({name for name, _, _ in operations}) == len(operations)
    samples = {"LISTS": [[3, 1, 2, 3], ["b", "a"], [], [5]], "NUMBER_LISTS": [[3, 1, 2, 3], [0, 10, -4], [], [5]],
               "NUMBERS": [0, 7, 60, -3], "TEXTS": ["", "a", "Good morning", "kiwi"]}[table]
    for name, price, function in operations:
        assert 1 <= price <= 4, name
        for sample in samples:
            before = repr(sample)
            try:
                rule_search.apply(function, sample)
            except rule_search._No:
                pass
            assert repr(sample) == before, name
