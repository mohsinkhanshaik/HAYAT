"""The exact rule behind a table (app/table_rules.py): found by trying, checked on every row, and honest when the table does not decide."""
from __future__ import annotations

import random

import pytest

from app.table_questions import NoTable, TableQuestions
from app.table_rules import NoRule, search


def table(seed: str, inputs: dict, rule, rows: int) -> list[dict]:
    rng, made = random.Random(seed), []
    while len(made) < rows:
        row = {name: rng.choice(list(values)) for name, values in inputs.items()}
        if row not in [{name: one[name] for name in inputs} for one in made]:
            made.append({**row, "out": rule(row)})
    return made


def says(rows: list[dict], *ask: dict) -> list[str]:
    return [one["value"] for one in search(rows, "out", ask)["asked"]]


def test_two_rules_by_even_and_odd():
    rows = table("a", {"dial": range(2, 20), "weight": range(2, 10)}, lambda r: 5 * r["dial"] + (r["weight"] if r["dial"] % 2 == 0 else -r["weight"]), 16)
    found = search(rows, "out", [{"dial": 13, "weight": 4}, {"dial": 30, "weight": 8}])
    assert [one["value"] for one in found["asked"]] == ["61", "158"] and "when dial is even" in found["rule"], found["text"]
    assert found["fits"] == found["rows"] == 16 and "every one of the 16 rows" in found["text"]


@pytest.mark.parametrize("name, inputs, rule, count, ask, wanted", [
    ("larger", {"left": range(2, 20), "right": range(2, 20)}, lambda r: 4 * max(r["left"], r["right"]) + 7, 16, {"left": 3, "right": 11}, "51"),
    ("product", {"a": range(1, 12), "b": range(1, 12)}, lambda r: 3 * r["a"] * r["b"] - 2, 12, {"a": 20, "b": 3}, "178"),
    ("law", {"v": range(1, 30), "m": range(1, 9)}, lambda r: 0.5 * r["m"] * r["v"] ** 2, 14, {"v": 40, "m": 2}, "1600"),
    ("region", {"kg": range(1, 25), "region": ["north", "south", "east"]}, lambda r: {"north": 4 + 2 * r["kg"], "south": 6 + 1.5 * r["kg"], "east": 9 + 3 * r["kg"]}[r["region"]], 24,
     {"kg": 30, "region": "south"}, "51"),
    ("tiers", {"kwh": range(5, 400, 5)}, lambda r: 0.2 * r["kwh"] if r["kwh"] < 100 else 20 + 0.3 * (r["kwh"] - 100) if r["kwh"] < 250 else 65 + 0.5 * (r["kwh"] - 250), 30, {"kwh": 300}, "90"),
    ("boxes", {"eggs": range(1, 90), "km": range(1, 30)}, lambda r: 2 * (r["eggs"] // 10) + 0.4 * r["km"] + 3, 25, {"eggs": 45, "km": 10}, "15"),
])
def test_rules_of_other_kinds(name, inputs, rule, count, ask, wanted):
    assert says(table(name, inputs, rule, count), ask) == [wanted]


def test_what_sets_the_failing_rows_apart():
    rows = table("stops", {"temp": range(10, 40), "door": ["open", "shut"], "load": range(1, 9)}, lambda r: "stops" if r["temp"] >= 28 and r["door"] == "shut" else "runs", 40)
    found = search(rows, "out", [{"temp": 36, "door": "shut", "load": 1}, {"temp": 36, "door": "open", "load": 1}])
    assert [one["value"] for one in found["asked"]] == ["stops", "runs"] and "door is shut" in found["rule"] and " and " in found["rule"], found["text"]


def test_it_says_when_the_table_does_not_decide():
    rows = [{"pieces": p, "out": 3 * p if p < 11 else 3 * p + 9} for p in (2, 3, 5, 6, 8, 9, 14, 15, 17, 18, 20)]
    asked = search(rows, "out", [{"pieces": 11}])["asked"][0]
    assert "between 9 and 14" in asked["note"], asked
    same = [{"left": a, "right": b, "out": 4 * a + b} for a, b in ((9, 2), (7, 3), (12, 5), (8, 8), (15, 6), (11, 1), (10, 4), (13, 9))]
    found = search(same, "out", [{"left": 2, "right": 9}])
    assert found["others"] and found["tells_them_apart"] and "another rule that fits every row gives" in found["asked"][0]["note"], found["text"]


def test_no_rule_is_made_up_for_noise():
    rng = random.Random(3)
    for seed in range(12):
        rng = random.Random(seed)
        found = search([{"a": rng.randrange(50), "b": rng.randrange(50), "out": rng.randrange(1000)} for _ in range(30)], "out")
        assert not found["found"] and found["text"].startswith("No simple rule"), found["text"]
        found = search([{"a": rng.randrange(50), "kind": rng.choice("xyz"), "out": rng.choice(["yes", "no"])} for _ in range(40)], "out")
        assert not found["found"], found["text"]
    with pytest.raises(NoRule):
        search([{"a": 1, "out": 2}, {"a": 2, "out": 4}], "out")


def test_the_tool_reads_a_file_or_rows_and_names_the_columns(tmp_path):
    asks = TableQuestions(lambda: None)
    path = tmp_path / "readings.csv"
    path.write_text("dial,weight,reading\n" + "\n".join(f"{a},{b},{a * 7 - b}" for a, b in ((3, 1), (4, 9), (6, 2), (8, 5), (11, 3), (2, 7), (9, 9))), encoding="utf-8")
    assert "7 × dial − weight" in asks.rule(path=str(path), ask=[{"dial": 20, "weight": 1}])["text"]
    assert asks.rule(path=str(path), target="Reading", ask=[{"DIAL": 20, "weight": 1}])["asked"][0]["value"] == "139"
    assert asks.rule(table="day; rain; train\nmon; yes; late\ntue; no; on time\nwed; yes; late\nthu; no; on time\nfri; no; on time")["rule"] == "train = late when rain is yes; on time otherwise"
    with pytest.raises(NoTable, match="has no column “price”.*dial, weight and reading"):
        asks.rule(path=str(path), target="price")


def test_what_the_listed_rows_have_in_common_over_two_tables(tmp_path):
    rng = random.Random(5)
    trips = [(f"T{n:02d}", rng.choice(["Ana", "Ben", "Caro"]), f"V{rng.randrange(1, 6)}") for n in range(1, 25)]
    parcels = [(f"P{n:03d}", rng.choice(trips)[0], rng.choice(["flat", "tall"])) for n in range(1, 61)]
    of = {trip[0]: trip for trip in trips}
    broken = [parcel[0] for parcel in parcels if of[parcel[1]][2] == "V3" and parcel[2] == "tall"]
    assert 2 < len(broken) < 30
    (tmp_path / "trips.csv").write_text("trip,driver,van\n" + "\n".join(map(",".join, trips)), encoding="utf-8")
    (tmp_path / "parcels.csv").write_text("parcel,trip,box\n" + "\n".join(map(",".join, parcels)), encoding="utf-8")
    (tmp_path / "broken.txt").write_text("Broken this week:\n" + "\n".join(broken), encoding="utf-8")
    asks = TableQuestions(lambda: None)
    found = asks.rule(path=str(tmp_path / "parcels.csv"), also=[str(tmp_path / "trips.csv")], marked=[str(tmp_path / "broken.txt")])
    assert found["marked"] == len(broken) and "van is V3" in found["rule"] and "box is tall" in found["rule"], found["text"]
    assert asks.rule(path=str(tmp_path / "parcels.csv"), also=[str(tmp_path / "trips.csv")], marked=broken)["rule"] == found["rule"]
    with pytest.raises(NoTable, match="none of those names"):
        asks.rule(path=str(tmp_path / "parcels.csv"), marked=["Q1", "Q2"])
    with pytest.raises(NoTable, match="shares no column"):
        (tmp_path / "other.csv").write_text("town,people\nUtrecht,1\nZwolle,2\n", encoding="utf-8")
        asks.rule(path=str(tmp_path / "parcels.csv"), also=[str(tmp_path / "other.csv")])


def test_three_things_together():
    rng = random.Random(9)
    rows = [{"a": rng.choice("pq"), "b": rng.choice("rs"), "c": rng.choice("tu"), "d": rng.choice("vw")} for _ in range(70)]
    rows = [{**row, "out": "fails" if (row["a"], row["b"], row["c"]) == ("p", "r", "t") else "works"} for row in rows]
    rule = search(rows, "out")["rule"]
    assert all(part in rule for part in ("a is p", "b is r", "c is t")) and "d is" not in rule, rule


def test_a_large_table_is_learned_from_the_rows_a_rule_gets_wrong():
    rng = random.Random(1)
    rows = [{**{f"c{i}": rng.randrange(1000) for i in range(9)}, "shop": rng.choice("ABCD")} for _ in range(4000)]
    late = search([{**row, "out": "late" if row["shop"] == "B" and row["c3"] > 517 else "ok"} for row in rows], "out")
    assert "shop is B" in late["rule"] and "c3 is 518 or more" in late["rule"], late["text"]
    price = search([{**row, "out": 2 * row["c1"] if row["c1"] < 640 else 1280 + 3 * (row["c1"] - 640) + row["c4"]} for row in rows], "out", [{"c1": 700, "c4": 5}])
    assert price["found"] and price["asked"][0]["value"] == "1465", price["text"]
    noise = search([{**row, "out": rng.random()} for row in rows], "out")
    assert not noise["found"]


def test_dates_are_read_as_days_weekdays_and_months():
    from datetime import date, timedelta

    days = [date(2026, 1, 1) + timedelta(n * 5) for n in range(40)]
    late = search([{"day": day.isoformat(), "out": "late" if day.weekday() == 0 else "on time"} for day in days], "out", [{"day": "2026-11-02"}, {"day": "2026-11-03"}])
    assert late["rule"] == "out = late when weekday of day is Monday; on time otherwise" and [one["value"] for one in late["asked"]] == ["late", "on time"], late["text"]
    assert search([{"day": day, "out": 2 * (day - days[0]).days + 1} for day in days], "out")["rule"] == "out = 2 × days since 2026-01-01 in day + 1"


def test_an_assumed_step_is_said_and_a_division_by_zero_is_no_crash():
    tiers = [{"kwh": k, "out": 0.2 * k if k < 100 else 20 + 0.5 * (k - 100)} for k in (10, 25, 40, 55, 70, 85, 130, 150, 170, 190, 210)]
    found = search(tiers, "out", [{"kwh": 115}])
    assert "kwh is 100 or more" in found["rule"] or "kwh is under 100" in found["rule"], found["text"]
    assert found["asked"][0]["value"] == "27.5" and "where the two sides meet" in found["asked"][0]["note"]
    ratio = [{"a": a, "b": b, "out": 12 * a / b + 1} for a, b in ((3, 2), (5, 4), (7, -2), (4, 6), (9, 3), (2, -1), (8, 12), (6, 5))]
    found = search(ratio, "out", [{"a": 5, "b": 0}, {"a": 5, "b": 6}])
    assert [one["value"] for one in found["asked"]] == ["undefined", "11"], found["text"]


def test_a_folder_of_tables_and_a_list_is_put_together(tmp_path):
    rng = random.Random(6)
    trips = [(f"T{n:02d}", rng.choice(["Ana", "Ben", "Caro"]), f"V{rng.randrange(1, 6)}") for n in range(1, 25)]
    parcels = [(f"P{n:03d}", rng.choice(trips)[0], rng.choice(["flat", "tall"])) for n in range(1, 61)]
    of = {trip[0]: trip for trip in trips}
    broken = [parcel[0] for parcel in parcels if of[parcel[1]][2] == "V3"]
    (tmp_path / "trips.csv").write_text("trip,driver,van\n" + "\n".join(map(",".join, trips)), encoding="utf-8")
    (tmp_path / "parcels.csv").write_text("parcel,trip,box\n" + "\n".join(map(",".join, parcels)), encoding="utf-8")
    (tmp_path / "notes.txt").write_text("Call the garage on Monday.", encoding="utf-8")
    (tmp_path / "broken.txt").write_text("Broken this week:\n" + "\n".join(broken), encoding="utf-8")
    found = TableQuestions(lambda: None).rule(path=str(tmp_path))
    assert found["text"].startswith("Taken together: parcels.csv with trips.csv; the rows in question are those listed in broken.txt.")
    assert found["marked"] == len(broken) and found["rule"].startswith("in question = yes when van is V3"), found["text"]
    with pytest.raises(NoTable, match="There is no table in empty. It holds no files"):
        (tmp_path / "empty").mkdir()
        TableQuestions(lambda: None).rule(path=str(tmp_path / "empty"))


def test_what_all_marked_rows_share_is_said_in_plain_words(tmp_path):
    """"in question = yes when box is tall and van is V44; no otherwise" was passed over, and the brain found a wrong cause of its own (sealed exam, 28 December 2026)."""
    rows = [("P%03d" % number, "V44" if number % 3 == 0 else "V11", "tall" if number % 2 == 0 else "flat") for number in range(1, 37)]
    (tmp_path / "parcels.csv").write_text("parcel,van,box\n" + "\n".join(",".join(row) for row in rows), encoding="utf-8")
    broken = [name for name, van, box in rows if van == "V44" and box == "tall"]
    (tmp_path / "damaged.txt").write_text("\n".join(broken), encoding="utf-8")
    found = TableQuestions(lambda: None).rule(path=str(tmp_path / "parcels.csv"), marked=[str(tmp_path / "damaged.txt")])
    assert f"There are {len(broken)} rows in question. What all {len(broken)} have in common, and none of the other {len(rows) - len(broken)} rows has:" in found["text"]
    assert "van is V44" in found["text"] and "box is tall" in found["text"] and "checked on every one of the 36 rows" in found["text"]


def test_a_folder_named_from_the_owners_folder_is_found(tmp_path, monkeypatch):
    """Given as "exam/parcels" it was looked for beside HAYAT, and the search failed every time (sealed exam, 28 December 2026)."""
    from app.safety.permissions import PermissionManager

    folder = tmp_path / "exam" / "parcels"
    folder.mkdir(parents=True)
    (folder / "parcels.csv").write_text("parcel,van\n" + "\n".join(f"P{number:03d},{'V44' if number % 4 == 0 else 'V11'}" for number in range(1, 25)), encoding="utf-8")
    (folder / "damaged.txt").write_text("\n".join(f"P{number:03d}" for number in range(4, 25, 4)), encoding="utf-8")
    monkeypatch.chdir(tmp_path.parent)
    tables = TableQuestions(lambda: None, PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    assert "van is V44" in tables.rule(path="exam/parcels")["text"]
