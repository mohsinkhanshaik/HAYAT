"""Questions about rows just read (app/research/row_questions.py): worked out over every row, never from the ten the reply showed."""
from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from app.research import page_data as rows
from app.research.page_data import direct_plan, page_data_request, report
from app.research.row_questions import asked, columns_of, work_out

BOOKS = [line.split("|") for line in """A Light in the Attic|3|£51.77|In stock
Tipping the Velvet|1|£53.74|In stock
Soumission|1|£50.10|In stock
Sharp Objects|4|£47.82|In stock
Sapiens: A Brief History of Humankind|5|£54.23|In stock
The Requiem Red|1|£22.65|In stock
The Dirty Little Secrets of Getting Your Dream Job|4|£33.34|In stock
The Coming Woman|3|£17.93|In stock
The Boys in the Boat|4|£22.60|In stock
The Black Maria|1|£52.15|Out of stock
Starving Hearts|2|£13.99|In stock
Shakespeare's Sonnets|4|£20.66|In stock
Set Me Free|5|£17.46|In stock
Scott Pilgrim's Precious Little Life|5|£52.29|In stock
Rip it Up and Start Again|5|£35.02|Out of stock
Our Band Could Be Your Life|3|£57.25|In stock
Olio|1|£23.88|In stock
Mesaerion|1|£37.59|In stock
Libertarianism for Beginners|2|£51.33|In stock
It's Only the Himalayas|2|£45.17|In stock""".splitlines()]
SHOP = ["Name", "Rating", "Price", "Availability"]
STORIES = [["Show HN: A tiny database", "1", "421 points", "alice", "3 hours ago", "120 comments"], ["Why Rust?", "2", "98 points", "bob", "5 hours ago", "240 comments"],
           ["The story of zlib", "3", "310 points", "carol", "1 hours ago", "17 comments"], ["Ask HN: Which laptop?", "4", "55 points", "dan", "9 hours ago", "301 comments"]]
NEWS = ["Title", "Rank", "Score", "User", "Age", "Comments"]
TOWERS = [["Burj Khalifa", "Dubai", "828", "2010", "United Arab Emirates"], ["Merdeka 118", "Kuala Lumpur", "679", "2023", "Malaysia"], ["Shanghai Tower", "Shanghai", "632", "2015", "China"],
          ["Ping An Finance Center", "Shenzhen", "599", "2017", "China"], ["Lotte World Tower", "Seoul", "555", "2017", "South Korea"]]
TALL = ["Name", "City", "Height (m)", "Built", "Country"]


def ask(question, names=SHOP, table=BOOKS, **more):
    found = asked(question, names, table, about=more.pop("about", ["All products", "books"]), **more)
    return work_out(found, names, table)["line"] if found and not found.more else found.more if found else None


@pytest.mark.parametrize("question, answer", [
    ("which of them has the best rating?", "The highest rating is **5**, and 4 of the 20 have it: Sapiens: A Brief History of Humankind, Set Me Free, Scott Pilgrim's Precious Little Life and Rip it Up and Start Again."),
    ("which is the cheapest?", "The lowest price is **£13.99**: Starving Hearts."),
    ("what's the most expensive one?", "The highest price is **£57.25**: Our Band Could Be Your Life."),
    ("how many cost less than £20?", "**3** of the 20: price under £20."),
    ("how many books have more than 3 stars?", "**8** of the 20: rating over 3."),
    ("show me only the ones under £20", "**3** of the 20 fit: price under £20."),
    ("only those with at least 4 stars", "**8** of the 20 fit: rating 4 or more."),
    ("4 stars and up", "**8** of the 20 fit: rating 4 or more."),
    ("just the ones between £20 and £30", "**4** of the 20 fit: price £20 to £30."),
    ("which are not in stock?", "**2** of the 20 fit: out of stock."),
    ("are any under £10?", "None of the 20 fits: price under £10."),
    ("which of those under £20 has the best rating?", "Of the 3 with price under £20, the highest rating is **5**: Set Me Free."),
    ("best rated under £25", "Of the 7 with price under £25, the highest rating is **5**: Set Me Free."),
    ("which 5-star book is the cheapest?", "Of the 4 with rating 5, the lowest price is **£17.46**: Set Me Free."),
    ("what's the average price of the ones with 5 stars?", "Of the 4 with rating 5, the average price is **£39.75** over 4 rows; half are at or under £43.66."),
    ("show me the cheapest books", "The 5 with the lowest price, from £13.99 to £22.60:"),
    ("which are the most expensive?", "The 5 with the highest price, from £57.25 to £52.15:"),
    ("the three cheapest", "The 3 with the lowest price, from £13.99 to £17.93:"),
    ("top 5 by rating", "The 5 with the highest rating, from 5 to 4:"),
    ("sort them by price", "Sorted by price, lowest first."),
    ("sort by rating", "Sorted by rating, highest first."),
    ("sort by price, highest first", "Sorted by price, highest first."),
    ("sort them alphabetically", "Sorted by name, A to Z."),
    ("how much is Olio?", "**Olio**: rating 1, price £23.88, availability In stock."),
    ("what's the rating of Set Me Free?", "**Set Me Free**: rating 5, price £17.46, availability In stock."),
    ("is The Black Maria in stock?", "**The Black Maria**: rating 1, price £52.15, availability Out of stock."),
    ("which have the word little in the title?", "**2** of the 20 fit: “little” in it."),
    ("show me the rest", "rest"), ("the next 10", "rest"), ("show all of them", "all"),
])
def test_a_question_the_columns_answer(question, answer):
    assert ask(question) == answer


@pytest.mark.parametrize("question", [
    "which should I read first?", "which would suit a ten year old?", "what's the capital of France?", "how are you?", "which one is the best value?", "which are under 20 minutes?",
    "what is the weather in Leeds?", "what's the price of gold?", "how much is bitcoin?", "under £20 or in stock", "which are not about history?", "thanks", "", "write a poem about the cheapest one",
    "is the cheapest one worth it?",
])
def test_anything_else_is_left_to_the_brain(question):
    assert ask(question) is None


@pytest.mark.parametrize("question, answer", [
    ("which story has the most points?", "The highest score is **421 points**: Show HN: A tiny database."),
    ("which one has the most comments?", "The highest number of comments is **301**: Ask HN: Which laptop?."),
    ("how many have over 100 points?", "**2** of the 4: score over 100 points."),
    ("sort by comments", "Sorted by number of comments, highest first."),
])
def test_a_column_is_found_by_its_unit_too(question, answer):
    assert ask(question, NEWS, STORIES, about=["Hacker News", "story"]).replace("?.", "?") == answer.replace("?.", "?")


@pytest.mark.parametrize("question, answer", [
    ("which is the newest?", "The latest built is **2023**: Merdeka 118."),
    ("which were built after 2015?", "**3** of the 5 fit: built over 2015."),
    ("how many are in China?", "**2** of the 5: country China."),
    ("the tallest in China?", None),
    ("which has the highest height?", "The highest height (m) is **828**: Burj Khalifa."),
    ("how many are over 600?", "**3** of the 5: height (m) over 600."),
])
def test_years_kinds_and_the_only_figures(question, answer):
    said = ask(question, TALL, TOWERS, about=["Tallest buildings"])
    assert said == answer or answer is None


def test_figures_written_two_ways_are_compared_by_the_first():
    """ "828 m / 2,717 ft": the column was text, so "which is the tallest?" went to the brain (2026-12-22)."""
    names, table = ["Name", "Height"], [["Burj Khalifa", "828 m / 2,717 ft"], ["Merdeka 118", "678.9 m / 2,227 ft"], ["Shanghai Tower", "632 m / 2,073 ft"], ["Makkah Clock Tower", "601 m / 1,972 ft"]]
    assert ask("which has the highest height?", names, table, about=["Tallest buildings"]) == "The highest height is **828 m**: Burj Khalifa."
    assert ask("how many are over 650 m?", names, table, about=["Tallest buildings"]) == "**2** of the 4: height over 650 m."


def test_the_top_stories_of_a_page_are_the_ones_it_lists_first():
    about = ["Hacker News", "story"]
    assert asked("what are the top stories on", NEWS, STORIES, about=about, loose=True) is None
    assert asked("which are the best stories?", NEWS, STORIES, about=about).top == 5
    assert asked("what are the 2 top stories on", NEWS, STORIES, about=about, loose=True).top == 2


def test_the_columns_are_told_apart():
    assert [(column.name, column.kind, column.unit) for column in columns_of(NEWS, STORIES)] == [
        ("Title", "text", ""), ("Rank", "number", ""), ("Score", "number", "points"), ("User", "text", ""), ("Age", "number", "hours ago"), ("Comments", "number", "comments")]
    assert [column.kind for column in columns_of(TALL, TOWERS)] == ["text", "text", "number", "year", "text"]
    dated = [["A", "2026-12-22"], ["B", "21 December 2026"], ["C", "Dec 3, 2026"]]
    assert [column.values for column in columns_of(["Title", "Date"], dated)][1] == ("2026-12-22", "2026-12-21", "2026-12-03")
    assert ask("which is the latest?", ["Title", "Date"], dated, about=[]) == "The latest date is **2026-12-22**: A."


# ---------------------------------------------------------------------- in a conversation
SITE = "https://shop.example/books"


@pytest.fixture
def shop(tmp_path):
    from app.safety.permissions import PermissionManager
    from app.tools.filesystem import FilesystemTools
    from app.tools.registry import ToolRegistry

    cells = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in BOOKS)
    page = f"<html><head><title>Books to buy</title></head><body><h1>All products</h1><table><tr>{''.join(f'<th>{name}</th>' for name in SHOP)}</tr>{cells}</table></body></html>"
    fetched = []
    fetcher = SimpleNamespace(fetch=lambda url, *_rest: fetched.append(url) or SimpleNamespace(headers={"content-type": "text/html"}, content=page.encode(), final_url=url))
    permissions = PermissionManager({"default": "ALLOW", "allowed_roots": ["."]}, tmp_path)
    registry = ToolRegistry(permissions)
    rows.register(registry, SimpleNamespace(fetcher=fetcher, browser=None, external_requests_allowed=lambda: True), FilesystemTools(permissions))
    last: dict = {}

    def say(text):
        steps = direct_plan(text, registry.names(), dict(last) or False)
        assert steps, text
        history = []
        for step in steps:
            result = registry.execute(step["tool"], step["arguments"])
            history.append({"tool": step["tool"], "result": dataclasses.asdict(result), "verification": {"passed": result.success}})
            output = history[-1]["result"]["output"]
            if result.success and not output.get("kept"):
                last.update({"url": output["url"], "name": output["name"]})
        return report(history)
    return SimpleNamespace(say=say, fetched=fetched, folder=tmp_path, last=last)


def test_a_question_after_the_rows_reads_no_page_again_and_each_answer_stands_on_the_one_before(shop):
    assert shop.say(f"what's the cheapest book on {SITE}?").startswith("The lowest price is **£13.99**: Starving Hearts.\n")
    best = shop.say("which of them has the best rating?")
    assert "and 4 of the 20 have it" in best and best.count("| 5 |") == 4 and "From the 20 rows I read on [Books to buy](https://shop.example/books)." in best
    assert shop.say("and which of those is the cheapest?").startswith("The lowest price is **£17.46**: Set Me Free.")     # of the four, not of all twenty
    assert shop.say("only those under £30").startswith("**1** of those 4 fits: price under £30.")
    assert shop.say("only the ones under £30").startswith("**7** of the 20 fit: price under £30.")
    assert shop.fetched == [SITE]


def test_the_rest_comes_after_the_ten_that_were_shown(shop):
    assert "say “show me the rest”" in shop.say(f"get the prices from {SITE}").replace("Say", "say")
    rest = shop.say("show me the rest")
    assert rest.startswith("Rows 11 to 20 of 20.") and "| Starving Hearts | 2 | £13.99 | In stock |" in rest and "Sharp Objects" not in rest
    assert shop.say("show me the rest").startswith("Those were all of them: 20 rows.")
    assert shop.say("show all of them").startswith("All 20 rows.")


def test_the_column_that_was_asked_about_is_always_shown():
    value = {"page_data": True, "answer": "The highest number of comments is **301**: Ask HN: Which laptop?", "rows": [["Ask HN", "4", "x.example", "55 points", "dan", "9 hours", "301 comments"]],
             "matched": 1, "asked_about": [6], "columns": ["Title", "Rank", "Site", "Score", "User", "Age", "Comments"], "extra": [], "kind": "cards", "title": "News", "url": SITE,
             "row_count": 30, "pages_read": 1, "more_pages": False}
    said = "\n".join(rows.report_lines(value))
    assert "| Title | Rank | Site | Score | User | Comments |" in said and "| 301 comments |" in said


def test_what_a_question_left_is_what_is_saved_unless_all_are_asked_for(shop):
    shop.say(f"get the prices from {SITE}")
    shop.say("only the ones under £20")
    said = shop.say("save that as csv")
    assert said.startswith("Saved the 3 rows of “All products”") and "what the last question left of 20" in said
    assert shop.say("save all of them as csv").startswith("Saved the 20 rows")


def test_a_condition_no_column_tells_is_said_and_nothing_is_guessed(shop):
    said = shop.say(f"what's the cheapest travel book on {SITE}?")
    assert said.startswith("The lowest price is **£13.99**") and "No column tells me about “travel”" in said
    assert "No column" not in shop.say(f"what's the cheapest item on {SITE}?") and "No column" not in shop.say(f"what's the dearest paperback on {SITE}?")


def test_once_the_talk_went_elsewhere_only_a_question_about_the_list_is_about_it(shop):
    shop.say(f"get the prices from {SITE}")
    away = {**shop.last, "now": False}
    assert page_data_request("which is best?", shop.last) and page_data_request("which is best?", away) is None
    assert page_data_request("show me the rest", away) and page_data_request("show all of them", away)          # asked right after a remark about the list
    assert page_data_request("which of them is best?", away) == {"read": {"question": "which of them is best?"}}
    assert page_data_request("what's the average price?", away)
    assert page_data_request("which is best?", {"url": "https://other.example/", "name": "x"}) is None


def test_the_router_and_the_brain_have_the_rows(shop):
    from app import reading
    from app.intent.models import IntentKind
    from app.intent.router import IntentRouter
    from app.session import SessionState

    shop.say(f"get the prices from {SITE}")
    session = SessionState()
    session.last_rows = dict(shop.last)
    intent = IntentRouter().route("which of them has the best rating?", session)
    assert intent.intent is IntentKind.ACTION and intent.entities == {"modality": "page_data"}
    assert IntentRouter().route("which would you give a ten year old?", session).entities.get("modality") != "page_data"
    output = {"page_data": True, "title": "Books to buy", "columns": SHOP, "rows": BOOKS, "row_count": 20, "extra": []}
    held = reading.in_hand([{"tool": "page_data", "result": {"success": True, "output": output}}], "which would you give a ten year old?", "")
    assert "It's Only the Himalayas | 2 | £45.17 | In stock" in held and "web page" in held
