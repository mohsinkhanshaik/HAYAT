"""The owner's own tables, read for exact answers: an Excel workbook, a CSV or TSV file, a JSON table.

``read`` turns a file into columns of figures, dates and words; ``Query`` holds a copy of it in memory and runs one SELECT on it
(app/table_questions.py asks the brain for that SELECT). The file itself is only read.

What people put into spreadsheets is allowed for: a title above the headings, "1.234,50 €" beside "$1,234.50", dates written
as text, a percentage format, and a "Total" row at the bottom, which would count everything twice.
"""
from __future__ import annotations

import csv
import io
import math
import re
import sqlite3
import statistics
import threading
import time
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as clock
from pathlib import Path
from typing import Any

KINDS = (".xlsx", ".xlsm", ".csv", ".tsv", ".json", ".jsonl", ".ndjson")
MOST_BYTES = 40 * 1024 * 1024
MOST_ROWS, MOST_CELLS, MOST_COLUMNS, MOST_SHEETS = 300_000, 2_000_000, 120, 12
#: Rows of a result that are fetched, and how long one query may take.
MOST_RESULTS, SECONDS = 500, 10.0


class NoTable(ValueError):
    """The file can't be read as a table: said to the owner as it is."""

    for_owner = True


@dataclass
class Column:
    name: str
    key: str
    kind: str                                            # "number", "date", "month" or "text"
    unit: str = ""
    filled: int = 0
    left_out: int = 0                                    # cells that are no figure or no date in a column of them
    low: Any = None
    high: Any = None
    values: list[tuple[str, int]] = field(default_factory=list)        # the different words, the most frequent first
    different: int = 0


@dataclass
class Table:
    title: str
    key: str
    columns: list[Column]
    rows: list[tuple[Any, ...]]
    one: str = ""                                        # what a row is called: "expense"; "row" when empty


@dataclass
class Workbook:
    path: Path
    tables: list[Table]
    notes: list[str]
    #: Sheets with the same columns, one per year or month, as one table more, and the keys of those sheets.
    together: Table | None = None
    parts: tuple[str, ...] = ()
    #: Made of HAYAT's own records, such as the owner's books: no file stands behind it.
    own: bool = False

    @property
    def rows(self) -> int:
        return sum(len(table.rows) for table in self.tables)


# ------------------------------------------------------------------------------------------------ figures
_SIGNS = {"$": "$", "€": "€", "£": "£", "₹": "₹", "¥": "¥", "usd": "$", "us$": "$", "eur": "€", "gbp": "£", "inr": "₹", "rs": "₹", "rs.": "₹", "jpy": "¥",
          "aed": "AED", "sar": "SAR", "cad": "CAD", "aud": "AUD", "chf": "CHF", "pkr": "PKR", "bdt": "BDT"}
_FIGURE = re.compile(r"(?P<open>\()?\s*(?P<minus>[-−–+])?\s*(?P<front>[$€£₹¥]|US\$|Rs\.?|[A-Z]{3}(?=\s*[-\d]))?\s*(?P<minus2>[-−])?\s*"
                     r"(?P<digits>\d[\d.,'’\u00a0\u202f ]*|[.,]\d+)\s*(?P<back>%|[$€£₹¥]|[^\W\d_]{1,4}\.?)?\s*\)?", re.I)
_DECIMAL_COMMA = re.compile(r",(?:\d{1,2}|\d{4,})$")
_DECIMAL_POINT = re.compile(r"\.(?:\d{1,2}|\d{4,})$")


def _number(digits: str, comma_is_decimal: bool | None) -> float | None:
    said = re.sub(r"[\s'’\u00a0\u202f]", "", digits).rstrip(".,")
    if "," in said and "." in said:
        decimal = "," if said.rfind(",") > said.rfind(".") else "."
    elif "," in said:
        decimal = "," if comma_is_decimal or not re.fullmatch(r"\d{1,3}(?:,\d{3})+", said) else ""
    elif "." in said:
        decimal = "" if re.fullmatch(r"\d{1,3}(?:\.\d{3}){2,}", said) or (comma_is_decimal and re.fullmatch(r"\d{1,3}\.\d{3}", said)) else "."
    else:
        decimal = "."
    said = said.replace("," if decimal == "." else ".", "") if decimal else re.sub(r"[.,]", "", said)
    try:
        return float(said.replace(",", "."))
    except ValueError:
        return None


def figure(cell: Any, comma_is_decimal: bool | None = None) -> tuple[float, str] | None:
    """("$1,234.50") -> (1234.5, "$"); None when the cell is no figure. "(1,200)" is minus 1,200, as accountants write it."""
    if isinstance(cell, bool) or cell is None:
        return None
    if isinstance(cell, (int, float)):
        return (float(cell), "") if math.isfinite(float(cell)) else None
    if isinstance(cell, str) and re.fullmatch(r"[-+]?\d+(?:\.\d+)?[eE][-+]?\d{1,3}", cell.strip()):        # 1.5E+05, as Excel writes large figures into a CSV
        return float(cell), ""
    if not isinstance(cell, str) or not (match := _FIGURE.fullmatch(cell.strip())) or (bool(match["open"]) != cell.strip().endswith(")")):
        return None
    amount = _number(match["digits"], comma_is_decimal)
    if amount is None:
        return None
    front, back = (match["front"] or "").strip().casefold(), (match["back"] or "").strip()
    if (front and front not in _SIGNS) or back.casefold().rstrip(".") in _MONTHS:              # "5 Jan" is a day
        return None
    unit = _SIGNS.get(front) or _SIGNS.get(back.casefold()) or back
    return (-amount if match["open"] or (match["minus"] or "") in "-−–" and match["minus"] or match["minus2"] else amount), unit


def _hours(cell: Any) -> float | None:
    """"7:30" and Excel's own times and durations as 7.5 hours, so that hours worked can be added up and taken from each other."""
    if isinstance(cell, clock):
        return cell.hour + cell.minute / 60 + cell.second / 3600
    if isinstance(cell, timedelta):
        return cell.total_seconds() / 3600
    if not isinstance(cell, str) or not (match := re.fullmatch(r"(\d{1,3}):([0-5]\d)(?::([0-5]\d))?\s*(?:h|hrs?|hours)?", cell.strip(), re.I)):
        return None
    return int(match[1]) + int(match[2]) / 60 + int(match[3] or 0) / 3600


def _sign_in(style: str) -> str:
    """The currency of a number format: '"£"#,##0', "[$€-407] #,##0.00", but no dollar in "[$-409]d mmm yyyy", which names a language."""
    named = re.search(r"\[\$([^\]-]+)", style)
    said = named[1].strip() if named else re.sub(r"\[\$[^\]]*\]", "", style)
    return _SIGNS.get(said.casefold(), "") or next((_SIGNS[sign] for sign in ("€", "£", "₹", "¥", "$") if sign in said), "")


def _is_a_name(cell: Any) -> bool:
    """A number that names something: "00412" and a 13-digit code keep every digit."""
    said = str(cell).strip()
    return isinstance(cell, str) and (bool(re.fullmatch(r"0\d+|\+\d{6,}", said)) or bool(re.fullmatch(r"\d{12,}", said)))


# ------------------------------------------------------------------------------------------------ dates
_MONTHS = {name: number for number, names in enumerate((("jan", "january", "januar", "enero", "janvier"), ("feb", "february", "februar", "febrero", "février"),
           ("mar", "march", "märz", "marzo", "mars"), ("apr", "april", "abril", "avril"), ("may", "mai", "mayo"), ("jun", "june", "juni", "junio", "juin"),
           ("jul", "july", "juli", "julio", "juillet"), ("aug", "august", "agosto", "août"), ("sep", "sept", "september", "septiembre", "septembre"),
           ("oct", "october", "oktober", "okt", "octubre", "octobre"), ("nov", "november", "noviembre", "novembre"),
           ("dec", "december", "dezember", "dez", "diciembre", "décembre")), 1) for name in names}
_CLOCK = r"(?:,?[\sT]+(?P<hour>\d{1,2}):(?P<minute>\d{2})(?::(?P<second>\d{2})(?:\.\d+)?)?\s*(?P<half>[ap]\.?m\.?)?(?:Z|[+-]\d{2}:?\d{2})?)?"
_WEEKDAY = r"(?:[^\W\d_]{2,10}\.?,?\s+)?"
_DATES = tuple(re.compile(pattern + _CLOCK, re.I) for pattern in (
    r"(?P<year>\d{4})[-/.](?P<month>\d{1,2})[-/.](?P<day>\d{1,2})",
    r"(?P<first>\d{1,2})[-/.](?P<other>\d{1,2})[-/.](?P<year>\d{4}|\d{2})",
    _WEEKDAY + r"(?P<day>\d{1,2})(?:st|nd|rd|th|\.)?[\s-]+(?P<name>[^\W\d_]{3,10})\.?[\s,-]+(?P<year>\d{4}|\d{2})",
    _WEEKDAY + r"(?P<name>[^\W\d_]{3,10})\.?\s+(?P<day>\d{1,2})(?:st|nd|rd|th)?,?\s+(?P<year>\d{4})",
))
_MONTH_OF = re.compile(r"(?P<name>[^\W\d_]{3,10})\.?[\s,-]+(?P<year>\d{4}|\d{2})|(?P<year2>\d{4})-(?P<month>0[1-9]|1[0-2])", re.I)


def _year(said: str) -> int:
    return int(said) if len(said) == 4 else int(said) + (2000 if int(said) < 70 else 1900)


def moment(cell: Any, day_first: bool) -> str | None:
    """A date as "2026-03-14", or "2026-03-14 09:30:00" with its time; None for anything else."""
    if isinstance(cell, datetime):
        return cell.strftime("%Y-%m-%d") if cell.time() == clock(0) else cell.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(cell, date):
        return cell.isoformat()
    if not isinstance(cell, str):
        return None
    said = cell.strip()
    for pattern in _DATES:
        if not (match := pattern.fullmatch(said)):
            continue
        parts = match.groupdict()
        if parts.get("first"):
            day, month = (parts["first"], parts["other"]) if day_first else (parts["other"], parts["first"])
        else:
            day, month = parts["day"], parts.get("month") or _MONTHS.get((parts.get("name") or "").casefold(), 0)
        hour = int(parts["hour"] or 0)
        if parts["half"]:
            hour = hour % 12 + (12 if parts["half"][0] in "pP" else 0)
        try:
            when = datetime(_year(parts["year"]), int(month), int(day), hour, int(parts["minute"] or 0), int(parts["second"] or 0))
        except ValueError:
            return None
        return when.strftime("%Y-%m-%d %H:%M:%S" if parts["hour"] else "%Y-%m-%d")
    return None


def _month(cell: Any) -> str | None:
    """"Jan 2026" and "2026-01" as "2026-01"."""
    if not isinstance(cell, str) or not (match := _MONTH_OF.fullmatch(cell.strip())):
        return None
    if match["year2"]:
        return cell.strip()
    number = _MONTHS.get(match["name"].casefold())
    return f"{_year(match['year'])}-{number:02d}" if number else None


def _day_first(cells: Iterable[Any], here: bool) -> tuple[bool, bool]:
    """Whether "03/04/2026" is the 3rd of April in this column, and whether the column itself says so."""
    pairs = [(int(match["first"]), int(match["other"])) for cell in cells if isinstance(cell, str) and (match := _DATES[1].fullmatch(cell.strip()))]
    if any(first > 12 for first, _other in pairs):
        return True, True
    if any(other > 12 for _first, other in pairs):
        return False, True
    if any("." in str(cell) for cell in cells if isinstance(cell, str) and _DATES[1].fullmatch(cell.strip())):
        return True, True                                             # 03.04.2026 is written only where the day comes first
    return here, not pairs


# ------------------------------------------------------------------------------------------------ rows
def _empty(cell: Any) -> bool:
    return cell is None or (isinstance(cell, str) and cell.strip().casefold() in ("", "-", "–", "—", "n/a", "na", "null", "none", "nan", "#n/a", "#ref!", "#div/0!", "#value!"))


def _delimiter(text: str) -> str:
    """The sign that cuts the most lines into the same number of cells. csv.Sniffer took a ";" inside a quoted heading for it.

    In "1,5;2,5" both signs do; a comma is then the decimal one, so it is tried last."""
    lines, best = text[:65_536].splitlines()[:300], (0.0, ",")
    for sign in "\t;|,":
        try:
            widths = [len(row) for row in csv.reader(lines, delimiter=sign) if row]
        except csv.Error:
            continue
        several = Counter(width for width in widths if width > 1).most_common(1)
        if several and several[0][1] / len(widths) > best[0]:
            best = (several[0][1] / len(widths), sign)
    return best[1]


def _from_text(path: Path) -> tuple[list[list[Any]], str]:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", "replace")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", "replace")                    # what Excel writes for "CSV" on many computers
    first = next((line for line in text.splitlines() if line.strip()), "")
    if match := re.fullmatch(r"sep=(.)", first.strip()):               # Excel's own hint, above the headings
        return [row for row in csv.reader(io.StringIO(text.split("\n", 1)[1], newline=""), delimiter=match[1])], match[1]
    delimiter = _delimiter(text)
    try:
        return [row for _number, row in zip(range(MOST_ROWS + 30), csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), strict=False)], delimiter
    except csv.Error as error:
        raise NoTable(f"{path.name} could not be read as a table: {error}.") from error


def _from_workbook(path: Path) -> list[tuple[str, list[list[Any]], list[str]]]:
    """(title, rows, the format of each column) of the sheets that are shown."""
    from openpyxl import load_workbook

    try:
        book = load_workbook(path, read_only=True, data_only=True)
    except Exception as error:                                        # openpyxl raises zipfile, KeyError and its own errors for damaged files
        raise NoTable(f"{path.name} could not be opened as an Excel workbook. It may be damaged or protected with a password.") from error
    try:
        sheets, cells = [], 0
        for sheet in book.worksheets[:MOST_SHEETS]:
            if getattr(sheet, "sheet_state", "visible") != "visible":
                continue
            rows: list[list[Any]] = []
            # Some programs write "A1" as the size of the whole sheet; then every column is asked for.
            wide = min(MOST_COLUMNS, sheet.max_column) if (sheet.max_column or 0) > 1 else MOST_COLUMNS
            if wide == MOST_COLUMNS and hasattr(sheet, "reset_dimensions"):
                sheet.reset_dimensions()
            for cells_of_row in sheet.iter_rows(values_only=True, max_col=wide):
                row = list(cells_of_row)
                while row and row[-1] is None:
                    row.pop()
                rows.append(row)
                cells += len(row)
                if len(rows) > MOST_ROWS + 20 or cells > MOST_CELLS:
                    raise NoTable(f"{path.name} is too large for me to count exactly: more than {MOST_ROWS:,} rows or {MOST_CELLS:,} cells. Save the part you need as its own file.")
            formats = [""] * max((len(row) for row in rows[:200]), default=0)
            for shown_row in sheet.iter_rows(max_row=60, max_col=wide):
                for number, cell in enumerate(shown_row):
                    if number < len(formats) and isinstance(cell.value, (int, float)) and not formats[number]:
                        formats[number] = str(getattr(cell, "number_format", "") or "")
            sheets.append((sheet.title, rows, formats))
        return sheets
    finally:
        book.close()


def _unsaved_formulas(path: Path, tables: Sequence[Table]) -> list[str]:
    """A note on columns that look empty because their formulas were never worked out: a program wrote the file and no spreadsheet has saved it since."""
    empty = {table.title: [column.name for column in table.columns if not column.filled] for table in tables if any(not column.filled for column in table.columns)}
    if not empty:
        return []
    from openpyxl import load_workbook

    book = load_workbook(path, read_only=True)
    try:
        for title, names in empty.items():
            if any(isinstance(cell, str) and cell.startswith("=") for row in book[title].iter_rows(max_row=60, max_col=MOST_COLUMNS, values_only=True) for cell in row):
                return [f"{', '.join(f'“{name}”' for name in names[:4])} {'holds' if len(names) == 1 else 'hold'} formulas whose results are not saved in the file, so I see nothing there. Open it in your spreadsheet program, save it, and ask again."]
    finally:
        book.close()
    return []


def _is_year(cell: Any) -> bool:
    return re.fullmatch(r"(?:19|20)\d\d", str(cell).strip()) is not None


def _heading_at(rows: Sequence[Sequence[Any]]) -> tuple[int, bool]:
    """(the row the table begins with, whether that row holds the headings). A title or a note above the table fills fewer cells."""
    width = max((sum(not _empty(cell) for cell in row) for row in rows[:60]), default=0)
    for index, row in enumerate(rows[:25]):
        filled = [cell for cell in row if not _empty(cell)]
        if len(filled) < max(1, math.ceil(width * .6)):
            continue
        words = [isinstance(cell, str) and figure(cell) is None and moment(cell, True) is None and moment(cell, False) is None for cell in filled]
        if all(words):
            return index, True
        # "Product, 2024, 2025, 2026": years above figures are headings too. A single one is, when no years stand below it.
        years = [not word and _is_year(cell) for word, cell in zip(words, filled, strict=True)]
        places = [place for place, cell in enumerate(row) if not _empty(cell) and _is_year(cell)]
        below = [other[place] for other in rows[index + 1:index + 6] for place in places if place < len(other)]
        return index, words[0] and all(word or year for word, year in zip(words, years, strict=True)) and (sum(years) >= 2 or (sum(words) >= 2 and not any(_is_year(cell) for cell in below)))
    return 0, False


_TOTAL = re.compile(r"(?i)(?:grand\s+|overall\s+)?(?:sub-?\s?)?(?:totals?|sum|summe|gesamt(?:summe)?|total\s+general|totale|totaal|итого)\s*[:.]?")
_KEYWORDS = frozenset("order group by select where from to table index having limit offset join on as and or not null case when then else end in is like between union all distinct set values "
                      "default check primary key references desc asc with exists transaction".split())


def _key(name: str, taken: set[str]) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    key = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:40]
    if not key or key[0].isdigit() or key in _KEYWORDS:
        key = f"{'c' if not key or key[0].isdigit() else ''}{'_' if key and key[0].isdigit() else ''}{key}{'_' if key in _KEYWORDS else ''}"
    unique, number = key, 2
    while unique in taken:
        unique, number = f"{key}_{number}", number + 1
    taken.add(unique)
    return unique


def _column(name: str, key: str, cells: list[Any], style: str, day_first_here: bool, european: bool, notes: list[str]) -> tuple[Column, list[Any]]:
    """The column's kind, read from its cells, and the cells as figures, dates or words."""
    filled = [cell for cell in cells if not _empty(cell)]
    said = [cell for cell in filled if isinstance(cell, str)]
    column = Column(name, key, "text", filled=len(filled))
    if not filled:
        return column, [None] * len(cells)
    if not any(_is_a_name(cell) for cell in said):
        stripped = [re.sub(r"[^\d.,]", "", cell) for cell in said]
        comma = (any(_DECIMAL_COMMA.search(cell) for cell in stripped) or european) and not any(_DECIMAL_POINT.search(cell) for cell in stripped)
        figures = [None if _empty(cell) else figure(cell, comma) for cell in cells]
        found = [one for one in figures if one is not None]
        units = Counter(unit for _amount, unit in found if unit)
        # "12 kg" and "3 boxes" in one column are two different things.
        if len(found) >= .8 * len(filled) and len(units) <= 1:
            scale = 100.0 if "%" in style and not units else 1.0
            unit = next(iter(units), "%" if "%" in style else _sign_in(style))
            amounts = [None if one is None else round(one[0] * scale, 10) for one in figures]
            present = [amount for amount in amounts if amount is not None]
            column.kind, column.unit, column.left_out = "number", unit, len(filled) - len(found)
            column.low, column.high, column.different = min(present), max(present), len(set(present))
            return column, amounts
    hours = [None if _empty(cell) else _hours(cell) for cell in cells]
    if (present := [one for one in hours if one is not None]) and len(present) == len(filled):
        column.kind, column.unit, column.low, column.high, column.different = "number", "h", min(present), max(present), len(set(present))
        return column, [None if one is None else round(one, 6) for one in hours]
    day_first, certain = _day_first(said, day_first_here)
    dates = [None if _empty(cell) else moment(cell, day_first) for cell in cells]
    present = [one for one in dates if one is not None]
    if len(present) >= .9 * len(filled):
        column.kind, column.left_out, column.different = "date", len(filled) - len(present), len(set(present))
        column.low, column.high = min(present)[:10], max(present)[:10]
        if not certain:
            notes.append(f"Dates such as {next(cell for cell in said if _DATES[1].fullmatch(cell.strip()))} are read as {'day/month/year' if day_first else 'month/day/year'}.")
        return column, dates
    months = [None if _empty(cell) else _month(cell) for cell in cells]
    present = [one for one in months if one is not None]
    if len(present) == len(filled):
        column.kind, column.low, column.high, column.different = "month", min(present), max(present), len(set(present))
        return column, months
    words = [None if _empty(cell) else ("TRUE" if cell is True else "FALSE" if cell is False else moment(cell, day_first) or "") if not isinstance(cell, (str, int, float)) or isinstance(cell, bool)
             else f"{cell:g}" if isinstance(cell, float) else " ".join(str(cell).split()) for cell in cells]
    counted: dict[str, list[Any]] = {}
    for word in words:
        if word is not None:
            entry = counted.setdefault(word.casefold(), [word, 0])
            entry[1] += 1
    column.values = [(word, count) for word, count in sorted(counted.values(), key=lambda entry: -entry[1])]
    column.different = len(counted)
    return column, words


def _table(title: str, rows: list[list[Any]], formats: list[str], taken: set[str], day_first: bool, european: bool, notes: list[str]) -> Table | None:
    rows = [row for row in rows if any(not _empty(cell) for cell in row)]
    if len(rows) < 2:
        return None
    start, named = _heading_at(rows)
    heading, body = (rows[start], rows[start + 1:]) if named else ([], rows[start:])
    width = max(len(row) for row in rows[start:start + 200])
    while width >= 3 and body and sum(not _empty(cell) for cell in body[-1]) <= 1:            # a source or a remark under the table
        body.pop()
    kept = []
    for number, row in enumerate(body):
        total = next((cell for cell in row if isinstance(cell, str) and _TOTAL.fullmatch(cell.strip())), None)
        if total is not None and (number >= len(body) - 3 or "sub" in total.casefold()) and any(figure(cell) for cell in row):
            if not any(note.startswith("The row “") for note in notes):
                notes.append(f"The row “{total.strip()}” is left out, so that nothing counts twice.")
            continue
        kept.append(row)
    if not kept:
        return None
    columns, cells_of, keys = [], [], set()
    for index in range(width):
        cells = [row[index] if index < len(row) else None for row in kept]
        name = " ".join(str(heading[index]).split()) if index < len(heading) and not _empty(heading[index]) else ""
        if not name and all(_empty(cell) for cell in cells):
            continue
        name = name or f"Column {index + 1}"
        column, values = _column(name, _key(name, keys), cells, formats[index] if index < len(formats) else "", day_first, european, notes)
        columns.append(column)
        cells_of.append(values)
    return Table(title, _key(title, taken), columns, list(zip(*cells_of, strict=True)))


def _merged(columns: Sequence[Column]) -> Column:
    filled = [column for column in columns if column.filled] or list(columns[:1])
    first, low, high = filled[0], [column.low for column in filled if column.low is not None], [column.high for column in filled if column.high is not None]
    counted: dict[str, list[Any]] = {}
    for word, count in (pair for column in filled for pair in column.values):
        counted.setdefault(word.casefold(), [word, 0])[1] += count
    values = [(word, count) for word, count in sorted(counted.values(), key=lambda entry: -entry[1])]
    return Column(first.name, first.key, first.kind, first.unit, sum(column.filled for column in filled), sum(column.left_out for column in filled), min(low, default=None), max(high, default=None), values,
                  len(values) if values else max(column.different for column in filled))


def _put_together(tables: Sequence[Table], taken: set[str]) -> tuple[Table | None, tuple[str, ...]]:
    """The rows of all sheets that have the same columns, with a column naming the sheet: "in both years together" needs one table."""
    for first in tables:
        names = [column.key for column in first.columns]
        same = [table for table in tables if sorted(names) == sorted(column.key for column in table.columns)]
        columns = [[next(column for column in table.columns if column.key == name) for table in same] for name in names]
        if len(same) < 2 or len(names) < 2 or any(len({(column.kind, column.unit) for column in group if column.filled}) > 1 for group in columns):
            continue
        key = "sheet"
        while key in names:
            key += "_"
        rows = [(table.title, *(row[place] for place in places)) for table in same for places in [[next(number for number, column in enumerate(table.columns) if column.key == name) for name in names]] for row in table.rows]
        sheet = Column("Sheet", key, "text", filled=len(rows), values=[(table.title, len(table.rows)) for table in same], different=len(same))
        return Table("all sheets", _key("all sheets", taken), [sheet, *map(_merged, columns)], rows), tuple(table.key for table in same)
    return None, ()


_read: dict[tuple[str, int, int], Workbook] = {}
_read_lock = threading.Lock()


def read(path: str | Path, *, day_first: bool = True) -> Workbook:
    """The tables of a file: every shown sheet of a workbook, or the one table of a text file. The last three stay in memory."""
    file = Path(path)
    if file.suffix.casefold() not in KINDS:
        better = " Save it as .xlsx first." if file.suffix.casefold() in (".xls", ".ods", ".xlsb", ".numbers") else ""
        raise NoTable(f"I can work with Excel (.xlsx), CSV, TSV and JSON tables; {file.name} is none of these.{better}")
    if not file.is_file():
        raise NoTable(f"There is no file {file}.")
    about = file.stat()
    if about.st_size > MOST_BYTES:
        raise NoTable(f"{file.name} has {about.st_size / 1e6:,.0f} MB; I read tables of up to {MOST_BYTES / 1e6:,.0f} MB. Save the part you need as its own file.")
    mark = (str(file.resolve()), about.st_mtime_ns, about.st_size)
    with _read_lock:
        if mark in _read:
            return _read[mark]
    notes: list[str] = []
    taken: set[str] = set()
    ending, tables = file.suffix.casefold(), []
    if ending in (".xlsx", ".xlsm"):
        for title, rows, formats in _from_workbook(file):
            if (made := _table(title, rows, formats, taken, day_first, False, notes)) is not None:
                tables.append(made)
        notes += _unsaved_formulas(file, tables)
    else:
        if ending in (".json", ".jsonl", ".ndjson"):
            from app.scientific_workbench import _json_rows
            try:
                rows, delimiter = _json_rows(file.read_text(encoding="utf-8-sig"), ending, notes), ","
            except (ValueError, UnicodeError) as error:
                raise NoTable(f"{file.name} holds no table I can read: {error}") from error
        else:
            rows, delimiter = _from_text(file)
        if len(rows) > MOST_ROWS:
            raise NoTable(f"{file.name} has more than {MOST_ROWS:,} rows, too many for me to count exactly. Save the part you need as its own file.")
        if (made := _table(file.stem, [row[:MOST_COLUMNS] for row in rows], [], taken, day_first, delimiter == ";", notes)) is not None:
            tables.append(made)
    if not tables:
        raise NoTable(f"{file.name} has no table with headings and rows.")
    book = Workbook(file, tables, notes, *_put_together(tables, taken))
    with _read_lock:
        while len(_read) >= 3:
            _read.pop(next(iter(_read)))
        _read[mark] = book
    return book


def from_text(text: str, name: str) -> Workbook:
    """A table that is in memory only, such as the workbench's demo: comma-separated lines with headings."""
    notes: list[str] = []
    table = _table(name, list(csv.reader(io.StringIO(text, newline=""))), [], set(), True, False, notes)
    if table is None:
        raise NoTable(f"{name} has no table with headings and rows.")
    return Workbook(Path(name), [table], notes)


def made(title: str, key: str, names: Sequence[str], rows: Sequence[Sequence[Any]], units: dict[str, str] | None = None, one: str = "") -> Table:
    """A table of values that are ready: figures as numbers, days as 2026-03-14, everything else as words."""
    columns = []
    for number, name in enumerate(names):
        cells = [row[number] for row in rows if row[number] is not None and row[number] != ""]
        column = Column(name.replace("_", " "), name, "text", (units or {}).get(name, ""), len(cells))
        if cells and all(isinstance(cell, (int, float)) for cell in cells):
            column.kind, column.low, column.high, column.different = "number", min(cells), max(cells), len(set(cells))
        elif cells and all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(cell)) for cell in cells):
            column.kind, column.low, column.high, column.different = "date", min(cells), max(cells), len(set(cells))
        else:
            column.values = Counter(str(cell) for cell in cells).most_common()
            column.different = len(column.values)
        columns.append(column)
    return Table(title, key, columns, [tuple(None if cell == "" else cell for cell in row) for row in rows], one)


# ------------------------------------------------------------------------------------------------ asking
class _Collected:
    """An SQL aggregate that needs all its values at once."""

    def __init__(self) -> None:
        self.values: list[tuple[Any, ...]] = []

    def step(self, *values: Any) -> None:
        if all(value is not None for value in values):
            self.values.append(values)

    def figures(self) -> list[float]:
        return [float(values[0]) for values in self.values if isinstance(values[0], (int, float))]


class _Median(_Collected):
    def finalize(self) -> float | None:
        return statistics.median(self.figures()) if self.figures() else None


class _Deviation(_Collected):
    def finalize(self) -> float | None:
        return statistics.stdev(self.figures()) if len(self.figures()) > 1 else None


class _Percentile(_Collected):
    def finalize(self) -> float | None:
        ordered = sorted(self.figures())
        if not ordered:
            return None
        place = min(1.0, max(0.0, float(self.values[0][1]) / 100)) * (len(ordered) - 1)
        low = int(place)
        return ordered[low] + (ordered[min(low + 1, len(ordered) - 1)] - ordered[low]) * (place - low)


def _pairs(values: list[tuple[Any, ...]]) -> tuple[list[float], list[float]]:
    kept = [(float(a), float(b)) for a, b in values if isinstance(a, (int, float)) and isinstance(b, (int, float))]
    return [a for a, _b in kept], [b for _a, b in kept]


class _Correlation(_Collected):
    def finalize(self) -> float | None:
        from app.scientific_workbench import _pearson
        first, second = _pairs(self.values)
        return _pearson(first, second) if len(first) >= 3 else None


class _CorrelationChance(_Collected):
    def finalize(self) -> float | None:
        from app.scientific_workbench import _p_value, _pearson
        first, second = _pairs(self.values)
        found = _pearson(first, second) if len(first) >= 3 else None
        return None if found is None else _p_value(found, len(first))


class _DifferenceChance(_Collected):
    """How often chance alone would make groups differ this much: Welch's t-test for two groups, Welch's analysis of variance for more."""

    def finalize(self) -> float | None:
        groups: dict[Any, list[float]] = {}
        for value, group in self.values:
            if isinstance(value, (int, float)):
                groups.setdefault(group.casefold() if isinstance(group, str) else group, []).append(float(value))
        return difference_chance([group for group in groups.values() if len(group) >= 2])


def difference_chance(groups: list[list[float]]) -> float | None:
    """The p-value of a difference between the groups' averages, their spreads allowed to differ (Welch 1951); None when it can't be said."""
    if len(groups) < 2:
        return None
    spreads = [statistics.variance(group) for group in groups]
    if not all(spreads):
        return None if not any(spreads) else _p_of_f(groups, [spread or min(one for one in spreads if one) * 1e-6 for spread in spreads])
    return _p_of_f(groups, spreads)


def _p_of_f(groups: list[list[float]], spreads: list[float]) -> float | None:
    from scipy.special import betainc

    count = len(groups)
    weights = [len(group) / spread for group, spread in zip(groups, spreads, strict=True)]
    everything = math.fsum(weights)
    middle = math.fsum(weight * statistics.fmean(group) for weight, group in zip(weights, groups, strict=True)) / everything
    between = math.fsum(weight * (statistics.fmean(group) - middle) ** 2 for weight, group in zip(weights, groups, strict=True)) / (count - 1)
    unsure = math.fsum((1 - weight / everything) ** 2 / (len(group) - 1) for weight, group in zip(weights, groups, strict=True))
    f = between / (1 + 2 * (count - 2) / (count * count - 1) * unsure)
    free, rest = count - 1, (count * count - 1) / (3 * unsure)
    value = float(betainc(rest / 2, free / 2, rest / (rest + free * f)))
    return min(1.0, max(0.0, value)) if math.isfinite(value) else None


def _of_date(make: Callable[[date], Any]) -> Callable[[Any], Any]:
    def convert(value: Any) -> Any:
        said = str(value or "")
        try:
            return make(date.fromisoformat(said[:10] if len(said) >= 10 else f"{said[:7]}-01"))
        except ValueError:
            return None
    return convert


FUNCTIONS: dict[str, Callable[[Any], Any]] = {
    # Named as in other databases, where month() is a number: written the other way round the brain compared "2026-03" with 3.
    "year": _of_date(lambda day: day.year), "month": _of_date(lambda day: day.month), "quarter": _of_date(lambda day: (day.month + 2) // 3), "week": _of_date(lambda day: day.isocalendar()[1]),
    "year_month": _of_date(lambda day: f"{day:%Y-%m}"), "year_quarter": _of_date(lambda day: f"{day.year}-Q{(day.month + 2) // 3}"), "year_week": _of_date(lambda day: "{}-W{:02d}".format(*day.isocalendar()[:2])),
    "weekday": _of_date(lambda day: ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")[day.weekday()]),
    "month_name": _of_date(lambda day: ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")[day.month - 1]),
}
AGGREGATES: dict[str, tuple[int, type]] = {"median": (1, _Median), "stdev": (1, _Deviation), "percentile": (2, _Percentile), "corr": (2, _Correlation),
                                           "p_corr": (2, _CorrelationChance), "p_difference": (2, _DifferenceChance)}
_ALLOWED = frozenset((sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE))


class Refused(ValueError):
    """The query is no single SELECT on the table, or it took too long."""


@dataclass
class Result:
    columns: list[str]
    rows: list[tuple[Any, ...]]
    more: bool = False


class Query:
    """A copy of the tables in memory. One SELECT at a time; nothing else is possible, and nothing is written anywhere."""

    def __init__(self, book: Workbook) -> None:
        self.book, self.connection = book, sqlite3.connect(":memory:", check_same_thread=False)
        for table in (*book.tables, *([book.together] if book.together is not None else [])):
            shown = ", ".join(f'"{column.key}" {"REAL" if column.kind == "number" else "TEXT COLLATE NOCASE"}' for column in table.columns)
            self.connection.execute(f'CREATE TABLE "{table.key}" ({shown})')
            self.connection.executemany(f'INSERT INTO "{table.key}" VALUES ({", ".join("?" * len(table.columns))})', table.rows)
        self.connection.commit()
        for name, make in FUNCTIONS.items():
            self.connection.create_function(name, 1, make, deterministic=True)
        for name, (count, kind) in AGGREGATES.items():
            self.connection.create_aggregate(name, count, kind)  # type: ignore[arg-type]
        if hasattr(self.connection, "setconfig"):                       # a misspelt column in double quotes is an error, not a word
            self.connection.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)
        if hasattr(self.connection, "setlimit"):
            self.connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4_000_000)
        self.connection.set_authorizer(self._allow)

    @staticmethod
    def _allow(action: int, first: str | None, second: str | None, *_rest: Any) -> int:
        named = str(second or first or "").casefold()
        return sqlite3.SQLITE_OK if action in _ALLOWED and named not in ("load_extension", "readfile", "writefile", "edit") else sqlite3.SQLITE_DENY

    def run(self, sql: str) -> Result:
        said = str(sql or "").strip().rstrip(";").strip()
        if not re.match(r"(?i)(?:select|with)\b", said):
            raise Refused("Only one SELECT is run.")
        said = self._with_table(said)
        until = time.monotonic() + SECONDS
        self.connection.set_progress_handler(lambda: int(time.monotonic() > until), 20_000)
        try:
            found = self.connection.execute(said)
            rows = found.fetchmany(MOST_RESULTS + 1)
            return Result([str(column[0]) for column in found.description or ()], rows[:MOST_RESULTS], len(rows) > MOST_RESULTS)
        except sqlite3.OperationalError as error:
            if "interrupted" in str(error):
                raise Refused(f"The query took longer than {SECONDS:.0f} seconds.") from error
            raise Refused(str(error)) from error
        except sqlite3.Error as error:                                  # "not authorized", two statements at once, …
            raise Refused(str(error)) from error
        finally:
            self.connection.set_progress_handler(None, 0)

    def _with_table(self, sql: str) -> str:
        """A query that forgot its FROM: with one table there is only one it can mean."""
        bare = re.sub(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"", lambda match: " " * len(match[0]), sql)
        if re.search(r"(?i)\bfrom\b", bare):
            return sql
        if len(self.book.tables) != 1:
            raise Refused("The query has no FROM: name the table it reads.")
        end = re.search(r"(?i)\b(?:where|group\s+by|having|order\s+by|limit)\b", bare)
        at = end.start() if end else len(sql)
        return f'{sql[:at].rstrip()} FROM "{self.book.tables[0].key}" {sql[at:]}'.rstrip()

    def close(self) -> None:
        self.connection.close()
