"""Rows from a web page: its tables, product cards, lists and embedded data, as named columns to read, sort and keep.

"Pull the table on https://… into Excel" was taken for a model download and "get all the links from https://…" for a change
of model (2026-12-22). A page could be read and captured, but nothing turned what stands on it into rows.

* Every set of rows on the page is found: HTML tables (merged cells opened, footnote marks and hidden sort keys left out),
  repeated cards and list items, schema.org data, and the lists a page carries for its own scripts.
* The set that fits the request is taken (a column that was named, a caption, "the second table"); the others are named.
* "All pages" follows the page's own "next" link on the same site, at most PAGES_MOST pages, never the same page twice.
* The page is untrusted. Its words become cells, never instructions, and a cell a spreadsheet would run as a formula is
  written as text.
* robots.txt, the publisher's rate limit and the active privacy route are those of every other page HAYAT reads.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import math
import re
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString, Tag

from app.logging import log_swallowed

_log = logging.getLogger("hayat.page_data")

PAGES_MOST = 20
ROWS_MOST = 5000
COLUMNS_MOST = 30
CELL_MOST = 1000
SECONDS_MOST = 150.0
TOOL_NAME, SAVE_NAME = "page_data", "page_data_save"


@dataclass
class RowSet:
    kind: str                                   # table, cards, data (schema.org), lists (the page's own data), facts, links, images
    name: str
    columns: list[str]
    rows: list[list[str]]
    number: int = 0                             # which table on the page, counted from the top; 0 for the others
    key: str = ""                               # finds the same set on the next page
    extra: set[int] = field(default_factory=set)  # columns that are addresses (links, pictures), kept out of a preview


# ---------------------------------------------------------------------- text and numbers
def _clean(value: Any) -> str:
    return " ".join(str(value or "").replace("\u200b", "").replace("\u00ad", "").split())[:CELL_MOST]


def _text(node: Tag) -> str:
    return _clean(node.get_text(" ", strip=True)).replace(" ,", ",").replace(" .", ".").replace("( ", "(").replace(" )", ")")


_CURRENCY = {"£": "£", "$": "$", "€": "€", "₹": "₹", "¥": "¥", "gbp": "£", "usd": "$", "eur": "€", "inr": "₹", "aed": "AED", "chf": "CHF",
             "cad": "CAD", "aud": "AUD", "us$": "$", "a$": "AUD", "c$": "CAD", "zł": "zł", "kr": "kr", "₽": "₽", "r$": "R$", "₩": "₩"}
_SIZES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9, "b": 1e9, "trillion": 1e12, "tn": 1e12, "t": 1e12}
_SIZED = re.compile(r"\d\s*(?:k|b|bn|mn|tn|thousand|million|billion|trillion)\b", re.I)  # a column that writes its figures in thousands or millions
_FIGURE = re.compile(r"(?<![\w.])([-−–+]?)\s*((?:us|a|c|r)?[£$€₹¥₽₩]|(?:gbp|usd|eur|inr|aed|chf|cad|aud|zł|kr)\b)?\s*(\d{1,3}(?:[ \u00a0\u202f'’]\d{3})+(?:[.,]\d+)?(?!\d)|\d[\d.,]*\d|\d)\s*"
                     r"(%|°[CF]?|(?:thousand|million|billion|trillion|mn|bn|tn|k|m|b|t)\b|(?:gbp|usd|eur|inr|aed|chf|cad|aud|zł|kr)\b|[£€₹])?", re.I)


def number(text: str, *, sized: bool = False) -> tuple[float, str] | None:
    """The one figure in a cell and what it counts ("£", "%", ""), or None when the cell is not a figure.

    "828 m" is a height and "$828 m" an amount: without a currency, m and t are metres and tonnes, unless they are written "62.4M" or ``sized``
    says that the column counts in thousands and millions.
    """
    value = _clean(text)
    if not value or len(value) > 48:
        return None
    found = list(_FIGURE.finditer(value))
    if len(found) != 1:
        return None
    sign, before, digits, after = found[0].groups()
    left = (value[:found[0].start()] + value[found[0].end():]).strip(" .,:;/()[]*†‡≈~<>-–")
    if len(left) > 14 or re.search(r"\d", left) or re.fullmatch(r"\d{4}-\d{2}.*|\d{1,2}[/:]\d{1,2}.*|\d{1,2}\.\d{1,2}\.\d{2,4}", value):
        return None
    digits = re.sub(r"[\s'’\u00a0\u202f]", "", digits)
    if "," in digits and "." in digits:
        digits = digits.replace(".", "").replace(",", ".") if digits.rfind(",") > digits.rfind(".") else digits.replace(",", "")
    elif digits.count(",") == 1 and len(digits.split(",")[1]) != 3:
        digits = digits.replace(",", ".")
    elif digits.count(".") > 1:
        if not re.fullmatch(r"\d{1,3}(?:\.\d{3})+", digits):
            return None                                                                      # a version number, not a figure
        digits = digits.replace(".", "")
    else:
        digits = digits.replace(",", "")
    try:
        figure = float(digits)
    except ValueError:
        return None
    mark = (after or "").lower()
    measured = mark in ("m", "t") and not before and not sized and not re.search(r"\d[MT]\b", found[0].group())
    figure *= _SIZES[mark] if mark in _SIZES and not measured else 1
    unit = _CURRENCY.get((before or "").lower()) or _CURRENCY.get(mark) or ("%" if mark == "%" else mark.upper() if mark.startswith("°") else mark if measured else "")
    if not unit and mark in ("m", "t", "") and left:
        unit = left.lower()[:14]
    return (-figure if sign in "-−–" and sign else figure), unit


_FIRST = re.compile(r"^(?P<first>[^/(\[|·;]{1,40}?)\s*(?:/\s|\s/|[(\[|·;])")


def leading(text: str, *, sized: bool = False) -> tuple[float, str] | None:
    """The first of two ways to write one figure: "828 m / 2,717 ft", "6,650 km (4,132 mi)"."""
    value = _clean(text)
    found = _FIRST.match(value) if len(value) <= 80 else None
    return number(found["first"], sized=sized) if found else None


def numbers(values: list[str], *, loosely: bool = False) -> tuple[list[float | None], str] | None:
    """A column as figures, when at least seven of its ten filled cells are figures of the same kind. ``loosely`` also reads "828 m / 2,717 ft"."""
    sized = any(_SIZED.search(value) for value in values if len(value) <= 80)
    read = [number(value, sized=sized) or (leading(value, sized=sized) if loosely else None) for value in values]
    filled = [value for value in values if value]
    figures = [item for item in read if item is not None]
    if len(filled) < 3 or len(figures) < 0.7 * len(filled):
        return None
    unit, same = Counter(item[1] for item in figures).most_common(1)[0]
    if same < 0.8 * len(figures):
        return None
    return [item[0] if item and item[1] == unit else None for item in read], unit


def written(value: float, unit: str) -> str:
    """The figure as the column writes it: "£33.34", "8.1%", "1,234", and a large amount in words: "$4.53 trillion"."""
    size, money = abs(value), unit in set(_CURRENCY.values())
    body = (f"{size / 1e12:,.4g} trillion" if money and size >= 1e12 else f"{size / 1e9:,.4g} billion" if money and size >= 1e9 else
            f"{size:,.2f}" if money and size < 100_000 else f"{size:,.0f}" if size >= 1000 or not size % 1 else f"{size:,.4g}")
    sign = "−" if value < 0 else ""
    if len(unit) == 1 and unit in "£$€₹¥₽₩" or unit == "R$":
        return f"{sign}{unit}{body}"
    return f"{sign}{body}{unit}" if unit in ("%",) or unit.startswith("°") else f"{sign}{body} {unit}".rstrip()


# ---------------------------------------------------------------------- tables
_SKIP_TABLES = re.compile(r"(?i)\b(?:navbox|metadata|ambox|sidebar|toc|mbox-small|vertical-navbox|nowraplinks)\b")


def _set_aside(soup: BeautifulSoup) -> set[int]:
    """The elements in the page's menus, small print and side columns rather than its content."""
    body = soup.body or soup
    whole = max(1, len(body.get_text(" ", strip=True)))
    for form in soup.find_all("form"):
        if len(form.get_text(" ", strip=True)) > 0.35 * whole or any(len(table.find_all("tr")) > 3 for table in form.find_all("table")):
            form.name = "div"                                                                # some sites wrap the whole page in one form
    out: set[int] = set()
    for node in soup.select("nav, footer, aside, form, body > header, [role=navigation], [role=banner], [role=contentinfo], [role=search]"):
        if id(node) not in out:
            out.add(id(node))
            out.update(id(inner) for inner in node.find_all(True))
    return out


def _quiet(soup: BeautifulSoup) -> None:
    """Text only a screen reader says is left out where something is shown, and kept where it is all there is."""
    for node in soup.select(".visually-hidden, .visuallyhidden, .sr-only, .screen-reader-text, .govuk-visually-hidden"):
        cell = node.find_parent(["td", "th", "li", "a", "h1", "h2", "h3", "h4", "p", "div"])
        if cell is not None and node.find_parent("caption") is None and len(cell.get_text(strip=True)) > len(node.get_text(strip=True)):
            node.decompose()


def _span(cell: Tag, name: str, most: int) -> int:
    value = str(cell.get(name) or "1").strip()
    return min(most, max(1, int(value))) if value.isdigit() else 1


def _grid(table: Tag) -> list[tuple[list[str], bool]]:
    """(cells, all of them headings) for each row, with merged cells repeated where they reach."""
    rows: list[tuple[list[str], bool]] = []
    held: dict[int, tuple[int, str]] = {}
    for line in table.find_all("tr"):
        if line.find_parent("table") is not table:
            continue
        cells = [cell for cell in line.find_all(["td", "th"], recursive=False)]
        row: list[str] = []
        for cell in cells:
            while len(row) in held and len(row) < 200:
                left, value = held.pop(len(row))
                if left > 1:
                    held[len(row)] = (left - 1, value)
                row.append(value)
            value, wide, deep = _text(cell), _span(cell, "colspan", 60), _span(cell, "rowspan", 2000)
            for _ in range(wide):
                if deep > 1:
                    held[len(row)] = (deep - 1, value)
                row.append(value)
        while len(row) in held and len(row) < 200:
            left, value = held.pop(len(row))
            if left > 1:
                held[len(row)] = (left - 1, value)
            row.append(value)
        if any(row):
            rows.append((row, bool(cells) and all(cell.name == "th" for cell in cells) and len(cells) > 1 or line.parent.name == "thead"))
        if len(rows) > ROWS_MOST + 20:
            break
    return rows


def _unique(names: Iterable[str]) -> list[str]:
    seen: Counter[str] = Counter()
    out = []
    for index, name in enumerate(names, 1):
        name = (name or f"Column {index}")[:80]
        seen[name.lower()] += 1
        out.append(name if seen[name.lower()] == 1 else f"{name} {seen[name.lower()]}")
    return out


def _heading_before(node: Tag) -> str:
    found = node.find_previous(["h1", "h2", "h3", "h4", "h5"])
    if found is None:
        return ""
    near = _text(found)[:120]
    above = found.find_previous([f"h{level}" for level in range(2, int(found.name[1]))]) if int(found.name[1]) > 2 else None
    # "2022" or "Results" says little by itself: the heading over it goes in front.
    return f"{_text(above)[:100]}, {near}" if above is not None and len(near) <= 16 and _text(above) else near


def _tidy(columns: list[str], rows: list[list[str]]) -> tuple[list[str], list[list[str]]]:
    """Every row as long as the headings; columns with nothing in them dropped, and a row that only repeats the headings."""
    width = max([len(columns), *(len(row) for row in rows)], default=0)
    columns = _unique([*columns, *([""] * (width - len(columns)))])
    rows = [[*row, *([""] * (width - len(row)))] for row in rows]
    lowered = [name.lower() for name in columns]
    rows = [row for row in rows if [cell.lower() for cell in row] != lowered and len({cell for cell in row if cell}) > (1 if width > 2 else 0)]
    keep = [index for index in range(width) if any(row[index] for row in rows)][:COLUMNS_MOST]
    return [columns[index] for index in keep], [[row[index] for index in keep] for row in rows]


def _table(table: Tag, number_of: int, page_title: str) -> RowSet | None:
    grid = _grid(table)
    if len(grid) < 2 or max(len(row) for row, _head in grid) < 2:
        return None
    heads = 0
    while heads < min(3, len(grid) - 1) and grid[heads][1]:
        heads += 1
    if heads:
        width = max(len(row) for row, _head in grid[:heads])
        names = []
        for column in range(width):
            parts: list[str] = []
            for row, _head in grid[:heads]:
                part = row[column] if column < len(row) else ""
                if part and part not in parts:
                    parts.append(part)
            names.append(f"{parts[0]} ({parts[-1]})" if len(parts) > 1 and len(parts[-1]) <= 5 else " ".join(parts))
    else:
        first = grid[0][0]
        below = [row for row, _head in grid[1:]]
        figures = [index for index in range(len(first)) if numbers([row[index] if index < len(row) else "" for row in below])]
        looks = all(cell and len(cell) <= 60 and number(cell) is None for cell in first) and len(set(first)) == len(first)
        heads = 1 if looks and (figures or len(below) >= 3 and table.find("thead")) else 0
        names = first if heads else []
    rows = [row for row, _head in grid[heads:]]
    columns, rows = _tidy(names, rows)
    if len(rows) < 1 or len(columns) < 2:
        return None
    caption = table.find("caption")
    name = _text(caption) if caption is not None else _heading_before(table) or page_title
    facts = not heads and len(columns) == 2 and len(rows) <= 60
    if facts:
        columns = ["What", "Value"]
    return RowSet("facts" if facts else "table", name[:160], columns, rows, number_of, f"table:{'|'.join(columns)}"[:400])


def _tables(soup: BeautifulSoup, title: str, aside: set[int]) -> list[RowSet]:
    out: list[RowSet] = []
    count = 0
    for table in soup.find_all("table"):
        classes = " ".join(table.get("class") or [])
        if table.get("role") == "presentation" or _SKIP_TABLES.search(classes) or id(table) in aside:
            continue
        if any(len(inner.find_all("tr")) >= len(table.find_all("tr", recursive=False)) + 2 for inner in table.find_all("table")):
            continue                                                                         # a table that only lays out others
        if _steps(table) > 1:
            continue                                                                         # several rows make one entry: read as cards
        count += 1
        found = _table(table, count, title)
        if found is None:
            count -= 1
        else:
            out.append(found)
    alike: dict[str, list[RowSet]] = {}
    for found in out:
        if found.kind == "table":
            alike.setdefault("|".join(found.columns), []).append(found)
    for columns, parts in alike.items():
        if len(parts) >= 3 and len({part.name for part in parts}) == len(parts):              # one table cut into parts, each under its own heading
            out.append(RowSet("table", f"{title}, all {len(parts)} parts", ["Part", *parts[0].columns],
                              [[part.name, *row] for part in parts for row in part.rows][:ROWS_MOST], 0, "parts:" + columns[:380]))
    return out


# ---------------------------------------------------------------------- repeated cards and list items
_STATE = re.compile(r"(?i)^(?:active|selected|first|last|odd|even|current|open|visible|hidden|loading|alt|js|is|has)(?:[-_]|$)|\d{2,}|^\d")
_CONTROLS = ("button", "form", "input", "select", "textarea", "label", "script", "style", "svg", "iframe", "noscript", "template")
_INLINE = {"a", "abbr", "b", "bdi", "br", "cite", "code", "em", "i", "mark", "q", "s", "small", "span", "strong", "sub", "sup", "time", "u", "var", "wbr",
           "font"}


def _full(words: str, title: str) -> str:
    """The whole name, when the page cuts the one it shows ("A Light in the ...") and keeps the rest in a title."""
    return title if words.endswith(("...", "…")) and len(title) >= len(words.rstrip(".… ")) else words


def _mark(node: Tag) -> str:
    names = sorted(name for name in (node.get("class") or []) if not _STATE.search(name))[:6]
    return node.name + "." + ".".join(names) if names else node.name


def _steps(table: Tag) -> int:
    """How many rows make one entry, when a table's rows repeat a pattern without any heading cell (a page's layout), else 1."""
    lines = [line for line in table.find_all("tr") if line.find_parent("table") is table]
    if len(lines) < 6 or table.find("th") is not None:
        return 1
    marks = [_mark(line) for line in lines]
    common, times = Counter(mark for mark in marks if "." in mark).most_common(1)[0] if any("." in mark for mark in marks) else ("", 0)
    if times < 3:
        return 1
    at = [index for index, mark in enumerate(marks) if mark == common]
    gap, same = Counter(b - a for a, b in zip(at, at[1:])).most_common(1)[0]
    return gap if 2 <= gap <= 4 and same >= 0.8 * (len(at) - 1) else 1


def _entries(soup: BeautifulSoup, aside: set[int]) -> list[tuple[str, list[list[Tag]]]]:
    """Groups of things built alike: each entry is one element, or it and the siblings that belong to it."""
    groups: dict[str, list[Tag]] = {}
    for node in soup.find_all(True):
        if node.name in _INLINE and node.name != "a" or node.name in _CONTROLS or node.name in ("html", "body", "head", "td", "th", "option", "br", "hr", "img",
                                                                                               "source", "picture", "meta", "link", "tbody", "thead", "caption"):
            continue
        parent = node.parent
        if parent is None:
            continue
        above = parent.parent if isinstance(parent.parent, Tag) else parent
        groups.setdefault(f"{_mark(node)}<{_mark(parent)}<{_mark(above)}", []).append(node)
    out = []
    for key, nodes in groups.items():
        if not 3 <= len(nodes) <= ROWS_MOST:
            continue
        if nodes[0].name == "tr" and nodes[0].find_parent("table") is not None and _steps(nodes[0].find_parent("table")) == 1:
            continue                                                                         # a data table's own rows
        inside = [node for node in nodes if id(node) not in aside]
        if len(inside) < 3:
            continue
        if nodes[0].name != "tr" and sum(any(len(table.find_all("tr")) >= 3 for table in node.find_all("table")) for node in inside) >= 0.5 * len(inside):
            continue                                                                         # parts of the page that each hold a table
        chosen = {id(node) for node in inside}
        follow = []
        for node in inside:
            tail: list[Tag] = []
            for sibling in node.next_siblings:
                if isinstance(sibling, Tag):
                    if id(sibling) in chosen or _mark(sibling) == _mark(node) or len(tail) >= 4:
                        break
                    tail.append(sibling)
            follow.append(tail)
        pattern, same = Counter(tuple(_mark(item) for item in tail) for tail in follow).most_common(1)[0]
        together = bool(pattern) and same >= 0.6 * len(inside) and nodes[0].name in ("tr", "dt", "h2", "h3", "h4", "h5")
        out.append((key, [[node, *(tail[:len(pattern)] if together else [])] for node, tail in zip(inside, follow)]))
    # The more entries and the more each says, the better; only the most promising are read in full.
    out.sort(key=lambda item: -len(item[1]) * min(400, sum(len(node.get_text(" ", strip=True)) for node in item[1][len(item[1]) // 2])))
    return out[:14]


def _own_text(node: Tag) -> str:
    return _clean("".join(str(child) for child in node.children if isinstance(child, NavigableString) and not isinstance(child, Comment)))


_STARS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5"}


def _rating(node: Tag) -> str:
    words = " ".join(node.get("class") or []).lower()
    if re.search(r"rating|stars?\b", words):
        for word, figure in _STARS.items():
            if re.search(rf"\b{word}\b", words):
                return figure
    said = str(node.get("aria-label") or node.get("title") or "")
    found = re.search(r"(\d(?:[.,]\d+)?)\s*(?:out\s+of|/)\s*(?:5|10)\b(?:\s*stars?)?|(\d(?:[.,]\d+)?)\s*stars?\b", said, re.I)
    return (found.group(1) or found.group(2)).replace(",", ".") if found else ""


def _fields(nodes: list[Tag], base: str) -> dict[str, tuple[str, str]]:
    """What one entry says: path inside it -> (kind, value). Kind: heading, link, href, image, date, rating, text."""
    out: dict[str, tuple[str, str]] = {}
    seen: Counter[str] = Counter()

    def put(path: str, kind: str, value: str) -> None:
        value = _clean(value)
        if value:
            seen[path + kind] += 1
            out[f"{path}|{kind}|{seen[path + kind]}"] = (kind, value)

    def walk(node: Tag, path: str, depth: int) -> None:
        if node.name in _CONTROLS or depth > 14 or len(out) > 80:
            return
        rating = _rating(node)
        if rating:
            put(f"{path}>rating.rating", "rating", rating)                                   # the class names the stars, so it differs from card to card
            if not node.get_text(strip=True) or node.name in ("p", "span", "div", "i") and len(node.get_text(strip=True)) < 4:
                return
        path = f"{path}>{_mark(node)}" if path else _mark(node)
        if node.name == "img":
            source = str(node.get("data-src") or node.get("src") or "").strip() or str(node.get("srcset") or "").split(" ")[0]
            if source and not source.startswith("data:"):
                put(path, "image", urljoin(base, source))
            return
        prop = str(node.get("itemprop") or "")
        if node.name == "time" or node.get("datetime"):
            put(path, "date", str(node.get("datetime") or node.get_text(" ", strip=True)))
            return
        if node.name == "a" and node.get("href"):
            href = urldefrag(urljoin(base, str(node["href"])))[0]
            if urlsplit(href).scheme in ("http", "https"):
                put(path, "href", href)
        kids = [child for child in node.children if isinstance(child, Tag)]
        whole = _text(node)
        if node.name in ("h1", "h2", "h3", "h4", "h5", "h6") and whole and len(whole) <= 300:
            anchor = node.find("a", href=True)
            put(path, "heading", _full(whole, _clean((anchor or node).get("title"))))
            if anchor is not None and urlsplit(urljoin(base, str(anchor["href"]))).scheme in ("http", "https"):
                put(path, "href", urldefrag(urljoin(base, str(anchor["href"])))[0])
            return
        plain = not any(child.name not in _INLINE or child.get("class") or child.get("datetime") or child.name == "a" and node.name != "a"
                        or child.find(True) for child in kids)
        if plain and whole:
            whole = _full(whole, _clean(node.get("title")))
            near = {item.name for item in (node, *list(node.parents)[:2]) if isinstance(item, Tag)}
            kind = ("heading" if near & {"h1", "h2", "h3", "h4", "h5", "h6"} or prop == "name" else "link" if "a" in near else
                    "prop:" + prop if prop else "text")
            put(path, kind, str(node.get("content") or whole))
            return
        if kids:
            own = _own_text(node)
            if len(own) > 1:
                put(path, "link" if node.name == "a" else "loose", own)
            for child in kids:
                walk(child, path, depth + 1)
        elif prop and node.get("content"):
            put(path, "prop:" + prop, str(node["content"]))

    for index, node in enumerate(nodes):
        walk(node, "" if index == 0 else f"+{index}", 0)
    return out


_GENERIC = re.compile(r"(?i)^(?:col|row|wrap(?:per)?|container|content|text|item|card|product|box|inner|outer|css|sc|jss?|mui\w*|chakra|flex|grid|left|right|top|"
                      r"bottom|block|body|main|section|block|media|list|tile|cell|line|small|large|sm|md|lg|xl|bold|muted|title|color|link|span|div|info|"
                      r"details?|desc|p|a|w|h|m|t|b|x|y|z|font|align|center|pull|unit|el|elem|element|component|module|u|c|l|o|g|is|has)$")


#: What fields are usually called: a class that says one of these names the column.
_FIELD = set("""address age album area artist author availability baths beds brand calories category change city club comments company condition cost country
currency date deadline department description difficulty director discount distance domain duration edition employer excerpt format genre
host ingredients isbn language level likes location model organizer pages place points position posted price published publisher quantity rank rate rating
release reviews salary score seller shipping site size sku source speaker stars status subtitle summary tags team time type updated user
venue version views volume year""".split())


def _named(path: str, kind: str) -> str:
    """A readable name for a column, from what the page calls the field; empty when it does not say."""
    def split(name: str) -> list[str]:
        words = re.split(r"[-_]+|(?<=[a-z])(?=[A-Z])", name)
        return [word.lower() for word in words if word.isalpha() and 2 < len(word) <= 16 and not _GENERIC.fullmatch(word) and re.search(r"(?i)[aeiouy]", word)]

    if kind.startswith("prop:"):
        return " ".join(re.split(r"[-_]+|(?<=[a-z])(?=[A-Z])", kind[5:])).lower().capitalize()
    steps = path.split("|")[0].split(">")
    for step in reversed(steps[-2:]):
        classes = [split(name) for name in step.split(".")[1:]]
        for words in classes:
            if set(words) & _FIELD:
                return " ".join(words[:3]).capitalize()
        if step == steps[-1] and any(classes):
            return " ".join(next(words for words in classes if words)[:2]).capitalize()
    return ""


def _joined(fields: dict[str, tuple[str, str]], steady: set[str]) -> dict[str, tuple[str, str]] | None:
    """What stands several times in one entry (its tags) as one value; None when an entry is a list of its own."""
    times = Counter(path.rsplit("|", 1)[0] for path in fields)
    if any(count > 12 for count in times.values()) or sum(count >= 4 for count in times.values()) >= 3:
        return None
    out: dict[str, tuple[str, str]] = {}
    for path, (kind, value) in fields.items():
        stem, _bar, place = path.rpartition("|")
        if stem in steady:
            out[f"{stem}|{place}"] = (kind, value)
        elif times[stem] == 1:
            out[stem + "|"] = (kind, value)
        elif kind in ("href", "image", "date", "rating"):
            out.setdefault(stem + "|", (kind, value))
        elif stem + "|*" not in out:
            out[stem + "|*"] = (kind, value)
        elif len(out[stem + "|*"][1]) < 400:
            out[stem + "|*"] = (kind, out[stem + "|*"][1] + ", " + value)
    return out


def _column_name(path: str, kind: str, values: list[str], read: list[dict[str, tuple[str, str]]]) -> str:
    """The field's own name; else what its figures count ("points"), else where its links lead (".../stargazers")."""
    named = _named(path, kind)
    if set(named.lower().split()) & _FIELD:
        return named
    figures = numbers(values)
    if figures and re.fullmatch(r"[a-z][a-z ]{3,}", figures[1]):
        return figures[1].capitalize()
    if kind == "link":
        targets = [item.get(f"{path.split('|')[0]}|href|{path.rpartition('|')[2]}", ("", ""))[1] for item in read]
        ends = Counter(urlsplit(target).path.rstrip("/").rsplit("/", 1)[-1] for target in targets if target).most_common(1)
        if ends and ends[0][1] >= 0.8 * len([target for target in targets if target]) and ends[0][0].isalpha():
            return _label(ends[0][0])
    return named


def _cards(key: str, entries: list[list[Tag]], base: str, title: str) -> RowSet | None:
    whole = [_fields(nodes, base) for nodes in entries]
    # Two or three things that stand side by side on nearly every card (stars, forks) are fields of their own, not a list.
    counts: dict[str, Counter[int]] = {}
    for item in whole:
        for stem, times in Counter(path.rsplit("|", 1)[0] for path in item).items():
            counts.setdefault(stem, Counter())[times] += 1
    steady = {stem for stem, times in counts.items() if (common := times.most_common(1)[0])[0] in (2, 3) and common[1] >= 0.8 * len(whole)}
    read = [_joined(item, steady) for item in whole]
    if sum(item is None for item in read) > 0.4 * len(read):
        return None                                                                          # a list of lists: each of those is read by itself
    read = [item or {} for item in read]
    paths = Counter(path for item in read for path in item)
    need = max(2, math.ceil(0.35 * len(entries)))
    keep = [path for item in read[:6] for path in item]                                      # in the order the page says them
    keep = [path for path in dict.fromkeys([*keep, *paths]) if paths[path] >= need][:60]
    columns: list[tuple[str, str, list[str]]] = []
    seen_values: list[list[str]] = []
    where: list[str] = []
    for path in keep:
        values = [item.get(path, ("", ""))[1] for item in read]
        kind = next(item[path][0] for item in read if path in item)
        filled = [value for value in values if value]
        common = Counter(filled).most_common(1)[0][1]
        telling = bool(set(_named(path, kind).lower().split()) & _FIELD) and not filled[0].endswith(":")
        if common >= 0.9 * len(filled) and (len(filled) < len(values) or not telling or kind in ("link", "href", "image", "heading")):
            continue                                                                         # the same words on every card say nothing
        bare = [re.sub(r"\W", "", value).lower() for value in values]
        if any(sum(a == b for a, b in zip(bare, other)) >= 0.9 * len(values) for other in seen_values):
            continue
        seen_values.append(bare)
        labels = [re.match(r"([A-Z][\w /()-]{1,28}?)\s*:\s+(\S.*)", value) for value in filled]
        if labels and all(labels) and len({found.group(1) for found in labels}) == 1:
            columns.append((labels[0].group(1), "text", [re.sub(r"^[^:]{1,30}:\s+", "", value) for value in values]))
            where.append(path)
            continue
        columns.append((_column_name(path, kind, values, read), kind, values))
        where.append(path)
    if not columns:
        return None
    priced = [index for index, (_name, kind, values) in enumerate(columns) if kind not in ("href", "image", "date")
              and (found := numbers(values)) and found[1] in set(_CURRENCY.values())]
    # ("4 comments" links to the talk about the story; "Story number 4" is its name)
    linked = [index for index, (_name, kind, values) in enumerate(columns) if kind == "link" and not where[index].endswith("|*")
              and not all(re.match(r"\W*\d", value) for value in values if value) and len(set(values)) > 0.6 * len(values)]
    main = next((index for index, (_name, kind, _values) in enumerate(columns) if kind == "heading"),
                # the link the page calls its title, else the one with the most to say (a story, not who sent it)
                max(linked, key=lambda index: (bool(re.search(r"(?i)title|headline|name(?!d)", ">".join(where[index].split("|")[0].split(">")[-2:]))
                                                    and not re.search(r"(?i)user|author|by", ">".join(where[index].split("|")[0].split(">")[-2:]))),
                                               sorted(len(value) for value in columns[index][2])[len(entries) // 2]), default=None) if linked else
                     max((index for index, (_name, kind, _values) in enumerate(columns) if kind not in ("href", "image", "rating", "date") and index not in priced),
                         key=lambda index: len(set(columns[index][2])), default=None))
    order = [index for index in range(len(columns)) if index != main and columns[index][1] not in ("href", "image")]
    links = [index for index in range(len(columns)) if columns[index][1] == "href"]
    pictures = [index for index in range(len(columns)) if columns[index][1] == "image"]
    names, out = [], []
    for index in [*([main] if main is not None else []), *order]:
        name, kind, values = columns[index]
        long = sorted(len(value) for value in values)[len(values) // 2] > 90
        names.append(("Name" if priced else name if kind.startswith("prop:") else "Text" if long else "Title") if index == main else "Price" if index in priced and "price" not in name.lower() else
                     name or {"date": "Date", "rating": "Rating"}.get(kind, "Text"))
        out.append(values)
    if links:
        # The link the title itself carries, or the first one on the card.
        own = [index for index in links if main is not None and where[index].split("|")[0] in (where[main].split("|")[0], where[main].split("|")[0].rpartition(">")[0])]
        names.append("Link")
        out.append(columns[(own or links)[0]][2])
    if pictures:
        names.append("Image")
        out.append(columns[pictures[0]][2])
    says = len(names) - bool(links) - bool(pictures)
    if says < 1 or (says < 2 and not links):
        return None
    rows = [list(row) for row in zip(*out)]
    named, rows = _tidy(names, rows)
    extra = {index for index, name in enumerate(named) if name in ("Link", "Image")}
    heading = _heading_before(entries[0][0]) or title
    return RowSet("cards", heading[:160], named, rows, key="cards:" + key, extra=extra) if len(rows) >= 3 else None


# ---------------------------------------------------------------------- schema.org data and the page's own lists
_WORDS = {"ratingValue": "Rating", "reviewCount": "Reviews", "ratingCount": "Ratings", "priceCurrency": "Currency", "datePublished": "Published",
          "dateModified": "Updated", "datePosted": "Posted", "headline": "Title", "lowPrice": "Price from", "highPrice": "Price to",
          "hiringOrganization": "Company", "jobLocation": "Location", "url": "Link", "validThrough": "Until", "startDate": "Starts", "endDate": "Ends"}
_SCHEMA_SKIP = {"BreadcrumbList", "WebSite", "Organization", "SearchAction", "ImageObject", "WebPage", "SiteNavigationElement", "Corporation",
                "CollectionPage", "ReadAction", "Person", "NewsMediaOrganization", "WPHeader", "WPFooter", "ListItem", "Offer", "AggregateRating"}


def _label(key: str) -> str:
    if key in _WORDS:
        return _WORDS[key]
    words = re.split(r"[-_\s.]+|(?<=[a-z])(?=[A-Z])", key)
    return " ".join(word.lower() for word in words if word).capitalize()[:60]


def _scalar(value: Any) -> str | None:
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return f"{value:g}" if isinstance(value, float) and value % 1 else str(int(value)) if value == value and abs(value) != math.inf else None
    if isinstance(value, str):
        plain = BeautifulSoup(value, "html.parser").get_text(" ") if "<" in value and ">" in value else value
        return _clean(plain)
    return None


def _flat(item: dict[str, Any], depth: int = 0, prefix: str = "") -> dict[str, str]:
    """One entry's plain values, a level or two into what it holds ("offers" -> its price)."""
    out: dict[str, str] = {}
    for key, value in item.items():
        if key.startswith(("@", "_")):
            continue
        plain = _scalar(value)
        if plain is not None:
            if plain and len(plain) <= CELL_MOST:
                out.setdefault(_label(prefix + "." + key if prefix and key not in _WORDS and key not in ("price", "availability") else key), plain)
        elif isinstance(value, dict) and depth < 2:
            if value.get("name") and key not in ("offers", "aggregateRating"):
                out.setdefault(_label(key), _clean(value["name"]))
            elif key == "address" or value.get("@type") == "PostalAddress":
                out.setdefault("Place", ", ".join(_clean(value[part]) for part in ("addressLocality", "addressRegion", "addressCountry") if isinstance(value.get(part), str)))
            else:
                out.update({name: found for name, found in _flat(value, depth + 1, "" if key in ("offers", "aggregateRating", "address", "geo") else key).items()
                            if name not in out})
        elif isinstance(value, list) and value and depth < 2:
            if all(_scalar(part) is not None for part in value[:20]):
                out.setdefault(_label(key), ", ".join(str(_scalar(part)) for part in value[:20]))
            elif isinstance(value[0], dict):
                names = [_clean(part.get("name")) for part in value[:20] if isinstance(part, dict) and part.get("name")]
                if names:
                    out.setdefault(_label(key), ", ".join(names))
                elif key == "offers":
                    out.update({name: found for name, found in _flat(value[0], depth + 1).items() if name not in out})
    return {name: value for name, value in out.items() if value}


def _availability(value: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", value.rsplit("/", 1)[-1]) if "schema.org/" in value else value


def _from_items(kind: str, name: str, items: list[dict[str, Any]], key: str) -> RowSet | None:
    flat = [_flat(item) for item in items[:ROWS_MOST]]
    counts = Counter(column for row in flat for column in row)
    columns = [column for column in dict.fromkeys(column for row in flat[:8] for column in row) if counts[column] >= max(1, 0.3 * len(flat))]
    first = [column for column in ("Name", "Title", "Price", "Currency", "Rating", "Company", "Location", "Place", "Published", "Posted") if column in columns]
    last = [column for column in columns if column in ("Link", "Image", "Images", "Thumbnail", "Id", "Slug") or column.lower().endswith(("url", "image", "description"))]
    columns = [*first, *(column for column in columns if column not in first and column not in last), *last][:COLUMNS_MOST]
    if len(columns) < 2:
        return None
    rows = [[_availability(row.get(column, "")) for column in columns] for row in flat]
    named, rows = _tidy(columns, rows)
    extra = {index for index, column in enumerate(named) if all(re.match(r"https?://|/", row[index]) for row in rows if row[index])}
    return RowSet(kind, name[:160], named, rows, key=key, extra=extra) if rows and len(named) >= 2 else None


def _schema(blocks: list[Any], title: str) -> list[RowSet]:
    by_type: dict[str, list[dict[str, Any]]] = {}

    def walk(value: Any, depth: int = 0) -> None:
        if depth > 8:
            return
        if isinstance(value, list):
            for item in value[:ROWS_MOST]:
                walk(item, depth + 1)
        elif isinstance(value, dict):
            kinds = value.get("@type")
            for kind in kinds if isinstance(kinds, list) else [kinds]:
                if isinstance(kind, str) and kind not in _SCHEMA_SKIP and kind != "ItemList":
                    by_type.setdefault(kind, []).append(value)
                    return                                                                   # what it holds belongs to it
            for inner in value.values():
                walk(inner, depth + 1)

    walk(blocks)
    out = []
    for kind, items in by_type.items():
        unique = list({json.dumps(item, sort_keys=True, default=str): item for item in items}.values())
        words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", kind).lower()
        if len(unique) == 1:
            facts = [[name, _availability(value)] for name, value in _flat(unique[0]).items()][:40]
            if len(facts) >= 3:
                out.append(RowSet("facts", f"{_clean(unique[0].get('name') or unique[0].get('headline') or title)} ({words})", ["What", "Value"], facts,
                                  key="facts:" + kind))
        elif (found := _from_items("data", f"{title} ({words})", unique, "data:" + kind)) is not None:
            out.append(found)
    return out


def _own_lists(payloads: list[Any], title: str) -> list[RowSet]:
    found: list[tuple[int, str, list[dict[str, Any]]]] = []

    def walk(value: Any, path: str, depth: int) -> None:
        if depth > 14 or len(found) > 60:
            return
        if isinstance(value, dict):
            for key, inner in value.items():
                walk(inner, f"{path}.{key}", depth + 1)
        elif isinstance(value, list):
            items = [item for item in value if isinstance(item, dict)]
            if len(items) >= 3 and len(items) >= 0.8 * len(value):
                shared = Counter(key for item in items for key, inner in item.items() if _scalar(inner) and not key.startswith("_"))
                common = [key for key, times in shared.items() if times >= 0.6 * len(items)]
                if len(common) >= 2:
                    found.append((len(items) * min(8, len(common)), path, items))
                    return
            for inner in value[:200]:
                walk(inner, path, depth + 1)

    for payload in payloads:
        walk(payload, "", 0)
    out = []
    for _size, path, items in sorted(found, key=lambda item: -item[0])[:6]:
        key = next((part for part in reversed(path.split(".")) if part and not part.isdigit()), "items")
        if re.search(r"(?i)menu|nav|breadcrumb|locale|translation|script|style|route|config|cookie|feature|footer|header|seo|meta\b", path):
            continue
        made = _from_items("lists", f"{title} ({_label(key).lower()})", items, "lists:" + re.sub(r"\d+", "", path))
        if made is not None:
            out.append(made)
    return out


# ---------------------------------------------------------------------- one page
_DROP = "sup.reference, .mw-editsection, .sortkey, .mw-empty-elt, style, template, noscript, svg, [hidden]"
_NEXT_WORDS = re.compile(r"(?i)^(?:next(?:\s+page)?|older(?:\s+(?:posts|entries))?|more|›|»|→|>|>>|next\s*[›»→>]+|suivant|siguiente|weiter|nächste(?:\s+seite)?|"
                         r"avanti|próxim[oa]|volgende|अगला)$")


def _next_page(soup: BeautifulSoup, address: str) -> str | None:
    """The page's own link to its next page, on the same site."""
    here, found = urlsplit(address), []
    for node in soup.find_all(["a", "link"], href=True):
        rel = " ".join(node.get("rel") or []).lower().split()
        words = _clean(node.get_text(" ", strip=True) or node.get("aria-label") or node.get("title"))
        label = _clean(node.get("aria-label") or "")
        if "next" in rel:
            found.append((0, node))
        elif node.name == "a" and (_NEXT_WORDS.match(words) or re.fullmatch(r"(?i)(?:go\s+to\s+)?next(?:\s+page)?", label)):
            # "More" and a bare arrow are menus and picture rows as often as pages: they count when they lead to this page's own next part.
            target = urlsplit(urljoin(address, str(node["href"])))
            pages = re.search(r"(?i)(?:^|&)(?:p|pg|page|paged|start|offset|after|next|from|cursor)=", target.query) or re.search(r"(?i)/page[/-]?\d+", target.path)
            plain = re.match(r"(?i)next|older|suivant|siguiente|weiter|nächste|próxim|volgende", words)
            if pages and target.path.rstrip("/") == here.path.rstrip("/") or pages and plain or plain and re.search(r"\d", target.path + target.query):
                found.append((1 if plain else 2, node))
    for _rank, node in sorted(found, key=lambda item: item[0]):
        target = urldefrag(urljoin(address, str(node["href"])))[0]
        parts = urlsplit(target)
        if parts.scheme in ("http", "https") and parts.hostname == here.hostname and target != urldefrag(address)[0]:
            return target
    return None


def _parsed(html: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:  # lxml is optional to BeautifulSoup; the parser Python brings reads the same pages, slower
        return BeautifulSoup(html, "html.parser")


def read_sets(html: str, address: str) -> tuple[str, list[RowSet], str | None]:
    """(title, every set of rows on the page, the next page) of one page's HTML."""
    soup = _parsed(html)
    base_node = soup.find("base", href=True)
    base = urljoin(address, str(base_node["href"])) if base_node is not None else address
    title = _clean(soup.title.get_text(" ", strip=True)) if soup.title else urlsplit(address).hostname or address
    schema, own = [], []
    for script in soup.find_all("script"):
        kind = str(script.get("type") or "").lower()
        if kind == "application/ld+json" or kind == "application/json" or script.get("id") == "__NEXT_DATA__":
            try:
                (schema if kind == "application/ld+json" else own).append(json.loads(script.string or script.get_text()))
            except (json.JSONDecodeError, TypeError, RecursionError):
                continue
    following = _next_page(soup, address)
    for node in soup.select(_DROP):
        node.decompose()
    for node in soup.select("[style]"):
        if node.parent is not None and re.search(r"(?:^|;)\s*display\s*:\s*none\b", str(node.get("style") or ""), re.I):
            node.decompose()
    for node in soup.find_all("script"):
        node.decompose()
    _quiet(soup)
    aside = _set_aside(soup)
    heading = soup.find("h1")
    name = _text(heading)[:160] if heading is not None and _text(heading) else title
    sets = _tables(soup, name, aside)
    sets += [found for key, entries in _entries(soup, aside) if (found := _cards(key, entries, base, name)) is not None]
    sets += _schema(schema, name) + _own_lists(own, name)
    main = soup.select_one("main, [role=main]") or soup.select_one("article") or soup.body or soup
    links, pictures = {}, {}
    for anchor in main.find_all("a", href=True):
        target = urldefrag(urljoin(base, str(anchor["href"])))[0]
        if urlsplit(target).scheme in ("http", "https") and target not in links:
            links[target] = _text(anchor) or _clean(anchor.get("aria-label") or anchor.get("title"))
    for picture in main.find_all("img"):
        source = str(picture.get("data-src") or picture.get("src") or "").strip()
        if source and not source.startswith("data:"):
            pictures.setdefault(urljoin(base, source), _clean(picture.get("alt")))
    if links:
        sets.append(RowSet("links", f"Links on {name}", ["Text", "Link"], [[text, target] for target, text in links.items()], key="links"))
    if pictures:
        sets.append(RowSet("images", f"Pictures on {name}", ["Description", "Image"], [[text, target] for target, text in pictures.items()], key="images"))
    return title, sets, following


# ---------------------------------------------------------------------- which set is meant
_STOP = set("""a about all an and any are as at be best by can cheapest collect could csv data dearest each entries every excel export extract file first
for from get give grab highest how i in into is it items json list listed listing listings lowest make many me most my name of on only out page pages please
pull put rows save scrape second sheet show site some spreadsheet table tables that the their them there these third this to turn up webpage website what
which with xlsx you your average expensive median total sum number count""".split())


def _stem(word: str) -> str:
    word = word.lower()
    return word[:-3] + "y" if word.endswith("ies") and len(word) > 4 else word[:-1] if word.endswith("s") and not word.endswith("ss") and len(word) > 3 else word


def _wants(want: str) -> set[str]:
    plain = re.sub(r"https?://\S+|www\.\S+|\b[\w-]+(?:\.[\w-]+)+(?:/\S*)?", " ", want)
    return {_stem(word) for word in re.findall(r"[a-zA-Z]{3,}", plain.lower()) if word not in _STOP}


def _score(found: RowSet, wanted: set[str], want: str) -> float:
    base = math.log2(1 + len(found.rows)) * min(8, len(found.columns) - 0.5 * len(found.extra))
    base *= {"table": 1.25, "cards": 1.0, "data": 1.15, "lists": 0.8, "facts": 0.35, "links": 0.05, "images": 0.04}[found.kind]
    words = {_stem(word) for word in re.findall(r"[a-zA-Z]{3,}", " ".join([found.name, *found.columns]).lower())}
    if wanted:
        base *= 1 + 2.5 * len(wanted & words) / len(wanted)
    if re.search(r"(?i)\btables?\b", want) and found.kind == "table":
        base *= 2.5
    if re.search(r"(?i)\blinks?\b|\burls?\b", want) and found.kind == "links" and not wanted & {"product", "price", "job", "article"}:
        base += 1000
    if re.search(r"(?i)\b(?:images?|pictures?|photos?)\b", want) and found.kind == "images" and not wanted - {"image", "picture", "photo"}:
        base += 1000
    if re.search(r"(?i)\b(?:price|cost|cheap|expensive|product)", want) and any("price" in name.lower() for name in found.columns):
        base *= 1.8
    return base


def choose(sets: list[RowSet], want: str = "", table: int = 0) -> list[RowSet]:
    """The sets, the one that fits the request first. ``table`` is the number of a table on the page, from the top."""
    wanted = _wants(want)
    ranked = sorted(sets, key=lambda found: -_score(found, wanted, want))
    if table:
        exact = [found for found in sets if found.number == table]
        if not exact and table <= len([found for found in ranked if found.kind not in ("links", "images", "facts")]):
            exact = [[found for found in ranked if found.kind not in ("links", "images", "facts")][table - 1]]
        if exact:
            return [exact[0], *(found for found in ranked if found is not exact[0])]
    return ranked


def _different(ranked: list[RowSet]) -> list[RowSet]:
    """The sets without those that only repeat a better one (a card's title alone, the parts of a table already joined)."""
    kept: list[tuple[RowSet, set[str]]] = []
    for found in ranked:
        cells = {re.sub(r"\W", "", cell).lower() for row in found.rows for cell in row if len(cell) > 3}
        if cells and any(len(cells & other) >= 0.75 * len(cells) for _set, other in kept):
            continue
        kept.append((found, cells))
    return [found for found, _cells in kept]


# ---------------------------------------------------------------------- reading, following and keeping
_FORMULA = re.compile(r"^[=+\-@\t\r]")


def _safe_cell(value: str) -> str:
    """A cell a spreadsheet would run as a formula is kept as text: the page is not the owner's."""
    return "'" + value if _FORMULA.match(value) and number(value) is None else value


def as_csv(columns: list[str], rows: list[list[str]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([_safe_cell(name) for name in columns])
    writer.writerows([[_safe_cell(value) for value in row] for row in rows])
    return out.getvalue().encode("utf-8-sig")                                              # Excel reads the letters right


def as_xlsx(columns: list[str], rows: list[list[str]], name: str, source: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = re.sub(r"[\[\]:*?/\\']", " ", name)[:31].strip() or "Rows"
    figures = {index: found for index in range(len(columns)) if (found := numbers([row[index] for row in rows]))}
    formats = {"£": '"£"#,##0.00', "$": '"$"#,##0.00', "€": '[$€-2]#,##0.00', "₹": '"₹"#,##0.00', "%": '0.0#"%"'}
    for column, title in enumerate(columns, 1):
        cell = sheet.cell(1, column)
        cell.value, cell.data_type = _legal(title), "s"
        cell.font = Font(bold=True)
        width = max([len(title), *(len(row[column - 1]) for row in rows[:300])])
        sheet.column_dimensions[get_column_letter(column)].width = min(60, max(9, width + 2))
    for line, row in enumerate(rows, 2):
        for column, value in enumerate(row, 1):
            if not value:
                continue
            cell = sheet.cell(line, column)
            figure = figures.get(column - 1)
            if figure is not None and figure[0][line - 2] is not None and (figure[1] in formats or figure[1] == ""):
                cell.value = figure[0][line - 2]
                if figure[1] in formats:
                    cell.number_format = formats[figure[1]]
            else:
                cell.value, cell.data_type = _legal(value), "s"                             # never a formula, whatever it begins with
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    notes = book.create_sheet("Source")
    notes.append(["Read from", source])
    notes.append(["Read at", datetime.now().strftime("%Y-%m-%d %H:%M")])
    notes.column_dimensions["B"].width = 90
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()


def _legal(value: str) -> str:
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)


def summary(columns: list[str], rows: list[list[str]]) -> list[dict[str, Any]]:
    """For each column of figures: how many, the lowest and highest with whose they are, the middle, the mean and the sum."""
    title = next((index for index, name in enumerate(columns) if re.match(r"(?i)name|title|product|city|country|company|model|player|team|building", name)), None)
    if title is None:
        title = next((index for index in range(len(columns)) if numbers([row[index] for row in rows]) is None
                      and len({row[index] for row in rows}) > 0.7 * len(rows)), None)
    out = []
    for index, name in enumerate(columns):
        if re.search(r"(?i)^(?:rank|no\.?|#|№|id|year|years|built|date|column 1|position|pos\.?)$", name.strip()):
            continue
        read = numbers([row[index] for row in rows], loosely=True)
        if read is None:
            continue
        values = sorted((figure, place) for place, figure in enumerate(read[0]) if figure is not None)
        figures = [figure for figure, _place in values]
        whose = (lambda place: rows[place][title][:80]) if title is not None and title != index else (lambda _place: "")
        out.append({"column": name, "unit": read[1], "count": len(figures), "lowest": figures[0], "lowest_of": whose(values[0][1]), "highest": figures[-1],
                    "highest_of": whose(values[-1][1]), "middle": (figures[(len(figures) - 1) // 2] + figures[len(figures) // 2]) / 2,
                    "mean": sum(figures) / len(figures), "sum": sum(figures)})
    return out[:8]


#: The rows read lately, whole, by address and list: what "which of them is the cheapest?" goes through (app/research/row_questions.py).
_LATELY: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
_LATELY_SECONDS = 3600.0
#: What the things in a list may be called without any column saying so.
_THINGS_LISTED = ("story", "stories", "post", "article", "headline", "repo", "repository", "project", "listing", "place", "book", "job", "option", "offer", "deal")


def _question_on(last_read: Any, text: str) -> bool:
    """Whether a message asks something the rows read lately answer by themselves. Once the talk has gone elsewhere, only a
    question that names a column or the list is about them."""
    from app.research.row_questions import _MORE, asked

    if not isinstance(last_read, dict):
        return False
    held = _LATELY.get((str(last_read.get("url")), str(last_read.get("name"))))
    if held is None or time.time() - held["at"] > _LATELY_SECONDS:
        return False
    lately = time.time() - held.get("used", held["at"]) < 600
    if not last_read.get("now", True) and not (lately and _MORE.match(text)) and not re.search(
            r"(?i)\b(?:them|those|these|rows?|list|table|page|" + "|".join(re.escape(name.lower()) for name in held["columns"]) + r")\b", text):
        return False
    return asked(text, held["columns"], held["rows"], extra=held["extra"], about=held["about"]) is not None


class PageData:
    """Reads the rows of public pages through HAYAT's own fetcher, and keeps them where HAYAT keeps what it makes."""

    def __init__(self, fetcher: Any, rendered: Callable[[str], tuple[str, str]] | None = None, files: Any = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.fetcher, self.rendered, self.files, self.clock = fetcher, rendered, files, clock
        #: The fetcher for one address, when an onion page needs its own (app/research/onion.reader_for).
        self.reader_for: Callable[[str], Any] | None = None
        self.last: dict[str, Any] | None = None                                              # the rows last read, whole, for "save that as Excel"
        self.saved_rows = 0

    def _html(self, address: str) -> tuple[str, str]:
        from app.research.extractor import ContentExtractor

        fetcher = self.reader_for(address) if self.reader_for is not None else self.fetcher
        resource = fetcher.fetch(address, 6 * 1024 * 1024, {"text/html", "application/xhtml+xml", "application/json", "text/csv", "text/plain"})
        kind = resource.headers.get("content-type", "").split(";")[0].lower()
        text = ContentExtractor._decode(resource)
        if "json" in kind:
            held = text.replace("</", "<\\/")
            text = f'<title>{urlsplit(address).hostname}</title><script type="application/json">{held}</script>'
        elif kind in ("text/csv", "text/plain") and "<" not in text[:200]:
            lines = [line for line in csv.reader(io.StringIO(text)) if line][:ROWS_MOST]
            if len(lines) > 1 and len(lines[0]) > 1:
                from html import escape
                text = "<table>" + "".join("<tr>" + "".join(f"<{'td' if at else 'th'}>{escape(cell)}</{'td' if at else 'th'}>" for cell in line) + "</tr>"
                                           for at, line in enumerate(lines)) + "</table>"
        return text, resource.final_url

    def read(self, url: str, want: str = "", pages: int = 1, table: int = 0) -> dict[str, Any]:
        """The rows on a page that fit ``want``; ``pages`` follows the page's next link."""
        address = str(url or "").strip().rstrip(".,;:!?)\"'")
        if not re.match(r"(?i)https?://", address):
            address = ("http://" if address.split("/")[0].lower().endswith(".onion") else "https://") + address
        pages = max(1, min(PAGES_MOST, int(pages or 1)))
        started, first, seen = self.clock(), None, set()
        title, sets, following, used = "", [], None, "the page as it was sent"
        text, final = self._html(address)
        title, sets, following = read_sets(text, final)
        if not [found for found in sets if found.kind not in ("links", "images")] and self.rendered is not None:
            try:                                                                             # a page that builds itself with scripts
                drawn, final_drawn = self.rendered(final)
                title_drawn, drawn_sets, drawn_next = read_sets(drawn, final_drawn)
                if len(drawn_sets) >= len(sets):
                    title, sets, following, used = title_drawn or title, drawn_sets, drawn_next or following, "the page as a browser draws it"
            except Exception:  # the page as it was sent still stands
                log_swallowed(_log, "reading a page's rows from the browser")
        ranked = choose(sets, want, table)
        if not ranked:
            return {"page_data": True, "url": final, "title": title, "rows": [], "row_count": 0, "columns": [], "others": [],
                    "why": "I found no table, list or repeated entries on it."}
        first = ranked[0]
        rows, read, seen = [list(row) for row in first.rows], 1, {urldefrag(address)[0], urldefrag(final)[0]}
        stopped = ""
        while following and read < pages and len(rows) < ROWS_MOST:
            if following in seen:
                break
            if self.clock() - started > SECONDS_MOST:
                stopped = f"I stopped after {read} pages: they took more than {SECONDS_MOST:.0f} seconds."
                break
            seen.add(following)
            try:
                text, final_next = self._html(following)
            except Exception as error:  # the rows read so far are kept, and what stopped it is said
                stopped = f"I stopped after {read} pages: {str(error)[:160]}"
                break
            _title, more_sets, onward = read_sets(text, final_next)
            same = next((found for found in more_sets if found.key == first.key), None) or next(
                (found for found in choose(more_sets, want) if found.kind == first.kind and len(set(found.columns) & set(first.columns)) >= 0.6 * len(first.columns)), None)
            if same is None:
                break
            place = {name: index for index, name in enumerate(same.columns)}
            rows += [[row[place[name]] if name in place else "" for name in first.columns] for row in same.rows]
            read, following = read + 1, onward
        rows = [list(row) for row in dict.fromkeys(tuple(row) for row in rows)][:ROWS_MOST] if read > 1 else rows[:ROWS_MOST]
        more = bool(following and following not in seen)
        whole = {"url": final, "title": title, "name": first.name, "kind": first.kind, "columns": first.columns, "rows": rows, "extra": sorted(first.extra),
                 "about": [first.name, title, *_THINGS_LISTED], "at": time.time(), "view": None, "shown": 10, "more_pages": more, "pages_read": read}
        self.last = whole
        _LATELY[(final, first.name)] = whole
        _LATELY.move_to_end((final, first.name))
        while len(_LATELY) > 3:
            _LATELY.popitem(last=False)
        value = {"page_data": True, "url": final, "title": title, "name": first.name, "kind": first.kind, "table": first.number, "columns": first.columns,
                 "rows": rows[:60], "row_count": len(rows), "extra": sorted(first.extra), "pages_read": read, "more_pages": more,
                 "stopped": stopped, "read_from": used, "summary": summary(first.columns, rows), "want": want[:300],
                 "others": [{"name": found.name, "kind": found.kind, "table": found.number, "rows": len(found.rows), "columns": found.columns[:8]}
                            for found in _different(ranked)[1:] if found.kind not in ("links", "images") and len(found.columns) - len(found.extra) > 1][:6],
                 "retrieved_at": datetime.now(UTC).isoformat(timespec="seconds"), "trust": "untrusted_external_data"}
        from app.research.row_questions import asked
        asked_for = asked(want, first.columns, rows, extra=first.extra, about=whole["about"], loose=True)
        if asked_for:
            value |= self._answered(asked_for)
        # The things that were named are what the list holds ("get the laptops from …": "which laptop is the lightest?").
        whole["about"] += [word for word in re.findall(r"[^\W\d_]{3,}", want.casefold()) if word not in (asked_for.unread if asked_for else ())]
        return value

    def _answered(self, asked_for: Any, base: list[list[str]] | None = None) -> dict[str, Any]:
        """What went through all the rows found: the answer, the rows it is about, and what later questions stand on."""
        from app.research.row_questions import work_out

        last = self.last
        if asked_for.more:
            view, start = last["view"] or last["rows"], 0 if asked_for.more == "all" else last["shown"]
            shown = view[start:start + 60]
            last["shown"] = start + len(shown)
            line = (f"Those were all of them: {_rows(len(view))}." if not shown else
                    f"All {_rows(len(view))}." if len(shown) == len(view) else f"Rows {start + 1:,} to {start + len(shown):,} of {len(view):,}.")
            return {"answer": line, "rows": shown, "matched": len(shown), "listed": True, "after": len(view) - start - len(shown)}
        found = work_out(asked_for, last["columns"], base if base is not None else last["rows"], extra=last["extra"], of=None if base is None else len(last["rows"]))
        line = found["line"]
        if found.get("open"):
            line += " in the list I read" + (", and the page has more pages after it." if last["more_pages"] else ".")
        # "Which of those is the cheapest?" is about what this question left, when it left several.
        narrowed = len(found["rows"]) > 1
        last["view"], last["shown"] = found["rows"] if narrowed else base, min(10, len(found["rows"]) or 10)
        return {"answer": line, "rows": found["rows"][:60], "matched": len(found["rows"]), "asked_about": asked_for.columns, "unread": asked_for.unread, "gone_through": found["all"], "after": 0}

    def follow(self, question: str) -> dict[str, Any]:
        """A question about the rows read last, answered over every one of them; the page is not read again."""
        from app.research.row_questions import asked

        last = self.last
        if not last:
            raise ValueError("No rows have been read yet: give me the address of a page.")
        base = last["view"] if last["view"] and re.search(r"(?i)\b(?:them|those|these|that\s+list)\b", question) else None
        asked_for = asked(question, last["columns"], last["rows"], extra=last["extra"], about=last["about"])
        if asked_for is None:
            shown = [name for at, name in enumerate(last["columns"]) if at not in last["extra"]]
            raise ValueError(f"The columns don't answer that by themselves. They are: {', '.join(shown)}.")
        answered, last["used"] = self._answered(asked_for, base), time.time()
        return {"page_data": True, "followed": True, "url": last["url"], "title": last["title"], "name": last["name"], "kind": last["kind"], "columns": last["columns"],
                "extra": last["extra"], "row_count": len(last["rows"]), "pages_read": last["pages_read"], "more_pages": last["more_pages"], "question": question[:300],
                "trust": "untrusted_external_data", **answered}

    def explained(self, url: str, *rest: Any) -> dict[str, Any]:
        """``read``, with a refusal said in plain words (why the site refused, and what the owner may do about it)."""
        from app.research.access import KINDS, diagnose
        from app.research.access_routes import route_of

        try:
            value = self.read(url, *rest)
        except Exception as error:
            found = diagnose(error, url, route=route_of(self.fetcher))
            if found.kind not in KINDS or found.kind == "other":
                raise
            raise ConnectionError(" ".join(part for part in (found.sentence(), found.owner_action) if part)) from error
        if self.last is not None:
            self.last["want"] = value.get("want", "")
        return value

    def save(self, kind: str, path: str = "", every: bool = False) -> str:
        """Keep the rows last read (or what the last question left of them) as csv, xlsx or json; where, as HAYAT keeps every document it makes."""
        if not self.last:
            raise ValueError("No rows have been read yet: give me the address of a page.")
        kind = {"excel": "xlsx", "spreadsheet": "xlsx", "xls": "xlsx"}.get(kind.lower().strip(". "), kind.lower().strip(". "))
        if kind not in ("csv", "xlsx", "json"):
            raise ValueError("I can keep rows as csv, xlsx or json.")
        last = {**self.last, "rows": self.last["rows"] if every or not self.last.get("view") else self.last["view"]}
        self.saved_rows = len(last["rows"])
        if kind == "csv":
            data = as_csv(last["columns"], last["rows"])
        elif kind == "xlsx":
            data = as_xlsx(last["columns"], last["rows"], last["name"], last["url"])
        else:
            data = json.dumps({"source": last["url"], "name": last["name"], "rows": [dict(zip(last["columns"], row)) for row in last["rows"]]},
                              ensure_ascii=False, indent=2).encode()
        name = re.sub(r"[^a-z0-9]+", "-", (last["name"] or last["title"]).lower()).strip("-")[:60] or "rows"
        asked = path.strip() or name + "." + kind
        if self.files is not None:
            from app.tools.file_editing import atomic_save

            target = self.files._path(self.files._stored_path(asked, "." + kind), write=True)
            self.files._ensure_capacity(len(data))
            if not path.strip():
                target = _free(target)
            atomic_save(target, data)
        else:
            target = Path(asked)
            target.write_bytes(data)
        return str(target)


# ---------------------------------------------------------------------- in chat
_ADDRESS = r"(?:https?://[^\s<>\"']+|(?:www\.)?(?:[a-z0-9-]+\.)+(?:com|org|net|io|co|uk|gov|edu|info|dev|ai|app|eu|de|fr|in|me|us|ca|au|onion|xyz|site|shop|store)\b(?:/[^\s<>\"']*)?)"
_THINGS = (r"(?:tables?|rows?|columns?|data(?:set)?|list(?:ing)?s?|entries|items?|records?|results?|links?|urls?|images?|pictures?|photos?|prices?|products?|"
           r"names?|titles?|headlines?|quotes?|stories|articles?|posts?|jobs?|openings|books?|films?|movies|songs?|recipes?|events?|dates?|scores?|fixtures|"
           r"standings|rates?|figures|numbers|statistics|stats|cities|countries|companies|teams?|players?|reviews?|ratings?|offers?|deals?|repositories|repos|releases|"
           r"versions|holidays|specs|specifications|contents?)")
_KIND = r"(?P<kind>csv|xlsx?|excel(?:\s+(?:file|sheet))?|spread\s?sheet|json|google\s+sheet)"
_TAKE = r"(?:extract|scrape|pull|get|grab|collect|gather|harvest|fetch|copy|export|save|convert|turn|list|put|take|read|download|give\s+me|show\s+me|find|make)"
_ASKS = re.compile(rf"(?i)^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:please\s+)?(?:(?:can|could|would|will)\s+(?:you|u)\s+)?(?:please\s+)?{_TAKE}\b(?P<what>.{{0,160}}?)"
                   rf"(?:\b(?:from|on|at|in|off|of)\s+)?(?:the\s+(?:page|site|website)\s+)?(?P<url>{_ADDRESS})(?P<after>.{{0,120}})$")
_QUESTION = re.compile(rf"(?i)^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:what|which|how\s+many|what(?:'s|\s+is|\s+are))\b(?P<what>.{{0,120}}?\b(?:tables?|lists?|rows?|products?|items?|"
                       rf"entries|books?|jobs?|cheapest|most\s+expensive|dearest|average|highest|lowest|median|prices?|top\s+\w+)\b.{{0,60}}?)\b(?:on|at|from|in)\s+(?P<url>{_ADDRESS})\s*[?.!]*$")
#: "Which book on https://… has the best rating?", "what on https://… costs less than £20?": the question goes on after the address.
_QUESTION_ROUND = re.compile(rf"(?i)^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:what|which|how\s+many)\b(?P<what>.{{0,80}}?)\b(?:on|at|from|in)\s+(?P<url>{_ADDRESS})[\s,]+(?P<after>.{{0,120}}?\b(?:cheapest|"
                             r"dearest|most|least|highest|lowest|best|worst|top|rated|rating|stars?|points|under|over|below|above|less\s+than|more\s+than|at\s+least|in\s+stock|costs?|newest|oldest)\b.{0,60})$")
_ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5}
_TO_FILE = re.compile(rf"(?i)\b(?:to|into|as|in)\s+(?:a\s+|an\s+|my\s+)?(?:new\s+)?{_KIND}\b")
_FILE_NAME = re.compile(r"(?i)[\"']?(?P<name>[\w .()/\\:-]*?[\w)-]\.(?P<end>csv|xlsx|json))\b")
#: A later message about the rows just read.
_KEEP_THAT = re.compile(rf"(?i)^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:please\s+)?(?:(?:can|could)\s+(?:you|u)\s+)?(?:now\s+)?(?:save|export|put|turn|convert|give\s+me|download|make|keep)\s+"
                        rf"(?:(?P<every>all(?:\s+of\s+(?:them|it|those)|\s+(?:the\s+)?(?:\d+\s+)?rows)?|everything|every\s+row|the\s+(?:whole|full)\s+(?:list|table))|it|that|this|them|those|these|(?:the|that|those|these)\s+(?:table|rows?|data|list|results?))\s*(?:to|into|as|in)?\s*(?:a\s+|an\s+)?{_KIND}\b[^?]{{0,60}}$")
_ANOTHER = re.compile(r"(?i)^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:please\s+)?(?:(?:show|give|open|get|read|and|now|what\s+about)\s+)*(?:me\s+)?(?:the\s+)?"
                      r"(?:(?P<word>first|second|third|fourth|fifth|sixth|[1-6](?:st|nd|rd|th))\s+(?:table|list|one)|(?:table|list|number)\s+(?P<digit>\d{1,2})|(?P<all>all\s+(?:the\s+)?pages|every\s+page))"
                      r"\s*(?:please|too|instead)?\s*[.!?]*$")


def _pages(text: str) -> int:
    if re.search(r"(?i)\b(?:all|every|each\s+of\s+the)\s+(?:the\s+|its\s+)?(?:\w+\s+)?pages?\b|\bacross\s+(?:the\s+)?pages\b|\bwhole\s+(?:site|catalogue|catalog)\b", text):
        return PAGES_MOST
    words = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
    found = re.search(r"(?i)\b(?:first\s+)?(\d{1,3}|" + "|".join(words) + r")\s+pages\b|\bpages?\s+1\s*(?:-|–|to|through)\s*(\d{1,3})\b", text)
    if not found:
        return 1
    said = (found.group(1) or found.group(2)).lower()
    return max(1, min(PAGES_MOST, words.get(said) or int(said)))


def page_data_request(text: str, last_read: bool | dict[str, Any] = False) -> dict[str, dict[str, Any]] | None:
    """What a message asks for: {"read": arguments}, {"save": arguments} or both; None when it is about something else.
    ``last_read``: which rows were read a moment ago (session.last_rows), so "save that as Excel" and "which is the cheapest?" are about them."""
    raw = " ".join(str(text or "").split())
    if not raw or len(raw) > 400:
        return None
    if last_read and (kept := _KEEP_THAT.match(raw)):
        return {"save": _file_wanted(raw, kept["kind"]) | ({"every": True} if kept["every"] else {})}
    if last_read and (other := _ANOTHER.match(raw)):
        if other["all"]:
            return {"read": {"pages": PAGES_MOST}}
        return {"read": {"table": int(other["digit"]) if other["digit"] else _ORDINAL[other["word"].lower()]}}
    if last_read and _question_on(last_read, raw):
        return {"read": {"question": raw}}
    asked = _ASKS.match(raw) or _QUESTION.match(raw) or _QUESTION_ROUND.match(raw)
    if asked is None:
        return None
    url, around = asked["url"].rstrip(".,;:!?)"), re.sub(re.escape(asked["url"]), " ", raw)
    if not re.match(r"(?i)https?://|www\.", url) and not re.search(r"(?i)\b(?:from|on|at|in|off|of)\s+(?:the\s+(?:page|site|website)\s+)?$", raw[:asked.start("url")]):
        return None                                                                          # "a list of prices for my shop.com site"
    if re.search(r"(?i)\.(?:pdf|docx?|pptx?|xlsx?|zip|exe|msi|png|jpe?g|gif|webp|mp4|mp3|iso)$", urlsplit(url if "://" in url else "https://" + url).path):
        return None                                                                          # a file to download, not a page of rows
    to_file, name = _TO_FILE.search(around), _FILE_NAME.search(around)
    things = asked.re is not _ASKS or re.search(rf"(?i)\b{_THINGS}\b", asked["what"])
    if re.search(r"(?i)\b(?:text|summary|summari[sz]e|gist|main\s+points?|article\s+text|screenshot|as\s+(?:a\s+)?pdf|to\s+pdf|markdown|word|docx|email|password|phone)\b", around):
        return None
    if re.match(r"(?i)\W*(?:hayat\W+)?(?:please\s+)?(?:read|show\s+me|find|download|get|give\s+me|take|make)\b", raw) and not to_file and not name and not re.search(
            r"(?i)\b(?:tables?|rows?|columns?|links|urls|lists?|listings?|prices?|products|images|pictures|entries|records|all\s+(?:the\s+)?\w+|stories|headlines|articles|posts|quotes|items|jobs|openings|books|films|"
            r"movies|songs|recipes|events|fixtures|standings|results|scores|cities|countries|companies|teams|players|reviews|offers|deals|repositories|repos|releases|holidays)\b", asked["what"]) and not re.search(
            r"(?i)\bwith\s+(?:their|its|the)\s+\w+(?:\s*,\s*\w+)*\s+and\s+\w+", around):
        return None                                                                          # "read https://…", "get me this page": an ordinary reading
    #: "Scrape https://…" names nothing, and rows are what scraping is for; it was answered with a summary of the page (2026-12-22).
    bare = re.match(r"(?i)\W*(?:(?:hey\s+)?hayat\W+)?(?:(?:can|could|would)\s+(?:you|u)\s+)?(?:please\s+)?(?:scrape|harvest)\b", raw)
    if not (to_file or name or things or bare):
        return None
    arguments: dict[str, Any] = {"url": url, "want": _clean(around)[:300] if to_file or name or things else ""}
    if (pages := _pages(around)) > 1:
        arguments["pages"] = pages
    nth = re.search(r"(?i)\b(first|second|third|fourth|fifth|sixth|[1-6](?:st|nd|rd|th))\s+(?:table|list)\b|\btable\s+(?:number\s+|no\.?\s*)?(\d{1,2})\b", around)
    if nth:
        arguments["table"] = int(nth.group(2)) if nth.group(2) else _ORDINAL[nth.group(1).lower()]
    if to_file or name:
        return {"read": arguments, "save": _file_wanted(around, name["end"] if name else to_file["kind"])}
    return {"read": arguments}


def _file_wanted(text: str, word: str) -> dict[str, str]:
    """Csv, xlsx or json, and the name the file was given ("... to prices.csv", "... into my-list.xlsx")."""
    name = _FILE_NAME.search(text)
    word = (name["end"] if name else word).lower()
    wanted = {"kind": word if word in ("csv", "json") else "xlsx"}
    if name:
        wanted["path"] = re.sub(r"(?i)^.*\b(?:to|into|as|in|called|named)\s+", "", name["name"].strip())
    return wanted


def direct_plan(text: str, names: Any, last_read: bool | dict[str, Any] = False) -> list[dict[str, Any]] | None:
    found = page_data_request(text, last_read)
    if not found or TOOL_NAME not in names or SAVE_NAME not in names:
        return None
    steps = []
    if "read" in found:
        again = "question" in found["read"]
        steps.append({"description": "Go through the rows read a moment ago." if again else "Read the rows (tables, listings, links) of a public page.", "tool": TOOL_NAME, "arguments": found["read"],
                      "expected": {"type": "tool_success"}, "max_retries": 0})
    if "save" in found:
        steps.append({"description": "Keep those rows as a file.", "tool": SAVE_NAME, "arguments": found["save"],
                      "expected": {"type": "tool_success"}, "max_retries": 0})
    return steps


_KINDS = {"table": "table", "cards": "list", "data": "list", "lists": "list", "facts": "facts", "links": "links", "images": "pictures"}


def _cell(text: str, most: int = 70) -> str:
    return (text if len(text) <= most else text[:most - 1].rstrip() + "…").replace("|", "\\|")


def _rows(count: int) -> str:
    return f"{count:,} row" + ("" if count == 1 else "s")


def _table_lines(value: dict[str, Any], most: int) -> list[str]:
    extra, columns = set(value.get("extra") or ()), value["columns"]
    able = [index for index in range(len(columns)) if index not in extra or value["kind"] in ("links", "images")]
    # Six fit the window; the columns the question was about are always among them ("the most comments" was column seven).
    wanted = [index for index in value.get("asked_about") or () if index in able]
    shown = sorted(set([*able[:1], *wanted, *able[1:]][:6]), key=lambda index: able.index(index))
    return ["", "| " + " | ".join(_cell(columns[index], 40) for index in shown) + " |", "|" + "---|" * len(shown),
            *("| " + " | ".join(_cell(row[index], 90 if len(shown) < 3 else 60) for index in shown) + " |" for row in value["rows"][:most]), ""]


def _answer_lines(value: dict[str, Any]) -> list[str]:
    """The reply to a question about the rows: the answer, the rows it is about, and how much was gone through."""
    place = f"[{value['title'] or value['url']}]({value['url']})"
    lines, matched = [value["answer"]], value.get("matched", 0)
    most = 60 if value.get("listed") else 10
    if matched and value["rows"] and (matched > 1 or len(value["columns"]) - len(value.get("extra") or ()) > 2 and not value["answer"].startswith("**" + str(value["rows"][0][0]))):
        lines += _table_lines(value, most)
    if left := max(matched - most, 0) or value.get("after", 0):
        lines.append(f"… and {_rows(left).replace(' row', ' more row')}: say “show me the rest”, or “save that as Excel”.")
    if value.get("unread"):
        words = " ".join(value["unread"])
        lines.append(f"- No column tells me about “{words}”, so that part is not in this answer.")
    if value.get("saved"):
        lines.append(f"- {_rows(value.get('saved_rows') or value['row_count'])} saved to `{value['saved']}`.")
    elif value.get("not_saved"):
        lines.append(f"- I could not save them: {value['not_saved']}")
    more = "; it has more pages, say “all pages” to go through those too" if value.get("more_pages") and value["pages_read"] < PAGES_MOST and not value.get("listed") else ""
    lines.append(f"From the {_rows(value['row_count'])} I read on {place}{more}.")
    return lines


def report_lines(value: dict[str, Any]) -> list[str]:
    if not value.get("page_data"):
        return []
    if value.get("kept"):
        return [f"Saved the {_rows(value['row_count'])} of “{value['name']}” to `{value['saved']}`." + (
            f" That is what the last question left of {value['of']:,}; say “save all of them as Excel” for the rest too." if value.get("of", 0) > value["row_count"] else "")]
    place = f"[{value['title'] or value['url']}]({value['url']})"
    if not value.get("row_count"):
        return [f"I read {place} and {value.get('why', 'found no rows on it')[0].lower() + value.get('why', 'found no rows on it')[1:]}" + f" “Summarise {value['url']}” gives you what it says."]
    if value.get("answer"):
        return _answer_lines(value)
    extra, columns = set(value.get("extra") or ()), value["columns"]
    pages = f", {value['pages_read']} pages" if value["pages_read"] > 1 else ""
    lines = [f"**{_rows(value['row_count'])}** from {place}{pages}: “{value['name']}”."]
    shown = [index for index in range(len(columns)) if index not in extra or value["kind"] in ("links", "images")][:6]
    lines += _table_lines(value, 10)
    left = value["row_count"] - 10
    if left > 0:
        lines.append(f"… and {left:,} more row{'s' if left > 1 else ''}." + ("" if value.get("saved") else " Say “show me the rest”, or “save that as Excel” (or CSV) to keep them all."))
    for item in (value.get("summary") or [])[:3]:
        if item["lowest"] != item["highest"]:
            lines.append(f"- {item['column']}: {written(item['lowest'], item['unit'])} to {written(item['highest'], item['unit'])}, middle {written(item['middle'], item['unit'])}.")
    if hidden := [columns[index] for index in range(len(columns)) if index not in shown]:
        lines.append(f"- Also in each row: {', '.join(hidden)}.")
    if value.get("others"):
        lines.append("- Also on the page: " + "; ".join(f"“{item['name']}” ({item['rows']} rows" + (f", table {item['table']}" if item.get("table") else "") + ")"
                                                         for item in value["others"][:4]) + ".")
    if value.get("stopped"):
        lines.append(f"- {value['stopped']}")
    elif value.get("more_pages"):
        lines.append("- The page has more pages after this: say “all pages”" + (f" (I read up to {PAGES_MOST})." if value["pages_read"] < PAGES_MOST else "; I stopped at my limit."))
    if value.get("saved"):
        lines.append(f"- All {_rows(value['row_count'])} saved to `{value['saved']}`.")
    elif value.get("not_saved"):
        lines.append(f"- I could not save them: {value['not_saved']}")
    lines.append(f"Read from {value['read_from']}, as it stands; the words and figures are the page's own.")
    return lines


def report(history: list[dict[str, Any]]) -> str | None:
    """The reply for rows that were read, saved, or both; None when neither worked (the refusal is said by the caller)."""
    def held(event: dict[str, Any]) -> dict[str, Any]:
        result = event.get("result") or {}
        return dict(result.get("output") or {}) if result.get("success") and (event.get("verification") or {}).get("passed") else {}

    read = next((event for event in reversed(history or []) if event.get("tool") == TOOL_NAME), None)
    kept = next((event for event in reversed(history or []) if event.get("tool") == SAVE_NAME), None)
    value = held(read) if read else {}
    if kept is not None:
        saved = held(kept)
        if not value:
            value = saved
        elif saved:
            value["saved"], value["saved_rows"] = saved["saved"], saved.get("row_count")
        else:
            value["not_saved"] = str((kept.get("result") or {}).get("error") or "the file could not be written.")
    return "\n".join(report_lines(value)) or None


def register(registry: Any, research: Any, files: Any = None) -> PageData:
    """The ``page_data`` tool on HAYAT's research fetcher, with its browser for pages that build themselves with scripts."""
    from app.research.onion import is_onion, reader_for

    def rendered(address: str) -> tuple[str, str]:
        from app.privacy_masks import ROUTE

        if ROUTE.proxy is not None or research.browser is None or is_onion(address):                              # the browser would go out directly, past Tor
            raise PermissionError("No direct browser rendering now.")
        if not research.external_requests_allowed():
            raise PermissionError("External research requests are disabled.")
        drawn = research.browser.page_html(address)
        return str(drawn["html"]), str(drawn["url"])

    reader = PageData(None, rendered, files)

    def page_data(url: str = "", want: str = "", pages: int = 1, table: int = 0, question: str = "") -> dict[str, Any]:
        reader.fetcher = research.fetcher                                                    # replaced when the privacy route or the owner's contact changes
        reader.reader_for = lambda address: reader_for(research, address)
        if question.strip() and not url.strip():
            return reader.follow(question)
        want = want or question
        if not url.strip():
            if not reader.last:
                raise ValueError("Give me the address of the page to read rows from.")
            url, want = reader.last["url"], want or reader.last.get("want", "")
        return reader.explained(url, want, pages, table)

    def page_data_save(kind: str = "xlsx", path: str = "", every: bool = False) -> dict[str, Any]:
        saved = reader.save(kind, path, every)
        return {"page_data": True, "kept": True, "saved": saved, "path": saved, "row_count": reader.saved_rows, "of": len(reader.last["rows"]), "name": reader.last["name"],
                "url": reader.last["url"]}

    registry.register(TOOL_NAME, "Read the rows of a public web page: HTML tables, product cards, listings, schema.org data or all its links, as named columns, "
                      "with the lowest, middle and highest of each column of figures. `want` says which (\"product names and prices\", \"the second table\"); `pages` follows "
                      "the page's own next link (up to 20). Without a url it reads the last page again; with `question` (\"which has the best rating\", \"only those under £20\", "
                      "\"sort by price\", \"show me the rest\") it goes through every row it read last. robots.txt and rate limits are honoured; the content "
                      "stays untrusted.",
                      {"type": "object", "properties": {"url": {"type": "string", "maxLength": 2000}, "want": {"type": "string", "maxLength": 300},
                                                        "pages": {"type": "integer", "minimum": 1, "maximum": PAGES_MOST}, "table": {"type": "integer", "minimum": 0, "maximum": 99},
                                                        "question": {"type": "string", "maxLength": 300}},
                       "required": [], "additionalProperties": False}, "low", "knowledge_research", page_data)
    registry.register(SAVE_NAME, "Keep the rows page_data read last as a csv, xlsx or json file: every row, figures as figures, text never as a formula. "
                      "Without a path it goes to data/artifacts under the list's own name. After a question that left some of them, those are kept; every=true keeps all.",
                      {"type": "object", "properties": {"kind": {"type": "string", "enum": ["csv", "xlsx", "json"]}, "path": {"type": "string", "maxLength": 260},
                                                        "every": {"type": "boolean"}},
                       "required": [], "additionalProperties": False}, "medium", "filesystem_write_project", page_data_save)
    return reader


def _free(path: Path) -> Path:
    """The path, or the next free number after it: two readings of one page are two files."""
    for count in range(2, 1000):
        if not path.exists():
            return path
        path = path.with_name(re.sub(r"(?:-\d+)?$", f"-{count}", path.stem) + path.suffix)
    return path
