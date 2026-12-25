"""Questions about rows that were just read, worked out over every row: "which of them has the best rating?", "only those
under £20", "sort them by price", "how much is Olio?", "show me the rest".

Asked of the brain, the first of these was answered from the ten rows the reply had shown: one book with five stars where the
page had four (live, 2026-12-22). A question is taken only when every word of it is accounted for by a column, a figure or a
plain function word; anything else goes to the brain, which is given the rows.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

_CURRENCY = "£$€₹¥₽₩"
_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15, "twenty": 20}
_NUM = (r"(?P<{0}>(?:[£$€₹¥₽₩]|gbp|usd|eur|inr|aed)?\s?\d[\d,]*(?:\.\d+)?\s?(?:%|percent\b|k\b|m\b|bn\b|thousand\b|million\b|billion\b)?|\b(?:" + "|".join(_WORDS) + r")\b)")
_MONTHS = {name: at for at, name in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
#: Words that carry no condition of their own in a question about a list.
_FILLER = frozenset("""which what whats who is are was were s re the a an of them those these this it its one ones that has have had having with and also please
me us give list only just filter keep do does did on in from at to page site table there here i can you could would will get tell name names called row rows item
items entry entries result results product products thing things all any still now then ok okay so but hayat by for their cost costs costing priced rated show see
find pick choose want need how many much number numbers count about out whose where when overall altogether whole currently right left exactly each's""".split())
_NAMELIKE = re.compile(r"(?i)^(?:name|title|product|city|country|company|model|player|team|building|book|headline|repository|repo)\b")
_YEARLIKE = re.compile(r"(?i)\b(?:year|built|founded|opened|released?|since|date|published|posted|updated|established|born|died|completed)\b")
_RATINGLIKE = re.compile(r"(?i)\b(?:rating|ratings?\s+value|stars?|score|reviewed|marks?)\b")
_PRICELIKE = re.compile(r"(?i)\b(?:prices?|costs?|fares?|rent|fee|amount)\b")
_PAYLIKE = re.compile(r"(?i)\b(?:salary|pay|wage|compensation)\b")
_STOCKLIKE = re.compile(r"(?i)\b(?:in\s+stock|out\s+of\s+stock|sold\s+out|available|unavailable)\b")


def _stem(word: str) -> str:
    word = word.lower()
    return word[:-3] + "y" if word.endswith("ies") and len(word) > 4 else word[:-1] if word.endswith("s") and not word.endswith("ss") and len(word) > 3 else word


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", str(text or "").casefold()))


def _day(value: str) -> str | None:
    """A date cell as YYYY-MM-DD (or YYYY), when it is written so that it can mean one day only."""
    text = str(value or "").strip()
    if found := re.match(r"(\d{4})-(\d{2})-(\d{2})\b", text):
        return found.group()
    if found := re.fullmatch(r"(?i)(?:\w{3,9},?\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3,9})\.?,?\s+(\d{4})(?:\b.*)?", text):
        day, month, year = found.groups()
    elif found := re.fullmatch(r"(?i)(?:\w{3,9},?\s+)?([a-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})(?:\b.*)?", text):
        month, day, year = found.groups()
    else:
        return None
    number = _MONTHS.get(month[:3].lower())
    return f"{year}-{number:02d}-{int(day):02d}" if number else None


@dataclass(frozen=True)
class Column:
    at: int
    name: str
    kind: str                                    # "number", "year", "date" or "text"
    unit: str = ""
    values: tuple[Any, ...] = field(default=(), repr=False)

    @property
    def price(self) -> bool:
        return self.kind == "number" and (self.unit[:1] in _CURRENCY and bool(self.unit) or self.unit in ("AED", "CHF", "zł", "kr") or bool(_PRICELIKE.search(self.name)))


def columns_of(names: Sequence[str], rows: Sequence[Sequence[str]], extra: Iterable[int] = ()) -> list[Column]:
    """What each column holds: figures with their unit, years, dates or words."""
    from app.research.page_data import numbers

    skip, found = set(extra), []
    for at, name in enumerate(names):
        if at in skip:
            continue
        cells = [str(row[at]) for row in rows]
        filled = [cell for cell in cells if cell]
        days = [_day(cell) for cell in cells]
        if filled and sum(day is not None for day in days) >= 0.7 * len(filled):
            found.append(Column(at, name, "date", "", tuple(days)))
            continue
        read = numbers(cells, loosely=True)
        if read is not None:
            figures = [value for value in read[0] if value is not None]
            year = bool(_YEARLIKE.search(name)) and not read[1] and all(1000 <= value <= 2200 for value in figures)
            found.append(Column(at, name, "year" if year else "number", read[1], tuple(read[0])))
        else:
            found.append(Column(at, name, "text", "", tuple(cells)))
    return found


@dataclass
class Asked:
    where: list[tuple[int, str, Any, Any]] = field(default_factory=list)     # column, "between"/"is"/"has"/"stock", low, high
    says: list[str] = field(default_factory=list)                            # the conditions in words
    order: tuple[int, bool] | None = None                                    # column, highest first
    top: int | None = None                                                   # how many of the order; 0: the first and what ties with it
    sort: bool = False
    measure: str = ""                                                        # "mean", "middle", "sum", "count"
    of: int | None = None                                                    # the column measured
    look_up: str = ""
    more: str = ""                                                           # "rest" or "all"
    unread: list[str] = field(default_factory=list)                          # words no column answers (only when `loose`)

    def __bool__(self) -> bool:
        return bool(self.where or self.order or self.measure or self.look_up or self.more)

    @property
    def columns(self) -> list[int]:
        """The columns the question is about, which the reply must show."""
        return list(dict.fromkeys([*([self.order[0]] if self.order else []), *([self.of] if self.of is not None else []), *(at for at, *_rest in self.where if at >= 0)]))


_MORE = re.compile(
    r"(?i)^(?:(?:ok(?:ay)?|and|now|please|can\s+you|could\s+you)[\s,]+)*(?:(?:show|give|list|see|what(?:'s|\s+is|\s+are)|print)\s+)?(?:me\s+)?(?:the\s+)?"
    r"(?:(?P<all>all(?:\s+of\s+(?:them|it|those))?|full\s+(?:list|table)|whole\s+(?:list|table|thing)|everything|all\s+(?:the\s+)?(?:rows|\d+))|"
    r"(?P<rest>rest(?:\s+of\s+(?:them|it|the\s+\w+))?|others?|other\s+\w+|remaining(?:\s+\w+)?|next(?:\s+(?:\d+|ten|few|ones))?|more(?:\s+(?:of\s+them|rows))?))(?:\s+please)?\s*[?.!]*$")
_BETWEEN = re.compile(rf"(?i)\b(?:between|from)\s+{_NUM.format('low')}\s+(?:and|to)\s+{_NUM.format('high')}|(?<![\w.]){_NUM.format('low2')}\s?(?:-|–)\s?{_NUM.format('high2')}")
_AT_MOST = re.compile(rf"(?i)\b(?P<op>under|below|beneath|(?:cheaper|lower|smaller|fewer|less|shorter)\s+than|up\s+to|at\s+most|no\s+more\s+than|not\s+(?:more|over)(?:\s+than)?|"
                      rf"max(?:imum)?(?:\s+of)?|within|before|until)\s+{_NUM.format('n')}|(?P<sign><=?|≤)\s?{_NUM.format('n2')}")
_AT_LEAST = re.compile(rf"(?i)\b(?P<op>over|above|(?:dearer|higher|greater|bigger|larger|more|longer|better)\s+than|at\s+least|no\s+(?:less|fewer)\s+than|not\s+under|min(?:imum)?(?:\s+of)?|"
                       rf"after|since)\s+{_NUM.format('n')}|(?P<sign>>=?|≥)\s?{_NUM.format('n2')}")
_OR_MORE = re.compile(rf"(?i){_NUM.format('n')}\s*(?P<unit>[a-z]{{3,}}\s+)?(?:(?P<up>\+|or\s+(?:more|higher|over|above|better|later|newer)|and\s+(?:up|over|above|higher|more))|"
                      rf"(?P<down>or\s+(?:less|fewer|lower|under|below|cheaper|earlier|older)|and\s+(?:under|below|less)))")
_EXACT = re.compile(rf"(?i)\b(?:exactly|equal\s+to|equals|rated|of|with|has|have|having|gets?|got|from|in|is|are|scoring|costing|costs?)\s+(?:a\s+)?{_NUM.format('n')}(?=\s|$|[?.!,])")
_UNIT_BEFORE = re.compile(rf"(?i)(?<![\w.]){_NUM.format('n')}[\s-](?=(?P<unit>[a-z]+))")
_HIGH = r"highest|most|biggest|largest|greatest|top|best|max(?:imum)?|longest|tallest|heaviest"
_LOW = r"lowest|least|fewest|smallest|min(?:imum)?|shortest|lightest|worst"
_DOWN_WORDS = r"(?:(?:high(?:est)?|dearest|most\s+expensive|best|biggest|largest|newest|latest)(?:\s+(?:first|to\s+\w+(?:\s+\w+)?))|desc(?:ending)?|z\s*(?:-|to)\s*a)"
_UP_WORDS = r"(?:(?:low(?:est)?|cheapest|worst|smallest|oldest|earliest)(?:\s+(?:first|to\s+\w+(?:\s+\w+)?))|asc(?:ending)?|a\s*(?:-|to)\s*z|alphabetical(?:ly)?)"
_COUNT_OF = r"(?P<top>\d{1,3}|" + "|".join(_WORDS) + r")"


def _figure(text: str, metres: bool = False) -> tuple[float, str]:
    """A figure in a question and its currency or per cent sign. "650 m" is a height where a column is in ``metres``."""
    raw = " ".join(str(text).lower().split())
    if raw in _WORDS:
        return float(_WORDS[raw]), ""
    unit = next((sign for sign in _CURRENCY if sign in raw), "") or {"gbp": "£", "usd": "$", "eur": "€", "inr": "₹", "aed": "AED"}.get(raw[:3], "") or (
        "%" if "%" in raw or "percent" in raw else "")
    value = float(re.sub(r"[^\d.]", "", re.search(r"\d[\d,]*(?:\.\d+)?", raw).group()))
    size = re.search(r"\d\s?(k|m|bn|thousand|million|billion)\b", raw)
    if metres and not unit and size and size.group(1) == "m":
        return value, "m"
    return value * ({"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9, "billion": 1e9}[size.group(1)] if size else 1), unit


class _Reader:
    """One question read against one table's columns."""

    def __init__(self, columns: list[Column], nouns: Iterable[str], names: Sequence[str], loose: bool) -> None:
        self.columns, self.names, self.loose = columns, names, loose
        self.metres = any(column.unit == "m" for column in columns)
        self.nouns = {_stem(word) for noun in nouns for word in re.findall(r"[^\W\d_]{3,}", noun)}
        self.word_for: dict[str, Column] = {}
        for column in columns:
            words = [re.sub(r"\s*[(\[].*", "", column.name.lower()).strip()]
            if column.price:
                words += ["price", "cost", "costs"]
            if _RATINGLIKE.search(column.name):
                words += ["rating", "stars", "star", "rated", "score", "review"]
            if _PAYLIKE.search(column.name):
                words += ["salary", "pay", "pays", "wage"]
            if column.kind in ("date", "year"):
                words += ["date", "year", "age"]
            if re.fullmatch(r"[a-z]{3,}", column.unit):
                words += [column.unit]                                       # "421 points" in a column called Score
            for word in words:
                for form in {word, _stem(word), word + "s", re.sub(r"y$", "ies", word)}:
                    if form:
                        self.word_for.setdefault(form, column)
        # One word of a longer name ("growth" for "Growth rate 2026"), when only one column has it.
        single = Counter(word for column in columns for word in set(re.findall(r"[^\W\d_]{3,}", column.name.lower())))
        for column in columns:
            for word in set(re.findall(r"[^\W\d_]{3,}", column.name.lower())):
                if single[word] == 1:
                    for form in {word, _stem(word), word + "s"}:
                        self.word_for.setdefault(form, column)
        self.named = "|".join(re.escape(word).replace(r"\ ", r"\s+") for word in sorted(self.word_for, key=len, reverse=True)) or r"(?!)"
        self.text = ""

    # ------------------------------------------------------------ which column
    def _column(self, word: str) -> Column | None:
        return self.word_for.get(" ".join(word.lower().split()))

    def _first(self, wanted: Any) -> Column | None:
        return next((column for column in self.columns if wanted(column)), None)

    @property
    def _price(self) -> Column | None:
        return self._first(lambda column: column.price and not _PAYLIKE.search(column.name))

    @property
    def _rating(self) -> Column | None:
        return self._first(lambda column: column.kind == "number" and _RATINGLIKE.search(column.name))

    @property
    def _date(self) -> Column | None:
        return self._first(lambda column: column.kind in ("date", "year"))

    @property
    def _only(self) -> Column | None:
        figures = [column for column in self.columns if column.kind == "number"]
        return figures[0] if len(figures) == 1 else None

    def _cut(self, match: re.Match[str], start: int | None = None, end: int | None = None) -> None:
        first, last = match.start() if start is None else start, match.end() if end is None else end
        self.text = self.text[:first] + " " * (last - first) + self.text[last:]

    def _meant(self, match: re.Match[str], unit: str, year: bool) -> tuple[Column, int, int] | None:
        """The column a comparison is about, with the stretch of the question that says so."""
        said = match.groupdict().get("unit")                                 # "4 stars and up"
        if said:
            column = self._column(said)
            return (column, match.start(), match.end()) if column and column.kind != "text" else None
        after = re.match(rf"(?i)[\s-]*(?P<word>{self.named})\b", self.text[match.end():])
        if after and (column := self._column(after["word"])) and column.kind != "text":
            return column, match.start(), match.end() + after.end()
        before = list(re.finditer(rf"(?i)\b(?P<word>{self.named})\b", self.text[:match.start()]))
        near = before[-1] if before and len(self.text[before[-1].end():match.start()].split()) <= 3 else None
        if near and (column := self._column(near["word"])) and column.kind != "text" and not (unit and column.unit != unit):
            return column, near.start(), match.end()
        if unit and (column := self._first(lambda one: one.unit == unit) or (self._price if unit != "%" else None)):
            return column, match.start(), match.end()
        if year and (column := self._date):
            return column, match.start(), match.end()
        if re.search(r"(?i)cheap|dear", match.group()) and self._price:
            return self._price, match.start(), match.end()
        word = re.match(r"[\s-]*([a-z]+)", self.text[match.end():])
        if word and (_stem(word.group(1)) not in _FILLER | self.nouns and word.group(1) not in _FILLER | self.nouns):
            return None                                                      # "under 20 minutes" where nothing is in minutes
        column = self._only or (self._price if re.search(r"(?i)\bcost|\bprice", self.text) else None)
        return (column, match.start(), match.end()) if column else None

    # ------------------------------------------------------------ the question
    def _compare(self, asked: Asked) -> bool:
        for pattern in (_BETWEEN, _OR_MORE, _AT_MOST, _AT_LEAST):
            while match := pattern.search(self.text):
                groups = match.groupdict()
                year = bool(re.search(r"\b(?:1[0-9]|20|21)\d\d\b", match.group()))
                if pattern is _BETWEEN:
                    low, high = groups["low"] or groups["low2"], groups["high"] or groups["high2"]
                    (first, unit), (last, unit_2) = _figure(low, self.metres), _figure(high, self.metres)
                    unit, bounds, said = unit or unit_2, (first, last), "{} to {}"
                else:
                    value, unit = _figure(groups.get("n") or groups.get("n2"), self.metres)
                    if pattern is _OR_MORE:
                        bounds, said = ((value, None), "{} or more") if groups["up"] else ((None, value), "{} or less")
                    elif pattern is _AT_MOST:
                        strict = bool(re.match(r"(?i)under|below|beneath|\w+\s+than|before", groups["op"] or "")) and not re.match(r"(?i)no\s", groups["op"] or "") or groups["sign"] == "<"
                        bounds, said = (None, (value, "under") if strict else value), "under {}" if strict else "{} or less"
                    else:
                        strict = bool(re.match(r"(?i)over|above|\w+\s+than|after", groups["op"] or "")) and not re.match(r"(?i)no\s", groups["op"] or "") or groups["sign"] == ">"
                        bounds, said = ((value, "over") if strict else value, None), "over {}" if strict else "{} or more"
                found = self._meant(match, unit, year)
                if found is None:
                    return False
                column, start, end = found
                self._cut(match, start, end)
                asked.where.append((column.at, "between", *bounds))
                asked.says.append(f"{_called(column)} " + said.format(*(_said(one, column) for one in ((first, last) if pattern is _BETWEEN else (value,)))))
        return True

    def _equal(self, asked: Asked) -> None:
        for pattern in (_UNIT_BEFORE, _EXACT):
            for match in list(pattern.finditer(self.text)):
                value, unit = _figure(match["n"], self.metres)
                year = bool(re.fullmatch(r"\s*(?:1\d|20|21)\d\d\s*", match["n"]))
                before = re.search(rf"(?i)\b(?P<word>{self.named})\s+(?:is|are|of|=)?\s*$", self.text[:match.start('n')])
                column = self._column(before["word"]) if before else None
                end = match.end()
                if pattern is _UNIT_BEFORE:
                    after = re.match(rf"(?i)(?P<word>{self.named})\b(?:\s+(?:rating|ratings))?", self.text[match.end():])
                    if not after or not (column := self._column(after["word"])):
                        continue
                    end = match.end() + after.end()
                elif column is None:
                    column = (self._rating if re.match(r"(?i)rated|scor", match.group()) else self._first(lambda one, unit=unit: one.unit == unit) if unit
                              else self._date if year else self._price if re.match(r"(?i)cost", match.group()) else None)
                if column is None or column.kind == "text":
                    continue
                if re.search(rf"(?i)\b(?:{_HIGH}|{_LOW}|cheapest|dearest|first)\s*$", self.text[:match.start('n')]):
                    continue                                                 # "the top 5 stars" is how many, not which
                self._cut(match, before.start() if before else match.start(), end)
                asked.where.append((column.at, "between", value, value))
                asked.says.append(f"{_called(column)} {_said(value, column)}")

    def _stock(self, asked: Asked) -> None:
        match = re.search(r"(?i)\b(?P<no>not\s+(?:in\s+stock|available)|out\s+of\s+stock|sold\s+out|unavailable)\b|\b(?:in\s+stock|available(?:\s+now)?)\b", self.text)
        column = self._first(lambda one: one.kind == "text" and any(_STOCKLIKE.search(cell) for cell in one.values))
        if match and column:
            self._cut(match)
            asked.where.append((column.at, "stock", not match["no"], None))
            asked.says.append("out of stock" if match["no"] else "in stock")

    def _contains(self, asked: Asked) -> None:
        for match in re.finditer(r"[\"“‘']([^\"”’']{2,60})[\"”’']|\b(?:with|have|has|having|containing|mention(?:s|ing)?|that\s+(?:say|contain|mention|include)s?)\s+(?:the\s+word\s+)?"
                                 r"([^\W\d_][\w'’ -]{1,40}?)\s+in\s+(?:the|its|their)\s+(?:name|title)s?\b", self.text):
            words = match.group(1) or match.group(2)
            opening = re.search(r"(?i)\b(?:with|having|containing|called|named|by|about|saying|mentioning|that\s+(?:say|contain|mention|include)s?|the\s+word)\s*$", self.text[:match.start()])
            self._cut(match, opening.start() if opening else match.start())
            asked.where.append((-1, "has", words, None))
            asked.says.append(f"“{words}” in it")

    def _order(self, asked: Asked) -> None:
        text = self.text
        if found := re.search(rf"(?i)\b(?:sort(?:ed)?|order(?:ed)?|rank(?:ed)?|arranged?)\b(?:\s+(?:them|it|these|those|this|that|all|the\s+\w+|{'|'.join(self.nouns) or 'rows'}s?))?"
                              rf"(?:\s+(?:by|on|from|in))?\s*(?:(?:the|their|its)\s+)?(?P<word>{self.named})?(?:\s+order)?[\s,]*(?:from\s+)?(?P<way>{_DOWN_WORDS}|{_UP_WORDS})?", text):
            way = found["way"] or ""
            column = self._column(found["word"]) if found["word"] else self._named_by(way)
            if column:
                self._cut(found)
                asked.order, asked.sort = (column.at, self._down(column, way)), True
                return
        if found := re.search(rf"(?i)\b(?:from\s+)?(?P<way>{_DOWN_WORDS}|{_UP_WORDS})\b", text):
            if column := self._named_by(found["way"]) or self._only:
                self._cut(found)
                asked.order, asked.sort = (column.at, bool(re.fullmatch(rf"(?i){_DOWN_WORDS}", found["way"]))), True
                return
        lead, tail = rf"(?:{_COUNT_OF}\s+)?", rf"(?:\s+{_COUNT_OF.replace('?P<top>', '?P<top2>')}\b(?!\s*(?:stars?|points?)))?"
        kinds: list[tuple[str, Any, bool]] = [
            (r"(?:cheapest|least\s+expensive|lowest[\s-]+priced?|most\s+affordable|best[\s-]+(?:priced?|deal|value\s+price)|costs?\s+(?:the\s+)?least)", self._price, False),
            (r"(?:dearest|most\s+expensive|priciest|costliest|highest[\s-]+priced|costs?\s+(?:the\s+)?most)", self._price, True),
            (r"(?:pays?\s+(?:the\s+)?(?:most|best)|best[\s-]+paid|highest[\s-]+paid|best[\s-]+paying|highest[\s-]+paying)", self._first(lambda one: bool(_PAYLIKE.search(one.name)) and one.kind == "number"), True),
            (r"(?:(?:best|top|highest)[\s-]+(?:rated|rating|ratings|scor(?:e|ed|ing)|reviewed|reviews?))", self._rating, True),
            (r"(?:(?:worst|lowest)[\s-]+(?:rated|rating|ratings|scor(?:e|ed|ing)|reviewed))", self._rating, False),
            (r"(?:newest|latest|most\s+recent(?:ly\s+\w+)?|youngest)", self._date, True),
            (r"(?:oldest|earliest)", self._date, False),
        ]
        for words, column, down in kinds:
            if column and (found := re.search(rf"(?i)\b{lead}{words}{tail}\b", text)):
                self._cut(found)
                asked.order, asked.top = (column.at, down), self._how_many(found)
                return
        for words, down in ((_HIGH, True), (_LOW, False)):
            if found := re.search(rf"(?i)\b{lead}(?:{words}){tail}\s+(?:(?:number|amount|count)\s+of\s+)?(?:by\s+|on\s+|in\s+)?(?P<word>{self.named})\b", text):
                column = self._column(found["word"])
                if column and column.kind != "text":
                    self._cut(found)
                    down = down if not (column.price and re.search(r"(?i)\bbest\b|\bworst\b", found.group())) else not down
                    asked.order, asked.top = (column.at, down), self._how_many(found)
                    return
            if found := re.search(rf"(?i)\b(?P<word>{self.named})\s+(?:is|are|was)\s+(?:the\s+)?(?:{words})\b", text):
                column = self._column(found["word"])
                if column and column.kind != "text":
                    self._cut(found)
                    asked.order, asked.top = (column.at, down), 0
                    return
        for words, down in ((r"best|top", True), (r"worst", False)):
            if self._rating and (found := re.search(rf"(?i)\b{lead}(?:{words}){tail}\b", text)):
                if self.loose and self._several(found) and not (found["top"] or found["top2"]):
                    return                                                   # "the top stories on …": as the page itself ranks them
                self._cut(found)
                asked.order, asked.top = (self._rating.at, down), self._how_many(found)
                return
        for words, down in ((_HIGH, True), (_LOW, False)):
            if self._only and (found := re.search(rf"(?i)\b{lead}(?:{words}){tail}\b", text)):
                self._cut(found)
                asked.order, asked.top = (self._only.at, down), self._how_many(found)
                return

    def _several(self, found: re.Match[str]) -> bool:
        """"The cheapest books", "which are the newest?": more than one is meant."""
        after = re.match(r"\s+(?:[^\W\d_]+\s+){0,2}?([^\W\d_]{3,}s|ones)\b", found.string[found.end():])
        return bool(after and (after.group(1).lower() == "ones" or _stem(after.group(1)) in self.nouns or _stem(after.group(1)) in _FILLER)
                    or re.search(r"(?i)\b(?:are|were)\s+(?:the\s+)?$", found.string[:found.start()]))

    def _how_many(self, found: re.Match[str]) -> int:
        """How many were asked for; 0 is the first and what ties with it, and a plural without a number is five."""
        said = (found["top"] or found["top2"] or "").lower()
        return min(200, _WORDS.get(said) or int(said)) if said else 5 if self._several(found) else 0

    def _named_by(self, way: str) -> Column | None:
        return (self._price if re.search(r"(?i)cheap|dear|expensive", way) else self._date if re.search(r"(?i)new|old|late|earl", way)
                else self._rating if re.search(r"(?i)best|worst", way) else self._first(lambda one: one.kind == "text") if re.search(r"(?i)alphabet|\ba\s*(?:-|to)\s*z", way) else None)

    def _down(self, column: Column, way: str) -> bool:
        if way:
            return bool(re.fullmatch(rf"(?i){_DOWN_WORDS}", way))
        return column.kind in ("date", "year") or column.kind == "number" and not column.price

    def _measure(self, asked: Asked) -> None:
        for words, kind in ((r"average|mean", "mean"), (r"median|middle|typical", "middle"), (r"total|sum|adds?\s+up(?:\s+to)?|altogether", "sum")):
            found = re.search(rf"(?i)\b(?:{words})\b(?:\s+(?:of\s+)?(?:the\s+)?(?:(?:number|amount)\s+of\s+)?(?P<word>{self.named})\b)?", self.text)
            if not found:
                continue
            column = self._column(found["word"]) if found["word"] else self._only or self._price
            if column and column.kind == "number":
                self._cut(found)
                asked.measure, asked.of = kind, column.at
                return
        if found := re.search(r"(?i)\bhow\s+many\b|\bnumber\s+of\b|\bcount\b", self.text):
            self._cut(found)
            asked.measure = "count"

    def _looked_up(self, asked: Asked) -> bool:
        """"How much is Olio?", "what's the rating of Sapiens?", "is Olio in stock?": one row by its name."""
        patterns = (r"^(?:and\s+|so\s+)?how\s+much\s+(?:is|does|are|was)\s+(?:the\s+)?(?P<x>.+?)(?:\s+costs?)?$",
                    r"^(?:and\s+)?what\s+(?:does|do|did)\s+(?:the\s+)?(?P<x>.+?)\s+(?:costs?|say|have)$",
                    rf"^(?:and\s+)?what(?:'s|’s|\s+is|\s+are)\s+(?:the\s+)?(?:{self.named})\s+(?:of|for)\s+(?:the\s+)?(?P<x>.+)$",
                    rf"^(?:and\s+)?how\s+(?:many|much)\s+(?:{self.named})\s+(?:does|do|did|has|have)\s+(?:the\s+)?(?P<x>.+?)(?:\s+(?:have|has|get|got))?$",
                    r"^(?:and\s+)?is\s+(?:the\s+)?(?P<x>.+?)\s+(?:in\s+stock|available|sold\s+out|out\s+of\s+stock)$",
                    r"^(?:tell\s+me|what(?:'s|’s)?|how|show\s+me)\s+(?:more\s+)?about\s+(?:the\s+)?(?P<x>.+)$")
        body = self.text.strip(" ?.!")
        for pattern in patterns:
            if (found := re.match(rf"(?i){pattern}", body)) and self.rows_named(found["x"]):
                asked.look_up = found["x"]
                return True
        return False

    def rows_named(self, words: str) -> list[int]:
        """Which rows carry this name: exactly, else beginning with it, else holding all its words; never more than three."""
        wanted = _plain(words)
        if len(wanted) < 2 or wanted in _FILLER or _stem(wanted) in self.nouns:
            return []
        names = [_plain(name) for name in self.names]
        for test in (lambda name: name == wanted, lambda name: name.startswith(wanted + " "), lambda name: f" {wanted} " in f" {name} ",
                     lambda name: len(wanted.split()) > 1 and set(wanted.split()) <= set(name.split())):
            if hits := [at for at, name in enumerate(names) if test(name)]:
                return hits if len(hits) <= 3 else []
        return []

    def _whole_cells(self, asked: Asked, left: list[str]) -> list[str]:
        """"How many are in Python?": words that are the whole of a cell in a column of kinds, places or states."""
        for size in range(min(4, len(left)), 0, -1):
            for start in range(len(left) - size + 1):
                wanted = " ".join(left[start:start + size])
                for column in self.columns:
                    if column.kind == "text" and column is not self.columns[0] and sum(_plain(cell) == wanted for cell in column.values) >= 1:
                        asked.where.append((column.at, "is", wanted, None))
                        asked.says.append(f"{column.name.lower()} {next(cell for cell in column.values if _plain(cell) == wanted)}")
                        return left[:start] + left[start + size:]
        return left

    def read(self, question: str) -> Asked | None:
        asked = Asked()
        self.text = re.sub(r"(?i)^(?:hey\s+)?hayat[\s,.!:-]+", "", " ".join(str(question or "").split()))
        if found := _MORE.match(self.text):
            asked.more = "all" if found["all"] else "rest"
            return asked
        if self._looked_up(asked):
            return asked
        self._contains(asked)
        self._stock(asked)
        if not self._compare(asked):
            return None
        self._equal(asked)
        self._order(asked)
        self._measure(asked)
        # What the question still says: each word must be a column asked about, a plain function word or the name of the things listed.
        left = [word for word in re.findall(r"[^\W_]+", re.sub(r"['’]s\b", " ", self.text.casefold()))]
        left = [word for word in left if word not in _FILLER and _stem(word) not in self.nouns and word not in self.nouns]
        if asked:
            left = [word for word in left if word not in self.word_for and _stem(word) not in self.word_for]
        if left:
            left = self._whole_cells(asked, left)
        if left and self.loose and re.search(rf"(?i)\b{re.escape(left[-1])}\b\s*(?:$|[?.!,]|(?:on|at|from|in|of|with|that|which|is|are|has|have|costs?|under|over|for)\b)", str(question)):
            left = left[:-1]                                                 # "the cheapest laptop on …": what the page lists; "travel" in "travel book" is not
        if left and not self.loose:
            return None
        asked.unread = left
        if asked.sort and asked.top is None and asked.measure == "":
            asked.top = None
        return asked if asked else None


def _written(value: Any, column: Column) -> str:
    from app.research.page_data import written

    if column.kind == "year" and isinstance(value, (int, float)):
        return f"{value:.0f}"
    if isinstance(value, (int, float)) and column.unit and _stem(column.unit) == _stem(column.name.lower()):
        return written(value, "")                                            # "number of comments 1,279", not "1,279 comments"
    return written(value, column.unit) if isinstance(value, (int, float)) else str(value)


def _called(column: Column) -> str:
    """The column in a sentence: "price", "height (m)", "number of comments"."""
    name = column.name.lower()
    return f"number of {name}" if column.kind == "number" and not column.price and re.search(r"(?<!s)s$", name) and _stem(name) != name else name


def _said(value: float, column: Column) -> str:
    """The figure in a condition, as short as it was said: "£20", not "£20.00"."""
    return re.sub(r"(?<=\d)\.00(?!\d)", "", _written(value, column))


def asked(question: str, names: Sequence[str], rows: Sequence[Sequence[str]], *, extra: Iterable[int] = (), about: Iterable[str] = (), loose: bool = False) -> Asked | None:
    """What a question asks of these rows, or None when it asks something the columns cannot answer by themselves."""
    if not rows or not str(question or "").strip() or len(question) > 300:
        return None
    columns = columns_of(names, rows, extra)
    title = _title(columns)
    return _Reader(columns, about, [str(row[title]) for row in rows], loose).read(question) if columns else None


def _title(columns: list[Column]) -> int:
    texts = [column for column in columns if column.kind == "text"]
    named = next((column for column in texts if _NAMELIKE.search(column.name)), None) or next(
        (column for column in texts if len(set(column.values)) > 0.7 * len(column.values)), None) or (texts or columns)[0]
    return named.at


def _fits(row: Sequence[str], number: int, asked_for: Asked, columns: dict[int, Column]) -> bool:
    for at, kind, low, high in asked_for.where:
        if kind == "has":
            if _plain(low) not in " ".join(_plain(row[one.at]) for one in columns.values() if one.kind == "text"):
                return False
            continue
        column = columns[at]
        value = column.values[number]
        if kind == "is":
            if _plain(value) != low:
                return False
        elif kind == "stock":
            out = bool(re.search(r"(?i)out\s+of\s+stock|sold\s+out|unavailable|not\s+available", value)) or not value.strip()
            if out == low:
                return False
        else:
            if value is None:
                return False
            if column.kind == "date":
                value = int(str(value)[:4])
            for bound, sign in ((low, 1), (high, -1)):
                if bound is None:
                    continue
                strict = isinstance(bound, tuple)
                gap = (value - (bound[0] if strict else bound)) * sign
                if gap < 0 or strict and gap <= 0:
                    return False
    return True


def _listed(names: list[str], most: int = 6) -> str:
    shown = [name if len(name) <= 80 else name[:79].rstrip() + "…" for name in names[:most]]
    more = len(names) - len(shown)
    return (", ".join(shown) + f" and {more} more" if more else shown[0] if len(shown) == 1 else ", ".join(shown[:-1]) + f" and {shown[-1]}") if shown else ""


def work_out(asked_for: Asked, names: Sequence[str], rows: list[list[str]], *, extra: Iterable[int] = (), of: int | None = None) -> dict[str, Any]:
    """{"line": the answer, "rows": the rows it is about, "all": how many were gone through}. ``of``: the rows are themselves
    what an earlier question left of so many."""
    columns = {column.at: column for column in columns_of(names, rows, extra)}
    title = _title(list(columns.values()))
    total, condition = len(rows), " and ".join(asked_for.says)
    among = f"the {total:,}" if of is None else f"those {total:,}"
    if asked_for.look_up:
        hits = _Reader(list(columns.values()), (), [str(row[title]) for row in rows], False).rows_named(asked_for.look_up)
        found = [rows[at] for at in hits]
        said = "; ".join(f"**{row[title]}**: " + ", ".join(f"{column.name.lower()} {row[column.at]}" for column in columns.values() if column.at != title and row[column.at]) for row in found)
        return {"line": said + ".", "rows": found, "all": total}
    kept = [number for number, row in enumerate(rows) if _fits(row, number, asked_for, columns)]
    found = [rows[number] for number in kept]
    if asked_for.where and not found:
        return {"line": f"None of {among} fits: {condition}.", "rows": [], "all": total}
    narrowed = f"Of the {len(found):,} with {condition}, the" if asked_for.where else "The"
    if asked_for.measure and asked_for.measure != "count" and asked_for.of is not None:
        column = columns[asked_for.of]
        values = sorted(value for value in (column.values[number] for number in kept) if value is not None)
        if values:
            middle = (values[(len(values) - 1) // 2] + values[len(values) // 2]) / 2
            figure = {"mean": sum(values) / len(values), "middle": middle, "sum": sum(values)}[asked_for.measure]
            lead = {"mean": "average", "middle": "middle", "sum": "total"}[asked_for.measure]
            tail = (f"half are at or under {_written(middle, column)}" if asked_for.measure == "mean" else f"from {_written(values[0], column)} to {_written(values[-1], column)}")
            return {"line": f"{narrowed} {lead} {_called(column)} is **{_written(figure, column)}** over {len(values):,} rows; {tail}.",
                    "rows": found if asked_for.where else [], "all": total}
    if asked_for.order is not None:
        column, down = columns[asked_for.order[0]], asked_for.order[1]
        key = (lambda number: str(column.values[number]).casefold()) if column.kind == "text" else (lambda number: column.values[number])
        ranked = sorted((number for number in kept if column.values[number] not in (None, "")), key=key, reverse=down)
        rest = [number for number in kept if number not in set(ranked)]
        if asked_for.sort or not ranked:
            way = ("Z to A" if down else "A to Z") if column.kind == "text" else ("newest first" if down else "oldest first") if column.kind in ("date", "year") else (
                "highest first" if down else "lowest first")
            lead = f"{len(found):,} of {among} fit ({condition}), sorted" if asked_for.where else "Sorted"
            return {"line": f"{lead} by {_called(column)}, {way}.", "rows": [rows[number] for number in ranked + rest], "all": total}
        most = asked_for.top or 0
        best = ranked[:most] if most else [number for number in ranked if column.values[number] == column.values[ranked[0]]]
        word = ("latest" if down else "earliest") if column.kind in ("date", "year") else "highest" if down else "lowest"
        value = _written(column.values[ranked[0]], column) if column.kind != "date" else rows[ranked[0]][column.at]
        if most > 1:
            line = f"{narrowed} {len(best):,} with the {word} {_called(column)}, from {value} to {_written(column.values[best[-1]], column) if column.kind != 'date' else rows[best[-1]][column.at]}:"
        elif len(best) == 1:
            line = f"{narrowed} {word} {_called(column)} is **{value}**: {_listed([rows[best[0]][title]])}."
        else:
            line = f"{narrowed} {word} {_called(column)} is **{value}**, and {len(best):,} of {'them' if asked_for.where else among} have it: {_listed([rows[number][title] for number in best])}."
        return {"line": line, "rows": [rows[number] for number in best], "all": total}
    if asked_for.measure == "count":
        if not asked_for.where:
            return {"line": f"There are **{total:,}**", "rows": [], "all": total, "open": True}
        return {"line": f"**{len(found):,}** of {among}: {condition}.", "rows": found, "all": total}
    return {"line": f"**{len(found):,}** of {among} fit{'s' if len(found) == 1 else ''}: {condition}.", "rows": found, "all": total}
