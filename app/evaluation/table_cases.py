"""Questions about tables whose answers are known (app/table_questions.py).

Five files as people keep them, made from a seed: sales with "$1,234.50" as text, a staff workbook with a title above the
headings and a "Total" row, marks from a European spreadsheet ("7,5", "14.03.2026"), expenses on one sheet per year, and an
experiment. The right answers are worked out here in plain Python from the rows before they are written, never with SQL.
"""
from __future__ import annotations

import csv
import random
import re
import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_CUSTOMERS = ("Acme Ltd", "Birch & Sons", "Cobalt Studio", "Delta Farms", "Ember Café", "Falcon Travel", "Greenway School", "Harbour Clinic", "Iris Media", "Juniper Homes", "Kestrel Bikes", "Lantern Books", "Maple Dental", "Northwind Gym",
              "Orchid Hotel", "Pioneer Labs", "Quarry Tools", "Riverside Church", "Saffron Kitchen", "Tidal Surf", "Umber Paints", "Violet Salon", "Willow Vets", "Yarrow Farm", "Zephyr Taxis", "Amber Optics", "Beacon Law", "Cedar Print")
_PRODUCTS = (("Desk", 240.0), ("Office chair", 135.5), ("Lamp", 38.9), ("Bookshelf", 119.0), ("Monitor arm", 64.25), ("Whiteboard", 88.0), ("Filing cabinet", 172.4))
_REGIONS = ("North", "South", "East", "West")
_FIRST = ("Aisha", "Ben", "Carla", "Dmitri", "Elena", "Farid", "Grace", "Hugo", "Ines", "Jonas", "Kavya", "Liam", "Mina", "Noah", "Olga", "Pedro", "Quinn", "Rosa", "Sami", "Tara", "Umar", "Vera", "Wei", "Yusuf")
_LAST = ("Adler", "Brandt", "Costa", "Dahl", "Evans", "Fischer", "Gomez", "Hassan", "Ivanov", "Jansen", "Khan", "Lopez", "Moretti", "Nilsen", "Okafor", "Patel")


@dataclass
class Case:
    id: str
    path: Path
    question: str
    #: Figures (with a small tolerance) and words the reply must hold; a tuple of words must come in this order.
    expect: list[Any]
    #: Words that would make it wrong.
    never: list[str] = field(default_factory=list)


def figures(text: str) -> list[float]:
    found = []
    for said in re.findall(r"-?\d[\d,]*(?:\.\d+)?", str(text)):
        try:
            found.append(float(said.replace(",", "")))
        except ValueError:
            continue
    return found


def right(case: Case, reply: str) -> bool:
    """Whether everything expected stands in the reply, and nothing that must not."""
    said, amounts = " ".join(reply.split()).casefold(), figures(reply)
    for wanted in case.expect:
        if isinstance(wanted, bool):
            continue
        if isinstance(wanted, (int, float)):
            # "9.8%" is 9.819 as people say it.
            if not any(abs(abs(amount) - abs(wanted)) <= max(.011, abs(wanted) * .0006) or (amount != int(amount) and round(abs(wanted), 1) == abs(amount)) for amount in amounts):
                return False
        elif isinstance(wanted, tuple):
            at = -1
            for word in wanted:
                at = said.find(str(word).casefold(), at + 1)
                if at < 0:
                    return False
        elif str(wanted).casefold() not in said:
            return False
    return not any(word.casefold() in said for word in case.never)


def _most(sums: dict[Any, float]) -> Any:
    return max(sums, key=lambda key: sums[key])


def _by(rows: Iterable[Any], key: Callable[[Any], Any], value: Callable[[Any], float]) -> dict[Any, float]:
    sums: dict[Any, float] = defaultdict(float)
    for row in rows:
        sums[key(row)] += value(row)
    return dict(sums)


def _sales(folder: Path, rng: random.Random) -> list[Case]:
    path, rows, day = folder / "sales.csv", [], date(2025, 1, 2)
    for number in range(rng.randint(380, 460)):
        when = day + timedelta(days=rng.randint(0, 696))                # 2 January 2025 to 29 November 2026
        product, price = rng.choices(_PRODUCTS, weights=(4, 6, 5, 2, 3, 2, 2))[0]
        rows.append({"id": 10_001 + number, "when": when, "customer": rng.choice(_CUSTOMERS), "product": product, "region": rng.choices(_REGIONS, weights=(5, 3, 4, 2))[0],
                     "quantity": rng.randint(1, 9), "price": round(price * rng.choice((1, 1, 1, .9, 1.1)), 2), "returned": rng.random() < .11})
    with path.open("w", encoding="utf-8", newline="") as file:
        out = csv.writer(file)
        out.writerow(["Order ID", "Order Date", "Customer", "Product", "Region", "Quantity", "Unit Price", "Returned"])
        for row in rows:
            out.writerow([row["id"], row["when"].isoformat(), row["customer"], row["product"], row["region"], row["quantity"], f"${row['price']:,.2f}", "yes" if row["returned"] else "no"])
    worth = lambda row: row["quantity"] * row["price"]
    year = rng.choice((2025, 2026))
    of_year = [row for row in rows if row["when"].year == year]
    this = [row for row in rows if row["when"].year == 2026]
    regions, months = _by(rows, lambda row: row["region"], worth), _by(this, lambda row: row["when"].month, worth)
    customer = rng.choice(sorted({row["customer"] for row in rows}))
    products = sorted((sums := _by(rows, lambda row: row["product"], worth)), key=lambda one: -sums[one])
    month = rng.randint(1, 11)
    quarters = _by(this, lambda row: (row["when"].month + 2) // 3, worth)
    weekdays = _by(rows, lambda row: _DAYS[row["when"].weekday()], worth)
    first, second = rng.sample(_REGIONS, 2)
    buys = _by(rows, lambda row: row["customer"], lambda _row: 1)
    often = sorted(buys.values())[-4]
    same = [sum(worth(row) for row in rows if row["when"].year == one and row["when"].month <= 11) for one in (2025, 2026)]
    pieces = _by(rows, lambda row: row["product"], lambda row: row["quantity"])
    return [Case(f"sales-{name}", path, question, expect) for name, question, expect in (
        ("total", f"What were our total sales in {year}?", [sum(map(worth, of_year))]),
        ("region", "Which region brought in the most revenue?", [_most(regions)]),
        ("customer", f"How many orders did {customer} place?", [sum(row["customer"] == customer for row in rows)]),
        ("order_value", "What is the average order value?", [statistics.fmean(map(worth, rows))]),
        ("top3", "top 3 products by revenue", [tuple(products[:3]), round(sums[products[0]], 2)]),
        ("returned", "What percentage of orders was returned?", [100 * sum(row["returned"] for row in rows) / len(rows)]),
        ("month", "Which month of 2026 was the best for sales?", [_MONTHS[_most(months) - 1]]),
        ("quarters", "sales per quarter in 2026", [round(quarters[one], 2) for one in sorted(quarters)]),
        ("buyers", f"How many different customers bought something in {_MONTHS[month - 1]} 2026?", [len({row["customer"] for row in this if row["when"].month == month})]),
        ("weekday", "On which day of the week is our revenue highest?", [_most(weekdays)]),
        ("compare", f"How much did {first} sell compared with {second}?", [regions[first], regions[second]]),
        ("often", f"Which customers ordered more than {int(often) - 1} times?", [name for name, count in buys.items() if count > often - 1]),
        ("median", "What is the median unit price?", [statistics.median(row["price"] for row in rows)]),
        ("growth", "By how many percent did sales from January to November change from 2025 to 2026?", [100 * (same[1] - same[0]) / same[0]]),
        ("pieces", "Which product did we sell the most pieces of, and how many?", [_most(pieces), max(pieces.values())]),
        ("returned_region", "Which region has the highest return rate?",
         [_most({region: statistics.fmean(row["returned"] for row in rows if row["region"] == region) for region in _REGIONS})]),
    )]


def _staff(folder: Path, rng: random.Random) -> list[Case]:
    from openpyxl import Workbook

    path, names = folder / "staff list.xlsx", [f"{first} {last}" for first in _FIRST for last in _LAST]
    departments, cities = ("Sales", "Support", "Engineering", "Finance", "Marketing"), ("Leeds", "Bristol", "Glasgow")
    base = {"Sales": 34_000, "Support": 28_500, "Engineering": 52_000, "Finance": 45_500, "Marketing": 37_000}
    rows = [{"name": name, "department": (department := rng.choice(departments)), "city": rng.choice(cities), "started": date(2012, 3, 1) + timedelta(days=rng.randint(0, 5_300)),
             "salary": base[department] + 250 * rng.randint(-14, 40) + number, "hours": rng.choice((37.5, 37.5, 40, 30, 20))} for number, name in enumerate(rng.sample(names, 46))]
    book = Workbook()
    sheet = book.active
    sheet.title = "Staff"
    sheet.append(["Staff list, December 2026"])
    sheet.append([])
    sheet.append(["Name", "Department", "City", "Started", "Salary", "Weekly hours"])
    for row in rows:
        sheet.append([row["name"], row["department"], row["city"], row["started"], row["salary"], row["hours"]])
    sheet.append(["Total", None, None, None, sum(row["salary"] for row in rows), sum(row["hours"] for row in rows)])
    for line in sheet.iter_rows(min_row=4, max_row=sheet.max_row, min_col=5, max_col=5):
        line[0].number_format = '"£"#,##0'
    book.save(path)
    department, city = rng.choice(departments), rng.choice(cities)
    ranked, longest = sorted(rows, key=lambda row: -row["salary"]), sorted(rows, key=lambda row: row["started"])
    average = {one: statistics.fmean(row["salary"] for row in rows if row["department"] == one) for one in departments if any(row["department"] == one for row in rows)}
    since = rng.randint(2019, 2024)
    return [Case(f"staff-{name}", path, question, expect) for name, question, expect in (
        ("count", f"How many people work in {department}?", [sum(row["department"] == department for row in rows)]),
        ("all", "How many people are on the list?", [len(rows)]),
        ("average", "average salary by department", [round(value, 2) for value in average.values()]),
        ("most", "Who earns the most, and how much?", [ranked[0]["name"], ranked[0]["salary"]]),
        ("longest", "Who has been with us the longest?", [longest[0]["name"]]),
        ("sum", "What do all salaries add up to?", [sum(row["salary"] for row in rows)]),
        ("since", f"How many people started in {since} or later?", [sum(row["started"].year >= since for row in rows)]),
        ("city", f"What is the average salary in {city}?", [statistics.fmean(row["salary"] for row in rows if row["city"] == city)]),
        ("gap", "What is the gap between the highest and the lowest salary?", [ranked[0]["salary"] - ranked[-1]["salary"]]),
        ("three", "List the three people who have been here longest.", [tuple(row["name"] for row in longest[:3])]),
        ("part_time", "How many people work less than 37.5 hours a week?", [sum(row["hours"] < 37.5 for row in rows)]),
        ("best_paid", "Which department pays best on average?", [_most(average)]),
    )]


def _marks(folder: Path, rng: random.Random) -> list[Case]:
    path, students = folder / "marks.csv", rng.sample([f"{first} {last[0]}." for first in _FIRST for last in _LAST[:4]], 24)
    level, classes = {name: rng.uniform(5, 8.6) for name in students}, {name: rng.choice(("7a", "7b")) for name in students}
    rows = [{"student": name, "class": classes[name], "subject": subject, "mark": min(10.0, max(1.0, round(2 * rng.gauss(level[name], 1.2)) / 2)), "when": date(2026, 1, 12) + timedelta(days=rng.randint(0, 150))}
            for name in students for subject in ("Maths", "English", "Biology", "History") for _again in range(2)]
    rng.shuffle(rows)
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        out = csv.writer(file, delimiter=";")
        out.writerow(["Student", "Class", "Subject", "Mark", "Date"])
        for row in rows:
            out.writerow([row["student"], row["class"], row["subject"], f"{row['mark']:g}".replace(".", ","), f"{row['when']:%d.%m.%Y}"])
    subject, name = rng.choice(("Maths", "English", "Biology", "History")), rng.choice(students)
    mean = lambda **wanted: statistics.fmean(row["mark"] for row in rows if all(row[key] == value for key, value in wanted.items()))
    averages = {one: mean(student=one) for one in students}
    march = sum(row["when"].month == 3 for row in rows)
    return [Case(f"marks-{label}", path, question, expect) for label, question, expect in (
        ("subject", f"What is the average mark in {subject}?", [mean(subject=subject)]),
        ("best", "Which student has the best average?", [_most(averages)]),
        ("below", "How many marks are below 5?", [sum(row["mark"] < 5 for row in rows)]),
        ("classes", "Which class does better in Maths?", ["7a" if mean(**{"class": "7a", "subject": "Maths"}) > mean(**{"class": "7b", "subject": "Maths"}) else "7b"]),
        ("march", "How many marks were given in March?", [march]),
        ("student", f"What marks did {name} get in {subject}?", [row["mark"] for row in rows if row["student"] == name and row["subject"] == subject]),
        ("hardest", "Which subject is the hardest for the students, going by the average?", [min(("Maths", "English", "Biology", "History"), key=lambda one: mean(subject=one))]),
    )]


def _expenses(folder: Path, rng: random.Random) -> list[Case]:
    from openpyxl import Workbook

    path, categories = folder / "expenses.xlsx", ("Rent", "Software", "Travel", "Office", "Advertising", "Phone")
    book, rows = Workbook(), []
    book.remove(book.active)
    for year in (2025, 2026):
        sheet = book.create_sheet(str(year))
        sheet.append(["Date", "Category", "Paid to", "Amount"])
        for month in range(1, 13 if year == 2025 else 12):
            for category in categories:
                for _again in range(1 if category in ("Rent", "Phone") else rng.randint(0, 3)):
                    amount = {"Rent": 850.0, "Phone": 32.5}.get(category) or round(rng.uniform(8, 420), 2)
                    row = {"when": date(year, month, rng.randint(1, 28)), "category": category, "amount": amount}
                    rows.append(row)
                    sheet.append([row["when"], category, f"{category} supplier {rng.randint(1, 9)}" if rng.random() > .08 else None, amount])
        for line in sheet.iter_rows(min_row=2, min_col=4, max_col=4):
            line[0].number_format = '#,##0.00 "€"'
        sheet.append([])
        sheet.append(["Receipts are in the blue folder."])
    book.save(path)
    year, category = rng.choice((2025, 2026)), rng.choice(("Software", "Travel", "Office", "Advertising"))
    spent = lambda **wanted: sum(row["amount"] for row in rows if (wanted.get("year") in (None, row["when"].year)) and wanted.get("category") in (None, row["category"]))
    of_2026 = _by((row for row in rows if row["when"].year == 2026), lambda row: row["category"], lambda row: row["amount"])
    ranked = sorted((one for one in of_2026 if one != "Rent"), key=lambda one: -of_2026[one])
    return [Case(f"expenses-{name}", path, question, expect) for name, question, expect in (
        ("year", f"How much did I spend in {year}?", [spent(year=year)]),
        ("both", f"How much have I spent on {category.lower()} in both years together?", [spent(category=category)]),
        ("biggest", f"What was my biggest single expense in {year} apart from the rent?", [max(row["amount"] for row in rows if row["when"].year == year and row["category"] != "Rent")]),
        ("monthly", "What did I spend per month on average in 2026?", [spent(year=2026) / 11]),
        ("rank", "Which category cost me the most in 2026 after the rent?", [ranked[0]]),
        ("more", "Did I spend more in 2025 or in 2026, and how much each year?", [spent(year=2025), spent(year=2026)]),
    )]


def _experiment(folder: Path, rng: random.Random) -> list[Case]:
    path = folder / "trial.csv"
    rows = [{"group": group, "dose": (dose := rng.choice((5, 10, 15, 20))), "response": round(40 + 1.4 * dose + (6 if group == "treated" else 0) + rng.gauss(0, 4), 1),
             "sleep": round(rng.gauss(7, .9), 1), "batch": rng.choice(("A", "B"))} for group in ("treated", "control") for _again in range(60)]
    rng.shuffle(rows)
    with path.open("w", encoding="utf-8", newline="") as file:
        out = csv.writer(file)
        out.writerow(["Patient", "Group", "Dose mg", "Response", "Sleep hours", "Batch"])
        for number, row in enumerate(rows, 1):
            out.writerow([f"P{number:03d}", row["group"], row["dose"], row["response"], row["sleep"], row["batch"]])
    mean = lambda group: statistics.fmean(row["response"] for row in rows if row["group"] == group)
    doses, answers = [row["dose"] for row in rows], [row["response"] for row in rows]
    return [Case(f"trial-{name}", path, question, expect, never) for name, question, expect, never in (
        ("real", "Is the difference in response between the treated and the control group real?", [mean("treated"), mean("control"), "probably real"], ["too weak"]),
        ("link", "Is there a link between dose and response?", [statistics.correlation(doses, answers), "strong link"], []),
        ("doses", "average response for each dose", [round(statistics.fmean(row["response"] for row in rows if row["dose"] == dose), 2) for dose in (5, 10, 15, 20)], []),
        ("highest", "Which patient had the highest response?", [f"P{max(range(len(rows)), key=lambda one: rows[one]['response']) + 1:03d}"], []),
    )]


def make(folder: Path, seed: int) -> list[Case]:
    """The five files written into the folder, and the questions about them."""
    folder.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    return [case for build in (_sales, _staff, _marks, _expenses, _experiment) for case in build(folder, rng)]
