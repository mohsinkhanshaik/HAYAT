"""The owner's tables are read as they are written, and one SELECT works on a copy of them (app/tables.py)."""
from __future__ import annotations

import csv
import math
import random
import statistics
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pytest

from app import tables
from app.tables import NoTable, Query, Refused, difference_chance, figure, moment, read


@pytest.fixture(autouse=True)
def nothing_kept():
    tables._read.clear()
    yield
    tables._read.clear()


def _csv(path: Path, text: str, encoding: str = "utf-8") -> Path:
    path.write_bytes(text.encode(encoding))
    return path


def _asked(path: Path, sql: str, **options) -> list[tuple]:
    query = Query(read(path, **options))
    try:
        return query.run(sql).rows
    finally:
        query.close()


@pytest.mark.parametrize(("said", "amount", "unit"), [
    ("$1,234.50", 1234.5, "$"), ("1.234,50 €", 1234.5, "€"), ("(1,200)", -1200, ""), ("-5", -5, ""), ("−5", -5, ""), ("45%", 45, "%"), ("2,5 %", 2.5, "%"), ("12 kg", 12, "kg"), ("£ 3.5", 3.5, "£"), ("3,5", 3.5, ""), ("1,200", 1200, ""),
    ("1 234,5", 1234.5, ""), ("1'234.50", 1234.5, ""), ("Rs. 1,200", 1200, "₹"), ("AED 45", 45, "AED"), ("€-3", -3, "€"), ("USD 12.5", 12.5, "$"), (".5", .5, ""), ("1,234,567", 1234567, ""), ("1.5E+05", 150000, ""), (7, 7, ""), (2.5, 2.5, ""),
])
def test_figures_are_read_as_people_write_them(said, amount, unit):
    assert figure(said) == (amount, unit)


@pytest.mark.parametrize("said", ["twelve", "3 rooms", "$", "", None, True, "5 Jan", "5 May", "A12", "12:30", "2026-03-14", "XYZ 45", "(5", float("nan"), "call 0800"])
def test_what_is_no_figure_stays_a_word(said):
    assert figure(said) is None


@pytest.mark.parametrize(("said", "day_first", "wanted"), [
    ("2026-03-14", False, "2026-03-14"), ("14/03/2026", True, "2026-03-14"), ("3/14/26", False, "2026-03-14"), ("14 March 2026", False, "2026-03-14"), ("Mar 14, 2026", True, "2026-03-14"), ("Sat 14 Mar 2026", True, "2026-03-14"),
    ("14.03.2026 09:30", True, "2026-03-14 09:30:00"), ("3/14/2026 2:05 PM", False, "2026-03-14 14:05:00"), ("2026-03-14T09:30:00Z", True, "2026-03-14 09:30:00"), ("14. März 2026", True, "2026-03-14"), (date(2026, 3, 14), True, "2026-03-14"),
    (datetime(2026, 3, 14, 9, 30), True, "2026-03-14 09:30:00"), ("14/03/2026", False, None), ("2026-13-01", True, None), ("March 2026", True, None), ("hello 12 2020", True, None), (20260314, True, None),
])
def test_dates_are_read_in_either_order(said, day_first, wanted):
    assert moment(said, day_first) == wanted


def test_a_csv_from_a_german_spreadsheet(tmp_path):
    path = _csv(tmp_path / "noten.csv", "Schüler;Note;Datum;Betrag\nJürgen;7,5;14.03.2026;1.234,50 €\nÄnne;8;02.04.2026;20 €\nJürgen;6,5;03.04.2026;\n", "cp1252")
    table = read(path, day_first=False).tables[0]
    assert [(column.name, column.key, column.kind, column.unit) for column in table.columns] == [("Schüler", "schuler", "text", ""), ("Note", "note", "number", ""), ("Datum", "datum", "date", ""), ("Betrag", "betrag", "number", "€")]
    assert table.rows[0] == ("Jürgen", 7.5, "2026-03-14", 1234.5)
    assert table.rows[2] == ("Jürgen", 6.5, "2026-04-03", None)         # a point between day and month: the day is first, whatever the computer's country
    assert not read(path).notes


def test_a_date_that_can_be_read_two_ways_says_how_it_was_read(tmp_path):
    path = _csv(tmp_path / "a.csv", "day,amount\n03/04/2026,5\n05/06/2026,7\n")
    assert read(path, day_first=True).tables[0].rows[0][0] == "2026-04-03"
    assert read(path, day_first=True).notes == ["Dates such as 03/04/2026 are read as day/month/year."]
    tables._read.clear()
    assert read(path, day_first=False).tables[0].rows[0][0] == "2026-03-04"
    certain = _csv(tmp_path / "b.csv", "day,amount\n03/04/2026,5\n05/16/2026,7\n")
    assert read(certain, day_first=True).tables[0].rows[0][0] == "2026-03-04" and not read(certain, day_first=True).notes


def test_the_different_ways_a_text_table_is_separated(tmp_path):
    for number, text in enumerate(("a,b\n1,x\n2,y\n", "a;b\n1;x\n2;y\n", "a\tb\n1\tx\n2\ty\n", "a|b\n1|x\n2|y\n", "sep=;\na;b\n1;x\n2;y\n", "\ufeffa,b\r\n1,x\r\n2,y\r\n")):
        table = read(_csv(tmp_path / f"{number}.csv", text)).tables[0]
        assert [column.key for column in table.columns] == ["a", "b"] and table.rows == [(1.0, "x"), (2.0, "y")], text
    assert read(_csv(tmp_path / "wide.tsv", "a\tb\n1\tx\n", "utf-16")).tables[0].rows == [(1.0, "x")]


def test_json_tables(tmp_path):
    path = _csv(tmp_path / "a.json", '[{"city": "Leeds", "visits": 3}, {"city": "York", "visits": 5}]')
    assert _asked(path, "SELECT city FROM a ORDER BY visits DESC LIMIT 1") == [("York",)]
    lines = _csv(tmp_path / "b.jsonl", '{"city": "Leeds", "visits": 3}\n{"city": "York", "visits": 5}\n')
    assert _asked(lines, "SELECT sum(visits) AS s FROM b") == [(8.0,)]
    with pytest.raises(NoTable, match=r"holds no table I can read"):
        read(_csv(tmp_path / "c.json", '"just words"'))


def _workbook(path: Path, sheets: dict[str, list[list]], formats: dict[tuple[str, str], str] | None = None, hidden: str = "") -> Path:
    from openpyxl import Workbook

    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets.items():
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
        if title == hidden:
            sheet.sheet_state = "hidden"
    for (title, letter), style in (formats or {}).items():
        for cell in book[title][letter]:
            cell.number_format = style
    book.save(path)
    return path


def test_a_workbook_as_people_keep_it(tmp_path):
    """A title above the headings, an empty row, a total row, a remark under the table, a hidden sheet, a currency format."""
    path = _workbook(tmp_path / "staff.xlsx", {
        "Staff": [["Staff list, December 2026"], [], ["Name", "Started", "Salary", "Share", "Active"], ["Ana", date(2020, 5, 1), 30000, .25, True], ["Ben", datetime(2021, 6, 2, 9, 30), 40000, .75, False],
                  ["Total", None, 70000, 1, None], [], ["Salaries are per year."]],
        "Notes": [["Ask Ana before changing this."]], "Old": [["Name", "Salary"], ["Cem", 1]]},
        {("Staff", "C"): '[$£-809]#,##0', ("Staff", "D"): "0%"}, hidden="Old")
    book = read(path)
    assert [table.title for table in book.tables] == ["Staff"]
    table = book.tables[0]
    assert [(column.key, column.kind, column.unit) for column in table.columns] == [("name", "text", ""), ("started", "date", ""), ("salary", "number", "£"), ("share", "number", "%"), ("active", "text", "")]
    assert table.rows == [("Ana", "2020-05-01", 30000.0, 25.0, "TRUE"), ("Ben", "2021-06-02 09:30:00", 40000.0, 75.0, "FALSE")]
    assert book.notes == ["The row “Total” is left out, so that nothing counts twice."]
    assert _asked(path, "SELECT sum(salary) AS s FROM staff") == [(70000.0,)]


@pytest.mark.parametrize(("style", "sign"), [('"£"#,##0', "£"), ("[$€-407] #,##0.00", "€"), ("[$-409]d mmm yyyy", ""), ("$#,##0.00", "$"), ('_-* #,##0.00 "€"_-', "€"), ("[$AED] #,##0", "AED"), ("General", ""), ("[$$-409]#,##0", "$")])
def test_the_currency_of_a_number_format(style, sign):
    assert tables._sign_in(style) == sign


def test_a_country_called_total_and_subtotals(tmp_path):
    """A total is left out at the end, a subtotal anywhere; a customer called "Total" in the middle of the list is a customer."""
    path = _csv(tmp_path / "a.csv", "customer,amount\nTotal,5\nBP,6\nSubtotal,11\nShell,7\nEni,1\nEni,1\nGrand total,20\n")
    assert [row[0] for row in read(path).tables[0].rows] == ["Total", "BP", "Shell", "Eni", "Eni"]


def test_years_as_headings_and_a_table_without_headings(tmp_path):
    years = _csv(tmp_path / "years.csv", "Product,2024,2025,2026\nTea,1,2,3\nJam,4,5,6\n")
    assert [column.key for column in read(years).tables[0].columns] == ["product", "c_2024", "c_2025", "c_2026"]
    bare = _csv(tmp_path / "bare.csv", "Ana,3\nBen,4\n")
    assert [column.name for column in read(bare).tables[0].columns] == ["Column 1", "Column 2"] and len(read(bare).tables[0].rows) == 2


def test_names_that_sql_could_not_use(tmp_path):
    path = _csv(tmp_path / "2026 order.csv", "Order,Größe (cm),%,Name,Name,2nd visit\n1,5,2,Ana,Li,3\n2,6,3,Ben,Ito,4\n")
    table = read(path).tables[0]
    assert table.key == "c_2026_order" and [column.key for column in table.columns] == ["order_", "groe_cm", "c", "name", "name_2", "c_2nd_visit"]
    assert _asked(path, "SELECT sum(order_) AS s FROM c_2026_order") == [(3.0,)]


def test_numbers_that_name_something_keep_every_digit(tmp_path):
    path = _csv(tmp_path / "a.csv", "article,phone,barcode\n00412,+442079460000,4006381333931\n00977,+442079460001,4006381333948\n")
    assert read(path).tables[0].rows[0] == ("00412", "+442079460000", "4006381333931")


def test_hours_can_be_added_up(tmp_path):
    path = _csv(tmp_path / "hours.csv", "day,start,end,break\n2026-03-02,09:00,17:30,0:30\n2026-03-03,08:15,16:00,0:45\n")
    assert [(column.kind, column.unit) for column in read(path).tables[0].columns] == [("date", ""), ("number", "h"), ("number", "h"), ("number", "h")]
    worked = _asked(path, 'SELECT sum("end_" - "start" - "break") AS worked FROM hours')[0][0]
    assert worked == pytest.approx(8.0 + 7.0)
    book = _workbook(tmp_path / "t.xlsx", {"T": [["who", "from", "took"], ["Ana", time(9, 15), timedelta(hours=26)], ["Ben", time(10, 0), timedelta(minutes=30)]]})
    assert read(book).tables[0].rows == [("Ana", 9.25, 26.0), ("Ben", 10.0, .5)]


def test_months_quarters_and_weekdays(tmp_path):
    path = _csv(tmp_path / "a.csv", "when,amount\n2026-01-31,1\n2026-02-01,2\n2026-12-27,4\n2027-01-01,8\n")
    assert _asked(path, "SELECT year_month(when_), year_quarter(when_), year(when_), year_week(when_), weekday(when_), month_name(when_) FROM a") == [
        ("2026-01", "2026-Q1", 2026, "2026-W05", "Saturday", "January"), ("2026-02", "2026-Q1", 2026, "2026-W05", "Sunday", "February"),
        ("2026-12", "2026-Q4", 2026, "2026-W52", "Sunday", "December"), ("2027-01", "2027-Q1", 2027, "2026-W53", "Friday", "January")]
    assert _asked(path, "SELECT month(when_), quarter(when_), week(when_) FROM a WHERE month(when_) BETWEEN 2 AND 12") == [(2, 1, 5), (12, 4, 52)]        # numbers, as in other databases
    months = _csv(tmp_path / "m.csv", "month,amount\nJan 2026,1\nFeb 2026,2\n")
    assert read(months).tables[0].columns[0].kind == "month" and read(months).tables[0].rows[0][0] == "2026-01"


def test_text_is_compared_without_regard_to_capitals_and_groups_together(tmp_path):
    path = _csv(tmp_path / "a.csv", "city,n\nLeeds,1\nleeds,2\nYork,4\n")
    assert _asked(path, "SELECT sum(n) AS s FROM a WHERE city = 'LEEDS'") == [(3.0,)]
    assert len(_asked(path, "SELECT city, sum(n) AS s FROM a GROUP BY city")) == 2
    assert read(path).tables[0].columns[0].different == 2


def test_cells_that_do_not_fit_are_counted_not_hidden(tmp_path):
    path = _csv(tmp_path / "a.csv", "item,price\n" + "".join(f"i{number},{number}\n" for number in range(1, 10)) + "x,ask\n")
    column = read(path).tables[0].columns[1]
    assert (column.kind, column.left_out, column.filled) == ("number", 1, 10)
    mixed = _csv(tmp_path / "b.csv", "item,amount\na,12 kg\nb,3 boxes\nc,4 kg\n")
    assert read(mixed).tables[0].columns[1].kind == "text"              # two kinds of things are not added up


@pytest.mark.parametrize("sql", ["DELETE FROM a", "SELECT 1; DROP TABLE a", "PRAGMA database_list", "ATTACH DATABASE 'x.db' AS x", "SELECT load_extension('x')", "UPDATE a SET n = 1", "INSERT INTO a VALUES (1)", "", "WITH x AS (SELECT 1) DELETE FROM a",
                                 "SELECT * FROM a UNION SELECT * FROM nothing", 'SELECT "nn" FROM a', "CREATE TABLE b (x)", "VACUUM"])
def test_nothing_but_one_select_runs(tmp_path, sql):
    path = _csv(tmp_path / "a.csv", "n,m\n1,2\n3,4\n")
    query = Query(read(path))
    with pytest.raises(Refused):
        query.run(sql)
    assert query.run("SELECT sum(n) AS s FROM a").rows == [(4.0,)]
    query.close()
    assert path.read_text(encoding="utf-8") == "n,m\n1,2\n3,4\n" and sorted(tmp_path.iterdir()) == [path]


def test_a_query_that_forgot_its_table(tmp_path):
    path = _csv(tmp_path / "a.csv", "n,g\n1,x\n3,y\n5,y\n")
    query = Query(read(path))
    assert query.run("SELECT sum(n) AS s").rows == [(9.0,)]
    assert query.run("SELECT g, sum(n) AS s WHERE g <> 'from x' GROUP BY g ORDER BY s DESC LIMIT 1").rows == [("y", 8.0)]
    query.close()
    two = _workbook(tmp_path / "b.xlsx", {"One": [["n"], [1], [2]], "Two": [["n"], [3], [4]]})
    query = Query(read(two))
    with pytest.raises(Refused, match="no FROM"):
        query.run("SELECT sum(n) AS s")
    query.close()


def test_a_query_without_end_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(tables, "SECONDS", .2)
    query = Query(read(_csv(tmp_path / "a.csv", "n,m\n1,2\n3,4\n")))
    with pytest.raises(Refused, match="longer than"):
        query.run("WITH RECURSIVE t(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM t) SELECT count(*) FROM t")
    query.close()


def test_a_long_result_is_cut_and_says_so(tmp_path):
    query = Query(read(_csv(tmp_path / "a.csv", "n,m\n" + "".join(f"{number},1\n" for number in range(700)))))
    result = query.run("SELECT n FROM a")
    assert len(result.rows) == tables.MOST_RESULTS and result.more
    query.close()


def test_the_statistics_agree_with_scipy(tmp_path):
    from scipy import stats

    rng = random.Random(4)
    rows = [("abc"[rng.randrange(3)], rng.gauss(10, 3), rng.gauss(5, 1)) for _again in range(90)]
    rows = [(group, x + (2 if group == "a" else 0), y + .3 * x) for group, x, y in rows]
    path = tmp_path / "a.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerows([("g", "x", "y"), *[(group, repr(x), repr(y)) for group, x, y in rows]])
    x, y = [row[1] for row in rows], [row[2] for row in rows]
    found = _asked(path, "SELECT median(x), stdev(x), percentile(x, 90), corr(x, y), p_corr(x, y) FROM a")[0]
    # Each cell keeps ten digits after the point, as many as a spreadsheet shows.
    assert found == pytest.approx((statistics.median(x), statistics.stdev(x), float(stats.scoreatpercentile(x, 90)), float(stats.pearsonr(x, y)[0]), float(stats.pearsonr(x, y)[1])), rel=1e-6)
    a, b = [row[1] for row in rows if row[0] == "a"], [row[1] for row in rows if row[0] == "b"]
    assert difference_chance([a, b]) == pytest.approx(float(stats.ttest_ind(a, b, equal_var=False).pvalue), rel=1e-9)
    assert _asked(path, "SELECT p_difference(x, g) FROM a WHERE g IN ('a', 'b')")[0][0] == pytest.approx(float(stats.ttest_ind(a, b, equal_var=False).pvalue), rel=1e-6)
    groups = [[row[1] for row in rows if row[0] == group] for group in "abc"]
    assert difference_chance(groups) == pytest.approx(float(stats.f_oneway(*groups, equal_var=False).pvalue), rel=1e-9)


def test_a_difference_that_cannot_be_judged():
    assert difference_chance([[1, 2, 3]]) is None                        # one group
    assert difference_chance([[2, 2, 2], [2, 2, 2]]) is None             # no spread at all
    from scipy import stats
    a, b = [1.0, 1.0, 1.0], [5.0, 6.0, 7.0]                              # one group without spread is held against the other's
    assert difference_chance([a, b]) == pytest.approx(float(stats.ttest_ind(a, b, equal_var=False).pvalue), rel=1e-4)


def test_files_that_are_no_table(tmp_path):
    with pytest.raises(NoTable, match="Save it as .xlsx first"):
        read(tmp_path / "old.xls")
    with pytest.raises(NoTable, match="There is no file"):
        read(tmp_path / "missing.csv")
    (tmp_path / "broken.xlsx").write_bytes(b"not a workbook")
    with pytest.raises(NoTable, match="damaged or protected"):
        read(tmp_path / "broken.xlsx")
    with pytest.raises(NoTable, match="no table with headings"):
        read(_csv(tmp_path / "empty.csv", "\n\n"))
    assert NoTable("x").for_owner                                       # said to the owner as it is


def test_a_table_that_is_too_large_is_refused_with_the_reason(tmp_path, monkeypatch):
    monkeypatch.setattr(tables, "MOST_ROWS", 50)
    with pytest.raises(NoTable, match="more than 50 rows"):
        read(_csv(tmp_path / "a.csv", "n,m\n" + "1,2\n" * 60))
    monkeypatch.setattr(tables, "MOST_BYTES", 40)
    with pytest.raises(NoTable, match="I read tables of up to"):
        read(_csv(tmp_path / "b.csv", "n,m\n" + "1,2\n" * 20))


def test_a_long_workbook_of_few_columns_is_not_taken_for_a_wide_one(tmp_path, monkeypatch):
    """openpyxl fills a row up to the columns asked for: 200 rows of 3 cells are 600 cells, not 24,000."""
    monkeypatch.setattr(tables, "MOST_CELLS", 1000)
    path = _workbook(tmp_path / "long.xlsx", {"S": [["a", "b", "c"], *[[number, 2, 3] for number in range(200)]]})
    assert len(read(path).tables[0].rows) == 200


def test_formulas_that_were_never_worked_out_are_named(tmp_path):
    path = _workbook(tmp_path / "f.xlsx", {"S": [["item", "price", "with tax"], ["a", 10, "=B2*1.2"], ["b", 20, "=B3*1.2"]]})
    assert read(path).notes == ["“with tax” holds formulas whose results are not saved in the file, so I see nothing there. Open it in your spreadsheet program, save it, and ask again."]
    bare = _workbook(tmp_path / "e.xlsx", {"S": [["item", "price", "remark"], ["a", 10, None], ["b", 20, None]]})
    assert read(bare).notes == []                                       # an empty column is just empty


@pytest.mark.parametrize(("text", "keys", "first"), [
    ("name;price\nTea;1,50\nCoffee;2,30\n", ["name", "price"], ("Tea", 1.5)), ("1,5;2,5\n3,5;4,5\n5,5;6,5\n", ["column_1", "column_2"], (1.5, 2.5)),
    ('"city; region",people\nLeeds,800000\nYork,200000\n', ["city_region", "people"], ("Leeds", 800000.0)), ("item\tnote\nTea\thot, sweet\nIce\tcold, clear, wet\n", ["item", "note"], ("Tea", "hot, sweet")),
    ("a|b|c\n1|2|3\n4|5|6\n", ["a", "b", "c"], (1.0, 2.0, 3.0)), ('name,remark\nTea,"two\nlines; here"\nIce,"one, two"\n', ["name", "remark"], ("Tea", "two lines; here")),
    ("item,shop,2025\nTea,Leeds,5\nIce,York,7\n", ["item", "shop", "c_2025"], ("Tea", "Leeds", 5.0)), ("Tea,Leeds,2024\nIce,York,2025\n", ["column_1", "column_2", "column_3"], ("Tea", "Leeds", 2024.0)),
    ("Sales report; first half\n\nregion,amount\nNorth,5\nSouth,7\n", ["region", "amount"], ("North", 5.0)), ("word\nTea\nIce\n", ["word"], ("Tea",)),
])
def test_the_sign_between_the_cells(tmp_path, text, keys, first):
    path = tmp_path / "t.csv"
    path.write_text(text, encoding="utf-8", newline="")
    table = read(path).tables[0]
    assert [column.key for column in table.columns] == keys and tuple(table.rows[0]) == first


def test_names_made_from_headings_hold_nothing_but_letters_digits_and_the_underscore(tmp_path):
    """They stand in the SQL text (app/code_review.py says why that is safe)."""
    path = tmp_path / "odd.csv"
    path.write_text('"a""; DROP TABLE x; --",Umsatz (€),select,2025,价格\n1,2,3,4,5\n2,3,4,5,6\n', encoding="utf-8")
    table = read(path).tables[0]
    assert [column.key for column in table.columns] == ["a_drop_table_x", "umsatz", "select_", "c_2025", "c"]
    assert table.columns[0].name == 'a"; DROP TABLE x; --'
    query = Query(read(path))
    try:
        assert query.run("SELECT a_drop_table_x, c FROM odd").rows == [(1.0, 5.0), (2.0, 6.0)]
    finally:
        query.close()


def test_a_changed_file_is_read_again(tmp_path):
    path = _csv(tmp_path / "a.csv", "n,m\n1,2\n")
    first = read(path)
    assert read(path) is first
    _csv(path, "n,m\n1,2\n5,6\n")
    assert len(read(path).tables[0].rows) == 2


def test_the_chance_is_a_share():
    rng = random.Random(1)
    for _again in range(40):
        groups = [[rng.gauss(0, 1) for _one in range(rng.randint(2, 9))] for _group in range(rng.randint(2, 5))]
        chance = difference_chance(groups)
        assert chance is not None and 0 <= chance <= 1 and math.isfinite(chance)
