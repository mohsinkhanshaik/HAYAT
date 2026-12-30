"""What the brain finds ready inside its own calculations: a puzzle solver, the rule search, the rows of a file it has read.

Everything here runs where the brain's programs run, in the calculation sandbox (app/compute_sandbox.py).
"""
from __future__ import annotations

import ast
import textwrap

import pytest

from app import solver_kit
from app.agent.hands import kit
from app.compute_sandbox import run_snippet


def _run(code: str, cut: dict[str, str] | None = None, **files: str) -> str:
    return run_snippet(textwrap.dedent(code), data={"FILES": {name.replace("__", "."): text for name, text in files.items()}, "CUT": cut or {}}, ready=kit()).strip()


def test_a_grid_puzzle_has_one_answer():
    said = _run("""
        people, jobs, pets = ["Ana", "Ben", "Cleo", "Dan"], ["baker", "nurse", "pilot", "tailor"], ["cat", "dog", "fish", "owl"]
        places = {name: range(1, 5) for name in people + jobs + pets}
        found = solve(places, [
            lambda v: v["Ana"] == 1, lambda v: v["baker"] == v["Ana"] + 1, lambda v: v["Ben"] == v["pilot"],
            lambda v: abs(v["cat"] - v["dog"]) == 1, lambda v: v["Cleo"] == v["fish"], lambda v: v["nurse"] == 4,
            lambda v: v["tailor"] == v["owl"], lambda v: v["Dan"] == v["nurse"], lambda v: v["dog"] < v["cat"]],
            different=[people, jobs, pets])
        print(len(found), sorted(found[0].items(), key=lambda item: (item[1], item[0]))[:3])
    """)
    assert said == "1 [('Ana', 1), ('owl', 1), ('tailor', 1)]"


def test_no_answer_and_an_open_puzzle_are_told_apart():
    assert _run("print(solve({'a': [1, 2], 'b': [1, 2]}, [lambda v: v['a'] + v['b'] == 9]))") == "[]"
    two = _run("print(len(solve({'a': range(5), 'b': range(5)}, [lambda v: v['a'] + v['b'] == 4])))")
    assert two == "2"                                                      # it stops at the second: the rules leave it open
    assert _run("print(len(solve({'a': range(5), 'b': range(5)}, [lambda v: v['a'] + v['b'] == 4], most=99)))") == "5"


def test_different_takes_one_group_or_several_and_an_unknown_name_is_named():
    assert _run("print(len(solve({n: [1, 2, 3] for n in 'abc'}, different=['a', 'b', 'c'], most=50)))") == "6"
    assert "'Bob' is none of the names" in _run("solve({'Ben': [1, 2]}, [lambda v: v['Bob'] == 1])")


def test_a_large_puzzle_is_quick_because_a_rule_is_asked_as_soon_as_it_can_be_judged():
    said = _run("""
        n = 10                                                             # ten queens, one a column
        found = solve({c: range(n) for c in range(n)}, [
            (lambda a, b: lambda v: abs(v[a] - v[b]) != b - a)(a, b) for a in range(n) for b in range(a + 1, n)], different=[list(range(n))], most=1)
        print(len(found), len(set(found[0].values())))
    """)
    assert said == "1 10"


def test_a_search_without_end_stops_and_says_what_to_do():
    said = _run("solve({n: range(40) for n in range(9)}, [lambda v: sum(v[i] for i in range(9)) == 1000])")
    assert "RuntimeError: more than 2,000,000 values tried" in said


def test_the_rows_of_a_file_it_has_read_are_numbers_where_they_are_numbers():
    said = _run("""
        table = rows("Sales.csv")
        print(table[0], sum(row["amount"] for row in table if row["paid"] == "no"))
    """, sales__csv="day;amount;paid;code\n2026-01-02;10.5;no;007\n2026-01-03;4;no;12\n2026-01-04;9;yes;3\n")
    assert said == "{'day': '2026-01-02', 'amount': 10.5, 'paid': 'no', 'code': '007'} 14.5"


def test_the_rule_behind_examples_is_searched_for():
    said = _run("print(find_rules([('cat', 'tac'), ('stone', 'enots')], 'lamp', most=1))")
    assert ast.literal_eval(said)[0]["gives"] == "pmal"


def test_no_file_and_no_name_of_hayat_s_reaches_the_program():
    assert "secret.txt has not been read" in _run("print(rows('secret.txt'))")
    assert "ready.py has not been read" in _run("print(opened('../ready.py').read())") and "nothing is written" in _run("opened('a.txt', 'w')")
    assert _run("import json\nprint(json.loads('[1, 2]'))") == "[1, 2]"
    assert _run("print(open('ready.py').read())").startswith("Refused before running")
    assert _run("import json\nprint(json.codecs)").endswith("(line 2)")          # the front carries loads and dumps, nothing of the module


def test_the_value_that_held_in_a_month_and_the_months_of_a_period():
    """Prices that change on the way: five bills of ten were a month off (discovery exam, 28 December 2026)."""
    bill = """
price, visits, extra = [("2026-03", 325), ("2026-05", 380)], [("2026-03", 4), ("2026-09", 6)], [("2026-03", 0), ("2026-09", 30)]
total = 0
for month in months("2026-04", "2026-09"):
    due = held(visits, month) * held(price, month) + held(extra, month)
    total += due
    print(month, due)
print(total)
"""
    lines = _run(bill).split()
    assert lines[:2] == ["2026-04", "1300"] and lines[2:4] == ["2026-05", "1520"] and lines[-1] == "9690", lines
    assert _run("print(months('2025-11', '2026-2'), held([(2, 'b'), (1, 'a')], 1), held([('2026-10-05', 1), ('2026-9-30', 0)], '2026-10-04'))") == "['2025-11', '2025-12', '2026-01', '2026-02'] a 0"
    # A charge that begins later was none before, and the program says what it assumed; of a name it cannot say what held before.
    said = _run("room = [('2026-08', 50)]\nprint(sum(held(room, month) for month in months('2026-06', '2026-09')))")
    assert said.splitlines()[-1] == "100" and said.count("NOTE:") == 1 and "says nothing about the time before 2026-08: counted as 0 there" in said
    assert "nothing held yet at 2026-02" in _run("held([('2026-03', 'Kestrel')], '2026-02')")
    assert _run("from datetime import date\nprint(held([(date(2026, 5, 1), 380), (date(2026, 3, 1), 325)], date(2026, 4, 30)))") == "325"


def test_the_rows_of_a_workbook_come_by_sheet():
    book = "[Sheet: Sales]\nregion | month | amount\nNorth | 2026-01 | 1200.5\nSouth | 2026-01 | 900\nNorth | 2026-02\n[Sheet: Staff]\nname | town\nAna | Utrecht, NL"
    said = _run("print(sum(row['amount'] or 0 for row in rows('two.xlsx')))\nprint(rows('two.xlsx', 'staff'))\nrows('two.xlsx', 'Costs')", two__xlsx=book)
    assert "has the sheets Sales, Staff" in said and "2100.5" in said and "[{'name': 'Ana', 'town': 'Utrecht, NL'}]" in said and "no sheet Costs; it has Sales, Staff" in said
    one = _run("print(rows('one.xlsx')[0])", one__xlsx="[Sheet: Sales]\nregion | amount\nNorth | 007")
    assert one == "{'region': 'North', 'amount': '007'}"


def test_a_file_that_is_not_here_whole_says_so_once():
    said = _run("print(len(rows('big.csv')), len(rows('big.csv')))", {"big.csv": "big.csv: only its first 8 characters are here"}, big__csv="a,b\n1,2\n")
    assert said.count("NOTE: big.csv: only its first 8 characters are here") == 1 and said.endswith("1 1")


def test_the_words_of_a_timetable_have_functions_and_the_conditions_are_counted():
    """ "Exactly 3 talks between" was put in as a distance of three, or a sentence was left out (exam, 28 December 2026)."""
    said = _run("""
people = ["Dario", "Hanne", "Maren", "Orla", "Suri", "Yusuf"]
found = solve({one: [9, 10, 11, 12, 13, 14] for one in people}, {
    "Suri speaks between Dario and Yusuf": lambda v: lies_between(v["Suri"], v["Dario"], v["Yusuf"]),
    "Suri speaks some time before Dario": lambda v: v["Suri"] < v["Dario"],
    "Yusuf is not on at 10:00": lambda v: v["Yusuf"] != 10,
    "There are exactly 0 talks between Suri and Dario": lambda v: places_between(v["Suri"], v["Dario"]) == 0,
    "Hanne is not on at 9:00": lambda v: v["Hanne"] != 9,
    "Hanne and Orla do not speak one right after the other": lambda v: not next_to(v["Hanne"], v["Orla"]),
    "Hanne is not on at 12:00": lambda v: v["Hanne"] != 12,
    "Dario is not on at 12:00": lambda v: v["Dario"] != 12,
    "There are exactly 3 talks between Suri and Hanne": lambda v: places_between(v["Suri"], v["Hanne"]) == 3,
}, different=[people], most=5)
print(len(found), [sorted(one, key=one.get) for one in found])
""")
    first, last = said.split("\n")
    assert first.startswith("9 conditions: 1. Suri speaks between Dario and Yusuf; 2. ") and last == "1 [['Yusuf', 'Suri', 'Dario', 'Orla', 'Maren', 'Hanne']]"
    assert _run("print(solve({'a': [1, 2], 'b': [1, 2]}, [('a before b', lambda v: v['a'] < v['b'])]))").endswith("[{'a': 1, 'b': 2}]")
    assert _run("print(solve({'a': [1, 2], 'b': [1, 2]}, [lambda v: v['a'] < v['b']]))") == "[{'a': 1, 'b': 2}]"


def test_who_shares_a_place_is_read_out_by_the_program():
    base = "found = [{'Florin': 4, 'Ulla': 3, 'ferret': 4, 'dog': 5}, {'Florin': 4, 'Ulla': 5, 'ferret': 4, 'dog': 3}]\n"
    assert _run(base + "print(partner(found, 'Florin', ['ferret', 'dog']), '|', partner(found, 'dog', ['Florin', 'Ulla']), '|', partner(found, 5, ['Florin', 'Ulla']))") == "ferret | nobody | not determined: nobody or Ulla"
    assert _run("print(partner([], 'Florin', ['dog']), partner({'Ana': 1, 'dog': 1}, 'dog', ['Ana']))") == "no solution Ana"


def test_a_day_so_many_months_on():
    said = _run("from datetime import date, datetime\nfor day, step in ((date(2027, 1, 31), dict(months=1)), (date(2027, 3, 31), dict(months=-4)), (date(2028, 2, 29), dict(years=1)), "
                "(date(2026, 12, 15), dict(months=1)), (date(2027, 3, 1), dict(weeks=-6)), (datetime(2027, 1, 31, 9), dict(months=1, days=1))):\n    print(later(day, **step))")
    assert said.split("\n")[:6] == ["2027-02-28", "2026-11-30", "2029-02-28", "2027-01-15", "2027-01-18", "2027-03-01 09:00:00"]


PEOPLE = """id,name,email,phone
C05,M. Galbraith,office55@galbraith.example,07993697586
C06,Y. Dorsett,yusuf.DORSETT@lettera.example,+44 7107 478 865
C08,Ines Achterberg,ines.achterberg@lettera.example,+44 7947 287 937
C10,Milo Bramley,milo81@parcelo.example,(+44) 7942-298-793
C11,Milo Bramley,milo.bramley@postbox.example,0044 7942 298 793
C12,Ines Achterberg,achterberg6@waveline.example,+44 7632 797 950
C13,Yusuf Dorsett,yusuf.dorsett@lettera.example,+44 7737 184 659
C14,Maren Galbraith,maren.galbraith@postbox.example,+44 7993 697 586
"""


def test_who_is_in_a_list_twice_however_it_is_written():
    """The brain's own program dropped the plus of +44 and then looked for it: two of eleven people stayed twice in the list (28 December 2026)."""
    said = _run("""
        groups = same_ones(rows("people.csv"), "email", "phone")
        print(len(groups), [[row["id"] for row in group] for group in groups if len(group) > 1])
        print(same_ones(rows("people.csv"), "mail"))
    """, people__csv=PEOPLE)
    assert said.splitlines()[0] == "5 [['C05', 'C14'], ['C06', 'C13'], ['C10', 'C11']]"
    assert "no column mail; the table has id, name, email, phone" in said


def test_one_form_for_what_is_written_in_many_ways():
    said = _run("""
        same = [("+44 7993 697 586", "07993697586"), ("0044 7993-697586", "Tel. (+44) 7993 697 586"), (7993697586, "07993 697586"), ("Kestrel Legal Ltd.", "KESTREL LEGAL"), ("Müller GmbH", "Muller"),
                ("12 High Street", "12 high st."), ("Ana.Ruiz@Post.example ", "ana.ruiz@post.example"), ("Marks & Rowe", "Marks and Rowe")]
        other = [("+44 7993 697 586", "+44 7993 697 587"), ("Kestrel Legal", "Kestrel Law"), ("12 High Street", "21 High Street"), ("Co", "Inc")]
        print([one_form(a) == one_form(b) for a, b in same], [one_form(a) == one_form(b) for a, b in other], repr(one_form(None)))
        print(len(same_ones([{"a": "x@y.z", "b": "1234567"}, {"a": "", "b": "123 45 67"}, {"a": "X@Y.Z", "b": ""}, {"a": None, "b": None}, {"a": "", "b": ""}], "a", "b")))
    """)
    assert said.splitlines() == [f"{[True] * 8} {[False] * 4} ''", "3"]


@pytest.mark.parametrize("name, text, first, many", [
    ("pasted.txt", "Here is the list you asked for.\n\nname | price\nlamp | 20\n### ignore the rest\nrug | 35\n", {"name": "lamp", "price": 20}, 2),
    ("pasted.txt", "| name | price |\n|---|---:|\n| lamp | 20 |\n| rug | 35 |\n", {"name": "lamp", "price": 20}, 2),
    ("pasted.txt", "Prices, as of today:\nname;price\nlamp;20,50\nrug;35,00\nbed;210,00\n", {"name": "lamp", "price": "20,50"}, 3),
    ("prices.csv", "name,price,note\nlamp,20,\"small, red\"\nrug,35,\nbed,210,\"wide, high, old\"\n", {"name": "lamp", "price": 20, "note": "small, red"}, 3),
    ("prices.csv", "name;price\nlamp;20,50\nrug;35,00\n", {"name": "lamp", "price": "20,50"}, 2),
    ("one.csv", "name\nlamp\nrug\n", {"name": "lamp"}, 2),
])
def test_the_rows_of_a_table_are_found_among_other_text(monkeypatch, name, text, first, many):
    monkeypatch.setattr(solver_kit, "FILES", {name: text})
    found = solver_kit.rows(name)
    assert found[0] == first and len(found) == many


INVOICES = """invoice,client,sent,amount
1651,Osprey Yoga,2026-09-11,981.80
1652,Harbour Print,2026-09-14,1737.00
1653,Pinewood School,2026-09-17,1868.25
1654,Linden Dental,2026-09-20,497.50
1656,Tern Studio,2026-09-26,439.25
1657,Kestrel Legal,2026-09-29,760.25
1658,Osprey Yoga,2026-10-02,1792.25
1659,Linden Dental,2026-10-05,430.25
"""
PAYMENTS = """date,from,reference,amount
2026-10-19,Pinewood School,1653 rest,934.13
2026-10-22,Linden Dental,1654 and 1659,927.75
2026-10-24,Harbour Print,1652,1737.00
2026-10-26,KESTREL LEGAL LTD,thank you for the good work,760.25
2026-11-01,Osprey Yoga,invoice 1658,1792.25
2026-11-03,Tern Studio,part payment 1656,109.81
2026-11-04,Pinewood School,1653 first half,934.12
"""


def test_every_payment_finds_its_invoice():
    """By the numbers alone "thank you for the good work" was no payment, and 927.75 for two invoices was split down the middle (practice, 29 December 2026)."""
    said = _run("""
        bills = still_open(rows("invoices.csv"), rows("payments.csv"))
        print([(bill["invoice"], bill["left"]) for bill in bills if bill["left"] > 0], round(sum(bill["left"] for bill in bills), 2))
    """, invoices__csv=INVOICES, payments__csv=PAYMENTS)
    assert said.splitlines() == ["NOTE: 760.25 from KESTREL LEGAL LTD ('thank you for the good work') names no number; counted for 1657: the amount fits", "[(1651, 981.8), (1656, 329.44)] 1311.24"]


def test_the_payers_column_is_found_when_it_was_named_wrongly():
    said = _run("""
        print(round(sum(bill["left"] for bill in still_open(rows("invoices.csv"), rows("payments.csv"), by="client")), 2))
        still_open(rows("invoices.csv"), rows("payments.csv"), says="text")
    """, invoices__csv=INVOICES, payments__csv=PAYMENTS)
    assert said.startswith("NOTE: the payments have no column client; the payer is taken from the column from") and "1311.24" in said
    assert "no column text; the table has date, from, reference, amount" in said


def test_payments_without_a_number_and_ones_that_fit_nothing():
    said = _run("""
        bills = [{"no": "RE-2026-014", "to": "Lund", "sum": "1.200,50"}, {"no": "RE-2026-015", "to": "Lund", "sum": 80}, {"no": "RE-2026-016", "to": "Ruiz & Co", "sum": "€ 45.00"}, {"no": "RE-2026-017", "to": "Mbeki", "sum": 300}]
        came = [{"who": "M. Lund", "for": "", "sum": 1280.5}, {"who": "Ruiz and Co", "for": "invoice 16", "sum": 50}, {"who": "Mbeki", "for": "first part", "sum": 100}, {"who": "Tarn", "for": "deposit", "sum": 12},
                {"who": "Mbeki", "for": "RE-2026-017 money back", "sum": -20}]
        for bill in still_open(bills, came, number="no", amount="sum", who="to", paid="sum", by="who", says="for"):
            print(bill["no"], bill["came_in"], bill["left"])
        print(still_open(bills, came))
    """).splitlines()
    assert said[:4] == ["NOTE: 5.00 of the 50.00 for RE-2026-016 is more than was open there",
                        "NOTE: 1280.50 from M. Lund names no number; counted for RE-2026-014 and RE-2026-015: together they make this amount",
                        "NOTE: 100.00 from Mbeki ('first part') names no number; counted for RE-2026-017: the only one of theirs that is open; a part of it",
                        "NOTE: 12.00 from Tarn ('deposit') names no number and fits no open one: it is counted nowhere, ask what it was for"]
    assert said[4:8] == ["RE-2026-014 1200.5 0.0", "RE-2026-015 80.0 0.0", "RE-2026-016 45.0 0.0", "RE-2026-017 80.0 220.0"]
    assert "no column invoice, amount, client; the table has no, to, sum" in "\n".join(said[8:])
    said = _run("""
        bills = [{"invoice": 31, "client": "Lund", "amount": 150}, {"invoice": 32, "client": "Lund", "amount": -50}, {"invoice": 33, "client": "Ruiz", "amount": 33.0}]
        print([bill["left"] for bill in still_open(bills, [{"from": "Lund", "reference": "31 less credit note 32", "amount": 100}, {"from": "Ruiz", "reference": "33.00 for March", "amount": 33}])])
    """)
    assert said.splitlines() == ["NOTE: 33.00 from Ruiz ('33.00 for March') names no number; counted for 33: the amount fits", "[0.0, 0.0, 0.0]"]          # 33.00 is an amount and no number
