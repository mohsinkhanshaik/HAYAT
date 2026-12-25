"""An invoice, a quote or a payment reminder from one plain sentence.

"Create an invoice for Harbour Cafe for 6 hours at 45 pounds for logo design" took 45 to 57 seconds, because the brain read every tool first.
"Write a polite payment reminder to Harbour Cafe" failed: the invoice's number stands in the books and not in the sentence (2026-12-23).

What a sentence leaves out is taken from the books (the client, the hourly rate, the open invoice) or asked for; no price is ever guessed. A
sentence with more in it than is understood here goes to the brain as before. Nothing is sent: the file is the owner's to check first.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date, timedelta
from typing import Any

from app.own_books import _MONEY_WORDS, _SIGN, _SUM, _hour_words, _hours_said, _tidy
from app.table_questions import shown

TOOL_NAMES = frozenset({"invoice_reminder"})
#: Tools whose result is told by ``made_lines`` when the sentence was understood here.
MADE = frozenset({"invoice_create", "quote_create", "invoice_void", *TOOL_NAMES})
_LEAD = (r"(?:(?:hey|hi|ok(?:ay)?|so|now|and|then|also)[\s,]+)*(?:hayat[\s,.!:-]+)?(?:please\s+)?(?:(?:can|could|would)\s+you\s+(?:please\s+)?|"
         r"i\s+(?:need|want|would\s+like|'d\s+like)\s+(?:you\s+to\s+)?)?")
_MAKE = r"(?:(?:create|make|write|prepare|draft|do|generate|issue|raise|draw\s+up|give\s+me|add)\s+(?:me\s+)?)?"
_KIND = r"(?P<kind>invoice|bill|quote|quotation|estimate|offer)"
_ONE = r"(?:an?\s+|the\s+|another\s+|one\s+)?(?:new\s+|short\s+|quick\s+)?"
_ASKS = (re.compile(rf"(?i){_LEAD}{_MAKE}{_ONE}{_KIND}\s+(?:for|to)\s+(?P<rest>.+)"),
         re.compile(rf"(?i){_LEAD}(?P<kind>invoice|bill|quote)\s+(?!(?:for|to|of|over|from|number|no)\b)(?P<rest>.+)"))
#: "A quote of 1200 pounds for Harbour Cafe for a website": the price before the client.
_PRICE_FIRST = re.compile(rf"(?i){_LEAD}{_MAKE}{_ONE}{_KIND}\s+(?:of|over|for)\s+(?P<price>{_SUM})\s+(?:for|to)\s+(?P<rest>.+)")
_FROM_QUOTE = (re.compile(rf"(?i){_LEAD}(?:turn|convert|change|make)\s+(?:the\s+)?(?:quote|quotation|estimate)?\s*(?:(?P<number>Q-\d{{4}}-\d{{3,6}})|(?:for|of|from)\s+(?P<who>.+?))\s+(?:in)?to\s+an?\s+invoice"),
               re.compile(rf"(?i){_LEAD}{_MAKE}{_ONE}invoice\s+(?:from|for|out\s+of|based\s+on)\s+(?:the\s+)?(?:quote|quotation|estimate)\s+(?:(?P<number>Q-\d{{4}}-\d{{3,6}})|(?:for|of|to)\s+(?P<who>.+?))"),
               re.compile(rf"(?i){_LEAD}invoice\s+(?:the\s+)?(?:quote|quotation|estimate)\s+(?:(?P<number>Q-\d{{4}}-\d{{3,6}})|(?:for|of|to)\s+(?P<who>.+?))"))
_ACCEPTED = re.compile(r"(?i)(?P<who>.+?)(?:\s+has|\s+have|'s)?\s+(?:just\s+|now\s+)?(?:accepted|approved|agreed\s+to|confirmed|signed)\s+(?:the|my|our)\s+(?:last\s+)?(?:quote|quotation|estimate|offer)(?:\s+(?P<number>Q-\d{4}-\d{3,6}))?")
_LOGGED = re.compile(r"(?i)(?:(?:for|with|including|from)\s+)?(?:(?:all|the|my|our|of)\s+)*(?:(?:logged|unbilled|noted|open|tracked|recorded|worked)\s+(?:hours|time|work)|(?:hours|time)\s+(?:that\s+)?(?:i|we)\s+(?:have\s+|'ve\s+)?(?:logged|noted|tracked|worked|recorded|spent))(?:\s+so\s+far)?")
_NUMBER = {word: number for number, word in enumerate(("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"), 1)}
_COUNT = rf"(?:\d{{1,4}}|{'|'.join(_NUMBER)})"
_PER_HOUR = r"\s*(?:(?:an?|per|/|the)\s*(?:hour|hr|h)\b|hourly\b)"
_EACH = r"\s+(?:each|apiece|a\s+piece|per\s+(?:piece|item|unit|page|day|month|week|session|lesson|photo|post|word))\b"
_TIME = (r"(?:\d{1,4}(?:[.,]\d{1,2})?|half\s+an|an?|one|two|three|four|five|six|seven|eight|nine|ten)(?:\s+and\s+a\s+half)?\s*(?:hours?|hrs?|h)\b(?:\s+and\s+a\s+half)?(?:\s+(?:and\s+)?\d{1,2}\s*min(?:ute)?s?)?")
_BY_HOUR = re.compile(rf"(?i)(?P<time>{_TIME})(?:\s+(?:(?:of|for|on)\s+)?(?P<before>.+?))?\s*(?P<how>\bat\b|@|\bfor\b|x|×)\s+{_SUM}(?P<per>{_PER_HOUR})?(?:\s*(?:\bfor\b|\bon\b|\bof\b|,|:|-|–)\s*(?P<after>.+))?")
_RATE_FIRST = re.compile(rf"(?i)(?P<before>.+?)\s+(?P<how>at|for)\s+{_SUM}(?P<per>{_PER_HOUR})\s*(?:,|\bfor\b)?\s*(?P<time>{_TIME})(?P<after>)")
_SUM_FIRST = re.compile(rf"(?i){_SUM}\s+(?:for|on|:|-|–)\s+(?P<what>.+)")
_WHAT_FIRST = re.compile(rf"(?i)(?:(?P<count>{_COUNT})\s*(?:x\s+)?)?(?P<what>.+?)\s*(?P<how>\bfor\b|\bat\b|@|:|–|,|=|\bcosting\b|\s-\s|\s)\s*(?:a\s+(?:fixed\s+)?(?:price|total)\s+of\s+)?{_SUM}(?P<per>{_EACH})?(?:\s+(?:in\s+total|total|fixed|flat))?")
_TIME_ONLY = re.compile(rf"(?i)(?P<time>{_TIME})(?:\s+(?:of|for|on)\s+(?P<what>.+))?")
#: A price as it is said: with its sign or unit, or after "for" and "at"; "3 hours" and "20%" are none.
_PRICE = re.compile(rf"(?i)(?P<said>\b(?:for|at)\s+|@\s*|[:=–]\s*)?{_SUM}(?!\s*(?:hours?|hrs?|h|min\w*|days?|weeks?|months?|x|×|%|per\s?cent|\d)\b)(?![\d%])")
_AND = re.compile(r"(\s*[;,]\s*(?:and\s+|plus\s+)?|\s+and\s+|\s+plus\s+|\s*\+\s*)")
_TERM = r"(?P<n>\d{1,3}|an?|" + "|".join(_NUMBER) + r")\s+(?P<unit>days?|weeks?|months?)"
_DUE = re.compile(rf"(?i)[\s,;]*(?:and\s+)?(?:due|payable|to\s+be\s+paid|with\s+payment|valid)\s+(?:in|within|after|for)\s+{_TERM}")
_TAX = re.compile(r"(?i)(?:[\s,;]*(?:plus|with|and|\+|adding|add)\s+|\s*[,;]\s*)(?P<tax>\d{1,2}(?:[.,]\d{1,2})?)\s*(?:%|per\s?cent)\s*(?:of\s+)?(?:vat|tax|gst|sales\s+tax)\b")
#: What is left of a sentence when it says more than a price and a thing: the brain's.
_MORE = re.compile(r"(?i)\b(?:vat|tax|gst|due|payable|deposit|discount|instal\w*|per\s?cent|if|should|because|whether|same\s+as|last\s+(?:one|time)|like\s+(?:the|last)|send|e-?mail)\b|%|\?")
_REMIND = (re.compile(rf"(?i){_LEAD}(?:write|draft|prepare|create|make|compose|give\s+me|do)?\s*(?:me\s+)?(?:an?\s+|the\s+|another\s+)?(?P<tone>(?:(?:polite|friendly|kind|gentle|nice|short|firm|stern|strict|serious|final|last|second|first|formal|but|and)[\s,]+)*)"
                      r"(?P<pay>payment\s+|invoice\s+)?(?:reminder|reminder\s+(?:letter|message|note|e-?mail))(?:\s+(?:letter|message|note|e-?mail))?(?:\s+(?:to|for)\s+(?:invoice\s+)?(?P<who>.+?))?(?:\s+(?:about|for|on|regarding|over)\s+(?:the\s+|their\s+|his\s+|her\s+|an?\s+)?(?:unpaid\s+|overdue\s+|open\s+|late\s+)*(?P<about>invoices?|payment|bill)(?:\s+(?P<number>INV-\d{4}-\d{3,6}))?)?"),
           re.compile(rf"(?i){_LEAD}remind\s+(?P<who>.+?)\s+(?:to\s+pay(?:\s+(?:me|us|the\s+invoice|their\s+invoice|the\s+bill))?|(?:about|of)\s+(?:the|their|his|her|an?|my|our)\s+(?:unpaid\s+|overdue\s+|open\s+|late\s+)*(?P<about>invoices?|payment|bill)|that\s+the\s+(?:invoice|payment)\s+is\s+(?:due|late|overdue|unpaid|open))(?P<tone>)(?P<pay>)"),
           re.compile(rf"(?i){_LEAD}chase\s+(?P<who>.+?)(?:\s+(?:for|about|over)\s+(?:the\s+|their\s+|his\s+|her\s+|my\s+)?(?:unpaid\s+|overdue\s+|open\s+|late\s+)*(?P<about>invoices?|payment|bill|money))?(?P<tone>)(?P<pay>)"))
_INVOICE_NUMBER = re.compile(r"(?i)INV-\d{4}-\d{3,6}")


# ------------------------------------------------------------------------------------------------ what is billed
def _what(words: str) -> str:
    text = re.sub(r"(?i)^(?:(?:an?|the|some|my|our|your|their|his|her)\s+)+", "", _tidy(words))
    return text if text[1:2].isupper() else text[:1].upper() + text[1:]              # "iPhone repair" keeps its letters


def _price(match: re.Match[str]) -> tuple[str, str]:
    unit = (match["sign"] or match["unit"] or "").casefold().rstrip(".") or ("rs" if re.search(r"(?i)\brs\.?\s?\d", match[0]) else "")
    return match["amount"].replace(",", ""), _MONEY_WORDS.get(unit, "")


def _item(piece: str, bare: bool = False) -> dict[str, str] | None:
    """One line of the invoice: "6 hours at 45 pounds for logo design", "a website for 1200 pounds", "2 banners at 25 pounds each"."""
    text = _tidy(re.sub(r"(?i)^(?:(?:for|over|of|and|plus|with|about)\s+|[:–-]\s*)", "", piece.strip()))
    if match := _BY_HOUR.fullmatch(text) or _RATE_FIRST.fullmatch(text):
        said, before, after = _hours_said(match["time"]), match["before"], match["after"]
        if said is None or said[0] <= 0 or before and after:
            return None
        what, (amount, currency) = _what(before or after or "Work"), _price(match)
        if match["how"].casefold() == "for" and not match["per"]:        # "6 hours for 270 pounds" is a price for all of them
            return _checked({"description": f"{what} ({_hour_words(said[0])})", "quantity": "1", "unit_price": amount, "currency": currency})
        return _checked({"description": what, "quantity": f"{round(said[0], 2):g}", "unit_price": amount, "currency": currency})
    if re.match(rf"(?i){_TIME}", text):
        return None
    if match := _SUM_FIRST.fullmatch(text):
        amount, currency = _price(match)
        if currency or len(amount) > 1:
            return _checked({"description": _what(match["what"]), "quantity": "1", "unit_price": amount, "currency": currency})
    if match := _WHAT_FIRST.fullmatch(text):
        amount, currency = _price(match)
        if not match["how"].strip() and not currency and not bare and not match["per"]:        # "room 12" has no price
            return None
        count = str(_NUMBER.get((match["count"] or "1").casefold(), match["count"] or "1"))
        if count != "1" and not match["per"] and match["how"].casefold() not in ("at", "@"):
            return _checked({"description": f"{count} {_tidy(match['what'])}", "quantity": "1", "unit_price": amount, "currency": currency})
        return _checked({"description": _what(match["what"]), "quantity": count, "unit_price": amount, "currency": currency})
    return None


def _prices(text: str) -> int:
    """How many prices stand in the words; the 5 in "a 5 page website" is none."""
    return sum(bool(match["said"] or match["sign"] or match["unit"]) for match in _PRICE.finditer(text))


def _checked(item: dict[str, str]) -> dict[str, str] | None:
    words = item["description"]
    return None if not words or len(words.split()) > 14 or _MORE.search(words) or _prices(words) or float(item["unit_price"]) <= 0 else item


def items(text: str) -> list[dict[str, str]] | None:
    """Every line of the invoice, or None when a part of the text is no line."""
    if _prices(text) <= 1 and (whole := _item(text)):
        # "logo design 150, two revisions 40 each" is two lines; "editing on 12, 13 and 14 December at 40 pounds" is one.
        several = re.search(r"(?i)\d\s*(?:,|and\b)", text) and not re.search(r"(?i)\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", text)
        return listed if several and (listed := _parts(text, bare=True)) and len(listed) > 1 else [whole]
    found = _parts(text)
    if found is None and (listed := _parts(text, bare=True)) and len(listed) > 1:       # "logo design 150, two revisions 40 each"
        return listed
    return found


def _parts(text: str, bare: bool = False) -> list[dict[str, str]] | None:
    found: list[dict[str, str]] = []
    held, before = "", ""
    for number, part in enumerate(_AND.split(text)):
        if number % 2:
            before = part
            held += part if held else ""
            continue
        held += part
        if made := _item(held, bare):
            found.append(made)
            held = ""
        elif found and not re.search(r"\d", held):       # "for logo and menu design": the rest of the name before it
            found[-1]["description"] += f"{before}{_tidy(held)}"
            held = ""
    return found if found and not held.strip() else None


def _terms(rest: str) -> tuple[str, dict[str, Any]]:
    """(the text without them, "due in 30 days" and "plus 20% VAT" as the tool wants them)."""
    more: dict[str, Any] = {}
    if match := _DUE.search(rest):
        number = 1 if match["n"].casefold() in ("a", "an") else int(_NUMBER.get(match["n"].casefold(), match["n"]))
        more["days"] = number * {"d": 1, "w": 7, "m": 30}[match["unit"][0].casefold()]
        rest = f"{rest[:match.start()]} {rest[match.end():]}"
    if match := _TAX.search(rest):
        more["tax_percent"] = match["tax"].replace(",", ".")
        rest = f"{rest[:match.start()]} {rest[match.end():]}"
    return _tidy(re.sub(r"(?i)[\s,]+(?:and|plus|with)\s*$", "", _tidy(rest)) if more else rest), more


# ------------------------------------------------------------------------------------------------ for whom
def client_in(rest: str, clients: Sequence[str]) -> tuple[str, str, bool] | None:
    """(the client's name, what follows it, whether the books know it), read from the start of ``rest``."""
    low = rest.casefold()
    for name in sorted(clients, key=len, reverse=True):
        if low.startswith(name.casefold()) and not re.match(r"\w", rest[len(name):]):
            return name, rest[len(name):].strip(), True
    match = re.match(r"(?P<client>[^\W\d_][^,.!?;:]{1,60}?)(?=\s+(?i:for|over|of|with|about|at|on|from|due|plus)\b|\s*[,:;–]|\s+-\s|$)", rest)
    if match is None:
        return None
    said = _tidy(match["client"])
    near = [name for name in clients if re.search(rf"(?i)(?<!\w){re.escape(said)}(?!\w)", name)] if len(said) > 2 else []
    if len(near) == 1:
        return near[0], rest[match.end():].strip(), True
    return (said, rest[match.end():].strip(), False) if said[:1].isupper() else None


def _lines_words(rows: Sequence[dict[str, str]], currency: str) -> str:
    sign = _SIGN.get(currency, currency)
    lines = [f"{row['description'][:1].lower()}{row['description'][1:]}" + (f" ({row['quantity']} × {shown(float(row['unit_price']), sign)})" if row["quantity"] != "1" else f" ({shown(float(row['unit_price']), sign)})") for row in rows]
    return lines[0] if len(lines) == 1 else ", ".join(lines[:-1]) + f" and {lines[-1]}"


def _step(kind: str, client: str, rows: Sequence[dict[str, str]], more: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    currencies = {row["currency"] for row in rows if row["currency"]}
    if len(currencies) > 1:
        return None
    arguments: dict[str, Any] = {"client": client, "items": [{key: row[key] for key in ("description", "quantity", "unit_price")} for row in rows], **({"currency": currencies.pop()} if currencies else {})}
    if "days" in more:
        arguments["due_days" if kind == "invoice" else "valid_days"] = min(more["days"], 365)
    if "tax_percent" in more:
        arguments["tax_percent"] = more["tax_percent"]
    return ("invoice_create" if kind == "invoice" else "quote_create"), arguments


# ------------------------------------------------------------------------------------------------ the sentence
def asked(text: str, clients: Sequence[str], ledger: Any, waiting: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """{"steps"} to run, {"say", "offer"} to ask first, or None when the sentence asks for none of this (or for more than is read here).

    ``waiting`` is the offer of the message before: "6 hours at 45 pounds for logo design" after "What shall the invoice say?".
    """
    said = " ".join(str(text or "").replace("’", "'").split()).strip()
    if not said or len(said) > 400 or ledger is None:
        return None
    if waiting and waiting.get("kind") == "document" and (whole := _filled(said, waiting)):
        return asked(whole, clients, ledger)
    plain = said.rstrip(" .!?")
    if (reminds := _reminder(plain, clients, ledger)) is not None:
        return reminds
    if (quoted := _from_quote(plain, clients, ledger)) is not None:
        return quoted
    if match := _PRICE_FIRST.fullmatch(plain):
        found, price = client_in(match["rest"], clients), match["price"]
        if found and (what := _tidy(re.sub(r"(?i)^for\s+", "", found[1]))):
            return _document(match["kind"], found, f"{what} for {price}", said, ledger)
    for pattern in _ASKS:
        if (match := pattern.fullmatch(plain)) and (found := client_in(match["rest"], clients)):
            return _document(match["kind"], found, found[1], said, ledger)
    return None


def _filled(said: str, waiting: dict[str, Any]) -> str:
    """The sentence HAYAT asked about, with the answer in it, when the answer is one."""
    answer = re.sub(r"(?i)^(?:it's|it\s+is|that's|just|please|ok(?:ay)?)[\s,]+", "", said.rstrip(" .!?"))
    if waiting.get("wants") == "rate":
        fits = re.fullmatch(rf"(?i)(?:at\s+)?{_SUM}(?:{_PER_HOUR})?", answer)
        return f"{waiting['asked']} {'' if answer.casefold().startswith('at ') else 'at '}{answer}" if fits else ""
    fits = items(_terms(answer)[0]) or _LOGGED.fullmatch(answer) or _TIME_ONLY.fullmatch(answer)
    return f"{waiting['asked']} {'' if answer.casefold().startswith('for ') else 'for '}{answer}" if fits else ""


def _document(kind: str, found: tuple[str, str, bool], rest: str, said: str, ledger: Any) -> dict[str, Any] | None:
    kind = "invoice" if kind.casefold() in ("invoice", "bill") else "quote"
    client, _after, known = found
    rest, more = _terms(rest)
    head = "Create an invoice for" if kind == "invoice" else "Make a quote for"
    if not rest:
        if not known and kind == "quote":                                # "a quote for Monday motivation" is none
            return None
        unbilled = _unbilled(ledger, client) if known and kind == "invoice" else None
        logged = f" Or say “for the logged hours”: {_hour_words(unbilled['hours'])} {'is' if unbilled['hours'] == 1 else 'are'} not billed yet." if unbilled else ""
        return {"say": f"What shall the {kind} for {client} say? Tell me the work and its price, for example “6 hours at 45 pounds for logo design” or “a website for 1200 pounds”.{logged}",
                "offer": {"kind": "document", "asked": f"{head} {client}", "wants": "items"}}
    if known and kind == "invoice" and (quoted := re.fullmatch(r"(?i)(?:from|for|based\s+on|out\s+of)\s+(?:the\s+)?(?:quote|quotation|estimate)(?:\s+(?P<number>Q-\d{4}-\d{3,6}))?", rest)):
        return _from_quote(f"turn the quote {quoted['number']} into an invoice" if quoted["number"] else f"turn the quote for {client} into an invoice", (client,), ledger)
    if known and kind == "invoice" and _LOGGED.fullmatch(rest):
        unbilled = _unbilled(ledger, client)
        bill = {"client": client, "include_unbilled_time": True, **({"due_days": more["days"]} if "days" in more else {}), **({"tax_percent": more["tax_percent"]} if "tax_percent" in more else {})}
        if unbilled is None:
            return {"say": f"No hours for {client} are waiting to be billed. Say “log 2 hours for {client}” when you have worked.", "bill": bill}
        if not unbilled["value_cents"]:
            return {"say": f"{_hour_words(unbilled['hours'])} for {client} {'is' if unbilled['hours'] == 1 else 'are'} not billed yet, but {client} has no hourly rate. Say “add client {client} at 40 an hour” with your rate, then I can bill them."}
        return {"steps": [("invoice_create", bill)]}
    rows = items(rest)
    if rows is None and (hours := _TIME_ONLY.fullmatch(_tidy(re.sub(r"(?i)^for\s+", "", rest)))) and not _MORE.search(hours["what"] or "") and not _prices(hours["what"] or ""):
        spent = _hours_said(hours["time"])
        rate = _rate(ledger, client) if known else None
        if spent is None:
            return None
        if rate is None:
            return {"say": f"At what rate? {client} has no hourly rate in your books. Say for example “at 45 pounds an hour”.", "offer": {"kind": "document", "asked": f"{head} {client} for {_tidy(re.sub(r'(?i)^for ', '', rest))}", "wants": "rate"}}
        rows = [{"description": _what(hours["what"] or "Work"), "quantity": f"{round(spent[0], 2):g}", "unit_price": rate[0], "currency": rate[1]}]
    if rows is None or (step := _step(kind, client, rows, more)) is None:
        return None
    if known:
        return {"steps": [step]}
    currency = step[1].get("currency") or ""
    return {"say": f"“{client}” isn't among your clients yet. Shall I add it and write the {kind}: {_lines_words(rows, currency)}?",
            "offer": {"kind": "books", "steps": [("client_add", {"name": client, **({"currency": currency} if currency else {})}), step]}}


def _unbilled(ledger: Any, client: str) -> dict[str, Any] | None:
    return next((row for row in ledger.unbilled_time()["unbilled"] if row["client"] == client and row["minutes"]), None)


def _rate(ledger: Any, client: str) -> tuple[str, str] | None:
    row = next((row for row in ledger.clients()["clients"] if row["name"] == client), None)
    return (f"{row['rate_cents'] / 100:.2f}", str(row["currency"])) if row and row["rate_cents"] else None


def _from_quote(plain: str, clients: Sequence[str], ledger: Any) -> dict[str, Any] | None:
    """"Turn the quote for Harbour Cafe into an invoice"; after "Harbour Cafe accepted the quote" it is offered."""
    match = next((found for pattern in _FROM_QUOTE if (found := pattern.fullmatch(plain))), None)
    accepted = match is None and (match := _ACCEPTED.fullmatch(plain)) is not None
    if match is None:
        return None
    number, who = (match["number"] or "").upper(), client_in(match["who"] or "", clients)
    if not number and (who is None or not who[2] or who[1]):
        return None
    quotes = [row for row in ledger.invoices("quotes")["documents"] if (row["number"] == number if number else who and row["client"] == who[0])]
    if not quotes:
        return {"say": f"No quote numbered {number} is in your books." if number else f"No quote for {who[0]} is in your books."}       # type: ignore[index]
    waiting = [row for row in quotes if row["status"] == "open"]
    if not waiting:
        return {"say": f"Quote {quotes[0]['number']} for {quotes[0]['client']} was turned into an invoice already."}
    if len(waiting) > 1:
        return {"say": f"{waiting[0]['client']} has {len(waiting)} open quotes: " + ", ".join(f"{row['number']} ({_total(row)})" for row in waiting[:8]) + f". Say which one, for example “turn {waiting[0]['number']} into an invoice”."}
    row = waiting[0]
    step = ("invoice_create", {"client": row["client"], "from_quote": row["number"], "currency": row["currency"]})
    if accepted:
        return {"say": f"Good news. Shall I turn quote {row['number']} ({_total(row)}) into an invoice for {row['client']}?", "offer": {"kind": "books", "steps": [step]}}
    return {"steps": [step]}


def _total(row: dict[str, Any], key: str = "total_cents") -> str:
    return shown(row[key] / 100, _SIGN.get(row["currency"], row["currency"]))


# ------------------------------------------------------------------------------------------------ payment reminders
def _reminder(plain: str, clients: Sequence[str], ledger: Any) -> dict[str, Any] | None:
    match = next((found for pattern in _REMIND if (found := pattern.fullmatch(plain))), None)
    if match is None:
        return None
    said, tone = " ".join((match["who"] or "").split()), " ".join(re.findall(r"[a-z]+", (match["tone"] or "").casefold()))
    number = _INVOICE_NUMBER.search(plain)
    arguments: dict[str, Any] = {"tone": tone} if tone else {}
    if number:
        return {"steps": [("invoice_reminder", {"number": number[0].upper(), **arguments})]}
    found = client_in(said, clients) if said else None
    if said and (found is None or not found[2] or found[1]):             # "a reminder for the dentist", "remind me to pay"
        if match["pay"] and found and not found[1]:
            return {"say": f"“{found[0]}” isn't among your clients, so I know of no invoice to remind them of."}
        return None
    if found:
        return {"steps": [("invoice_reminder", {"client": found[0], **arguments})]}
    if not (match["pay"] or match["about"]):
        return None
    late = ledger.invoices("unpaid")["documents"]
    owing = sorted({row["client"] for row in late})
    if len(owing) == 1:
        return {"steps": [("invoice_reminder", {"client": owing[0], **arguments})]}
    return {"say": "Nobody owes you money: no invoice is open." if not owing else f"For whom? {', '.join(owing[:-1])} and {owing[-1]} have open invoices. Say for example “write a payment reminder to {owing[0]}”."}


def reminder(ledger: Any, number: str = "", client: str = "", tone: str = "", today: date | None = None) -> dict[str, Any]:
    """The letter for the open invoices of a client, from the books alone: every figure and date in it stands there."""
    from app.tools.business import BooksError

    today = today or date.today()
    rows = [row for row in ledger.invoices()["documents"] if (row["number"] == number.strip().upper() if number else row["client"].casefold() == client.strip().casefold())]
    if not rows:
        raise BooksError(f"No invoice {'numbered ' + number.strip().upper() if number else f'for {client}'} is in your books.")
    name = str(rows[0]["client"])
    waiting = sorted((row for row in rows if row["status"] == "unpaid" and row["balance_cents"] > 0), key=lambda row: str(row["due"]))
    if not waiting:
        what = f"Invoice {rows[0]['number']} is {'void' if rows[0]['status'] == 'void' else 'paid'}" if number or len(rows) == 1 else f"All {len(rows)} invoices for {name} are paid"
        raise BooksError(f"{what}, so there is nothing to remind {name} of.")
    late = [(today - date.fromisoformat(str(row["due"]))).days for row in waiting]
    words, most = tone.casefold().split(), max(late)
    firm = bool({"firm", "stern", "strict", "serious", "final", "last"} & set(words)) or (not words and most > 30)
    final, second = bool({"final", "last"} & set(words)), "second" in words
    by = shown((today + timedelta(days=7)).isoformat())
    profile, notes = ledger.profile(), next((str(row["notes"] or "") for row in ledger.clients()["clients"] if row["name"] == name), "")
    contact = re.search(r"(?i:\bcontact(?:\s+person)?)\s*[:,]?\s+((?:[A-Z][\w'’-]+)(?:\s+[A-Z][\w'’-]+){0,2})", notes)
    kind = "Final reminder" if final else "Second reminder" if second else "Reminder"
    totals: dict[str, int] = {}
    for row in waiting:
        totals[row["currency"]] = totals.get(row["currency"], 0) + row["balance_cents"]
    total = " and ".join(shown(cents / 100, _SIGN.get(currency, currency)) for currency, cents in totals.items())
    one = waiting[0]
    subject = f"{kind}: invoice {one['number']}, {total}" if len(waiting) == 1 else f"{kind}: {len(waiting)} open invoices, {total}"
    when = lambda days, due: f"was due on {shown(due)}, {days} {'day' if days == 1 else 'days'} ago" if days > 0 else f"is due {'today' if days == 0 else f'on {shown(due)}'}"
    if len(waiting) == 1:
        part = "" if one["balance_cents"] == one["total_cents"] else f" Of the {_total(one)} on it, {_total(one, 'balance_cents')} is still open."
        if late[0] > 0:
            body = (f"Invoice {one['number']} for {_total(one)} {when(late[0], one['due'])}, and it is still unpaid.{part}" if firm else
                    f"I hope you are well. Invoice {one['number']} for {_total(one)} {when(late[0], one['due'])}, and I have not seen the payment yet.{part} Perhaps it was overlooked.")
        else:
            body = f"This is a friendly reminder that invoice {one['number']} for {_total(one)} {when(late[0], one['due'])}.{part}"
    else:
        listed = "\n".join(f"- {row['number']}: {_total(row, 'balance_cents')}, {when(days, row['due']).removeprefix('was ').removeprefix('is ')}" for row, days in zip(waiting, late, strict=True))
        body = ("" if firm else "I hope you are well. ") + f"These invoices are still open, {total} together:\n\n{listed}"
    ask = (f"Please pay the full amount by {by}. If something about the invoice is unclear, let me know before then." if firm else
           f"Could you please pay {'it' if len(waiting) == 1 else 'them'} by {by}?" if most > 0 else f"Thank you for paying {'it' if len(waiting) == 1 else 'them'} in time.")
    closing = "Kind regards," if not final else "Regards,"
    signed = "\n".join(line for line in (profile["owner_name"], profile["business_name"], profile["email"]) if line)
    pay = f"\n\nHow to pay: {profile['payment_instructions']}" if profile["payment_instructions"] else ""
    paid = "If you have paid in the meantime, please ignore this message."
    letter = f"Dear {contact[1] if contact else f'{name} team'},\n\n{body}\n\n{ask} {paid}{pay}\n\n{closing}\n{signed or '[your name]'}"
    return {"client": name, "to": str(ledger.document(one["number"]).get("client_email") or ""), "subject": subject, "letter": letter, "invoices": [row["number"] for row in waiting], "open": total,
            "days_late": most, "signed": bool(signed)}


def made_lines(tool: str, value: dict[str, Any]) -> str:
    """The reply after a document was made or a reminder written."""
    if tool == "invoice_reminder":
        late = int(value.get("days_late") or 0)
        state = f"{late} {'day' if late == 1 else 'days'} late" if late > 0 else "not late yet"
        many = len(value["invoices"]) > 1
        note = f"{value['open']} is open on {'these invoices' if many else value['invoices'][0]}, {state}. Nothing has been sent. " + (f"The address in your books is {value['to']}." if value.get("to") else f"Your books have no e-mail address for {value['client']}.")
        return f"**Subject:** {value['subject']}\n\n{value['letter']}\n\n---\n\n{note}" + ("" if value.get("signed") else " Tell me your business's name, and I sign it.")
    if tool == "invoice_void":
        return f"Invoice {value['number']} is void. Its number stays used, so your numbering has no gap; hours of yours on it can be billed again. The PDF is still in the folder: don't send it."
    invoice = value.get("kind") == "invoice"
    rows = value.get("items") or []
    lines = [f"{'Invoice' if invoice else 'Quote'} {value['number']} for {value['client']}: **{_total(value)}**, {'due' if invoice else 'valid until'} {shown(value['due'])}.", ""]
    if rows:
        money = lambda cents: _total({"total_cents": cents, "currency": value["currency"]})
        lines += ["| What | Quantity | Price | Amount |", "|---|---|---|---|", *(f"| {row['description']} | {row['quantity']} | {money(row['unit_cents'])} | {money(row['amount_cents'])} |" for row in rows)]
        if value.get("tax_cents"):
            lines.append(f"| Tax {value['tax_bp'] / 100:g}% | | | {money(value['tax_cents'])} |")
        lines.append("")
    lines += [f"Saved: {value['path']}", str(value.get("next_step") or "")]
    return "\n".join(lines).strip()


def register_document_tools(registry: Any, ledger: Any) -> None:
    text = {"type": "string", "maxLength": 200}
    registry.register("invoice_reminder", "Write a payment reminder for a client's open invoices from the books: numbers, amounts, dates and days late are the recorded ones. By client, or one invoice by its number. "
                      "tone: polite, friendly, firm or final. Returns the letter; sends nothing.",
                      {"type": "object", "properties": {"client": text, "number": text, "tone": text}, "additionalProperties": False}, "low", "filesystem_write_project",
                      lambda client="", number="", tone="": reminder(ledger, number, client, tone))
