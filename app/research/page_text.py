"""A web page's own text, author and dates, as a reader would take them from it.

What HAYAT researched and answered from was the page with a space put between every two pieces of markup and none of its
structure (measured on thirty public pages, 2026-12-22): "$ 19 . 99", "H 2 O", "10 6 cells" for 10⁶, a table's cells run
together, an example's lines and indentation gone, "{'@type': 'Person', 'name': ...}" as an author, the moment of the
request as the day a page was last changed, and of a front page made of many <article> cards only the first one.

* ``main_part``: the part that is the page: its main element, or its one big article; a page of cards is all of them.
* ``without_side_parts``: menus, share buttons, cookie notices and link lists inside that part, by their role, their name
  and how much of them is links; never a part that holds much of the text.
* ``reading_text``: the text line by line as it is laid out: inline markup joins as it is written, blocks part, the cells
  of a data table are kept apart by " | ", code keeps its lines, a power is 10^6.
* ``author_of``, ``published_of``, ``updated_of``: from the page's metadata, its structured data (names looked up in the
  graph) and, last, what stands beside the headline. A date the web server gives is marked as the server's.
"""
from __future__ import annotations

import re
from typing import Any, Iterable

from bs4 import BeautifulSoup, NavigableString, Tag

_BLOCKS = frozenset(
    "p li div section article h1 h2 h3 h4 h5 h6 tr pre blockquote figcaption figure caption table thead tbody tfoot ul ol dl dt dd header aside main address details "
    "summary hr legend option fieldset center body html form".split())
#: Markup inside a word or a sentence: what stands before and after it is joined as it is written.
_FLOWING = frozenset("b i em strong u s small mark abbr sup sub code kbd samp var big tt font ins del dfn q cite wbr bdi bdo ruby rt rp".split())
_KEEPS_LINES = frozenset({"pre", "textarea"})
#: A space that must survive the clean-up of lines: the indentation of code.
_HARD = "\ue000"
_UNIT = re.compile(r"(?:\d|\)|\b(?:[munpfkMGTcd]?(?:m|s|g|L|l|J|N|K|V|A|W|Pa|Hz|mol)|ft|in|yd|mi|[a-zA-Z]))$")


def _words(node: Any) -> int:
    return len(node.get_text(" ").split())


# ---------------------------------------------------------------------- the part that is the page
def main_part(soup: BeautifulSoup) -> Any:
    """The element that holds the page's own content."""
    body = soup.body or soup
    whole = _words(body)
    mains = [node for node in soup.select("main,[role=main]") if not node.find_parent("main")]
    if mains:
        best = max(mains, key=_words)
        if _words(best) >= 40 or _words(best) >= .3 * whole:
            return best
    articles = [node for node in soup.select("article") if not node.find_parent("article")]
    if articles:
        sizes = sorted((_words(node) for node in articles), reverse=True)
        best = max(articles, key=_words)
        # One article and its teasers, or a page of cards: a front page was read as its first card alone.
        if len(articles) == 1 or sizes[0] >= 3 * sizes[1]:
            if sizes[0] >= 40 or sizes[0] >= .3 * whole:
                return best
    return body


_SIDE = re.compile(
    r"(?i)(?:^|[-_\s])(?:cookies?|consent|gdpr|ccpa|newsletter|sign-?up|subscrib\w*|share|sharing|social|breadcrumbs?|related|recommended|recirc\w*|promos?|advert\w*|ads?|sponsor\w*|"
    r"side-?bar|pagination|pager|toolbar|skip|menu|nav|navbar|navigation|toc|contents|feedback|survey|comments?|banner|popup|modal|masthead)(?:$|[-_\s])")
#: Says little by itself: some sites build the whole page of "widgets" (BBC Learning English was read as two words, 2026-12-22).
_MAYBE_SIDE = re.compile(r"(?i)(?:^|[-_\s])widgets?(?:$|[-_\s])")
_SIDE_ROLES = frozenset({"navigation", "search", "contentinfo", "dialog", "alertdialog", "menu", "menubar", "toolbar", "complementary", "banner", "tablist"})


def without_side_parts(main: Any) -> None:
    """Take menus, notices and link lists out of the page's part (in place)."""
    whole = max(1, _words(main))
    for by_name in (True, False):
        parts, taken, gone = [], set(), 0
        for node in main.find_all(True):
            if node.name in ("html", "body", "main") or any(id(outer) in taken for outer in node.parents):
                continue
            role = str(node.get("role") or "").lower()
            called = " ".join([*(node.get("class") or []), str(node.get("id") or "")]) if by_name else ""
            side = node.name in ("nav", "aside") or role in _SIDE_ROLES or node.get("aria-modal") == "true" or bool(_SIDE.search(called))
            maybe = not side and bool(_MAYBE_SIDE.search(called))
            if not (side or maybe) or node.name in ("h1", "h2", "h3", "p", "a", "span", "pre", "table", "tr", "td", "th", "article"):
                continue
            size = _words(node)
            linked = sum(_words(link) for link in node.find_all("a"))
            # A side part is small or made of links. One that holds a good part of the text is the text, whatever it is called.
            if (gone + size > .5 * whole and size > 40) or not (linked > .5 * size or (side and (size < 30 or node.name == "nav"))):
                continue
            gone += size
            taken.add(id(node))
            parts.append(node)
        if whole - gone >= 40 or whole - gone >= .3 * whole:                                # otherwise hardly anything is left: the names lied, and only real menus go
            break
    for node in parts:
        node.decompose()


# ---------------------------------------------------------------------- the text
def _data_table(table: Any) -> bool:
    return (table.find("th") is not None and table.find("table") is None
            and str(table.get("role") or "").lower() not in ("presentation", "none"))


def reading_text(root: Any) -> str:
    """The text of an element as it is laid out, one line for each block."""
    out: list[str] = []
    data_tables: dict[int, bool] = {}
    line_starts = True                          # nothing on this line yet
    space = False                               # white space was written since the last piece
    parted = False                              # an element that is a box of its own began or ended since
    alone = False                               # the last piece was "." or "," by itself (a price in four parts)

    def newline() -> None:
        nonlocal line_starts, space, parted, alone
        if not line_starts:
            out.append("\n")
        line_starts, space, parted, alone = True, False, False, False

    def write(piece: str) -> None:
        nonlocal line_starts, space, parted, alone
        body = piece.strip()
        if not body:
            space = space or bool(piece)
            return
        if line_starts:
            gap = ""
        elif space or piece[0].isspace():
            gap = " "
        elif parted:
            before = out[-1][-1]
            gap = "" if body[0] in ".,;:!?)]}%\u2026'\u2019\u201d\u00bb" or before in "([{\u2018\u201c\u00ab$\u00a3\u20ac\u00a5#@" or (alone and body[0].isdigit()) else " "
        else:
            gap = ""
        alone = body in (".", ",")
        out.append(gap + body)
        line_starts, space, parted = False, piece[-1].isspace(), False

    # (node, inside code, inside a cell, leaving it)
    todo: list[tuple[Any, bool, bool, bool]] = [(root, False, False, False)]
    while todo:
        node, code, cell, leaving = todo.pop()
        if isinstance(node, NavigableString):
            if type(node) is not NavigableString:
                continue                                                                      # a comment, the doctype
            if code:
                for index, line in enumerate(str(node).replace("\r\n", "\n").expandtabs(4).split("\n")):
                    if index:
                        newline()
                        # an empty line inside code stays one
                        out.append("" if out and out[-1] == "\n" else "\n")
                    if line:
                        out.append(line.replace(" ", _HARD))
                        line_starts = False
            else:
                write(re.sub(r"\s+", " ", str(node)))
            continue
        name = node.name
        block = name in _BLOCKS and not cell
        if leaving:
            if block:
                newline()
            elif name not in _FLOWING:
                parted = True
            continue
        if name == "br":
            if cell:
                space = True
            else:
                newline()
            continue
        if block:
            newline()
        elif name in ("td", "th"):
            if cell and node.find_previous_sibling(["td", "th"]) is not None:
                out.append(" |" if not line_starts else "|")
                line_starts, space = False, True
            else:
                parted = True
        elif name not in _FLOWING:
            parted = True
        if name == "sup" and not code:
            raised = node.get_text().strip()
            before = "".join(out[-2:])[-12:]
            if node.find("a") is None and re.fullmatch(r"[+\u2212\u2013-]?\w{1,4}", raised) and not re.fullmatch(r"(?i)st|nd|rd|th|tm|sm|er|e|o|a", raised) and not line_starts and not space:
                if _UNIT.search(before) and (raised.lstrip("+\u2212\u2013-").isdigit() or before[-1:].isdigit() or before[-1:] == ")"):
                    out.append("^" + raised.replace("\u2212", "-").replace("\u2013", "-"))
                    continue
                if raised.isdigit():                                                          # a note's number
                    out.append(f" [{raised}]")
                    continue
        if name == "table":
            data_tables[id(node)] = _data_table(node)
        inside = cell or (name == "tr" and (table := node.find_parent("table")) is not None and data_tables.get(id(table), False))
        todo.append((node, code, cell, True))
        for child in reversed(node.contents):
            todo.append((child, code or name in _KEEPS_LINES, inside, False))
    lines = [re.sub(r"[ \t\f\v\u00a0]+", " ", line).strip(" \t\f\v\u00a0") for line in "".join(out).split("\n")]
    return "\n".join(line for line in lines if line.replace(_HARD, "")).replace(_HARD, " ")


# ---------------------------------------------------------------------- structured data
_WORK = re.compile(r"(?i)article|posting|report|webpage|documentation|book|recipe|review|dataset|creativework|course|howto|faqpage|event|product")


def _nodes(blocks: Iterable[Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    todo = list(blocks)
    while todo and len(found) < 2000:
        value = todo.pop(0)
        if isinstance(value, dict):
            found.append(value)
            todo.extend(value.values())
        elif isinstance(value, list):
            todo.extend(value)
    return found


def _names(value: Any, known: dict[str, dict[str, Any]], depth: int = 0) -> list[str]:
    """The people or organisations an "author" names: a name, an entry, a list of them, or a pointer into the graph."""
    if isinstance(value, str):
        return [] if re.match(r"(?i)https?://|#|_:", value.strip()) and value not in known else (
            _names(known[value], known, depth + 1) if value in known and depth < 4 else [value.strip()] if value.strip() else [])
    if isinstance(value, list):
        return [name for item in value[:60] for name in _names(item, known, depth)]
    if isinstance(value, dict):
        if value.get("name"):
            return _names(value["name"], {}, depth)
        pointer = str(value.get("@id") or "")
        if pointer in known and depth < 4 and known[pointer] is not value:
            return _names(known[pointer], known, depth + 1)
    return []


def _works(blocks: list[Any]) -> list[dict[str, Any]]:
    """The entries that describe the page or what it publishes, the most telling first."""
    nodes = [node for node in _nodes(blocks) if _WORK.search(str(node.get("@type") or ""))]
    return sorted(nodes, key=lambda node: 0 if re.search(r"(?i)article|posting|report", str(node.get("@type"))) else 1)


def _joined(names: Iterable[str]) -> str | None:
    kept = [name for name in dict.fromkeys(" ".join(str(name).split())[:120] for name in names) if name and not re.match(r"(?i)https?://|@?$", name)]
    if not kept:
        return None
    return ", ".join(kept) if len(kept) <= 8 else f"{', '.join(kept[:6])} and {len(kept) - 6} others"


def _metas(soup: BeautifulSoup, *names: str) -> list[str]:
    found: dict[str, list[str]] = {}
    for node in soup.find_all("meta"):
        called = str(node.get("name") or node.get("property") or node.get("itemprop") or "").lower()
        if called in names and str(node.get("content") or "").strip():
            found.setdefault(called, []).append(str(node["content"]).strip())
    return next((found[name] for name in names if name in found), [])


def author_of(soup: BeautifulSoup, blocks: list[Any]) -> str | None:
    """Who the page says wrote it."""
    known = {str(node["@id"]): node for node in _nodes(blocks) if node.get("@id") and node.get("name")}
    written = _joined(re.sub(r"^([^,]+),\s*([^,]+)$", r"\2 \1", name) for name in _metas(soup, "citation_author", "dc.creator", "dcterms.creator"))
    said = written or _joined(_metas(soup, "author", "article:author", "parsely-author", "sailthru.author", "byl"))
    if said:
        return re.sub(r"(?i)^by\s+", "", said)
    for work in _works(blocks):
        if (named := _joined(_names(work.get("author") or work.get("creator"), known))) is not None:
            return named
    beside = [node.get_text(" ", strip=True) for node in soup.select('[rel~="author"], [itemprop="author"], .byline, .author-name, .post-author, .entry-author')]
    beside = [re.sub(r"(?i)^(?:written\s+|posted\s+)?by\s+", "", " ".join(name.split())) for name in beside]
    beside = [name for name in dict.fromkeys(beside) if 2 <= len(name) <= 80 and len(name.split()) <= 10]
    return _joined(beside) if len(beside) <= 3 else None                                       # a list of posts has a writer for each


def _dated(node: Any) -> str:
    return str(node.get("content") or node.get("datetime") or node.get_text(" ", strip=True) or "").strip()[:60]


def _in_data(blocks: list[Any], key: str) -> str | None:
    return next((str(work[key]).strip() for work in _works(blocks) if isinstance(work.get(key), str) and work[key].strip()), None)


def published_of(soup: BeautifulSoup, blocks: list[Any], main: Any = None) -> str | None:
    """When the page says it was published."""
    said = _metas(soup, "article:published_time", "citation_online_date")
    if said:
        return said[0]
    if (found := _in_data(blocks, "datePublished")) is not None:
        return found
    said = _metas(soup, "citation_publication_date", "citation_date", "dcterms.issued", "dc.date.issued", "datepublished", "parsely-pub-date", "sailthru.date", "pubdate",
                  "publish-date", "publication_date", "publish_date", "date", "dc.date", "dcterms.date")
    if said:
        return said[0]
    for node in soup.select('[itemprop="datePublished"], time[pubdate]')[:1]:
        if _dated(node):
            return _dated(node)
    # The time beside the headline of a page that is one article; in a list of posts every entry has its own.
    if main is not None and len(main.find_all("article")) <= 1 and len(main.find_all("h1")) <= 1:
        times = main.find_all("time", datetime=True)
        for node in times[:1] if len(times) <= 3 else []:
            before = 0
            for text in node.find_all_previous(string=True):
                if main not in text.parents:
                    break
                before += len(str(text).split())
                if before > 150:
                    return None
            return _dated(node)
    return None


def updated_of(soup: BeautifulSoup, blocks: list[Any]) -> str | None:
    """When the page says it was last changed."""
    said = _metas(soup, "article:modified_time", "og:updated_time", "dcterms.modified", "dc.date.modified", "datemodified", "last-modified", "revised")
    if said:
        return said[0]
    if (found := _in_data(blocks, "dateModified")) is not None:
        return found
    return next((_dated(node) for node in soup.select('[itemprop="dateModified"]')[:1] if _dated(node)), None)


def text_in_data(blocks: list[Any]) -> str:
    """The article a page carries only in its structured data; the longest one."""
    texts = [str(work[key]) for work in _works(blocks) for key in ("articleBody", "text") if isinstance(work.get(key), str)]
    longest = max(texts, key=len, default="")
    return BeautifulSoup(longest, "html.parser").get_text("\n") if "<" in longest and ">" in longest else longest


def moved_to(soup: BeautifulSoup) -> str | None:
    """Where a page that only forwards its visitors sends them (<meta http-equiv="refresh">)."""
    for node in soup.find_all("meta", attrs={"http-equiv": re.compile(r"(?i)^refresh$")}):
        found = re.match(r"\s*(\d+)\s*;\s*url\s*=\s*['\"]?([^'\"]+)", str(node.get("content") or ""), re.I)
        if found and int(found[1]) <= 5:
            return found[2].strip()
    return None


def shown_after_a_click(soup: BeautifulSoup) -> set[int]:
    """The parts a visible button opens (an answer under its question): folded, not hidden from the reader."""
    named = {part for node in soup.find_all(["button", "a", "summary", "h2", "h3", "h4", "div", "span"], attrs={"aria-controls": True}) if not node.find_parent("nav")
             for part in str(node["aria-controls"]).split()}
    return {id(node) for node in soup.find_all(id=True) if str(node["id"]) in named and str(node.get("role") or "").lower() not in ("dialog", "menu", "listbox", "alertdialog")
            and node.name not in ("nav", "ul", "form")} if named else set()


def is_whole_page_form(form: Tag, words: int) -> bool:
    """ASP.NET wraps the whole page in one <form>; taken out as a form, the page was empty."""
    return _words(form) > .5 * max(1, words)
