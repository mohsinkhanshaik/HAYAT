"""Rows from a web page (app/research/page_data.py): what stands on it, as columns, and nothing the page could make a spreadsheet do."""
from __future__ import annotations

import csv
import io
from dataclasses import asdict
from types import SimpleNamespace

import httpx
import pytest

from app.research import page_data as rows
from app.research.page_data import PageData, as_csv, as_xlsx, choose, direct_plan, leading, number, numbers, page_data_request, read_sets, report, summary, written

SITE = "https://shop.example/list"


def _page(body: str, title: str = "The shop") -> str:
    return f"<html><head><title>{title}</title></head><body>{body}</body></html>"


class Pages:
    """A fetcher that answers from a dictionary and counts what it was asked."""

    def __init__(self, pages: dict[str, str], kind: str = "text/html; charset=utf-8"):
        self.pages, self.kind, self.asked = pages, kind, []

    def fetch(self, url, max_bytes=None, allowed_types=None):
        self.asked.append(url)
        if url not in self.pages:
            asked = httpx.Request("GET", url)
            raise httpx.HTTPStatusError("HTTP 404", request=asked, response=httpx.Response(404, request=asked))
        found = self.pages[url]
        if isinstance(found, Exception):
            raise found
        return SimpleNamespace(headers={"content-type": self.kind}, content=found.encode(), final_url=url)


def _cards(*names, first=10, more=""):
    """A product grid as shops build it: the full name in a title attribute, the rating in a class, one next link."""
    cards = "".join(f"<li><article class='product_pod'><div class='image'><a href='item{i}.html'><img src='p{i}.jpg' alt='{name}'></a></div>"
                    f"<p class='star-rating Three'></p><h3><a href='item{i}.html' title='{name}'>{name[:9]}...</a></h3>"
                    f"<div class='product_price'><p class='price_color'>£{first + i}.50</p><p class='instock availability'><i></i> In stock </p>"
                    f"<form><button>Add to basket</button></form></div></article></li>" for i, name in enumerate(names))
    return _page(f"<header><nav><ul><li><a href='/'>Home</a></li><li><a href='/a'>A</a></li><li><a href='/b'>B</a></li></ul></nav></header>"
                 f"<h1>All products</h1><ol class='row'>{cards}</ol>{more}")


# ---------------------------------------------------------------------- figures
@pytest.mark.parametrize("text, expected", [
    ("£51.77", (51.77, "£")), ("$1,234.50", (1234.5, "$")), ("1.234,50 €", (1234.5, "€")), ("8,1 %", (8.1, "%")), ("4.5", (4.5, "")), ("1 234,50 €", (1234.5, "€")), ("5-star", (5.0, "star")), ("−3.5%", (-3.5, "%")),
    ("1,417,492,000", (1417492000.0, "")), ("2.5 million", (2500000.0, "")), ("$3bn", (3e9, "$")), ("421 points", (421.0, "points")), ("₹ 1,20,000", (120000.0, "₹")),
])
def test_a_cell_with_one_figure_is_read(text, expected):
    assert number(text) == expected


@pytest.mark.parametrize("text", ["", "In stock", "2026-12-22", "12:30", "22.12.2026", "3.15.2", "10-20", "Dec. 8, 2026", "iPhone 15 Pro Max 256", "a long line of words with 7 in the middle of it all"])
def test_a_cell_that_is_not_a_figure_is_left_as_text(text):
    assert number(text) is None


def test_a_column_is_figures_only_when_nearly_all_of_it_is():
    assert numbers(["£1.00", "£2.00", "", "sold out", "£4.00"]) == ([1.0, 2.0, None, None, 4.0], "£")
    assert numbers(["1", "two", "three", "4"]) is None and numbers(["£1", "$2", "€3", "£4"]) is None
    assert (written(33.339, "£"), written(-8.1, "%"), written(1234567, ""), written(421, "points")) == ("£33.34", "−8.1%", "1,234,567", "421 points")
    assert (written(4.53e12, "$"), written(980e9, "$"), written(-2.5e9, "€"), written(1.5e9, "AED"), written(1417492000, "")) == ("$4.53 trillion", "$980 billion", "−€2.5 billion", "1.5 billion AED", "1,417,492,000")


def test_a_letter_after_a_figure_is_a_size_or_a_measure():
    """"828 m" beside "$828 m", and a column that writes one row "$4.53 T" and the next "$980 B" (2026-12-22)."""
    assert (number("828 m"), number("$828 m"), number("12 t"), number("62.4M"), number("828 m", sized=True)) == ((828.0, "m"), (828e6, "$"), (12.0, "t"), (62.4e6, ""), (828e6, ""))
    assert numbers(["$4.53 T", "$3.9 T", "$980 B", "$45 B"]) == ([4.53e12, 3.9e12, 980e9, 45e9], "$")
    assert numbers(["12.4 M", "980 K", "1.1 M"]) == ([12.4e6, 980e3, 1.1e6], "")
    assert numbers(["828 m", "679 m", "632 m"]) == ([828.0, 679.0, 632.0], "m")


@pytest.mark.parametrize(("text", "expected"), [("828 m / 2,717 ft", (828.0, "m")), ("6,650 km (4,132 mi)", (6650.0, "km")), ("93 | 305", (93.0, "")), ("$1.2 bn (2025)", (1.2e9, "$")), ("828 m", None), ("Burj Khalifa (Dubai)", None)])
def test_one_figure_written_two_ways(text, expected):
    assert leading(text) == expected


def test_a_column_of_figures_written_two_ways_is_read_only_when_asked_for():
    column = ["828 m / 2,717 ft", "678.9 m / 2,227 ft", "632 m / 2,073 ft", ""]
    assert numbers(column) is None and numbers(column, loosely=True) == ([828.0, 678.9, 632.0, None], "m")


# ---------------------------------------------------------------------- tables
MERGED = """<h2>Tallest buildings</h2><table class="wikitable sortable"><caption>Buildings of 350 m and more</caption>
<tr><th rowspan="2">Rank</th><th rowspan="2">Name</th><th colspan="2">Height</th><th rowspan="2">Country</th></tr><tr><th>m</th><th>ft</th></tr>
<tr><td>1</td><td><span class="sortkey">khalifa</span>Burj Khalifa<sup class="reference">[1]</sup></td><td>828</td><td>2,717</td><td rowspan="2">Emirates</td></tr>
<tr><td>2</td><td>Marina 106</td><td>445</td><td>1,460</td></tr>
<tr><td>3</td><td>Taipei 101</td><td>508</td><td>1,667</td><td>Taiwan</td></tr></table>"""


def test_merged_cells_footnotes_and_two_rows_of_headings():
    _title, sets, _next = read_sets(_page(MERGED), SITE)
    table = choose(sets)[0]
    assert table.name == "Buildings of 350 m and more" and table.kind == "table"
    assert table.columns == ["Rank", "Name", "Height (m)", "Height (ft)", "Country"]
    assert table.rows == [["1", "Burj Khalifa", "828", "2,717", "Emirates"], ["2", "Marina 106", "445", "1,460", "Emirates"], ["3", "Taipei 101", "508", "1,667", "Taiwan"]]
    height = next(item for item in summary(table.columns, table.rows) if item["column"] == "Height (m)")
    assert (height["lowest"], height["lowest_of"], height["highest"], height["highest_of"], height["middle"]) == (445.0, "Marina 106", 828.0, "Burj Khalifa", 508.0)
    assert not any(item["column"] == "Rank" for item in summary(table.columns, table.rows))


def test_one_table_in_parts_is_read_as_one():
    part = "<h3>{0}</h3><table><tr><th>Date</th><th>Holiday</th></tr><tr><td>1 January</td><td>New Year</td></tr><tr><td>{0} May</td><td>May day</td></tr></table>"
    _title, sets, _next = read_sets(_page("<h2>Holidays</h2>" + "".join(part.format(year) for year in (2026, 2027, 2028)), "Bank holidays"), SITE)
    whole = choose(sets)[0]
    assert whole.name == "Bank holidays, all 3 parts" and whole.columns == ["Part", "Date", "Holiday"] and len(whole.rows) == 6
    assert whole.rows[2] == ["Holidays, 2027", "1 January", "New Year"]
    assert choose(sets, "the second table", 2)[0].rows[1] == ["2027 May", "May day"]


def test_a_layout_table_and_a_menu_are_not_rows():
    body = "<nav><ul>" + "".join(f"<li><a href='/m{i}'>Menu entry {i}</a></li>" for i in range(12)) + "</ul></nav><table role='presentation'><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>"
    _title, sets, _next = read_sets(_page(body + "<p>Only words here.</p>"), SITE)
    assert not [found for found in sets if found.kind not in ("links", "images")]


# ---------------------------------------------------------------------- cards, embedded data
def test_a_product_grid_gives_names_prices_ratings_and_stock():
    _title, sets, following = read_sets(_cards("A Light in the Attic", "Tipping the Velvet", "Soumission", "Sharp Objects",
                                               more="<ul class='pager'><li class='next'><a href='page-2.html'>next</a></li></ul>"), SITE)
    grid = choose(sets, "product names and prices")[0]
    assert grid.columns == ["Name", "Rating", "Price", "Availability", "Link", "Image"]
    assert grid.rows[1] == ["Tipping the Velvet", "3", "£11.50", "In stock", "https://shop.example/item1.html", "https://shop.example/p1.jpg"]
    assert following == "https://shop.example/page-2.html" and {grid.columns[index] for index in grid.extra} == {"Link", "Image"}


def test_entries_of_two_table_rows_each_are_put_together():
    lines = "".join(f"<tr class='athing' id='{i}'><td class='rank'>{i}.</td><td class='title'><span class='titleline'><a href='https://site{i}.example/x'>Story number {i}</a></span></td></tr>"
                    f"<tr><td></td><td class='subtext'><span class='score'>{40 + i} points</span> by <a class='hnuser' href='user?id=u{i}'>user{i}</a> | <a href='item?id={i}'>{i + 3} comments</a></td></tr>"
                    f"<tr class='spacer'></tr>" for i in range(1, 6))
    _title, sets, _next = read_sets(_page(f"<table class='itemlist'>{lines}</table>", "News"), "https://news.example/")
    stories = choose(sets)[0]
    row = dict(zip(stories.columns, stories.rows[2]))
    assert len(stories.rows) == 5 and row["Title"] == "Story number 3" and row["Score"] == "43 points" and row["Link"] == "https://site3.example/x"
    assert "user3" in row.values() and "6 comments" in row.values()


def test_schema_org_and_the_page_s_own_lists_are_read():
    offers = ",".join(f'{{"@type":"Product","name":"Lamp {i}","sku":"L{i}","offers":{{"@type":"Offer","price":"{i}9.00","priceCurrency":"EUR"}}}}' for i in range(1, 5))
    _title, sets, _next = read_sets(_page(f'<script type="application/ld+json">{{"@context":"https://schema.org","@graph":[{offers}]}}</script><p>Lamps</p>'), SITE)
    lamps = choose(sets, "product prices")[0]
    assert lamps.kind == "data" and len(lamps.rows) == 4 and {"Name", "Price"} <= set(lamps.columns)
    assert dict(zip(lamps.columns, lamps.rows[2]))["Name"] == "Lamp 3"
    own = '{"props":{"pageProps":{"rates":[' + ",".join(f'{{"currency":"C{i}","rate":{i}.25}}' for i in range(1, 7)) + "]}}}"
    _title, sets, _next = read_sets(_page(f'<div id="__next"></div><script id="__NEXT_DATA__" type="application/json">{own}</script>'), SITE)
    rates = choose(sets, "rates")[0]
    assert rates.kind == "lists" and [row[:2] for row in rates.rows][:2] == [["C1", "1.25"], ["C2", "2.25"]]


def test_a_broken_script_on_the_page_changes_nothing():
    body = '<script type="application/ld+json">{"@type": "Product", </script><script type="application/json">[1, 2</script>' + MERGED
    _title, sets, _next = read_sets(_page(body), SITE)
    assert len(choose(sets)[0].rows) == 3


# ---------------------------------------------------------------------- following pages
def _three_pages():
    following = "<a rel='next' href='{}'>Next</a>"
    return Pages({"https://shop.example/1": _cards("Alpha one", "Beta two", "Gamma three", first=10, more=following.format("/2")),
                  "https://shop.example/2": _cards("Delta four", "Epsilon five", "Zeta six", first=20, more=following.format("/3")),
                  "https://shop.example/3": _cards("Eta seven", "Theta eight", "Iota nine", first=30, more=following.format("/1"))})


def test_all_pages_are_followed_once_each():
    pages = _three_pages()
    found = PageData(pages).read("https://shop.example/1", "names and prices", pages=20)
    assert found["row_count"] == 9 and found["pages_read"] == 3 and not found["more_pages"]
    assert pages.asked == ["https://shop.example/1", "https://shop.example/2", "https://shop.example/3"]
    price = next(item for item in found["summary"] if item["column"] == "Price")
    assert (price["lowest"], price["highest"], price["highest_of"]) == (10.5, 32.5, "Iota nine")


def test_one_page_says_there_are_more_and_a_failing_page_keeps_what_was_read():
    pages = _three_pages()
    assert PageData(pages).read("https://shop.example/1")["more_pages"] is True and len(pages.asked) == 1
    pages.pages["https://shop.example/2"] = ValueError("HTTP 503")
    found = PageData(pages).read("https://shop.example/1", pages=5)
    assert found["row_count"] == 3 and found["stopped"] == "I stopped after 1 pages: HTTP 503"


def test_a_slow_site_is_not_followed_for_ever():
    clock = iter(range(0, 10_000, 100))
    found = PageData(_three_pages(), clock=lambda: next(clock)).read("https://shop.example/1", pages=20)
    assert found["pages_read"] == 2 and "more than 150 seconds" in found["stopped"]


def test_the_next_page_is_on_the_same_site():
    _title, _sets, following = read_sets(_cards("Alpha one", "Beta two", "Gamma three", more="<a rel='next' href='https://elsewhere.example/2'>Next</a>"), SITE)
    assert not following


# ---------------------------------------------------------------------- a page that builds itself
def test_a_page_without_rows_is_drawn_by_the_browser_only_then():
    drawn = []

    def rendered(address):
        drawn.append(address)
        return _page(MERGED), address

    pages = Pages({SITE: _page("<div id='app'>Loading</div>"), "https://shop.example/t": _page(MERGED)})
    reader = PageData(pages, rendered)
    assert reader.read("https://shop.example/t")["read_from"] == "the page as it was sent" and drawn == []
    found = reader.read(SITE)
    assert found["row_count"] == 3 and found["read_from"] == "the page as a browser draws it" and drawn == [SITE]


def test_no_rows_and_no_browser_is_said():
    found = PageData(Pages({SITE: _page("<p>Only words.</p>")})).read(SITE)
    assert found["row_count"] == 0 and "found no table" in "\n".join(rows.report_lines(found))


# ---------------------------------------------------------------------- files
EVIL = [["=HYPERLINK(\"http://evil.example\",\"x\")", "£1.00"], ["@SUM(A1)", "£2.00"], ["+cmd|' /C calc'!A0", "£3.00"], ["-5% off", "£4.00"], ["Zürich", "£5.00"]]


def test_a_cell_never_becomes_a_formula():
    read = list(csv.reader(io.StringIO(as_csv(["Name", "Price"], EVIL).decode("utf-8-sig"))))
    assert [line[0][0] for line in read[1:4]] == ["'", "'", "'"] and read[5] == ["Zürich", "£5.00"]
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(as_xlsx(["Name", "Price"], EVIL, "Offers: all [1/2]", "https://shop.example/list")))
    sheet = book.worksheets[0]
    assert [sheet.cell(line, 1).data_type for line in range(2, 7)] == ["s"] * 5 and sheet["A2"].value.startswith("=HYPERLINK")
    assert sheet["B2"].value == 1.0 and sheet["B2"].data_type == "n" and "£" in sheet["B2"].number_format
    assert book["Source"]["B1"].value == "https://shop.example/list" and "/" not in sheet.title


# ---------------------------------------------------------------------- what is asked for
READS = {
    "extract the table from https://en.wikipedia.org/wiki/List_of_tallest_buildings to a csv": ({}, {"kind": "csv"}),
    "scrape the product names and prices from https://books.toscrape.com": ({}, None),
    "get all the links from https://example.org": ({}, None),
    "can you grab the prices from books.toscrape.com please": ({"url": "books.toscrape.com"}, None),
    "pull the table on https://example.org/population into excel": ({}, {"kind": "xlsx"}),
    "what tables are on https://example.org/population?": ({}, None),
    "how many products are on https://books.toscrape.com": ({}, None),
    "collect the first 5 pages of quotes from quotes.toscrape.com": ({"pages": 5}, None),
    "get the stories on https://news.ycombinator.com with their points and comments": ({"url": "https://news.ycombinator.com"}, None),
    "show me the headlines on https://news.example.org": ({}, None),
    "scrape all pages of https://books.toscrape.com/page-1.html into prices.csv": ({"pages": 20}, {"kind": "csv", "path": "prices.csv"}),
    "Hayat, put the second table from https://x.example/table?from=USD in my-rates.xlsx": ({"table": 2, "url": "https://x.example/table?from=USD"}, {"kind": "xlsx", "path": "my-rates.xlsx"}),
}


@pytest.mark.parametrize("text", READS)
def test_what_reads_rows(text):
    read, save = READS[text]
    found = page_data_request(text)
    assert found and all(found["read"][name] == value for name, value in read.items()) and found.get("save") == save
    assert "http" not in found["read"]["want"]


@pytest.mark.parametrize("text", [
    "summarize https://example.org", "read https://example.org", "download https://example.org/report.pdf", "download https://example.org/data.csv",
    "take a screenshot of https://example.org", "get me this page https://example.org", "what is on https://example.org", "save my list of groceries to food.csv", "save that as excel",
    "the second table", "extract the text from https://example.org/article", "make a list of prices for my shop.com site", "can you find me a cheap laptop on amazon.com",
    "find the email address on https://example.org", "", "x" * 500,
])
def test_what_is_left_to_other_tools(text):
    assert page_data_request(text) is None


@pytest.mark.parametrize("text, expected", [
    ("save that as excel", {"save": {"kind": "xlsx"}}), ("export the table to json", {"save": {"kind": "json"}}), ("put it in a spreadsheet called books.xlsx", {"save": {"kind": "xlsx", "path": "books.xlsx"}}),
    ("the second table", {"read": {"table": 2}}), ("table 3", {"read": {"table": 3}}), ("all pages", {"read": {"pages": 20}}), ("thanks", None), ("save that to groceries.txt", None),
])
def test_what_follows_the_rows_just_read(text, expected):
    assert page_data_request(text, True) == expected


def test_the_router_sends_it_there_and_web_addresses_are_no_models_or_cameras():
    from app.intelligence.camera_eyes import look_request
    from app.intent.router import IntentRouter
    from app.session import SessionState

    router = IntentRouter()
    assert router.route("get all the links from https://example.org").entities == {"modality": "page_data"}
    session = SessionState()
    assert router.route("save that as excel", session).entities.get("modality") != "page_data"
    session.last_rows = {"url": SITE, "name": "All products"}
    assert router.route("save that as excel", session).entities == {"modality": "page_data"}
    assert router.model_pull_request("get me the article at https://example.org/article") is None
    assert router.model_pull_request("get me the model qwen3:4b") == "qwen3:4b" and router.model_pull_request("get mistral from ollama") == "mistral"
    assert router.model_pull_request("pull https://huggingface.co/unsloth/Qwen3-4B-GGUF") == "hf.co/unsloth/Qwen3-4B-GGUF"
    assert look_request("what is on https://example.org") is None and look_request("what's on cameras_nyc:abc")["arguments"] == {"event_id": "cameras_nyc:abc"}


# ---------------------------------------------------------------------- the tools, the plan and the reply
@pytest.fixture
def tools(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.filesystem import FilesystemTools
    from app.tools.registry import ToolRegistry

    permissions = PermissionManager({"default": "ALLOW", "allowed_roots": ["."]}, tmp_path)
    registry = ToolRegistry(permissions)
    research = SimpleNamespace(fetcher=_three_pages(), browser=None, external_requests_allowed=lambda: True)
    rows.register(registry, research, FilesystemTools(permissions))
    return registry, research, tmp_path


def _run(registry, steps):
    history = []
    for step in steps:
        result = registry.execute(step["tool"], step["arguments"])
        history.append({"tool": step["tool"], "result": asdict(result), "verification": {"passed": result.success}})
    return history


def test_reading_and_saving_from_one_sentence(tools):
    registry, _research, folder = tools
    history = _run(registry, direct_plan("scrape all pages of https://shop.example/1 into prices.csv", registry.names()))
    said = report(history)
    assert said.startswith("**9 rows** from [The shop](https://shop.example/1), 3 pages: “All products”.")
    assert "| Name | Rating | Price | Availability |" in said and "| Iota nine | 3 | £32.50 | In stock |" in said
    assert "- Price: £10.50 to £32.50, middle £21.50." in said and "- Also in each row: Link, Image." in said
    kept = folder / "data" / "artifacts" / "prices.csv"
    assert kept.exists() and len(kept.read_text(encoding="utf-8-sig").splitlines()) == 10 and "All 9 rows saved to" in said


def test_the_answer_comes_first_when_a_question_was_asked(tools):
    registry, _research, _folder = tools
    ask = lambda text: report(_run(registry, direct_plan(text, registry.names()))).splitlines()[0]
    assert ask("what's the cheapest book on https://shop.example/1?") == "The lowest price is **£10.50**: Alpha one."
    assert ask("what is the average price on https://shop.example/1") == "The average price is **£11.50** over 3 rows; half are at or under £11.50."
    assert ask("how many products are on https://shop.example/1") == "There are **3** in the list I read, and the page has more pages after it."


def test_saving_later_never_overwrites_and_needs_rows_first(tools):
    registry, _research, folder = tools
    assert not registry.execute("page_data_save", {"kind": "xlsx"}).success
    _run(registry, direct_plan("get the prices from https://shop.example/1", registry.names()))
    for _ in range(2):
        said = report(_run(registry, direct_plan("save that as excel", registry.names(), True)))
        assert said.startswith("Saved the 3 rows of “All products” to `")
    assert sorted(path.name for path in (folder / "data" / "artifacts").iterdir()) == ["all-products-2.xlsx", "all-products.xlsx"]


def test_rows_that_could_not_be_saved_are_still_shown(tools):
    registry, _research, _folder = tools
    history = _run(registry, direct_plan("get the prices from https://shop.example/1", registry.names()))
    history.append({"tool": "page_data_save", "result": {"success": False, "error": "Path is outside every allowed root."}, "verification": {"passed": False}})
    said = report(history)
    assert "**3 rows**" in said and "I could not save them: Path is outside every allowed root." in said


def test_a_site_that_refuses_is_explained_in_plain_words(tools):
    registry, research, _folder = tools
    from app.research.fetcher import RobotsDisallowed

    research.fetcher = Pages({"https://closed.example/": RobotsDisallowed("https://closed.example/", "Disallow: /")})
    said = registry.execute("page_data", {"url": "https://closed.example/"}).error
    assert "closed.example's robots.txt asks automated readers not to fetch this" in said
    assert "says this page doesn't exist" in registry.execute("page_data", {"url": "https://closed.example/none"}).error


def test_the_browser_stays_closed_behind_tor(tools, monkeypatch):
    registry, research, _folder = tools
    from app import privacy_masks

    drawn = []
    research.fetcher = Pages({SITE: _page("<div id='app'>Loading</div>")})
    research.browser = SimpleNamespace(page_html=lambda url: drawn.append(url) or {"html": _page(MERGED), "url": url})
    monkeypatch.setattr(privacy_masks.ROUTE, "proxy", "socks5h://127.0.0.1:9050", raising=False)
    registry.execute("page_data", {"url": SITE})
    assert drawn == []
    monkeypatch.setattr(privacy_masks.ROUTE, "proxy", None, raising=False)
    registry.execute("page_data", {"url": SITE})
    assert drawn == [SITE]


def test_the_session_knows_what_that_means():
    from app.session import SessionState

    session = SessionState()
    event = lambda tool, **output: SimpleNamespace(history=[{"tool": tool, "result": {"success": True, "output": output}, "verification": {"passed": True}}], goal="", complete=True)
    session.update_from_outcome(event("page_data", page_data=True, url=SITE, name="All products", row_count=3))
    assert session.last_rows == {"url": SITE, "name": "All products"}
    session.update_from_outcome(event("page_data_save", page_data=True, kept=True, path="data/artifacts/a.csv", url=SITE, name="All products", row_count=3))
    assert session.last_rows and session.last_file == "data/artifacts/a.csv"
    session.update_from_outcome(event("get_time", now="12:00"))
    assert session.last_rows == {}


def test_a_bare_scrape_reads_the_rows():
    """ "Scrape https://…" was answered with a summary of the page (2026-12-22)."""
    from app.research.page_data import page_data_request

    for text in ("scrape https://books.toscrape.com", "scrape this site: https://books.toscrape.com", "Can you scrape https://books.toscrape.com?"):
        assert page_data_request(text) == {"read": {"url": "https://books.toscrape.com", "want": ""}}
    for text in ("scrape the text of https://a.com/x", "scrape https://a.com/x and summarise it", "scrape the paint off the door", "scrape https://a.com/file.pdf"):
        assert page_data_request(text) is None
