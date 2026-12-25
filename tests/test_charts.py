"""Charts drawn as pictures for the chat (app/charts.py): how they are asked for, what is read out of a file or a reply, and what is refused."""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from app import charts
from app.charts import Charts, NotDrawn, bar_chart, chart_request, chart_that, exact, figures_in, in_time, line_chart, moved, read_table, report_lines, share_chart, short, ticks
from app.intent.router import IntentRouter
from app.safety.permissions import PermissionManager
from app.session import SessionState


@pytest.fixture(autouse=True)
def _own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(charts, "ROOT", tmp_path / "charts")
    # A window opened by an earlier test may have left another appearance: every test here starts from the usual one.
    monkeypatch.setattr(charts, "_look", {"surface": "#1A221F", "text": "#F7F8F2", "muted": "#ADB6A5", "line": "#DDBB68"})


# ---------------------------------------------------------------------- the drawing
def test_the_axis_has_round_figures():
    assert ticks(0, 100) == [0.0, 25.0, 50.0, 75.0, 100.0] and ticks(89.6, 96.7)[0] <= 89.6 and ticks(89.6, 96.7)[-1] >= 96.7 and 3 <= len(ticks(89.6, 96.7)) <= 6
    assert [short(value) for value in (1284, 12900, 4_200_000, 3.4e12, .25)] == ["1,284", "12.9K", "4.2M", "3.4T", "0.25"]
    assert [exact(value, unit) for value, unit in ((45.5, "$"), (4.2, "%"), (12, "km"), (2_100_000, "€"), (-30, "£"))] == ["$45.50", "4.2%", "12 km", "€2.1M", "-£30"]
    with pytest.raises(ValueError, match="finite"):
        ticks(0, float("inf"))


def test_a_step_of_two_and_a_half_keeps_its_half():
    steps = ticks(0, 9)
    step = steps[1] - steps[0]
    assert [short(value, step) for value in (0, 2.5, 5, 7.5, 10)] == ["0", "2.5", "5", "7.5", "10"] or step != 2.5
    assert [short(value, 2.5) for value in (2.5, 7.5)] == ["2.5", "7.5"] and short(2_500_000, 2_500_000) == "2.5M"


def test_the_figure_beside_a_bar():
    assert [exact(value, unit) for value, unit in ((45.5, "$"), (45, "$"), (839847.4, "t"), (12345.67, "$"), (2.134e6, "$"), (57.93e6, "km"), (4.96e12, "$"), (4.25, "%"), (0.055, "°C"))] == \
        ["$45.50", "$45", "839,847 t", "$12,345.67", "$2.13M", "57.9M km", "$4.96T", "4.25%", "0.06 °C"]


def test_how_far_a_line_went():
    """In per cent, but in the unit itself for shares and degrees, and as a multiple when it grew more than tenfold."""
    assert [moved(values, unit) for values, unit in (([80, 100], "$"), ([100, 80], ""), ([20, 35.5], "%"), ([0.13, 1.41], "°C"), ([-23.4, 61.7], "mm"), ([1000, 45_000], "$"), ([5, 5], "")) ] == \
        ["▲ 25.0%", "▼ 20.0%", "▲ 15.5 points", "▲ 1.28 °C", "▲ 85.1 mm", "▲ 45-fold", "0.0%"]


@pytest.mark.parametrize(("labels", "time"), [(["2024/25", "2025/26"], True), (["1990s", "2000s"], True), (["1850", "1900"], True), (["Jan 2026", "Feb 2026"], True), (["Q1 2026", "Q2 2026"], True), (["8,849", "8,611"], False), (["Rent", "Food"], False)])
def test_which_labels_are_steps_in_time(labels, time):
    assert in_time(labels) is time


def test_shares_in_per_cent_that_do_not_make_a_whole(monkeypatch):
    """A pie of percentages keeps them as they are; what is missing to a hundred is a part of its own, not spread over the others."""
    drawn = []
    monkeypatch.setattr(charts._Sheet, "text", lambda self, x, y, words, size=11.5, **more: drawn.append(words))
    share_chart("Sources", [("Coal", 33), ("Gas", 22), ("Water", 14)], unit="%")
    assert {"33%", "22%", "14%"} <= set(drawn)


def test_years_before_1970_and_the_smallest_first():
    path = line_chart("Population", [("India", [(date(year, 1, 1), 450e6 + (year - 1960) * 15e6) for year in range(1960, 2026)])])
    assert path.is_file() and bar_chart("Smallest", [("Nauru", 21), ("Tuvalu", 26), ("San Marino", 61.2)], unit="km²", smallest_first=True).is_file()


def test_a_histogram_counts():
    assert chart_request("make a histogram of 3, 4, 4, 5, 5, 5, 6") == {"kind": "histogram", "values": [3.0, 4.0, 4.0, 5.0, 5.0, 5.0, 6.0]}
    assert charts.counts([3, 4.0, 4.0, 5.0, 5.0, 5.0, 7.0][1:]) == (["4", "5", "6", "7"], [2.0, 3.0, 0.0, 1.0])               # a value nobody has is a gap, not left out
    labels, figures = charts.counts([1.2, 1.4, 1.5, 2.2, 2.4, 3.1])
    assert labels[0] == "1.0–1.5" and sum(figures) == 6
    value = Charts().draw("histogram", values=[21, 34, 28, 45, 52, 19, 33, 41, 38, 29, 31, 60, 27, 35, 44, 23, 39, 30, 36, 48])
    said = report_lines(value)
    assert said.startswith("Here is the histogram of your 20 figures. Most of them, 8, are from 30 to 40.\n") and Path(said.splitlines()[-1]).is_file()


def test_a_line_is_a_picture_in_the_windows_colours():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    points = [(start + timedelta(days=number), 100 + number % 9 - (40 if number == 60 else 0)) for number in range(120)]
    path = line_chart("Gold, the last 4 months", [("Gold", points)], subtitle="US dollars", unit="$", source="Somewhere")
    with Image.open(path) as picture:
        assert picture.size == (1520, 760) and picture.convert("RGB").getpixel((2, 2)) == (0x1A, 0x22, 0x1F)
    charts.use(SimpleNamespace(PANEL="#FFFFFF", WHITE="#152033", MUTED="#4C5D73", GOLD="#946400"))
    with Image.open(line_chart("On white", [("Gold", points)])) as picture:
        assert picture.convert("RGB").getpixel((2, 2)) == (255, 255, 255)
    assert charts._colours() is charts._LIGHT


def test_only_so_many_lines_and_only_real_figures():
    with pytest.raises(ValueError, match="More than 4 lines"):
        line_chart("Many", [(str(number), [("a", 1), ("b", 2)]) for number in range(5)])
    with pytest.raises(ValueError, match="at least two figures"):
        line_chart("One", [("One", [("a", 1)])])
    with pytest.raises(ValueError, match="above zero"):
        share_chart("Loss", [("a", 5), ("b", -2)])
    assert line_chart("Four", [(name, [("Jan", 1), ("Feb", number)]) for number, name in enumerate(("North", "South", "East", "West"))]).is_file()


def test_bars_and_parts(monkeypatch):
    drawn = []
    monkeypatch.setattr(charts._Sheet, "text", lambda self, x, y, words, size=11.5, **more: drawn.append((words, y)))
    bar_chart("Costs", [("Fun", 150), ("Rent", 800), ("Food", 300)], unit="£")
    heights = {words: y for words, y in drawn}
    assert heights["Rent"] < heights["Food"] < heights["Fun"] and "£800" in heights                 # the longest bar first
    drawn.clear()
    bar_chart("Many", [(f"Row {number}", number) for number in range(1, 30)])
    assert any("the 16 largest of 29" in words for words, _y in drawn) and "Row 1" not in {words for words, _y in drawn}
    drawn.clear()
    share_chart("Parts", [(f"Part {number}", 10) for number in range(12)])
    assert "Other (5)" in {words for words, _y in drawn} and sum(words.endswith("%") for words, _y in drawn) == 8


def test_only_the_newest_pictures_are_kept(monkeypatch):
    monkeypatch.setattr(charts, "KEEP", 3)
    paths = [bar_chart(f"Chart {number}", [("a", 1), ("b", number + 1)]) for number in range(5)]
    assert len(list(charts.ROOT.glob("*.png"))) == 3 and paths[-1].is_file() and not paths[0].exists()


# ---------------------------------------------------------------------- how it is asked for
@pytest.mark.parametrize(("text", "wanted"), [
    ("Make a pie chart: rent 800, food 300, fun 150", {"kind": "pie", "labels": ["Rent", "Food", "Fun"], "values": [800.0, 300.0, 150.0]}), ("make a bar chart of rent 800, food 300 and fun 150", {"kind": "bar", "labels": ["Rent", "Food", "Fun"], "values": [800.0, 300.0, 150.0]}),
    ("Plot 3, 5, 8, 13, 21", {"kind": "line", "values": [3.0, 5.0, 8.0, 13.0, 21.0]}), ("line chart of Jan 120, Feb 135, Mar 128, Apr 150, May 171", {"kind": "line", "labels": ["Jan", "Feb", "Mar", "Apr", "May"], "values": [120.0, 135.0, 128.0, 150.0, 171.0]}),
    ("draw a pie chart of my monthly costs: rent £800, food £300, phone £45.50", {"kind": "pie", "labels": ["Rent", "Food", "Phone"], "values": [800.0, 300.0, 45.5], "title": "My monthly costs", "unit": "£"}),
    ("chart 10 apples, 20 pears and 5 plums", {"kind": "bar", "labels": ["Apples", "Pears", "Plums"], "values": [10.0, 20.0, 5.0]}), ("make a graph of 2021: 10, 2022: 14, 2023: 19", {"kind": "bar", "labels": ["2021", "2022", "2023"], "values": [10.0, 14.0, 19.0]}),
    ("make a bar chart: Everest 8,849 m, K2 8,611 m", {"kind": "bar", "labels": ["Everest", "K2"], "values": [8849.0, 8611.0], "unit": "m"}), ("chart revenue $12m, costs $9m", {"kind": "bar", "labels": ["Revenue", "Costs"], "values": [12e6, 9e6], "unit": "$"}),
    ("chart sales.csv", {"path": "sales.csv"}), ("make a bar chart from \"C:/my data/sales.xlsx\"", {"path": "C:/my data/sales.xlsx", "kind": "bar"}), ("chart revenue by city from sales.csv", {"path": "sales.csv", "column": "revenue", "by": "city"}),
])
def test_how_people_ask(text, wanted):
    assert chart_request(text) == wanted
    assert IntentRouter(None).route(text, SessionState()).entities["plain_steps"] == [("draw_chart", wanted)]


def test_the_title_of_a_chart_of_the_answer_above():
    """"Only for the North" was the title of a chart of the revenue by month in the North."""
    table = "| Month | Total revenue |\n|---|---:|\n| January 2026 | $5,114.82 |\n| February 2026 | $8,571.02 |\n| March 2026 | $8,796.49 |\n\nWorked out from 455 rows of sales.csv."
    for asked, title in (("only for the North", "Total revenue by month, only for the North"), ("and by month?", "Total revenue by month"), ("what were our sales in each month of this year?", "What were our sales in each month of this year")):
        messages = [{"role": "user", "content": asked}, {"role": "assistant", "content": table}]
        assert charts.chart_that("as a chart", SessionState(), messages)["arguments"]["title"] == title


@pytest.mark.parametrize("text", ["draw a chart", "draw a horse", "plot a story about a dragon", "plot twist ideas for my novel", "make me a flow chart of the login process", "draw a diagram of how the heart works", "what's the pie chart for?", "show me the bitcoin chart",
                                  "create a bar chart of population by country", "is this chart right?", "show me a real chart"])
def test_other_sentences_with_the_same_words(text):
    assert chart_request(text) is None


TABLE = "Here are your costs:\n\n| Category | Amount | Share |\n|---|---:|---:|\n| **Food** | £300.00 | 24% |\n| Rent | £800.00 | 64% |\n| Fun | £150.00 | 12% |\n\nTotal: £1,250.00"


@pytest.mark.parametrize(("reply", "wanted"), [
    (TABLE, {"labels": ["Food", "Rent", "Fun"], "values": [300.0, 800.0, 150.0], "unit": "£"}), ("- **Everest**: 8,849 m\n- K2 — 8,611 m\nSource: the survey", {"labels": ["Everest", "K2"], "values": [8849.0, 8611.0], "unit": "m"}),
    ("1. Tokyo: 37 million people\n2. Delhi: 33 million people", {"labels": ["Tokyo", "Delhi"], "values": [37e6, 33e6]}), ("| Year | Sales |\n|---|---|\n| 2023 | 14 |\n| 2024 | 19 |", {"labels": ["2023", "2024"], "values": [14.0, 19.0]}),
    ("- Food: 300 (24%)\n- Rent: 800 (64%)\n- Total: 1100", {"labels": ["Food", "Rent"], "values": [300.0, 800.0]}), ("The meeting is at 10:30. It takes 45 minutes.", None), ("- Start: 10:30\n- End: 11:45", None), ("- Speed: 5 km/h\n- Range: 300 km", None),
    ("1. Boil 200 g of pasta.\n2. Add 3 eggs.", None),
])
def test_the_figures_of_a_reply(reply, wanted):
    assert figures_in(reply) == wanted


def _asked(reply: str) -> list[dict[str, str]]:
    return [{"role": "user", "content": "Show me what I spent this month?"}, {"role": "assistant", "content": reply}]


@pytest.mark.parametrize(("text", "kind"), [("chart that", "bar"), ("show that as a chart", "bar"), ("Show me that as a pie chart", "pie"), ("make a bar chart of that", "bar"), ("make it a pie chart", "pie"), ("can you plot those numbers?", "bar"), ("put that in a graph", "bar"),
                                            ("as a pie chart please", "pie"), ("as a pie chart", "pie"), ("and as a chart?", "bar"), ("now a line chart instead", "line"), ("turn this into a chart", "bar"), ("draw a graph of the figures", "bar")])
def test_chart_that(text, kind):
    found = chart_that(text, SessionState(), _asked(TABLE))
    assert found == {"arguments": {"labels": ["Food", "Rent", "Fun"], "values": [300.0, 800.0, 150.0], "unit": "£", "kind": kind, "title": "What I spent this month"}}


def test_the_chart_above_in_another_form_and_no_figures():
    session = SessionState(last_chart={"kind": "bar", "title": "Costs", "labels": ["A", "B"], "values": [1.0, 2.0], "unit": ""})
    assert chart_that("make it a pie chart", session, _asked("Here it is."))["arguments"] == {"kind": "pie", "title": "Costs", "labels": ["A", "B"], "values": [1.0, 2.0], "unit": ""}
    assert chart_that("chart that", SessionState(), _asked("It is Tuesday."))["say"].startswith("I find no figures in my last answer") and chart_that("chart that", SessionState(), []) is None
    assert all(chart_that(text, SessionState(), _asked(TABLE)) is None for text in ("draw that", "make a chart", "make it red", "show that as a table", "what does that chart show?"))


HEIGHTS = {"kind": "bar", "title": "Tallest buildings in the world", "labels": [f"Tower {letter}" for letter in "ABCDEFGHIJKL"], "values": [float(number) for number in range(120, 0, -10)], "unit": "m", "source": "[The list](https://towers.example/)"}
SALES = {"kind": "line", "title": "Sales", "labels": [str(year) for year in range(2015, 2027)], "values": [5.0, 9.0, 4.0, 8.0, 7.0, 6.0, 3.0, 2.0, 10.0, 1.0, 12.0, 11.0], "unit": ""}


@pytest.mark.parametrize(("text", "last", "kind", "labels"), [
    ("make it a line chart of the ten tallest", HEIGHTS, "line", [f"Tower {letter}" for letter in "ABCDEFGHIJ"]), ("only the top 5", HEIGHTS, "bar", ["Tower A", "Tower B", "Tower C", "Tower D", "Tower E"]),
    ("just the 3 shortest", HEIGHTS, "bar", ["Tower L", "Tower K", "Tower J"]), ("as a pie chart of the first four", HEIGHTS, "pie", ["Tower A", "Tower B", "Tower C", "Tower D"]), ("only the bottom two please", HEIGHTS, "bar", ["Tower L", "Tower K"]),
    ("only the last 5 years", SALES, "line", ["2022", "2023", "2024", "2025", "2026"]), ("just the first 3", SALES, "line", ["2015", "2016", "2017"]), ("only the three best years", SALES, "bar", ["2023", "2025", "2026"]),
])
def test_fewer_rows_of_the_chart_above(text, last, kind, labels):
    found = chart_that(text, SessionState(last_chart=dict(last)), _asked("Here is the chart."))["arguments"]
    assert (found["kind"], found["labels"]) == (kind, labels) and found["values"] == [dict(zip(last["labels"], last["values"], strict=True))[label] for label in labels]
    assert found.get("source", "") == last.get("source", "")


def test_what_is_not_about_the_chart_above():
    picture = _asked("Here is the chart.\nC:\\HAYAT\\artifacts\\charts\\tallest-20261222.png")
    session = SessionState(last_chart=dict(HEIGHTS))
    assert chart_that("show me the top 5", session, picture)["arguments"]["labels"] == HEIGHTS["labels"][:5]            # right under the picture
    assert chart_that("show me the top 5", session, _asked("It is Tuesday.")) is None                                     # later in the talk it may mean anything
    assert all(chart_that(text, session, picture) is None for text in ("show me the 10 newest emails", "the last 5 invoices", "what are the 3 best films?", "open the top 3 results"))


def test_where_the_figures_are_from():
    drawn = Charts().draw(labels=["A", "B"], values=[1, 2], title="Two", source="[The list](https://towers.example/)")
    assert drawn["cited"] == "[The list](https://towers.example/)" and report_lines(drawn).endswith("\nThe figures are from [The list](https://towers.example/).")
    with pytest.raises(NotDrawn, match="Give me the figures"):
        Charts().draw(kind="bar")


# ---------------------------------------------------------------------- a file
def _charts(folder: Path, find=None) -> Charts:
    return Charts(PermissionManager({"default": "ALLOW", "permissions": {}}, folder), find)


def test_two_columns_of_a_file(tmp_path):
    (tmp_path / "sales.csv").write_text("Id;Month;Region;Revenue\n1;Jan;North;1.200,50\n2;Jan;South;300\n3;Feb;North;1.500\n", encoding="utf-8")
    heading, rows = read_table(tmp_path / "sales.csv")
    assert heading == ["Id", "Month", "Region", "Revenue"] and len(rows) == 3
    drawn = _charts(tmp_path).draw(path=str(tmp_path / "sales.csv"), column="revenue", by="month")
    assert drawn["title"] == "Revenue by Month" and drawn["rows"][0] == {"label": "Jan", "value": 1500.5} and Path(drawn["picture"]).is_file()          # January's two rows together
    text = report_lines(drawn)
    assert text.startswith("Here is the chart “Revenue by Month”.\nThe highest is ") and text.splitlines()[-1] == drawn["picture"]
    with pytest.raises(ValueError, match="no single column “profit”.*Id, Month, Region, Revenue"):
        _charts(tmp_path).draw(path=str(tmp_path / "sales.csv"), column="profit")


def test_an_excel_file(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    book = openpyxl.Workbook()
    for row in (["Day", "Visitors"], [date(2026, 12, 1), 30], [date(2026, 12, 2), 45]):
        book.active.append(row)
    book.save(tmp_path / "visits.xlsx")
    drawn = _charts(tmp_path).draw(path=str(tmp_path / "visits.xlsx"))
    assert drawn["rows"] == [{"label": "2026-12-01", "value": 30.0}, {"label": "2026-12-02", "value": 45.0}]


def test_a_file_said_by_its_name_alone(tmp_path):
    folder = tmp_path / "Documents"
    folder.mkdir()
    (folder / "sales.csv").write_text("Month,Revenue\nJan,5\nFeb,7\n", encoding="utf-8")
    entry = lambda place: {"name": place.name, "path": str(place)}
    found = lambda **asked: {"files": [entry(folder / "sales.csv"), {"name": "old sales.csv", "path": str(folder / "old sales.csv")}] if asked == {"words": "sales", "kind": ".csv"} else []}
    assert _charts(tmp_path, found).draw(path="sales.csv")["rows"][1] == {"label": "Feb", "value": 7.0}
    twice = lambda **_asked: {"files": [entry(folder / "sales.csv"), entry(tmp_path / "other" / "sales.csv")]}
    with pytest.raises(ValueError, match="2 files are called sales.csv"):
        _charts(tmp_path, twice).draw(path="sales.csv")
    with pytest.raises(FileNotFoundError, match="There is no file sales.csv"):
        _charts(tmp_path, lambda **_asked: {"files": []}).draw(path="sales.csv")
    with pytest.raises(ValueError, match="CSV, TSV or Excel"):
        (tmp_path / "notes.txt").write_text("5", encoding="utf-8")
        _charts(tmp_path).draw(path=str(tmp_path / "notes.txt"))


def test_what_is_missing_is_said():
    with pytest.raises(ValueError, match="Give me the figures to draw"):
        Charts().draw(kind="bar")
    with pytest.raises(ValueError, match="There are 2 labels for 3 figures"):
        Charts().draw(labels=["a", "b"], values=[1, 2, 3])
    two = Charts().draw(labels=["Jan", "Feb"], series=[{"name": "North", "values": [1, 2]}, {"name": "South", "values": [3, 1]}])
    assert report_lines(two).splitlines()[1] == "At the end: North 2, South 1."


def test_in_the_chat():
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        say = lambda text: runtime.assistant.handle(text).response.display_text
        first = say("Make a pie chart: rent 800, food 300, fun 150")
        assert first.startswith("Here is the chart “Your figures as shares”.\nRent is the largest part: 800, 64% of 1,250.") and Path(first.splitlines()[-1]).is_file()
        second = say("make it a bar chart")
        assert "The highest is 800 (Rent), the lowest 150 (Fun)" in second and second.splitlines()[-1] != first.splitlines()[-1]
        assert "I can't" not in say("Plot 3, 5, 8, 13, 21")
    finally:
        runtime.close()
