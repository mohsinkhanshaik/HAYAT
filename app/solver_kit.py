"""Ready at hand inside the brain's own calculations (``run_python`` in app/agent/hands.py).

A language model slips where a program does not: it loses track of a count, tries three rules and believes the third, gives two people
the same day. It is good at saying what the puzzle *is*. So the brain states the names, the values and the rules, and ``solve`` finds
every assignment that fits (one answer, several or none); ``find_rules`` tries thousands of rules on examples (app/rule_search.py);
``rows`` reads a table out of a file the brain has read, so that no figure is copied by hand.

This file is plain Python without state. HAYAT runs it inside the calculation sandbox (app/compute_sandbox.py), in a process of its own
without files or network: ``FILES`` is what HAYAT put there, the texts by file name.
"""
import csv
import re
import unicodedata
from fractions import Fraction

FILES: dict = {}
#: Files too long to be here whole, with what is missing: said when a program uses one, never passed over.
CUT: dict = {}
#: Values tried at most before ``solve`` gives up.
MOST_TRIED = 2_000_000


class _Open(Exception):
    """A rule asked for a name that has no value yet."""


class _Sofar(dict):
    """The assignment as far as it goes. A rule that reads a name without a value yet cannot be judged yet."""

    def __init__(self, names):
        super().__init__()
        self.names = names

    def __missing__(self, name):
        if name in self.names:
            raise _Open(name)
        raise KeyError(f"{name!r} is none of the names: {sorted(map(str, self.names))[:40]}")


def solve(values, rules=(), different=(), most=2):
    """Every way (at most ``most``) to give each name one of its values so that all rules hold.

    ``values``: {"Ana": [1, 2, 3], "Ben": [1, 2, 3]}. ``rules``: functions of the assignment, lambda v: v["Ana"] < v["Ben"].
    ``different``: groups of names whose values all differ, [["Ana", "Ben"]]. Returns a list of dictionaries; [] means that no
    assignment fits, two that the rules leave it open.

    ``rules`` may carry the sentence each of them stands for: {"Ana speaks before Ben": lambda v: ...}. They are then counted and listed, so that a
    sentence of the text that was left out is seen."""
    values = {name: list(dict.fromkeys(options)) for name, options in values.items()}
    named = list(rules.items()) if isinstance(rules, dict) else [rule if isinstance(rule, (tuple, list)) else ("", rule) for rule in rules]
    rules = [rule for _said, rule in named]
    if any(said for said, _rule in named):
        print(f"{len(named)} conditions: " + "; ".join(f"{number}. {str(said)[:90]}" for number, (said, _rule) in enumerate(named, 1)))
    groups = [list(group) for group in ([different] if different and isinstance(next(iter(different)), str) and all(name in values for name in different) else different)]
    for name in (name for group in groups for name in group):
        if name not in values:
            raise KeyError(f"{name!r} is none of the names: {sorted(map(str, values))[:40]}")
    beside = {name: {other for group in groups if name in group for other in group} - {name} for name in values}
    v, found, tried = _Sofar(set(values)), [], 0
    waits = [None] * len(rules)                          # the name each undecided rule asked for last

    def holds():
        settled = []
        for index, rule in enumerate(rules):
            if waits[index] is True or waits[index] is not None and waits[index] not in v:
                continue
            before = waits[index]
            try:
                fits = rule(v)
            except _Open as missing:
                waits[index] = missing.args[0]
                settled.append((index, before))
                continue
            settled.append((index, before))
            waits[index] = True
            if not fits:
                return False, settled
        return True, settled

    def go(left):
        nonlocal tried
        if not left:
            found.append(dict(v))
            return len(found) >= most
        name = min(left, key=lambda item: len(left[item]))
        others = {item: options for item, options in left.items() if item != name}
        for value in left[name]:
            tried += 1
            if tried > MOST_TRIED:
                raise RuntimeError(f"more than {MOST_TRIED:,} values tried: give fewer possible values or more rules")
            v[name] = value
            rest, dead = others, False
            if beside[name]:
                rest = {item: [option for option in options if option != value] if item in beside[name] else options for item, options in others.items()}
                dead = any(not options for options in rest.values())
            if not dead:
                fits, settled = holds()
                if fits and go(rest):
                    return True
                for index, before in reversed(settled):
                    waits[index] = before
            del v[name]
        return False

    fits, _ = holds()                                    # rules about nothing at all
    if fits:
        go(values)
    return found


def places_between(one, other):
    """How many places lie between two: 0 for neighbours. "Exactly 3 talks between Ana and Ben" is places_between(v["Ana"], v["Ben"]) == 3."""
    return abs(one - other) - 1


def next_to(one, other):
    """Side by side, on whichever side."""
    return abs(one - other) == 1


def lies_between(one, first, second):
    """Somewhere between two others, not necessarily right between them, whichever of the two comes first."""
    return min(first, second) < one < max(first, second)


def partner(found, one, group):
    """The member of a group that shares the place of ``one`` in every solution, or is at the place ``one``: partner(found, "Florin", pets).

    With the only solution in front of it, the brain read out the wrong name twice in two house puzzles (28 December 2026)."""
    if not found:
        return "no solution"
    found = [found] if isinstance(found, dict) else found
    names = []
    for solution in found:
        place = solution[one] if one in solution else one
        names.append(", ".join(str(name) for name in group if name != one and solution.get(name) == place) or "nobody")
    different = list(dict.fromkeys(names))
    return different[0] if len(different) == 1 else "not determined: " + " or ".join(different)


_SAID = set()                                            # what held() has said once in this program


def _way(pairs, start, goal):
    """The shortest chain of comparisons from one name to another, [] when none leads there."""
    after = {}
    for first, second in pairs:
        after.setdefault(first, []).append(second)
    ways, seen = [[start]], set()
    while ways:
        way = ways.pop(0)
        for name in after.get(way[-1], ()):
            if name == goal:
                return [*way, name]
            if name not in seen:
                seen.add(name)
                ways.append([*way, name])
    return []


def who_is_ahead(pairs, one, other):
    """Which of two stands ahead, from comparisons [("Ida", "Jon"), ...], each with the one ahead first: its name, "cannot be told", or "contradiction" when they cannot all be true.

    "Dagny is faster than Esme, Esme is faster than Sabine" stood among eleven statements, and the reply was that nothing was said about Dagny and Sabine (sealed exam, 29 December 2026)."""
    pairs = [tuple(pair) for pair in pairs]
    names = dict.fromkeys(name for pair in pairs for name in pair)
    for name in (one, other):
        if name not in names:
            raise KeyError(f"{name} stands in none of the comparisons; they name {', '.join(names)}")
    if loop := next((way for name in names if (way := _way(pairs, name, name))), None):
        print("they cannot all be true:", " > ".join(loop))
        return "contradiction"
    for first, second in ((one, other), (other, one)):
        if way := _way(pairs, first, second):
            print(" > ".join(way))
            return first
    return "cannot be told"


def whole_order(pairs):
    """Everybody in one order, the one ahead of all first, when the comparisons settle it: "Ida, Jon, Kim"; otherwise what they leave open, or "contradiction"."""
    pairs = [tuple(pair) for pair in pairs]
    names = list(dict.fromkeys(name for pair in pairs for name in pair))
    if loop := next((way for name in names if (way := _way(pairs, name, name))), None):
        print("they cannot all be true:", " > ".join(loop))
        return "contradiction"
    order = sorted(names, key=lambda name: -sum(bool(_way(pairs, name, other)) for other in names))
    loose = [(a, b) for a, b in zip(order, order[1:]) if not _way(pairs, a, b)]
    return ", ".join(order) if not loose else "cannot be told: " + "; ".join(f"{a} and {b} may stand either way" for a, b in loose)


def held(changes, when):
    """The value in force at a time, from [(when it began, value), ...]: the last one that had begun by then.

    "From May a visit costs 420" was worked out as from June on, and a month before the agreement counted as in it: five bills of ten came out
    wrong (28 December 2026). So the brain writes down what the papers say, a beginning and a value, and which one holds is looked up."""
    begun = [(start, place, value) for place, (start, value) in enumerate(changes) if _moment(start) <= _moment(when)]
    if not begun and changes and all(isinstance(value, (int, float)) for _start, value in changes):
        # "From August a room charge of 50": before it there was none. With an error here every such bill took the brain another round (sealed exam, 28 December
        # 2026); told in what the program prints, it sees whether something else held then.
        first = min((start for start, _value in changes), key=_moment)
        told = f"NOTE: {list(changes)} says nothing about the time before {first}: counted as 0 there. If another value held before, begin the list with it."
        if told not in _SAID:
            _SAID.add(told)
            print(told)
        return 0
    if not begun:
        # The corrected line stands in the message: a brain copies what it is shown, and told only what was wrong one sent the same program eight times.
        raise ValueError(f"nothing held yet at {when}: the first begins at {min((start for start, _value in changes), key=_moment, default='no time')}. "
                         f"If there was no such charge before, write the list as {[(when, 0), *changes]}; otherwise put the value of that time in place of the 0")
    return max(begun, key=lambda one: (_moment(one[0]), one[1]))[2]


def _moment(value):
    """A time that can be compared: "2026-5" lies before "2026-10", and a month begins on its first day."""
    if isinstance(value, str):
        parts = value.strip().replace("/", "-").replace(".", "-").split("-")
        if parts and all(part.isdigit() for part in parts):
            return tuple(int(part) for part in parts) + (1,) * (3 - len(parts))
    try:
        return (value.year, value.month, value.day)
    except AttributeError:
        return value if isinstance(value, tuple) else (value,)


def later(day, *, days=0, weeks=0, months=0, years=0):
    """The day so much later, or earlier with numbers below 0. A month has no such day: its last one, as contracts and banks count it.

    "At least 4 months before 31 March" ended in "day must be in range 1..30 for month 11", and the program was written a second time (28 December 2026)."""
    from datetime import timedelta

    year, month = divmod(day.year * 12 + day.month - 1 + months + 12 * years, 12)
    last = (day.replace(year=year + (month == 11), month=(month + 1) % 12 + 1, day=1) - timedelta(days=1)).day
    return day.replace(year=year, month=month + 1, day=min(day.day, last)) + timedelta(days=days + 7 * weeks)


def stands_in(name, *words):
    """The line of a paper that was read in which one of these words stands, or "": stands_in("booking.txt", "member"). It says what it found.

    A rule with a condition holds only when the papers of the case name it. "Goods from the sale: a voucher" was applied to a toaster whose order says nothing of a sale, by two versions of HAYAT out of two, and
    told beside the rule to look for the words the brain still took it for granted (29 December 2026). In a program it is looked up."""
    lines = [line.strip() for line in _text(name).splitlines() if line.strip()]
    for word in words:
        plain = " ".join(str(word).lower().split())
        for line in lines:
            if re.search(rf"(?<!\w){re.escape(plain)}", " ".join(line.lower().split())):
                print(f"{word!r} stands in {name}: {line[:200]}")
                return line
    print(f"{' / '.join(repr(str(word)) for word in words)}: stands nowhere in {name}, so this condition is not met")
    return ""


def first_end(given, every="month", **notice):
    """The first day on which something can end that only ends with a week, month, quarter, half-year or year, when notice is given on this day: first_end(date(2031, 6, 3), "half-year", weeks=6).

    "Always to the end of a calendar quarter, notice at least 2 months before that day", given on 10 May, became 31 July in three versions of HAYAT out of three (sealed exam, 29 December 2026)."""
    from datetime import date, timedelta

    given = given if hasattr(given, "month") else date(*_moment(given)[:3])
    given = date(given.year, given.month, given.day)
    said = re.sub(r"[^a-z]+", " ", str(every).lower()).strip()
    size = next((much for word, much in (("half", 6), ("quarter", 3), ("month", 1), ("year", 12)) if word in said), 0)
    if not size and "week" not in said:
        raise ValueError(f"{every!r}: say 'week', 'month', 'quarter', 'half-year' or 'year'")
    for step in range(600):
        if size:
            place = given.year * 12 + given.month - 1 + step
            if (place + 1) % size:
                continue
            end = date((place + 1) // 12, (place + 1) % 12 + 1, 1) - timedelta(days=1)
        else:
            end = given + timedelta(days=6 - given.weekday() + 7 * step)
        if later(end, **{name: -much for name, much in notice.items()}) >= given:
            return end
    raise ValueError("no such day in the next 50 years")


def months(first, last):
    """Every month from the first to the last, both included: months("2026-04", "2026-09")."""
    (year, month), end = _moment(first)[:2], _moment(last)[:2]
    found = []
    while (year, month) <= end and len(found) < 1200:
        found.append(f"{year}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return found


def _text(name):
    """The text of a file that was read, by its name or its path."""
    asked = "/" + str(name).replace("\\", "/").strip("/").casefold()
    fitting = [item for item in FILES if asked.endswith("/" + item.casefold())] or [item for item in FILES if ("/" + item.casefold()).endswith(asked)]
    if len(fitting) > 1:
        raise KeyError(f"{name} stands for several files: {', '.join(fitting)}; name one of them")
    for item in fitting:
        if CUT.get(item):
            print(f"NOTE: {CUT.pop(item)}")
        return FILES[item]
    raise FileNotFoundError(f"{name} has not been read; read it with read_file first" + (f" (read so far: {', '.join(FILES)})" if FILES else ""))


class _Lines:
    """A text that was read, used like an open file."""

    def __init__(self, text):
        self._left = iter(text.splitlines(True))

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        return False

    def __iter__(self):
        return self._left

    def __next__(self):
        return next(self._left)

    def read(self):
        return "".join(self._left)

    def readline(self):
        return next(self._left, "")

    def readlines(self):
        return list(self._left)

    def close(self):
        self._left = iter(())


def opened(name, mode="r", *_settings, **_more):
    """``open`` inside a calculation: the text HAYAT has read, line by line; nothing is ever written."""
    if any(letter in str(mode) for letter in "wax+"):
        raise PermissionError("nothing is written from here; print what you need, or save it with write_file")
    return _Lines(_text(name))


def table_lines(lines, notes=False):
    """(the separator, the lines of the table) in a text: a sentence above the heading is left out, and with ``notes`` every line between the rows that has no separator."""
    lines = [line for line in lines if line.strip()]
    if not lines:
        return ",", []
    mark = max("|;\t,", key=lambda one: sum(one in line for line in lines))              # of two in as many lines the comma comes last: it stands in "20,50" too
    start = next((place for place, line in enumerate(lines) if mark in line), 0)
    return mark, [line for line in lines[start:] if mark in line or not notes]


def rows(name, sheet=None):
    """The rows of a CSV, TSV or Excel file among FILES as dictionaries; whole and decimal numbers are numbers. ``sheet``: which one of a workbook."""
    lines, sheets = [], {}
    for line in _text(name).splitlines():
        if line.startswith("[Sheet: ") and line.endswith("]"):
            lines = sheets.setdefault(line[8:-1], [])
        elif line.strip():
            lines.append(line)
    if sheets:                                           # a workbook, as app/document_text.py writes it out: cells between upright lines
        named = [item for item in sheets if item.casefold() == str(sheet or "").strip().casefold()]
        if sheet and not named:
            raise KeyError(f"{name} has no sheet {sheet}; it has {', '.join(sheets)}")
        if not sheet and len(sheets) > 1:
            print(f"NOTE: {name} has the sheets {', '.join(sheets)}; these are the rows of {next(iter(sheets))}. rows(name, 'sheet') gives another.")
        lines = sheets[named[0] if named else next(iter(sheets))]
    if not lines:
        return []
    mark, lines = ("|", lines) if sheets else table_lines(lines, notes=str(name) == "pasted.txt")
    if mark == "|" and not sheets:                       # "| name | price |" with a line of dashes below the heading
        lines = [line.strip().strip("|") for line in lines if set(line) - set("|-: ")]

    def value(cell):
        cell = (cell or "").strip()
        for kind in (int, float):
            try:
                return kind(cell) if not (len(cell) > 1 and cell[0] == "0" and cell.isdigit()) else cell
            except ValueError:
                pass
        return cell

    return [{(key or "").strip(): value(cell) if isinstance(cell, str) or cell is None else cell for key, cell in row.items()}
            for row in csv.DictReader(lines, delimiter=mark)]


#: One name for what an address or a company is written with in several ways.
_WORDS_FOR = {"street": "st", "str": "st", "strasse": "st", "road": "rd", "avenue": "ave", "av": "ave", "lane": "ln", "drive": "dr", "square": "sq", "and": "&", "und": "&", "saint": "st"}
_LEGAL_FORMS = {"ltd", "limited", "gmbh", "inc", "llc", "llp", "plc", "co", "corp", "corporation", "company", "ag", "sa", "sarl", "srl", "bv", "nv", "ug", "kg", "pty", "pvt"}


def one_form(value):
    """A value in a bare form that can be compared, however it was written: an e-mail address in small letters, a telephone number by its last nine digits
    (+44 7..., 0044 7... and 07... are one), anything else in small letters without signs, accents and a company's legal form."""
    text = str("" if value is None else value).strip()
    if "@" in text:
        return re.sub(r"[\s<>]|^mailto:", "", text.lower())
    digits = re.sub(r"\D", "", text)
    if len(digits) >= 7 and not re.search(r"[^\W\d_]", re.sub(r"(?i)\b(?:tel|telephone|phone|mobile|mob|fax|cell)\b", "", text)):
        return digits[-9:]
    plain = "".join(letter for letter in unicodedata.normalize("NFKD", text.lower().replace("ß", "ss")) if not unicodedata.combining(letter))
    words = [_WORDS_FOR.get(word, word) for word in re.findall(r"[^\W_]+|&", plain)]
    while len(words) > 1 and words[-1] in _LEGAL_FORMS:
        words.pop()
    return " ".join(words)


def same_ones(table, *columns):
    """The rows that belong together because one of these columns holds the same, however it is written: same_ones(rows("contacts.csv"), "email", "phone").

    A list of groups, those of one row included, so its length is how many different ones there are. When A shares the address with B and B the number with C, all three are one.
    A program that dropped the plus of +44 and then looked for it left two of eleven people twice in the list (28 December 2026)."""
    table = list(table)
    missing = [column for column in columns if table and column not in table[0]]
    if missing or not columns:
        raise KeyError(f"no column {', '.join(missing) or 'named'}; the table has {', '.join(map(str, table[0] if table else []))}")
    leads = list(range(len(table)))

    def lead(one):
        while leads[one] != one:
            leads[one] = leads[leads[one]]
            one = leads[one]
        return one

    seen = {}
    for place, row in enumerate(table):
        for column in columns:
            form = one_form(row[column])
            if form and form not in ("n a", "none", "unknown", "0"):
                kind = "mail" if "@" in form else "number" if form.isdigit() else column            # a number is the same one in the column "phone" and in "mobile"
                leads[lead(place)] = lead(seen.setdefault((kind, form), place))
    groups = {}
    for place, row in enumerate(table):
        groups.setdefault(lead(place), []).append(row)
    return list(groups.values())


def _money(value):
    """An amount as a number, however it is written: 1200.5, "1,200.50", "1.200,50 EUR", "(80.00)"."""
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[^\d.,()-]", "", str(value or ""))
    mark = max(text.rfind("."), text.rfind(","))
    if mark >= 0 and len(re.sub(r"\D", "", text[mark:])) == 3 and not ("," in text and "." in text):
        mark = -1                                                                    # "1,200" is a thousand and two hundred
    whole, cents = (text[:mark], text[mark:]) if mark >= 0 else (text, "")
    number = float((re.sub(r"\D", "", whole) or "0") + "." + (re.sub(r"\D", "", cents) or "0"))
    return -number if text.startswith(("-", "(")) else number


def still_open(bills, payments, number="invoice", amount="amount", who="client", paid="amount", by="from", says="reference"):
    """The bills again, each with what came in for it ("came_in") and what is missing ("left"), once every payment is set against them.

    The words are the names of the columns: number, amount and who of the bills, paid, by and says of the payments. A payment goes to the bills whose numbers its text names, one
    after the other and to none more than it asks for. Without a number it goes to the bill of the same payer over just that amount, to those of theirs that make it together, or
    to the only one they have open. What was placed without a number, and what could not be placed, is printed.

    By numbers alone, "thank you for the good work" was no payment, and what was paid came out as open; one transfer for two invoices was split down the middle (29 December 2026)."""
    from itertools import combinations

    bills, payments, told = [dict(bill) for bill in bills], list(payments), []
    if by and payments and by not in payments[0] and bills and who in bills[0]:            # by='client', for a column "from": the one that holds the names of the bills
        names = {one_form(bill[who]) for bill in bills}
        share, column = max((sum(one_form(payment.get(column)) in names for payment in payments) / len(payments), column) for column in payments[0])
        if share >= .5:
            told.append(f"the payments have no column {by}; the payer is taken from the column {column}")
            by = column
    for table, columns in ((bills, (number, amount, who)), (payments, (paid, by, says))):
        missing = [column for column in columns if column and table and column not in table[0]]
        if missing:
            raise KeyError(f"no column {', '.join(missing)}; the table has {', '.join(map(str, table[0]))}")
    for bill in bills:
        bill["came_in"], bill["left"] = 0.0, round(_money(bill[amount]), 2)

    def put(chosen, rest):
        for bill in sorted(chosen, key=lambda one: one["left"] > 0):                      # a credit note among them comes first: it adds to what was sent
            part = min(rest, bill["left"])
            bill["came_in"], bill["left"], rest = round(bill["came_in"] + part, 2), round(bill["left"] - part, 2), round(rest - part, 2)
        return rest

    def place_of(parts, text):
        """Where such a number stands in a text, or -1; 1651 is not the amount 1651.00."""
        before, after = r"(?<!\d)" if parts[0].isdigit() else r"(?<![^\W\d_])", r"(?!\d|[.,]\d\d\b)" if parts[-1].isdigit() else r"(?![^\W\d_])"
        found = re.search(before + r"[\W_]*".join(parts) + after, text)
        return found.start() if found else -1

    def named(text):
        text = str("" if text is None else text).lower()
        whole = [(re.findall(r"[^\W\d_]+|\d+", str(bill[number]).lower()), bill) for bill in bills]
        last = [([rf"0*{parts[-1].lstrip('0')}"], bill) for parts, bill in whole if len(parts) > 1 and parts[-1].isdigit() and len(parts[-1].lstrip("0")) > 1]     # "no. 14" for INV-2026-014
        for numbers in (whole, last):
            found = [(at, bill) for parts, bill in numbers if parts and (at := place_of(parts, text)) >= 0]
            if found:
                return [bill for _at, bill in sorted(found, key=lambda one: one[0])]
        return []

    def of(chosen):
        return " and ".join(str(bill[number]) for bill in chosen)

    without = []
    for payment in payments:
        sum_, chosen = _money(payment[paid]), named(payment[says]) if says else []
        if not chosen:
            without.append(payment)
            continue
        asked = sum(bill["left"] for bill in chosen)
        rest = put(chosen, sum_)
        if rest > .004:
            told.append(f"{rest:.2f} of the {sum_:.2f} for {of(chosen)} is more than was open there")
        elif len(chosen) > 1 and asked - sum_ > .004:
            told.append(f"the {sum_:.2f} for {of(chosen)} does not cover them all; it was set against them in this order")
    for payment in without:
        sum_, payer = _money(payment[paid]), set(one_form(payment[by]).split()) if by else set()
        words = f"{sum_:.2f}" + (f" from {payment[by]}" if by else "") + (f" ({str(payment[says]).strip()!r})" if says and str(payment[says] or "").strip() else "")
        still = [bill for bill in bills if bill["left"] > .004]
        theirs = [bill for bill in still if payer and who and (names := set(one_form(bill[who]).split())) and (names <= payer or payer <= names)]
        exact = [bill for bill in theirs or still if abs(bill["left"] - sum_) < .005]
        together = [] if exact else [group for size in range(2, min(len(theirs), 8) + 1) for group in combinations(theirs[:14], size) if abs(sum(bill["left"] for bill in group) - sum_) < .005]
        if exact and (theirs or len(exact) == 1):
            chosen, why = exact[:1], "the amount fits" if theirs else "only the amount fits, the payer is another one"
        elif len(together) == 1:
            chosen, why = list(together[0]), "together they make this amount"
        elif len(theirs) == 1 and sum_ < theirs[0]["left"]:
            chosen, why = theirs, "the only one of theirs that is open; a part of it"
        else:
            told.append(f"{words} names no number and fits no open one: it is counted nowhere, ask what it was for")
            continue
        put(chosen, sum_)
        told.append(f"{words} names no number; counted for {of(chosen)}: {why}")
    for line in told:
        print(f"NOTE: {line}")
    return bills


def _zone(name):
    """A time zone by its name ("Asia/Kolkata") or its city; None for "here", the clock of this computer."""
    from zoneinfo import ZoneInfo, available_timezones

    said = str(name or "").strip()
    if said.casefold() in ("", "here", "local"):
        return None
    try:
        return ZoneInfo(said)
    except (KeyError, ValueError, OSError):
        city = one_form(said.replace("_", " "))
        fitting = sorted(zone for zone in available_timezones() if "/" in zone and one_form(zone.rsplit("/", 1)[1].replace("_", " ")) == city)
    if not fitting:
        raise KeyError(f"no time zone {said!r}: write it as Area/City, such as 'Asia/Kolkata' for Mumbai")
    return ZoneInfo(fitting[0])


def _clock(value):
    """(hour, minute) of a clock time: 9, "9:00", "17.30", "5 pm", "noon", "24:00"."""
    if hasattr(value, "hour"):
        return value.hour, value.minute
    text = str(value).strip().casefold()
    if text in ("noon", "midday", "midnight"):
        return (24, 0) if text == "midnight" else (12, 0)
    found = re.fullmatch(r"(\d{1,2})(?:[:.h](\d{2}))?(?::\d{2})?\s*(?:([ap])\.?\s*m\.?|o'clock|h)?", text)
    if not found or int(found[1]) > 24 or int(found[2] or 0) > 59:
        raise ValueError(f"{value!r} is no clock time; write it as '17:30'")
    hour = int(found[1]) % 12 + (12 if found[3] == "p" else 0) if found[3] else int(found[1])
    return hour, int(found[2] or 0)


def _instant(moment, zone):
    """What a clock on the wall of a place shows ("2026-03-17 15:00"), as a moment that can be compared with others."""
    from datetime import datetime, timedelta

    if hasattr(moment, "hour"):
        wall = moment.replace(tzinfo=None)
    else:
        day, _space, clock = str(moment).strip().replace("T", " ").partition(" ")
        year, month, number = _moment(day)[:3]
        hour, minute = _clock(clock.strip() or "0:00")
        wall = datetime(year, month, number) + timedelta(hours=hour, minutes=minute)
    return wall.astimezone() if zone is None else wall.replace(tzinfo=zone)


def time_there(moment, here, there):
    """What the clock shows in another place: time_there("2026-03-17 15:00", "Europe/Madrid", "Asia/Tokyo") is "23:00", with the day when it is another one."""
    begin = _instant(moment, _zone(here))
    shown = begin.astimezone(_zone(there))
    return f"{shown:%H:%M}" + ("" if shown.date() == begin.date() else f" on {shown:%A}, {shown.day} {shown:%B}")


def time_between(start, here, end, there):
    """How long from a clock time in one place to a clock time in another: "8 hours 50 minutes"."""
    from datetime import timezone

    minutes = round((_instant(end, _zone(there)).astimezone(timezone.utc) - _instant(start, _zone(here)).astimezone(timezone.utc)).total_seconds() / 60)
    if minutes < 0:
        raise ValueError(f"{end} in {there} lies before {start} in {here}; is it a day later?")
    parts = [(minutes // 60, "hour"), (minutes % 60, "minute")]
    return " ".join(f"{count} {unit}{'' if count == 1 else 's'}" for count, unit in parts if count) or "0 minutes"


def hours_in_common(day, *people):
    """From when to when all of them are there, in the time of the first one: hours_in_common("2026-03-17", ("Europe/Madrid", "9:00", "17:30"), ("Asia/Tokyo", "8:00", "16:00")).

    Each one is (time zone, from, to) on their own clock. In the head, nine o'clock in Singapore became two in Berlin in summer, and the call was set for the middle of somebody's
    night (29 December 2026). The others' days before and after count too: Tuesday morning in Auckland is Monday in Los Angeles."""
    from datetime import datetime, timedelta, timezone

    if len(people) == 1 and people and not isinstance(people[0][0], str):
        people = tuple(people[0])                                                    # given as one list
    first, date = _zone(people[0][0]), datetime(*_moment(day)[:3])
    common = []
    for number, (place, begin, end) in enumerate(people):
        zone, (from_, to) = _zone(place), (_clock(begin), _clock(end))
        spans = []
        for shift in (0,) if not number else (-1, 0, 1):
            start = date + timedelta(days=shift)
            opens, closes = start + timedelta(hours=from_[0], minutes=from_[1]), start + timedelta(days=int(to <= from_), hours=to[0], minutes=to[1])
            spans.append((_instant(opens, zone).astimezone(timezone.utc), _instant(closes, zone).astimezone(timezone.utc)))
        if number:
            near = max(range(3), key=lambda one: (sum(max(0.0, (min(b, spans[one][1]) - max(a, spans[one][0])).total_seconds()) for a, b in own), one == 1))      # noqa: B023  (their day that meets ours)
            opens, closes, theirs = *(one.astimezone(first) for one in spans[near]), date + timedelta(days=near - 1)
            print(f"{place}: {begin} to {end} there" + ("" if near == 1 else f" on {theirs:%A}") + f" is {opens:%H:%M} to {closes:%H:%M} in {people[0][0]}"
                  + ("" if opens.date() == date.date() else f", beginning on {opens:%A}"))
        else:
            own = spans
        common = spans if not number else [(max(a, c), min(b, d)) for a, b in common for c, d in spans if max(a, c) < min(b, d)]
    return " and ".join(f"{a.astimezone(first):%H:%M} to {b.astimezone(first):%H:%M}" for a, b in common) or "no common time"


def ways_through(rides, start, goal, after="0:00", by=None, change=0, most=5):
    """The sensible ways through a timetable, the one that is there first on top: ways_through([("Lund", "8:05", "Vik", "8:50"), ...], "Lund", "Aros", after="8:00", change=8).

    A ride is (from, leaves, to, arrives). ``after``: at the start from this time on; ``by``: there by this time; ``change``: minutes needed between two rides. A way is left out when another one leaves no
    earlier and is there no later, so the first one arrives first and the last one leaves last. "I can be at the station at 13:15" got a train at 12:58, the arrival had been compared instead of the departure, and
    three of four connections read off by eye were wrong (29 December 2026)."""
    def minutes(value):
        hour, minute = _clock(value)
        return 60 * hour + minute

    def said(moment):
        return f"{moment // 60 % 24}:{moment % 60:02d}" + (" the next day" if moment >= 1440 else "")

    key = lambda place: one_form(str(place))  # noqa: E731
    legs = [(key(one[0]), minutes(one[1]), key(one[2]), (minutes(one[3]) - minutes(one[1])) % 1440, one) for one in rides]
    places = {place: str(name) for leg in legs for place, name in ((leg[0], leg[4][0]), (leg[2], leg[4][2]))}
    for name in (start, goal):
        if key(name) not in places:
            raise KeyError(f"{name!r} stands in none of the rides. Places: {', '.join(sorted(set(places.values())))}")
    ready, latest, found = minutes(after), minutes(by) if by is not None else None, []
    for first in legs:
        if first[0] != key(start):
            continue
        leaves = first[1] + (1440 if first[1] < ready else 0)
        best, open_ = {first[2]: (leaves + first[3], [(first[4], leaves, leaves + first[3])])}, [first[2]]
        while open_:                                                                 # from every place reached, on with whatever leaves there after the change
            place = open_.pop()
            there, way = best[place]
            for leg in legs:
                if leg[0] != place or place == key(goal) or any(key(ride[0]) == leg[2] for ride, _from, _to in way):
                    continue
                goes = leg[1]
                while goes < there + change:
                    goes += 1440
                if leg[2] not in best or goes + leg[3] < best[leg[2]][0]:
                    best[leg[2]] = goes + leg[3], [*way, (leg[4], goes, goes + leg[3])]
                    open_.append(leg[2])
        if key(goal) in best and (latest is None or best[key(goal)][0] <= latest):
            found.append((leaves, *best[key(goal)]))
    found.sort(key=lambda one: (one[1], -one[0], len(one[2])))
    kept = [one for place, one in enumerate(found) if not any(other[0] >= one[0] for other in found[:place])]
    if not kept:
        print(f"no way from {start} to {goal} from {said(ready)} on" + (f" that is there by {said(latest)}" if latest is not None else ""))
    for place, (leaves, there, way) in enumerate(kept[:most]):
        rode = ", ".join(f"{said(goes)} {ride[0]} - {said(comes)} {ride[2]}" for ride, goes, comes in way)
        print(f"{'first there' if not place else 'leaves later'}: leaves {said(leaves)}, arrives {said(there)}, {len(way) - 1} change{'' if len(way) == 2 else 's'}: {rode}")
    return [(said(leaves), said(there), [ride for ride, _goes, _comes in way]) for leaves, there, way in kept]


def hours_within(start, end, first="0:00", last="24:00"):
    """How many hours of a stretch lie in a part of the day: hours_within("2031-03-04 15:30", "0:30", "22:00", "6:00") is 2.5; without that part, how long it is.

    The end may be a clock time alone, then it is the next one after the start. A shift walked through hour by hour from 15:30 lost the half hour after 22:00, and the week's pay was wrong (29 December 2026)."""
    from datetime import datetime, timedelta

    def moment(value, after=None):
        if hasattr(value, "hour"):
            return value.replace(tzinfo=None)
        day, _space, clock = str(value).strip().replace("T", " ").partition(" ")
        if clock:
            hour, minute = _clock(clock)
            return datetime(*_moment(day)[:3]) + timedelta(hours=hour, minutes=minute)
        if after is None:
            raise ValueError(f"{value!r} has no day: write the start as '2031-03-04 15:30'")
        hour, minute = _clock(day)
        found = after.replace(hour=0, minute=0) + timedelta(hours=hour, minutes=minute)
        return found if found > after else found + timedelta(days=1)

    begin = moment(start)
    finish = moment(end, begin)
    (hour, minute), (until, beyond) = _clock(first), _clock(last)
    opens, lasts = timedelta(hours=hour, minutes=minute), timedelta(hours=until, minutes=beyond) - timedelta(hours=hour, minutes=minute)
    lasts += timedelta(days=1) if lasts <= timedelta(0) else timedelta(0)
    day, inside = begin.replace(hour=0, minute=0, second=0) - timedelta(days=1), timedelta(0)
    while day <= finish:
        inside += max(timedelta(0), min(finish, day + opens + lasts) - max(begin, day + opens))
        day += timedelta(days=1)
    return inside.total_seconds() / 3600


def what_to_order(things, days, weeks):
    """What runs out before a delivery, and how many whole packs are enough for the weeks after it: what_to_order([("soap", 40, 35, 12), ...], days=10, weeks=3), each with what is there, used a week, in a pack.

    What is there today is used up until the delivery comes. Two of four times the stock of today was taken off all the same, and once "9.1 left that day" was told as running out (29 December 2026)."""
    from math import ceil

    told = []
    for name, there, weekly, pack in things:
        there, weekly, pack = (Fraction(str(value)) for value in (there, weekly, pack))
        left = max(Fraction(0), there - weekly * Fraction(str(days)) / 7)
        packs, before = max(0, ceil((weekly * Fraction(str(weeks)) - left) / pack)), weekly > 0 and there / weekly * 7 < Fraction(str(days))
        print(f"{name}: " + (f"RUNS OUT after {float(there / weekly * 7):.1f} days, before the delivery: order {packs} packs" if before else
                             f"lasts until the delivery, {float(left):.1f} left then ({packs} packs would be enough for the {weeks} weeks after it)"))
        told.append((name, before, packs))
    return told


def find_rules(examples, query, most=5):
    """The rules that fit every example [(input, output), ...], simplest first, each with what it gives for ``query``."""
    return [{"rule": " then ".join(map(str, fit["steps"])) if isinstance(fit["steps"], (list, tuple)) else str(fit["steps"]), "gives": fit["answer"]}
            for fit in search([(given, wanted) for given, wanted in examples], query)[:most]]  # noqa: F821 (app/rule_search.py stands in front)
