"""Values a program read wrongly on their way from one table to another.

"Make clean.csv out of messy.csv, every amount as a plain number": 2.310,70 became 2.31 and 5.691,48 became 5.69. The program had ended well, the file
was there, eight rows of eight, and nobody noticed (office tasks, 28 December 2026). Whoever writes 2.310,70 means 2310.70: where a point and a comma both
stand in a number, the last of them is the decimal sign. And 03.11.2026, with points, is the third of November.

Only what is certain is named: the right value is nowhere in the new file, and a wrong reading of it is. A file that leaves rows out, adds up or rounds
is no reason for a word.
"""
from __future__ import annotations

import csv
import io
import re
from datetime import date
from pathlib import Path

TABLES = frozenset({".csv", ".tsv", ".txt", ".json", ".jsonl", ".md", ".xml", ".html"})
MOST_BYTES = 2_000_000
_AMOUNT = re.compile(r"[-+]?(?:\d{1,3}(?:[.,'\u2019 \u00a0]\d{3})+|\d+)[.,]\d{1,2}")
_CURRENCY = re.compile(r"(?i)^(?:[$\u20ac\u00a3\u00a5]|eur|usd|gbp|chf)\s*|\s*(?:[$\u20ac\u00a3\u00a5]|eur|usd|gbp|chf)$")
_DAY = re.compile(r"(\d{1,2})\.(\d{1,2})\.(\d{4})")
_PLAIN = re.compile(r"(?<![\w.,-])-?\d+(?:\.\d+)?(?![\w,]*\d)")


def amount(text: str) -> float | None:
    """The number an amount stands for, in either writing: 2.310,70 and 2,310.70 are both 2310.7. None when it is none, or when it cannot be told (1.430)."""
    bare = _CURRENCY.sub("", str(text or "").strip())
    if not _AMOUNT.fullmatch(bare):
        return None
    whole, cents = re.fullmatch(r"(.*)[.,](\d{1,2})", bare).groups()
    return float(re.sub(r"[^\d+-]", "", whole) + "." + cents)


def _misreadings(text: str) -> set[float]:
    """What comes out when the signs of an amount are taken the wrong way round, or left out."""
    bare = _CURRENCY.sub("", str(text or "").strip()).replace(" ", "").replace("\u00a0", "")
    found = set()
    for reading in (bare.replace(",", ""), bare.replace(".", "").replace(",", "."), bare.replace(",", "."), re.sub(r"[.,']", "", bare)):
        try:
            found.add(round(float(reading), 2))
        except ValueError:
            continue
    return found


def _cells(text: str, suffix: str) -> list[str]:
    if suffix in {".csv", ".tsv"}:
        first = text.lstrip("\ufeff").split("\n", 1)[0]
        sign = "\t" if suffix == ".tsv" else max(",;\t|", key=first.count)
        return [cell.strip() for row in csv.reader(io.StringIO(text), delimiter=sign) for cell in row]
    return re.findall(r"[^\s\"'<>|;]+", text)


def misread(source: str, target: str, *, source_kind: str = ".csv", target_kind: str = ".csv", most: int = 4) -> list[tuple[str, str, str]]:
    """(as it was written, what it means, what the new text has instead) for every value that was certainly read wrongly."""
    try:
        read, made = _cells(source, source_kind.lower()), "\n".join(_cells(target, target_kind.lower()))
    except csv.Error:
        return []
    numbers = {round(float(one), 2) for one in _PLAIN.findall(made)} | {value for cell in made.split("\n") if (value := amount(cell)) is not None}
    found: list[tuple[str, str, str]] = []
    for cell in dict.fromkeys(read):
        if (right := amount(cell)) is not None and right not in numbers:
            if wrong := sorted(value for value in _misreadings(cell) - {right} if value in numbers and value):
                found.append((cell, f"{right:.2f}", f"{wrong[0]:g}"))
        elif day := _DAY.fullmatch(cell):
            number, month, year = map(int, day.groups())
            try:
                meant, turned = date(year, month, number), date(year, number, month)
            except ValueError:
                continue                                                             # the thirteenth month: it cannot be read the other way round
            if meant != turned and meant.isoformat() not in made and cell not in made and turned.isoformat() in made:
                found.append((cell, meant.isoformat(), turned.isoformat()))
        if len(found) == most:
            break
    return found


#: What stands between the fault, which the person is told too, and the way to put it right, which is for the brain alone.
_HOW = " Correct the program and write the file again."
#: Told only that 5,556.02 is 5556.02, the brain wrote "a comma means decimals" into five programs in a row (28 December 2026).
READS_BOTH = r'''def amount(text):                                    # 2.310,70 and 2,310.70 are both 2310.7
    text = re.sub(r"[^\d.,-]", "", text)
    last = max(text.rfind("."), text.rfind(","))
    if last < 0 or len(text) - last > 3:             # no decimals: 1,430 and 1.430 are 1430
        return float(re.sub(r"[.,]", "", text))
    return float(re.sub(r"[.,]", "", text[:last]) + "." + text[last + 1:])'''


def for_the_person(note: str) -> str:
    """The fault without the way to put it right."""
    return note.split(_HOW, 1)[0].rstrip(".")


def told(sources: list[Path], target: Path) -> str:
    """One sentence about the values of these files that stand in the new one wrongly read; "" when none does, or when a file cannot be read."""
    said, amounts, days = [], False, False
    for source in sources:
        try:
            if source == target or not {source.suffix.lower(), target.suffix.lower()} <= TABLES or max(source.stat().st_size, target.stat().st_size) > MOST_BYTES:
                continue
            wrong = misread(source.read_text(encoding="utf-8-sig", errors="replace"), target.read_text(encoding="utf-8-sig", errors="replace"),
                            source_kind=source.suffix, target_kind=target.suffix)
        except OSError:
            continue
        said += [f"{source.name} says {written}, which is {right}, and {target.name} has {instead}" for written, right, instead in wrong]
        days = days or any(right.count("-") == 2 for _, right, _ in wrong)
        amounts = amounts or any(right.count("-") < 2 for _, right, _ in wrong)
    if not said:
        return ""
    return ("Values were read wrongly: " + "; ".join(said) + "." + _HOW
            + (" Where a point and a comma both stand in a number, the last of them is the decimal sign. Read every amount with this function, as it is here (import re):\n" + READS_BOTH if amounts else "")
            + ("\nA date with points begins with the day: datetime.strptime(text, \"%d.%m.%Y\")." if days else ""))
