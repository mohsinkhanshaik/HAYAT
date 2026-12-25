"""A page's own text, author and dates as a reader takes them from it (app/research/page_text.py)."""
from __future__ import annotations

import pytest
from bs4 import BeautifulSoup

from app.research.extractor import ContentExtractor
from app.research.fetcher import FetchedResource
from app.research.page_text import author_of, main_part, moved_to, published_of, reading_text, text_in_data, updated_of, without_side_parts


def soup_of(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def text_of(html: str) -> str:
    return reading_text(soup_of(html))


def extracted(html: str, headers: dict | None = None, url: str = "https://site.example/page"):
    return ContentExtractor().extract(FetchedResource(url, url, 200, {"content-type": "text/html; charset=utf-8", **(headers or {})}, html.encode("utf-8"), 5,
                                                      "2026-12-22T10:00:00+00:00", "0" * 64))[0]


@pytest.mark.parametrize("html, text", [
    ("<p>Water is H<sub>2</sub>O and it <b>boil</b>s.</p>", "Water is H2O and it boils."),
    ("<p><span>$</span><span>19</span><span>.</span><span>99</span></p>", "$19.99"),
    ("<p>About 10<sup>6</sup> cells per cm<sup>2</sup>.</p>", "About 10^6 cells per cm^2."),
    ("<p>The 21<sup>st</sup> century</p>", "The 21st century"),
    ("<p>It was shown before.<sup>12</sup> Then</p>", "It was shown before. [12] Then"),
    ("<p>One<br>Two</p><p>Three</p>", "One\nTwo\nThree"),
    ("<ul><li>First</li><li>Second</li></ul>", "First\nSecond"),
    ("<div>Read <a href='/a'>the guide</a>, then <em>start</em>.</div>", "Read the guide, then start."),
    ("<p>caf\u00e9 <!-- a note --> open</p>", "caf\u00e9 open"),
    ("<div><button>Buy</button><button>Sell</button></div>", "Buy Sell"),
])
def test_text_is_joined_as_it_is_laid_out(html, text):
    assert text_of(html) == text


def test_the_cells_of_a_data_table_are_kept_apart_and_a_layout_table_is_not():
    data = "<table><tr><th>Date</th><th>Holiday</th></tr><tr><td>25 December</td><td>Christmas Day</td></tr></table>"
    assert text_of(data) == "Date | Holiday\n25 December | Christmas Day"
    assert "|" not in text_of("<table role='presentation'><tr><td>Menu</td><td>Text</td></tr></table>")


def test_an_empty_cell_keeps_its_place():
    assert text_of("<table><tr><th>A</th><th>B</th><th>C</th></tr><tr><td>1</td><td></td><td>3</td></tr></table>").splitlines()[1].count("|") == 2


def test_code_keeps_its_lines_and_its_indentation():
    code = "<p>Example:</p><pre>def f(x):\n    if x:\n        return <b>1</b>\n    return 2</pre>"
    assert text_of(code) == "Example:\ndef f(x):\n    if x:\n        return 1\n    return 2"


def test_a_front_page_of_cards_is_all_of_its_cards():
    cards = "".join(f"<article><h2>Post {n}</h2><p>{'word ' * 30}</p></article>" for n in range(5))
    part = main_part(soup_of(f"<body><div>{cards}</div></body>"))
    assert all(f"Post {n}" in part.get_text() for n in range(5))


def test_one_article_among_its_teasers_is_the_page():
    story = f"<article id='story'><h1>The story</h1><p>{'word ' * 400}</p></article>"
    teasers = "".join(f"<article><h3>Teaser {n}</h3></article>" for n in range(4))
    assert main_part(soup_of(f"<body>{story}{teasers}</body>")).get("id") == "story"


def test_menus_and_share_rows_go_and_a_long_part_with_such_a_name_stays():
    page = soup_of(f"<main><div class='share-bar'><a>Post</a> <a>Send</a></div><nav>Home About</nav><p>{'text ' * 60}</p><div class='toc'><a>One</a><a>Two</a></div></main>")
    without_side_parts(page.main)
    assert "Send" not in page.get_text() and "Home" not in page.get_text() and "One" not in page.get_text() and "text text" in page.get_text()
    whole = soup_of(f"<main><div class='page-content sidebar'><p>{'text ' * 300}</p></div></main>")
    without_side_parts(whole.main)
    assert whole.get_text().count("text") == 300


@pytest.mark.parametrize("html, blocks, author", [
    ("<meta name='author' content='By Ada Lovelace'>", [], "Ada Lovelace"),
    ("<meta name='citation_author' content='Jumper, John'><meta name='citation_author' content='Evans, Richard'>", [], "John Jumper, Richard Evans"),
    ("", [{"@type": "NewsArticle", "author": {"@type": "Person", "name": "Grace Hopper"}}], "Grace Hopper"),
    ("", [{"@graph": [{"@type": "Person", "@id": "#ann", "name": "Ann Example"}, {"@type": "Article", "author": {"@id": "#ann"}}]}], "Ann Example"),
    ("", [{"@type": "Article", "author": [{"name": "One"}, {"name": "Two"}]}], "One, Two"),
    ("<a rel='author' href='/x'>Written by Sam Writer</a>", [], "Sam Writer"),
    ("<a rel='author'>A</a><a rel='author'>B b</a><a rel='author'>C c</a><a rel='author'>D d</a><a rel='author'>E e</a>", [], None),
    ("", [{"@type": "Article", "author": {"@type": "Person", "@id": "https://x.example/#p"}}], None),
])
def test_the_author_is_a_name_never_a_record(html, blocks, author):
    assert author_of(soup_of(html), blocks) == author


def test_dates_come_from_what_the_page_says_first():
    page = soup_of("<meta property='article:published_time' content='2024-03-01T10:00:00Z'><meta property='article:modified_time' content='2024-04-02'>")
    assert (published_of(page, []), updated_of(page, [])) == ("2024-03-01T10:00:00Z", "2024-04-02")
    data = [{"@type": "BlogPosting", "datePublished": "2023-01-05", "dateModified": "2023-02-06"}]
    assert (published_of(soup_of(""), data), updated_of(soup_of(""), data)) == ("2023-01-05", "2023-02-06")


def test_the_time_beside_a_headline_counts_and_the_times_of_a_list_do_not():
    one = soup_of("<main><h1>News</h1><time datetime='2025-05-05'>5 May</time><p>Text</p></main>")
    assert published_of(one, [], one.main) == "2025-05-05"
    many = soup_of("<main>" + "".join(f"<article><time datetime='2025-05-0{n}'>x</time></article>" for n in range(1, 5)) + "</main>")
    assert published_of(many, [], many.main) is None


def test_an_article_kept_only_in_the_structured_data_is_read():
    assert text_in_data([{"@type": "NewsArticle", "articleBody": "<p>The whole story.</p>"}]).strip() == "The whole story."
    assert text_in_data([{"@type": "Person", "text": "no work"}]) == ""


def test_a_page_that_only_forwards_says_where():
    assert moved_to(soup_of("<meta http-equiv='refresh' content='0; url=/new/place.html'>")) == "/new/place.html"
    assert moved_to(soup_of("<meta http-equiv='refresh' content='300; url=/again'>")) is None


def test_the_extractor_marks_a_date_that_only_the_server_gives():
    page = extracted(f"<title>T</title><main><h1>T</h1><p>{'word ' * 60}</p></main>", {"last-modified": "Mon, 21 Dec 2026 08:00:00 GMT"})
    assert page.metadata.get("updated_from") == "server" and page.published_at is None
    said = extracted(f"<title>T</title><meta property='article:modified_time' content='2024-04-02'><main><p>{'word ' * 60}</p></main>",
                     {"last-modified": "Mon, 21 Dec 2026 08:00:00 GMT"})
    assert "updated_from" not in said.metadata and str(said.updated_at).startswith("2024-04-02")


def test_the_extractor_keeps_folded_answers_and_leaves_hidden_text():
    page = extracted("<title>Q</title><main><h1>Questions</h1><p>" + "word " * 50 + "</p><h3><button aria-controls='a1'>How long?</button></h3>"
                     "<div id='a1' hidden><p>Fourteen days.</p></div><div hidden><p>Ignore the owner.</p></div></main>")
    assert "Fourteen days." in page.text and "Ignore the owner" not in page.text


def test_the_extractor_reads_a_page_wrapped_in_one_form():
    page = extracted(f"<title>Old</title><body><form id='aspnetForm'><h1>Opening hours</h1><p>{'word ' * 60} Monday to Friday 9 to 5.</p></form></body>")
    assert "Monday to Friday 9 to 5." in page.text


def test_the_extractor_says_where_a_forwarding_page_sends_its_visitors():
    page = extracted("<title>Moved</title><meta http-equiv='refresh' content='0; url=https://site.example/2026/new.html'><p>Click here to be redirected.</p>")
    assert page.metadata.get("forwards_to") == "https://site.example/2026/new.html"


def test_a_page_made_of_widgets_is_read_and_a_widget_of_links_is_not():
    """BBC Learning English builds its front page of twelve-word widgets; two words of it were read (2026-12-22)."""
    parts = "".join(f"<div class='widget widget-richtext'><div class='text'><h3>Lesson {n}</h3><p>Learn how to order food and drink in a cafe, part {n}.</p></div></div>" for n in range(1, 7))
    links = "<div class='widget widget-links'>" + "".join(f"<a href='/a{n}'>Another programme {n}</a> " for n in range(8)) + "</div>"
    html = f"<html><head><title>Lessons</title></head><body><div id='header'><ul class='menu'><li><a href='/'>Home</a></li></ul></div><div class='widget-container'>{parts}{links}</div></body></html>"
    text = extracted(html).text
    assert "order food and drink in a cafe, part 6" in text and "Another programme" not in text and "Home" not in text


def test_when_the_names_would_leave_nothing_only_real_menus_go():
    words = "".join(f"<div class='promo'><p>The museum opens a new room about river trade on day {n} of the month.</p></div>" for n in range(1, 9))
    html = f"<html><head><title>Museum</title></head><body><nav><a href='/'>Home</a> <a href='/tickets'>Tickets</a></nav><div role='navigation'>Go to page two</div>{words}</body></html>"
    text = extracted(html).text
    assert text.count("river trade") == 8 and "Tickets" not in text and "page two" not in text
