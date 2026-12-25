"""The owner's own books in everyday words: what was spent, earned, worked and owed, and entries noted as they are said.

"Which invoices are still unpaid?" and "What did I spend on software this year?" were answered by the brain, which hadn't looked; "How many
hours did I work this week?" was searched for on the web; "I spent 38.50 on printer ink" was chatted about and noted nowhere (found
2026-12-23). The usual questions are counted by code here, on every record of the ledger (app/tools/business.py). Any other question is
worked out like one about a spreadsheet: the books become tables in memory, the brain writes one query, SQLite runs it
(app/table_questions.py). Nothing leaves this computer.

A plain statement ("I spent 38.50 on printer ink yesterday") is offered as an entry and noted on a yes: it may have been private money.
"Note an expense of 38.50 for printer ink" is noted at once. An entry can be taken back ("undo that"); it is kept in a journal, not lost.
"""
from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from app import table_questions, tables
from app.logging import log_swallowed
from app.said_day import add_months
from app.said_period import Period, past_day, said_period
from app.table_questions import shown
from app.tables import NoTable, Query, Result, Workbook

_log = logging.getLogger(__name__)
TOOL_NAMES = frozenset({"books_question"})
PATH = table_questions.OWN_BOOKS
LISTED = 12                                                              # rows shown one by one; more are told by category
_SIGN = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹"}
_CALLED = {"USD": "US dollars", "EUR": "euros", "GBP": "pounds", "INR": "rupees"}

#: Tables: title for sentences, key for the query, columns.
_KINDS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "invoices": ("invoices", "invoice", ("number", "client", "issued", "due", "total", "paid", "still_owed", "status", "currency")),
    "income": ("payments received", "payment received", ("date", "received_from", "kind", "description", "amount", "currency")),
    "expenses": ("expenses", "expense", ("date", "category", "description", "amount", "currency")),
    "hours": ("time entries", "time entry", ("date", "client", "description", "hours", "value", "billed", "currency")),
    "quotes": ("quotes", "quote", ("number", "client", "issued", "valid_until", "total", "status", "currency")),
    "leads": ("leads", "lead", ("title", "source", "status", "value", "follow_up", "added", "currency")),
    "clients": ("clients", "client", ("name", "hourly_rate", "invoiced", "paid", "still_owed", "since", "currency")),
}
_AMOUNTS = frozenset({"total", "paid", "still_owed", "amount", "value", "hourly_rate", "invoiced"})

ABOUT = """These are the books of the one who asks, who runs a small business. income: money received, by client or other source. invoices: what was billed; still_owed is the part not paid yet, status is open, overdue or paid. expenses: money spent. hours: time worked for clients; value is hours times the client's rate, billed says whether it stands on an invoice. Profit is income minus expenses: add up each in a subquery of its own, never by joining them. "Earned" means income received, unless the question says billed or invoiced."""
_MIXED = " Amounts are in more than one currency (column currency): never add them up together, group by currency."


# ------------------------------------------------------------------------------------------------ the books as tables
def books(ledger: Any) -> Workbook:
    """Every record of the ledger as tables in memory; a table without rows is left out."""
    def work(db: Any) -> dict[str, list[tuple[Any, ...]]]:
        today = date.today().isoformat()
        cents = lambda value: round((value or 0) / 100, 2)
        rows = lambda sql: [tuple(row) for row in db.execute(sql)]
        paid = "(SELECT COALESCE(SUM(p.amount_cents), 0) FROM payments p WHERE p.number = d.number)"
        invoices = [(number, client, issued, due, cents(total), cents(got), cents(total - got), "paid" if got >= total else "overdue" if due < today else "open", currency)
                    for number, client, issued, due, total, got, currency in
                    rows(f"SELECT d.number, c.name, d.issued, d.due, d.total_cents, {paid}, d.currency FROM documents d JOIN clients c ON c.id = d.client_id "
                         "WHERE d.kind = 'invoice' AND d.status != 'void' ORDER BY d.issued, d.number")]
        income = [(day, client, "invoice", number, cents(amount), currency) for day, client, number, amount, currency in
                  rows("SELECT p.paid_on, c.name, p.number, p.amount_cents, d.currency FROM payments p JOIN documents d ON d.number = p.number JOIN clients c ON c.id = d.client_id")]
        income += [(day, source, "other income", description, cents(amount), currency) for day, source, description, amount, currency in
                   rows("SELECT received_on, source, description, amount_cents, currency FROM other_income")]
        found = {"invoices": invoices, "income": income}
        found["expenses"] = [(day, category, description, cents(amount), currency) for day, category, description, amount, currency in
                             rows("SELECT spent_on, category, description, amount_cents, currency FROM expenses ORDER BY spent_on, id")]
        found["hours"] = [(day, client, description, round(minutes / 60, 4), cents(minutes * rate / 60), "yes" if number else "no", currency) for day, client, description, minutes, rate, number, currency in
                          rows("SELECT t.work_date, c.name, t.description, t.minutes, t.rate_cents, t.invoice_number, c.currency FROM time_entries t JOIN clients c ON c.id = t.client_id WHERE t.running_since IS NULL ORDER BY t.work_date, t.id")]
        found["quotes"] = [(number, client, issued, due, cents(total), status, currency) for number, client, issued, due, total, status, currency in
                           rows("SELECT d.number, c.name, d.issued, d.due, d.total_cents, d.status, d.currency FROM documents d JOIN clients c ON c.id = d.client_id WHERE d.kind = 'quote' ORDER BY d.issued, d.number")]
        found["leads"] = [(title, source, status, cents(value) or None, follow_up, created[:10], currency) for title, source, status, value, follow_up, created, currency in
                          rows("SELECT title, source, status, value_cents, follow_up, created, currency FROM leads ORDER BY id")]
        # A client billed in another currency than that of the hourly rate has a row for each: sums of two currencies are none.
        found["clients"] = []
        for name, rate, created, currency in rows("SELECT name, rate_cents, created, currency FROM clients ORDER BY name COLLATE NOCASE"):
            billed = [row for row in invoices if row[1] == name]
            units = list(dict.fromkeys(([currency] if rate or not billed else []) + [row[-1] for row in billed]))
            found["clients"] += [(name, (cents(rate) or None) if unit == currency else None, *(round(sum(row[column] for row in billed if row[-1] == unit), 2) for column in (4, 5, 6)), created[:10], unit) for unit in units]
        return found

    found = ledger._run(work)
    found["income"] = sorted([*found["income"], *_product_sales(ledger)])
    currencies = {row[-1] for rows in found.values() for row in rows}
    unit = _SIGN.get(only := next(iter(currencies)), only) if len(currencies) == 1 else ""
    made = []
    for key, (title, one, columns) in _KINDS.items():
        if rows := found[key]:
            kept = columns[:-1] if len(currencies) == 1 else columns
            made.append(tables.made(title, key, kept, [row[:len(kept)] for row in rows], {name: unit for name in kept if name in _AMOUNTS}, one))
    return Workbook(Path(PATH), made, [], own=True)


def _product_sales(ledger: Any) -> list[tuple[Any, ...]]:
    """Each sale of a digital product, net of fees and refunds, on its local day."""
    store = getattr(ledger, "products", None)
    if store is None or not Path(getattr(store, "path", "") or "").is_file():
        return []
    db = store._db()
    try:
        return [(str(day), str(title), "product sale", str(reference), round(net / 100, 2), str(currency)) for day, title, reference, net, currency in db.execute(
            "SELECT date(s.recorded, 'localtime'), p.title, s.reference, s.gross_cents - s.fee_cents - s.refund_cents, p.currency FROM sales s JOIN products p ON p.id = s.product_id")]
    finally:
        db.close()


# ------------------------------------------------------------------------------------------------ what is a question about the books
_LEAD = re.compile(r"(?i)^(?:(?:hey|hi|hello|ok(?:ay)?|so|and|but|now|well|please|also|then)[\s,]+|hayat[\s,.!:-]+|(?:can|could|would)\s+(?:you|u)\s+(?:please\s+)?(?:tell|show|give)\s+(?:me|us)\s+|(?:tell|show|give)\s+(?:me|us)\s+|do\s+you\s+know\s+|i\s+(?:want|need|would\s+like|'d\s+like)\s+to\s+(?:know|see)\s+)+")
_NOT_HERE = re.compile(r"(?i)\b(?:how\s+(?:can|could|do|would|should|to)|what\s+(?:is|are)\s+an?\b|should|why|explain|write|draft|create|make\s+(?:an?|me|the)\b(?!\s+(?:profit|loss))|send|e-?mail|template|example|tips?|advice|ideas?|suggest\w*|if|calories|(?<!before\s)tax|"
                       r"mortgage|loan|spreadsheets?|excel|csv|xlsx|files?|sleep|slept|gym|steps|phone|screen|tv|games?|you|hayat)\b")
#: "Which is better for me: two big clients or ten small ones?", "how likely is it that …", "my plan: price 450 …": thought about, not counted.
_THINKING = re.compile(r"(?i)\bbusiness\s+(?:plan|model)\b|\b(?:my|our)\s+plan\b|\b(?:better|worse|smarter|wiser|safer|best|good)\s+for\s+(?:me|us|my|our)\b|\b(?:is|are)\s+(?:it\s+)?(?:better|smarter|wiser|safer|worth)\b|\bhow\s+(?:likely|probable)\b|\b(?:odds|chances?|probability|would|will|might|enough)\b")
_WHO = r"(?P<who>[^?.!,]{2,60}?)"
_I = r"(?:i|we)"
_SPENT = (re.compile(rf"(?:how\s+much\s+(?:money\s+)?(?:did|have|do)|what\s+(?:did|have|do))\s+{_I}\s+(?:already\s+)?(?:spend|spent|pay|paid)(?:\s+(?:the\s+)?(?P<most>most)(?:\s+money)?)?(?:\s+money)?(?:\s+(?:on|for)(?:\s+(?P<what>[^?.!,]{{2,60}}?))?)?"),
          re.compile(r"(?:what\s+(?:are|were)\s+|how\s+(?:high|big|much|large)\s+(?:are|were|is|was)\s+|list\s+|show\s+)?(?:all\s+)?(?:of\s+)?(?:my|our)\s+(?:(?P<most>biggest|largest|highest|top)\s+)?(?:(?P<what>[\w&-]+(?:\s+[\w&-]+)?)\s+)?(?:business\s+)?"
                     r"(?:expenses?|costs|spending|outgoings)(?:\s+(?:on|for)\s+(?P<on>[^?.!,]{2,60}?))?"),
          re.compile(r"where\s+(?:does|did|do)\s+(?:all\s+)?(?P<most>my|our)\s+money\s+go"),
          re.compile(r"(?:how\s+much\s+(?:money\s+)?|what\s+)(?:went|goes|has\s+gone)\s+(?:out|for)(?:\s+(?:on|for)\s+(?P<what>[^?.!,]{2,60}?))?"))
_EARNED = (re.compile(rf"(?:how\s+much\s+(?:money\s+)?|what\s+)(?:did|have)\s+{_I}\s+(?:already\s+)?(?:earn(?:ed)?|make|made|take\s+in|taken\s+in|bring\s+in|brought\s+in|receive[d]?|get\s+paid|got\s+paid|been\s+paid)(?:\s+(?:from|with|by|for)\s+{_WHO})?"),
           re.compile(r"(?:(?:what|how\s+(?:high|big|much|large))\s+(?:is|was|were|are)\s+|show\s+)?(?:my|our)\s+(?:total\s+|business\s+)?(?:(?:net\s+)?(?P<profit>profit)|income|revenue|turnover|earnings)(?:\s+before\s+tax)?"),
           re.compile(rf"(?:did|do|have|am|are)\s+{_I}\s+(?:make|made|making)\s+(?:a\s+|any\s+)?(?P<profit>profit|loss|money)"),
           re.compile(rf"(?:how\s+much\s+(?:money\s+)?|what\s+)(?:came|comes|has\s+come)(?:\s+in)?(?:\s+from\s+{_WHO})?"),
           re.compile(r"(?:how\s+much\s+(?:money\s+)?|what\s+)(?:did|has|have|does)\s+(?P<client>[^?.!,]{2,60}?)\s+(?:already\s+)?(?:bring|brought|pay|paid|make|made|earn|earned|spend|spent|give|given)(?:\s+(?:me|us))?(?:\s+in)?(?:\s+with\s+(?:me|us))?"),
           re.compile(r"how\s+(?:am\s+i|are\s+we|(?:is|does|did)\s+(?:it|(?:my|our|the)\s+(?:business|company|studio|shop))(?:\s+(?:going|look))?)(?:\s+(?P<doing>doing|going|look(?:ing)?))?"))
#: "Show my income and expenses by month as a chart": counted by code, so that it works in the first month too.
_FLOW = r"(?:income|earnings|revenue|turnover|expenses?|costs|spending|outgoings|profits?|(?:working\s+|worked\s+|logged\s+)?hours)"
_AND = r"(?:\s*(?:,|&|\+)\s*|\s+)(?:and\s+|versus\s+|vs\.?\s+|against\s+|with\s+|plus\s+)?(?:my\s+|our\s+)?"
_MONTHLY = re.compile(rf"(?:(?:show|list|compare|draw|plot|chart|make|give)\s+(?:me\s+|us\s+)?)?(?:an?\s+|the\s+)?(?:(?:bar\s+|line\s+)?(?:chart|graph|table|overview|list)\s+(?:of|with|for)\s+)?(?:what\s+(?:is|are|was|were)\s+)?(?:my\s+|our\s+)?(?P<lead>monthly\s+)?"
                      rf"(?P<one>{_FLOW})(?:{_AND}(?P<two>{_FLOW}))?(?:{_AND}(?P<three>{_FLOW}))?(?P<by>\s+(?:by|per|for\s+each|each|every|month\s+by)\s+month)?(?:\s+(?:as|in)\s+an?\s+(?:bar\s+|line\s+)?(?:chart|graph|table))?")
_WORKED = (re.compile(rf"how\s+(?:many\s+hours|much\s+time|long|much)\s+(?:did|have)\s+{_I}\s+(?:already\s+)?(?:work(?:ed)?|log(?:ged)?|bill(?:ed)?)(?:\s+(?:for|on|with)\s+{_WHO})?"),
           re.compile(rf"how\s+many\s+hours(?:\s+(?:for|on|with)\s+{_WHO})?(?:\s+(?:so\s+far|in\s+total|altogether))?"),
           re.compile(rf"how\s+(?:many\s+hours|much\s+time)\s+(?:did|have)\s+{_I}\s+(?:spend|spent|put\s+in(?:to)?)\s+(?:working\s+)?(?:for|on|with)\s+(?P<client>[^?.!,]{{2,60}}?)"),
           re.compile(rf"(?:show\s+|list\s+|what\s+are\s+)?(?:my|our)\s+(?:working\s+|worked\s+|logged\s+)hours(?:\s+(?:for|on|with)\s+{_WHO})?"))
_OWED = (re.compile(r"who\s+(?:still\s+)?owes\s+(?:me|us)(?:\s+(?:any\s+)?money|\s+anything|\s+something)?(?:\s+still)?"),
         re.compile(r"(?:which|what|how\s+many|are\s+there|do\s+(?:i|we)\s+have|show|list|any)?\s*(?:are\s+)?(?:any\s+|all\s+|my\s+|our\s+|the\s+|of\s+)*(?P<late>unpaid|open|outstanding|overdue|late|unsettled)\s+(?:invoices?|payments)(?:\s+(?:are\s+there|do\s+(?:i|we)\s+have))?(?:\s+(?:for|from|of)\s+(?P<who>[^?.!,]{2,60}?))?"),
         re.compile(r"(?:which|what|how\s+many)\s+(?:of\s+)?(?:my\s+|our\s+|the\s+)?invoices?\s+(?:is|are|have|has)\s+(?:still\s+|yet\s+)?(?:not\s+(?:yet\s+)?(?:been\s+)?paid|(?P<late>unpaid|open|outstanding|overdue|late|unsettled)|to\s+be\s+paid|waiting)(?:\s+(?:yet|still))?"),
         re.compile(r"(?:which|what)\s+(?:clients?|customers?)\s+(?:have|has|did)\s*(?:not|n't)\s+(?:yet\s+)?(?:paid|pay)(?:\s+(?:me|us|yet|their\s+invoices?))*"),
         re.compile(r"how\s+much\s+(?:money\s+)?(?:am\s+i|are\s+we|is)\s+(?:still\s+)?owed(?:\s+to\s+(?:me|us))?|(?:how\s+much\s+(?:money\s+)?|what\s+)is\s+(?:still\s+)?(?:outstanding|open|unpaid|due|to\s+be\s+paid|left(?:\s+to\s+(?:pay|be\s+paid))?)"),
         re.compile(r"(?:how\s+much\s+(?:money\s+)?|what\s+)(?:do|does)\s+(?P<who>[^?.!,]{2,60}?)\s+(?:still\s+)?owe(?:\s+(?:me|us))?(?:\s+(?:now|still))?"),
         re.compile(r"(?:what|how\s+much(?:\s+(?:more|money))?)(?:\s+is)?\s+(?:still\s+)?left\s+for\s+(?P<who>[^?.!,]{2,60}?)\s+to\s+pay(?:\s+(?:me|us))?"),
         re.compile(r"(?:what|how\s+much(?:\s+(?:more|money))?)\s+(?:does|do|has|have)\s+(?P<who>[^?.!,]{2,60}?)\s+(?:still\s+)?(?:have\s+|got\s+)?(?:left\s+)?to\s+pay(?:\s+(?:me|us))?(?:\s+still)?"),
         re.compile(r"(?:what|how\s+much(?:\s+(?:more|money))?)\s+is\s+(?:still\s+)?(?:to\s+come|missing|open|outstanding|due|unpaid)\s+(?:from|for|with|by)\s+(?P<who>[^?.!,]{2,60}?)"),
         re.compile(r"(?:has|have|did)\s+(?P<who>[^?.!,]{2,60}?)\s+(?:already\s+)?(?:paid|pay)(?:\s+(?:me|us|(?:the|their|his|her|its|my|our)\s+(?:last\s+)?(?:invoices?|bill)))?(?:\s+(?:yet|already))?"))
_CLIENTS = re.compile(r"(?:who\s+are\s+|list\s+|show\s+|how\s+many\s+)?(?:all\s+)?(?:of\s+)?(?:(?:my|our)\s+)?(?:clients|customers)(?:\s+(?:do\s+(?:i|we)\s+have|have\s+(?:i|we)(?:\s+got)?))?")
_BEST = (re.compile(r"(?:which|what|whose)\s+(?:clients?|customers?)\s+(?:brings?|brought|pays?|paid|has\s+paid|makes?|made|gives?|gave|earns?|earned|is\s+worth)\s+(?:(?:me|us)\s+)?(?:in\s+)?(?:the\s+)?most(?:\s+money)?"),
         re.compile(r"(?:who|which|what)\s+(?:is|was|are|were)\s+(?:my|our)\s+(?:best|biggest|top|largest|most\s+valuable)\s+(?:paying\s+)?(?:clients?|customers?)"))
#: Words that make a question one about the books when the asker speaks of their own.
_BOOKISH = re.compile(r"(?i)\b(?:invoices?|invoiced|quotes|expenses?|clients?|customers?|billable|unbilled|billed|turnover|revenue|income|profits?|earnings|leads|earn(?:ed)?|spent|spend|spending|owes?|owed|(?:hours|time)\s+(?:did|have)\s+(?:i|we)\s+(?:work|log)(?:ed)?|payments)\b")
_OWN = re.compile(r"(?i)\b(?:my|me|i|i've|i'm|we|our|us)\b")
_ASKING = re.compile(r"(?i)^(?:who|what|which|whose|how\s+(?:much|many|long|high|big|large|often)|when|where|is|are|was|were|am|did|do|does|has|have|list|show|compare|average|total|top|biggest|draw|plot|chart|(?:a|an)\s+(?:bar\s+|line\s+|pie\s+)?(?:chart|graph)|my|our|all|any)\b")
_ABOUT_A_CLIENT = re.compile(r"(?i)\b(?:pay|paid|pays|payments?|invoices?|invoiced|billed|owes?|hours|worked|earn(?:ed)?|bring|brought|quotes?|rate)\b")
_FULL = ((r"\bwhat's\b", "what is"), (r"\bwho's\b", "who is"), (r"\bwhere's\b", "where is"), (r"\bi've\b", "i have"), (r"\bwe've\b", "we have"), (r"\bi'm\b", "i am"), (r"n't\b", " not"),
         (r"\b(?:at\s+the\s+moment|right\s+now|currently|at\s+present|these\s+days)\b", "this month"))
_OTHER_MONEY = re.compile(r"(?i)\b(?:wallet|portfolio|bitcoin|crypto|shares?|stocks?|salary|wages|bills|calls?|messages?|pots?|afford|budget)\b")
_CHART = re.compile(r"(?i)\b(?:as\s+an?\s+)?(?:(?:bar|line|pie|column)\s+)?(?:chart|graph|diagram|plot)\b")


def _plain(text: str) -> str:
    said = " ".join(str(text or "").replace("’", "'").split()).strip()
    for short, full in _FULL:
        said = re.sub(rf"(?i){short}", full, said)
    return _LEAD.sub("", said).strip(" ?.!,")


def _knows(text: str, clients: Sequence[str]) -> str:
    """The client named in the text, by its whole name or its first words: "harbour" for Harbour Cafe."""
    said = re.findall(r"[^\W_]+", text.casefold())
    low = f" {' '.join(said)} "
    for name in sorted(clients, key=len, reverse=True):
        words = re.findall(r"[^\W_]+", name.casefold())
        words = words[1:] if len(words) > 1 and words[0] == "the" else words       # "old forge" is The Old Forge
        if words and (f" {' '.join(words)} " in low or len(words[0]) > 4 and f" {words[0]} " in low):
            return name
    return ""


def question(text: str, clients: Sequence[str] = (), going_on: bool = False) -> dict[str, Any] | None:
    """The arguments of ``books_question`` for a question about the owner's own books, or None.

    ``going_on``: the message before was about them too, so "how much is still open?" needs no "my" (searched for on the web, 2026-12-23)."""
    from app.business_deep import deep_request

    said = " ".join(str(text or "").split())
    plain = _plain(said)
    if not plain or len(said) > 240 or _NOT_HERE.search(plain) or _OTHER_MONEY.search(plain) or _THINKING.search(plain):
        return None
    asked, client = usual(plain, date.today()), _knows(plain, clients)
    if asked is not None:
        # "How much time did I spend on my garden?" is no question about the books, unless it names a client; "how am I doing?" may be about anything,
        # "how am I doing this month?" from someone who keeps their clients here is not.
        keeps = bool(clients) and asked[2] is not None
        if "client" in asked[1] and not client or "doing" in asked[1] and (deep_request(said) or not (going_on or keeps or re.search(r"(?i)\b(?:business|company|studio|shop)\b", plain))):
            return None
        # "What did I make yesterday?" may be a cake; "how much did I make" is money.
        if asked[0] == "earned" and not (going_on or keeps or client) and re.match(r"(?i)\W*what\s+(?:did|have)\s+(?:i|we)\s+(?:already\s+)?(?:make|made|get|got|take|taken|bring|brought|receive)", plain):
            return None
        if not (going_on or _OWN.search(plain) or client or re.search(r"(?i)\b(?:invoices|expenses|clients)\b", plain) or asked[2] is not None and re.fullmatch(r"(?i)\W*(?:how\s+much(?:\s+money)?|what)\s+(?:came\s+in|went\s+out)\b.*", plain)):
            return None
    elif not (client and _ABOUT_A_CLIENT.search(plain) and _ASKING.search(plain)):
        if not (_OWN.search(plain) and _BOOKISH.search(plain) and _ASKING.search(plain)):
            return None
    return {"question": said, **({"chart": True} if _CHART.search(said) else {})}


def usual(plain: str, today: date) -> tuple[str, dict[str, str], Period | None] | None:
    """(kind of answer, its words, the period) for the questions code can count: "spent", "earned", "worked", "owed", "clients", "best", "months"."""
    within = said_period(plain, today)
    if (monthly := _MONTHLY.fullmatch(" ".join((plain.replace(within.words, " ", 1) if within else plain).casefold().split()).strip(" ?.!,"))) and (monthly["lead"] or monthly["by"]):
        return "months", {name: monthly[name] for name in ("one", "two", "three") if monthly[name]}, within
    if _CHART.search(plain) or re.search(r"(?i)\b(?:average|per|each|(?<!paid\s)by|compared?|than|versus|vs|or|and|which\s+(?:month|week|day|year)|median)\b", re.sub(r"(?i)\bwhich\s+(?:clients?|customers?)\b", "", plain)):
        return None
    period = said_period(plain, today)
    low = " ".join((plain.replace(period.words, " ", 1) if period else plain).casefold().split()).strip(" ?.!,")
    low = re.sub(r"\s+(?:so\s+far|until\s+now|up\s+to\s+now|to\s+date|in\s+total|altogether|overall|all\s+in\s+all)$", "", low)
    for kind, patterns in (("owed", _OWED), ("best", _BEST), ("spent", _SPENT), ("earned", _EARNED), ("worked", _WORKED), ("clients", (_CLIENTS,))):
        for pattern in patterns:
            if match := pattern.fullmatch(low):
                words = {name: " ".join(value.split()) for name, value in match.groupdict().items() if value}
                if kind == "clients" and not re.search(r"\b(?:my|our|i|we|clients)\b", low):
                    continue
                if kind == "earned" and pattern is _EARNED[-1]:          # "how is it?" alone asks nothing about money
                    if not (words.get("doing") or re.search(r"\b(?:going|look)\b", low)):
                        continue
                    words = {"profit": "profit", "doing": "doing"}
                if kind == "spent" and re.search(r"\b(?:it|this|that|these|those|him|her|them|you)\b", words.get("what", "") + " " + words.get("on", "")):
                    return None
                return kind, words, period
    return None


# ------------------------------------------------------------------------------------------------ the usual answers, by code
def _joined(parts: Sequence[str]) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}" if parts else ""


class _Counted:
    """One question's queries on the books, and the figures as sentences and tables."""

    def __init__(self, book: Workbook, today: date) -> None:
        self.book, self.today, self.query = book, today, Query(book)
        self.held = {table.key: table for table in book.tables}
        self.ran: list[str] = []

    def mixed(self, key: str) -> bool:
        return any(column.key == "currency" for column in self.held[key].columns)

    def sums(self, key: str, column: str, where: str) -> tuple[str, int, list[tuple[str, float]]]:
        """("£158.50 and $20", number of rows, the sums by currency)."""
        grouped = self.mixed(key)
        named, by = ("currency", " GROUP BY currency ORDER BY total DESC") if grouped else ("''", "")
        rows = self.run(f"SELECT {named} AS currency, sum({column}) AS total, count(*) AS number FROM {key}{where}{by}").rows
        unit = next((one.unit for one in self.held[key].columns if one.key == column), "")
        found = [(_SIGN.get(str(currency), str(currency)) or unit, float(total)) for currency, total, _number in rows if total is not None]
        return _joined([shown(round(total, 2), sign) for sign, total in found]), sum(int(row[2] or 0) for row in rows), found

    def run(self, sql: str) -> Result:
        self.ran.append(sql)
        return self.query.run(sql)

    def listed(self, key: str, sql: str, most: int = LISTED) -> str:
        """The rows as a table; amounts of several currencies carry their own sign."""
        result = self.run(sql)
        units = {column: next((one.unit for one in self.held[key].columns if one.key == ("amount" if column == "sum" else column)), "") for column in result.columns}
        if "currency" in result.columns:
            place = result.columns.index("currency")
            columns = [column for column in result.columns if column != "currency"]
            rows = [tuple(shown(value, _SIGN.get(str(row[place]), str(row[place]))) if name in _AMOUNTS or name == "sum" else value for name, value in zip(result.columns, row, strict=True) if name != "currency") for row in result.rows]
            result, units = Result(columns, rows, result.more), {}
        return table_questions._rows(result, units, set(), most)


def _within(period: Period | None, column: str = "date") -> str:
    if period is None or period.everything:
        return ""
    return f" WHERE {column} >= '{period.start}'" + (f" AND {column} < '{period.end}'" if period.end != "9999-12-31" else "")


def _and(where: str, condition: str) -> str:
    return f"{where} AND {condition}" if where else f" WHERE {condition}"


def _proper(count: _Counted, key: str, column: str, who: str) -> str:
    """The name as the books spell it, when only one fits."""
    names = count.run(f"SELECT DISTINCT {column} FROM {key} WHERE {column} LIKE {_like(who)} LIMIT 2").rows
    return str(names[0][0]) if len(names) == 1 else who


def _like(words: str) -> str:
    """The words as a LIKE pattern; quotes doubled, wildcards of the owner's own taken out."""
    return "'%" + re.sub(r"[%_]", " ", words).replace("'", "''").strip() + "%'"


def _spent(count: _Counted, words: dict[str, str], period: Period | None) -> str:
    what = re.sub(r"^(?:my|our|the|all|business)\s+", "", words.get("what") or words.get("on") or "")
    if what in ("money", "things", "stuff", "expenses", "everything", "business", "total", "monthly", "yearly", "recent", "last", "latest"):
        what = ""
    if "expenses" not in count.held:
        return "No expense is noted in your books yet. Tell me about one, for example “note an expense of 38.50 for printer ink”, and I keep it."
    when = f" {period.label}" if period is not None and period.label else ""
    where = _within(period)
    if what:
        stem = what[:-1] if what.endswith("s") and len(what) > 4 else what
        some = _and(where, f"(category LIKE {_like(stem)} OR description LIKE {_like(stem)})")
        total, number, _sums = count.sums("expenses", "amount", some)
        if not number:
            everything, all_of_them, _sums = count.sums("expenses", "amount", where)
            if not all_of_them:
                return f"No expense is noted{when or ' yet'}, so nothing for {what} either."
            by = count.listed("expenses", f"SELECT category, sum(amount) AS sum{', currency' if count.mixed('expenses') else ''} FROM expenses{where} GROUP BY category{', currency' if count.mixed('expenses') else ''} ORDER BY sum DESC")
            return f"Nothing for “{what}” is noted{when}. All your expenses{when} come to {everything}:\n\n{by}"
        where, head = some, f"You spent {total} on {what}{when}."
    else:
        total, number, _sums = count.sums("expenses", "amount", where)
        if not number:
            return f"No expense is noted{when}. The newest one is from {shown(count.run('SELECT max(date) AS day FROM expenses').rows[0][0])}."
        head = f"You spent {total}{when}{'' if when else _since(count, 'expenses')}, on {number} {'expense' if number == 1 else 'expenses'}."
    extra = ", currency" if count.mixed("expenses") else ""
    if words.get("most") and not what:
        top = count.run(f"SELECT category, sum(amount) AS sum{extra} FROM expenses{where} GROUP BY category{extra} ORDER BY sum DESC LIMIT 1").rows[0]
        by = count.listed("expenses", f"SELECT category, sum(amount) AS sum, count(*) AS expenses{extra} FROM expenses{where} GROUP BY category{extra} ORDER BY sum DESC")
        return f"Most of your money goes to {top[0]}{when}. {head}\n\n{by}"
    if number == 1:
        row = count.run(f"SELECT date, description, category FROM expenses{where}").rows[0]
        return f"{head[:-1]}: {row[1]} ({row[2]}), {shown(row[0])}." if not what else f"{head} That was {row[1]}, {shown(row[0])}."
    if number <= LISTED:
        return f"{head}\n\n" + count.listed("expenses", f"SELECT date, description AS paid_for, category, amount{extra} FROM expenses{where} ORDER BY date DESC, amount DESC")
    return f"{head}\n\n" + count.listed("expenses", f"SELECT category, sum(amount) AS sum, count(*) AS expenses{extra} FROM expenses{where} GROUP BY category{extra} ORDER BY sum DESC")


def _since(count: _Counted, key: str) -> str:
    return f" since {shown(count.run(f'SELECT min(date) AS day FROM {key}').rows[0][0])}"


def _earned(count: _Counted, words: dict[str, str], period: Period | None) -> str:
    when = f" {period.label}" if period is not None and period.label else ""
    who = words.get("who") or words.get("client") or ""
    if "income" not in count.held:
        owed = f" {count.sums('invoices', 'still_owed', '')[0]} is billed and not paid yet." if "invoices" in count.held else ""
        if words.get("profit") and "expenses" in count.held and (spent := count.sums("expenses", "amount", _within(period)))[1]:
            owed = f" Your expenses{when} come to {spent[0]}, so that is what you are down before tax.{owed}"
        if words.get("doing") and (hours := _hours_done(count, period)):
            return f"No money received is noted in your books yet.{hours}{owed}"
        return f"No money received is noted in your books yet.{owed} Tell me when a client pays, for example “Acme has paid the invoice”, and I keep it."
    where = _within(period)
    if who:
        who = _proper(count, "income", "received_from", who)
        where = _and(where, f"received_from LIKE {_like(who)}")
    total, number, sums = count.sums("income", "amount", where)
    if not number and words.get("doing") and (hours := _hours_done(count, period)):
        return f"No money received is noted{when}.{hours}"
    if not number:
        return f"No money from {who} is noted{when or ' yet'}." if who else f"No money received is noted{when}. The newest is from {shown(count.run('SELECT max(date) AS day FROM income').rows[0][0])}."
    extra = ", currency" if count.mixed("income") else ""
    head = f"You received {total}{f' from {who}' if who else ''}{when}{'' if when or who else _since(count, 'income')}, in {number} {'payment' if number == 1 else 'payments'}."
    if who:
        return head
    doing = words.get("doing") is not None
    if "expenses" not in count.held and words.get("profit"):
        head += f" No expense is noted{when or ' yet'}, so that is the profit before tax, as far as your books know."
    if "expenses" in count.held:
        costs, spent, out = count.sums("expenses", "amount", _within(period))
        if spent and len(sums) <= 1 and len(out) <= 1 and (not out or not sums or out[0][0] == sums[0][0]):
            left = round(sums[0][1] - out[0][1], 2)
            if words.get("profit"):
                head = f"Your {'profit' if left >= 0 else 'loss'}{when or _since(count, 'income')} is {shown(abs(left), sums[0][0])} before tax: {total} received, {costs} spent."
            else:
                head += f" Your expenses were {costs}, which {'leaves a profit' if left >= 0 else 'makes a loss'} of {shown(abs(left), sums[0][0])} before tax."
        elif spent:
            head += f" Your expenses were {costs}."
        elif words.get("profit"):
            head += f" No expense is noted{when}, so that is the profit before tax."
    if doing:
        head += _hours_done(count, period)
        earlier = _before_it(period)
        if earlier is not None and (was := count.sums("income", "amount", _within(earlier)))[1]:
            head += f" {earlier.label[:1].upper()}{earlier.label[1:]} {was[0]} came in."
        if "invoices" in count.held and (waiting := count.sums("invoices", "still_owed", " WHERE still_owed > 0"))[1]:
            late = count.sums("invoices", "still_owed", " WHERE status = 'overdue'")
            head += f" {waiting[0]} is billed and not paid yet" + (f", {late[0]} of it overdue." if late[1] else ".")
    sources = count.run(f"SELECT count(DISTINCT received_from) AS sources FROM income{where}").rows[0][0]
    if sources > 1:
        head += "\n\n" + count.listed("income", f"SELECT received_from, sum(amount) AS sum{extra} FROM income{where} GROUP BY received_from{extra} ORDER BY sum DESC")
    return head


def _hours_done(count: _Counted, period: Period | None) -> str:
    """" You worked 12 hours in December 2026. At your rates that is £540, none of it on an invoice yet.", or "" when there are none."""
    number = count.run(f"SELECT count(*) AS number FROM hours{_within(period)}").rows[0][0] if "hours" in count.held else 0
    if not number:
        return ""
    said = " ".join(_worked(count, {}, period).split("\n\n")[0].split())
    return " " + (f"{said.rsplit('. ', 1)[0]}." if number == 1 else said)           # which job the one entry was is another question


def _before_it(period: Period | None) -> Period | None:
    """The month, quarter or year before one, to set beside it."""
    if period is None or period.everything:
        return None
    start, end = date.fromisoformat(period.start), date.fromisoformat(period.end)
    months = (end.year - start.year) * 12 + end.month - start.month
    if start.day != 1 or end.day != 1 or months not in (1, 3, 12):
        return None
    first = add_months(start, -months)
    label = f"in {first:%B %Y}" if months == 1 else f"in {first.year}" if months == 12 and first.month == 1 else f"in the {'three months' if months == 3 else 'year'} before"
    return Period(first.isoformat(), start.isoformat(), label, "")


def _worked(count: _Counted, words: dict[str, str], period: Period | None) -> str:
    when, who = f" {period.label}" if period is not None and period.label else "", words.get("who") or words.get("client") or ""
    if "hours" not in count.held:
        return "No hours are noted in your books yet. Tell me about them, for example “log 2.5 hours for Acme on the menu design”, and I keep them."
    where = _within(period)
    if who:
        who = _proper(count, "hours", "client", who)
        where = _and(where, f"(client LIKE {_like(who)} OR description LIKE {_like(who)})")
    hours, number = count.run(f"SELECT sum(hours) AS hours, count(*) AS entries FROM hours{where}").rows[0]
    if not number:
        return f"No hours{f' for {who}' if who else ''} are noted{when or ' yet'}." + (f" The newest entry is from {shown(count.run('SELECT max(date) AS day FROM hours').rows[0][0])}." if not who else "")
    value, _number, sums = count.sums("hours", "value", where)
    open_value, open_number, _sums = count.sums("hours", "value", _and(where, "billed = 'no'"))
    head = f"You worked {shown(round(hours, 2))} {'hour' if hours == 1 else 'hours'}{f' for {who}' if who else ''}{when}{'' if when else _since(count, 'hours')}."
    if any(total for _sign, total in sums):
        head += f" At your rates that is {value}" + (", none of it on an invoice yet." if open_number == number else f"; {open_value} of it is not on an invoice yet." if open_number else ", all of it billed.")
    extra = ", currency" if count.mixed("hours") else ""
    if number == 1:
        row = count.run(f"SELECT client, description, date FROM hours{where}").rows[0]
        return f"{head} {row[0]}: {row[1]}, {shown(row[2])}."
    if number <= LISTED:
        return f"{head}\n\n" + count.listed("hours", f"SELECT date, client, description, hours FROM hours{where} ORDER BY date DESC")
    return f"{head}\n\n" + count.listed("hours", f"SELECT client, sum(hours) AS hours, sum(value) AS value{extra} FROM hours{where} GROUP BY client{extra} ORDER BY hours DESC")


def _to_be_billed(count: _Counted, who: str) -> str:
    """"2.5 hours for Mrs Okafor, worth £75, are waiting to be billed", or "": what an open invoice doesn't show."""
    where = _and(" WHERE billed = 'no'", f"client LIKE {_like(who)}") if who else " WHERE billed = 'no'"
    if "hours" not in count.held or not (hours := count.run(f"SELECT sum(hours) AS hours FROM hours{where}").rows[0][0]):
        return ""
    named = [str(row[0]) for row in count.run(f"SELECT DISTINCT client FROM hours{where} ORDER BY client").rows]
    worth = count.sums("hours", "value", _and(where, "value > 0"))
    whose = f" for {named[0]}" if len(named) == 1 else ""
    return (f" {_hour_words(round(hours, 2))}{whose}{f', worth {worth[0]},' if worth[1] else ''} {'is' if hours == 1 else 'are'} waiting to be billed."
            + (f" Say “create an invoice for {named[0]} for the logged hours” to write it." if len(named) == 1 else ""))


def _owed(count: _Counted, words: dict[str, str], _period: Period | None) -> str:
    if "invoices" not in count.held:
        waiting = _to_be_billed(count, words.get("who", ""))
        return "No invoice is in your books yet, so nobody owes you anything there." + (waiting or " Say “create an invoice for Acme for 3 hours at 40 dollars” to write one.")
    who, late = words.get("who", ""), words.get("late", "") in ("overdue", "late")
    extra = ", currency" if count.mixed("invoices") else ""
    where = _and(" WHERE still_owed > 0", "status = 'overdue'") if late else " WHERE still_owed > 0"
    if who:
        known = count.run(f"SELECT DISTINCT client FROM invoices WHERE client LIKE {_like(who)}").rows
        if not known:
            return f"No invoice for “{who}” is in your books.{_to_be_billed(count, who)}"
        who = str(known[0][0]) if len(known) == 1 else who
        where = _and(where, f"client LIKE {_like(who)}")
    total, number, _sums = count.sums("invoices", "still_owed", where)
    if not number:
        if who:
            return f"{who} owes you nothing: every invoice is paid.{_to_be_billed(count, who)}"
        if late:
            _total, waiting, _sums = count.sums("invoices", "still_owed", " WHERE still_owed > 0")
            return "No invoice is overdue." + (f" {waiting} {'is' if waiting == 1 else 'are'} open and not due yet." if waiting else " All of them are paid.")
        return f"Nobody owes you money: {'your one invoice is' if (all_of := len(count.held['invoices'].rows)) == 1 else f'all {all_of} invoices are'} paid.{_to_be_billed(count, '')}"
    owing = [str(row[0]) for row in count.run(f"SELECT DISTINCT client FROM invoices{where} ORDER BY client").rows]
    past = _and(where, "status = 'overdue'")
    overdue = count.run(f"SELECT number, due FROM invoices{past} ORDER BY due").rows
    if number == 1:
        row = count.run(f"SELECT number, due, status FROM invoices{where}").rows[0]
        days = (count.today - date.fromisoformat(str(row[1]))).days
        due = f"due {shown(row[1])}" if row[2] != "overdue" else f"{days} {'day' if days == 1 else 'days'} overdue, it was due {shown(row[1])}"
        return f"{owing[0]} owes you {total}: invoice {row[0]}, {due}.{_to_be_billed(count, who) if who else ''}"
    head = f"{owing[0]} owes you {total}" if len(owing) == 1 else f"{len(owing)} clients owe you {total} together"
    head += f", on {number} {'overdue ' if late else ''}invoices." + ("" if late else f" {len(overdue)} of them {'is' if len(overdue) == 1 else 'are'} overdue." if overdue else " None is overdue.")
    return f"{head}\n\n" + count.listed("invoices", f"SELECT number AS invoice, client, due, status, still_owed{extra} FROM invoices{where} ORDER BY due", 40)


def _clients(count: _Counted, _words: dict[str, str], _period: Period | None) -> str:
    if "clients" not in count.held:
        return "No client is in your books yet. Say “add a client: Acme, hello@acme.example, 40 dollars an hour” to note one."
    number = len({row[0] for row in count.held["clients"].rows})
    extra = ", currency" if count.mixed("clients") else ""
    return f"You have {number} {'client' if number == 1 else 'clients'}.\n\n" + count.listed("clients", f"SELECT name, hourly_rate, invoiced, still_owed{extra} FROM clients ORDER BY invoiced DESC, name", 40)


def _best(count: _Counted, _words: dict[str, str], period: Period | None) -> str:
    when = f" {period.label}" if period is not None and period.label else ""
    if "income" not in count.held:
        return _earned(count, {}, period)
    where, extra = _and(_within(period), "kind = 'invoice'"), ", currency" if count.mixed("income") else ""
    rows = count.run(f"SELECT received_from AS client, sum(amount) AS sum{extra} FROM income{where} GROUP BY received_from{extra} ORDER BY sum DESC").rows
    if not rows:
        return f"No client has paid an invoice{when or ' yet'}, by your books."
    sign = _SIGN.get(str(rows[0][2]), str(rows[0][2])) if extra else next((one.unit for one in count.held["income"].columns if one.key == "amount"), "")
    all_of_it = sum(row[1] for row in rows)
    share = "" if extra or len(rows) == 1 else f", {shown(100 * rows[0][1] / all_of_it, '%')} of what your clients paid"
    head = f"{rows[0][0]} brought you the most{when}: {shown(round(rows[0][1], 2), sign)}{share}."
    return head if len(rows) == 1 else f"{head}\n\n" + count.listed("income", f"SELECT received_from AS client, sum(amount) AS sum{extra} FROM income{where} GROUP BY received_from{extra} ORDER BY sum DESC")


_FLOWS = (("income", r"income|earn|reven|turno", "Received", "amount"), ("expenses", r"expens|cost|spend|outgo", "Spent", "amount"), ("hours", r".*hours", "Hours", "hours"))


def _months(count: _Counted, words: dict[str, str], period: Period | None) -> tuple[str, str, dict[str, Any]] | None:
    """(the sentence, the table, what its chart shows) for income, expenses, profit or hours month by month; None when several currencies are in it."""
    named = " ".join(words.values())
    profit = "profit" in named
    asked = [flow for flow in _FLOWS if any(re.match(flow[1], word) for word in words.values()) or profit and flow[0] != "hours"]
    kept = [flow for flow in asked if flow[0] in count.held]
    if not kept:
        return (_worked if asked[0][0] == "hours" else _spent if asked[0][0] == "expenses" else _earned)(count, {"profit": "profit"} if profit else {}, period), "", {}
    if any(count.mixed(key) for key, _word, _title, _column in kept):
        return None
    found = {title: {str(month): float(total or 0) for month, total in count.run(f"SELECT year_month(date) AS month, sum({column}) AS total FROM {key}{_within(period)} GROUP BY month ORDER BY month").rows} for key, _word, title, column in kept}
    seen = sorted({month for months in found.values() for month in months})
    if not seen:
        return f"Nothing is noted{f' {period.label}' if period is not None and period.label else ' yet'}.", "", {}
    year, month, months = int(seen[0][:4]), int(seen[0][5:7]), []
    while f"{year}-{month:02d}" <= seen[-1]:
        months.append(f"{year}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    unit = {title: next((one.unit for one in count.held[key].columns if one.key == column), "") for key, _word, title, column in kept}
    columns = {title: [round(found[title].get(one, 0), 2) for one in months] for title in found}
    if len({"Received", "Spent"} & columns.keys()) == 2:                  # both sides are known: what is left of it
        columns["Left before tax"], unit["Left before tax"] = [round(got - spent, 2) for got, spent in zip(columns["Received"], columns["Spent"], strict=True)], unit["Received"]
    names = [date(int(one[:4]), int(one[5:7]), 1).strftime("%B %Y") for one in months]
    totals = _joined([f"{shown(round(sum(values), 2), unit[title])} {'hours' if title == 'Hours' else title.casefold()}" for title, values in columns.items() if title != "Left before tax"])
    if left := columns.get("Left before tax"):
        over = shown(abs(round(sum(left), 2)), unit["Left before tax"])
        totals += f"; {over} is left before tax" if sum(left) >= 0 else f"; {over} more went out than came in, before tax"
    missing = [title for key, _word, title, _column in asked if key not in count.held]
    head = f"{names[0]}{f' to {names[-1]}' if len(names) > 1 else ''}: {totals}." + (f" No {' and no '.join('money received' if title == 'Received' else 'expense' if title == 'Spent' else 'hours' for title in missing)} is noted yet." if missing else "")
    table = "\n".join([f"| Month | {' | '.join(columns)} |", f"|---|{'---:|' * len(columns)}", *(f"| {name} | {' | '.join(shown(values[row], unit[title]) for title, values in columns.items())} |" for row, name in enumerate(names))])
    return head, table if len(months) > 1 or len(columns) > 1 else "", {"months": names, "columns": columns, "unit": next(iter(unit.values())), "words": " and ".join(title.casefold() for title in columns)}


def _drawn_months(shows: dict[str, Any], source: str) -> str:
    """Month by month as lines; a single month as bars beside each other."""
    from app.charts import Charts, NotDrawn

    names, columns = shows["months"], shows["columns"]
    try:
        if len(names) == 1:
            if len(columns) < 2:
                return ""
            return str(Charts().draw(kind="bar", title=names[0], labels=list(columns), values=[values[0] for values in columns.values()], unit=shows["unit"], source=source)["picture"])
        short = [name if len(names) <= 4 else f"{name[:3]} {name[-4:]}" for name in names]
        if len(columns) == 1:
            return str(Charts().draw(kind="bar", title=f"{next(iter(columns))} by month", labels=short, values=next(iter(columns.values())), unit=shows["unit"], source=source)["picture"])
        return str(Charts().draw(kind="line", title=f"{_joined(list(columns))} by month", labels=short, series=[{"name": title, "values": values} for title, values in columns.items()], unit=shows["unit"], source=source)["picture"])
    except (NotDrawn, ValueError):
        log_swallowed(_log, "drawing the months of the books")
        return ""


_USUAL: dict[str, Callable[[_Counted, dict[str, str], Period | None], str]] = {"spent": _spent, "earned": _earned, "worked": _worked, "owed": _owed, "clients": _clients, "best": _best}


def _named(question: str, words: dict[str, str]) -> dict[str, str]:
    """The names as the owner wrote them: the patterns read small letters."""
    return {name: (match[0] if (match := re.search(re.escape(value).replace(r"\ ", r"\s+"), question, re.I)) else value) for name, value in words.items()}


_ANOTHER_FORM = re.compile(r"(?i)\W*(?:(?:and|but|now|please|can\s+you|could\s+you|hayat)[\s,]+)*(?:(?:show|draw|give|make|plot|put|list)\s+(?:me\s+)?(?:it|that|this|them|those)\s+)?(?:(?:as|in|into)\s+)?an?\s+(?:bar\s+|line\s+)?(?:(?P<chart>chart|graph)|table|list)(?:\s+please)?\W*")


_AND_WHAT = re.compile(r"(?i)^(?:(?:and|but|what\s+about|how\s+about|only|just|(?:the\s+)?same|then)\s+)*")
_ON_WHAT = re.compile(r"(?i)(?:how\s+much\s+(?:(?:of\s+(?:it|that)\s+)?(?:is|was|went|goes|did\s+(?:i|we)\s+spend|have\s+(?:i|we)\s+spent)\s+)?)?(?P<on>(?:just\s+)?(?:on|for|to|from|with)\s+)?(?P<what>[\w&'. -]{2,40})")


def _goes_on(said: str, before: dict[str, Any] | None, today: date, clients: Sequence[str] = ()) -> str:
    """"And last year?", "and on software?", "what about Mill & Sons?" after a question that code counted: that question with the other period, thing
    or client in it. "" when it is another one."""
    plain, earlier = _AND_WHAT.sub("", _plain(said)), _plain(str((before or {}).get("question") or ""))
    found = usual(earlier, today) if earlier else None
    if found is None or not plain or usual(plain, today):
        return ""
    period, old = said_period(plain, today), found[2]
    rest = _tidy(plain.replace(period.words, " ", 1) if period else plain)
    if period is not None and re.fullmatch(r"(?i)(?:for|in|on)?", rest):
        whole = earlier.replace(old.words, period.words, 1) if old else f"{earlier} {period.words}"
        return whole if usual(whole, today) else ""
    match = _ON_WHAT.fullmatch(" ".join(rest.split()))
    if match is None:
        return ""
    what, when = _tidy(re.sub(r"(?i)^(?:my|our|the|all)\s+", "", match["what"])), f" {(period or old).words}" if period or old else ""      # type: ignore[union-attr]
    client = _knows(what, clients) if len(what.split()) <= 5 else ""
    # "Casa Verde transferred 100 euros yesterday" was read as the question before it with another day (2026-12-24).
    if client and set(re.findall(r"[^\W_]+", what.casefold())) - set(re.findall(r"[^\W_]+", client.casefold())) - {"for", "from", "with", "about", "the", "s", "alone", "only", "too", "instead", "please"}:
        return ""
    if not client and (named := re.fullmatch(r"(?:(?i:for|from|with|about|by)\s+)?([A-Z][\w&'’-]*(?:\s+(?:of|the|and|&|[A-Z][\w&'’-]*))*)\W*", _AND_WHAT.sub("", " ".join(said.split())))):
        client = named[1]                                                # "and for Blue Door?": nobody the books know, and the answer says so
    if client:
        asked = {"owed": f"how much does {client} owe me", "worked": f"how many hours did I work for {client}{when}", "earned": f"how much did I earn from {client}{when}", "best": f"how much did I earn from {client}{when}"}.get(found[0], "")
        return asked
    if found[0] != "spent" or not (match["on"] or category(what) != "other" or what.casefold() in {name for name, _words in _CATEGORIES}) or len(what.split()) > 4 or _NOT_HERE.search(what) or _BOOKISH.search(what) \
            or re.search(r"(?i)\b(?:it|this|that|these|those|him|her|them|rest|others?|else|all|me|us|what|which|who|how|why|when|where)\b", what):
        return ""
    return f"how much did I spend on {what}{when}"


class OwnBooks:
    """``books_question``: the usual questions counted by code, every other one by the query the brain writes."""

    def __init__(self, ledger: Any, model: Callable[[], Any]) -> None:
        self.ledger, self.model = ledger, model

    def ask(self, question: str = "", chart: bool = False, before: dict[str, Any] | None = None, today: date | None = None) -> dict[str, Any]:
        said = " ".join(str(question or "").split())
        if not said:
            raise NoTable("What do you want to know about your books?")
        book, day = books(self.ledger), today or date.today()
        said = _goes_on(said, before, day, self.ledger.client_names()) or said
        if (form := _ANOTHER_FORM.fullmatch(said)) and before and (earlier := usual(_plain(str(before.get("question") or "")), day)) and earlier[0] == "months":
            said, chart = _CHART.sub("", str(before["question"])).strip(), bool(form["chart"])       # "as a chart" after the months as a table
        value = {"table_answer": True, "path": PATH, "question": said, "sql": "", "rows": book.rows, "words": table_questions._words(book) if book.tables else []}
        found = usual(_plain(said), day)
        if found and found[0] == "months":
            count = _Counted(book, day) if book.tables else _Empty(day)
            try:
                made = _months(count, found[1], found[2])
            finally:
                if book.tables:
                    count.query.close()
            if made is not None:
                head, table, shows = made
                drawn = bool(chart or _CHART.search(said))
                picture = _drawn_months(shows, f"{Path(PATH).name}, {book.rows:,} records") if shows and drawn else ""
                alone = "A chart needs a second figure to compare it with, so I haven't drawn one yet." if drawn and shows and not picture else ""
                return {**value, "text": "\n\n".join(part for part in (head, table, alone, picture) if part), "said": head, "sql": count.ran[0] if count.ran else "", **({"picture": picture} if picture else {})}
        if not chart and found and found[0] != "months":
            kind, words, period = found
            if not book.tables:
                text = _USUAL[kind](_Empty(day), words, period)
                return {**value, "text": text, "said": text}
            count = _Counted(book, day)
            try:
                text = _USUAL[kind](count, _named(said, words), period)
            finally:
                count.query.close()
            return {**value, "text": text, "said": text, "sql": count.ran[0] if count.ran else ""}
        if not book.tables:
            text = "Your books are empty so far. I can keep clients, hours, quotes, invoices, payments and expenses, for example “note an expense of 38.50 for printer ink”."
            return {**value, "text": text, "said": text}
        model = self.model()
        if model is None:
            raise NoTable("My brain isn't running, and it writes the calculation for this question. Ask what you spent, earned or worked in a month, or who owes you money: I count those without it.")
        missing = [title for key, (title, _one, _columns) in _KINDS.items() if key not in {table.key for table in book.tables}]
        about = ABOUT + (_MIXED if any(column.key == "currency" for table in book.tables for column in table.columns) else "") + (f" Nothing is noted yet of: {', '.join(missing)}." if missing else "")
        return table_questions.answer(book, said, model, chart=chart, before=before, about=about)


class _Empty(_Counted):
    """Books without a single record: every usual answer then says what is missing."""

    def __init__(self, today: date) -> None:                             # no table, so nothing is ever run
        self.today, self.held, self.ran = today, {}, []


# ------------------------------------------------------------------------------------------------ entries as they are said
_MONEY_WORDS = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "dollar": "USD", "dollars": "USD", "usd": "USD", "bucks": "USD", "euro": "EUR", "euros": "EUR", "eur": "EUR", "pound": "GBP", "pounds": "GBP", "gbp": "GBP", "quid": "GBP",
                "rupee": "INR", "rupees": "INR", "rs": "INR", "inr": "INR", "dirham": "AED", "dirhams": "AED", "aed": "AED", "riyal": "SAR", "riyals": "SAR", "sar": "SAR", "cad": "CAD", "aud": "AUD", "chf": "CHF", "francs": "CHF", "sgd": "SGD", "nzd": "NZD"}
_UNIT = "|".join(sorted((re.escape(word) for word in _MONEY_WORDS if word.isalpha()), key=len, reverse=True))
_SUM = rf"(?:(?P<sign>[$€£₹])\s?|\brs\.?\s?)?(?P<amount>\d[\d,]*(?:\.\d{{1,2}})?)(?:\s?(?P<unit>[€£₹$]|(?:{_UNIT})\b\.?))?"
_CATEGORIES = (
    ("software", r"software|apps?|subscriptions?|licen[cs]es?|adobe|canva|figma|github|notion|slack|zoom|dropbox|microsoft\s+365|office\s+365|google\s+workspace|hosting|domains?|servers?|cloud|aws|chatgpt|claude|plugins?|fonts?"),
    ("materials", r"(?:trimmer|mower|chain\s?saw|saw|generator|kiln|stove|heater|machine)\s+(?:fuel|petrol|gas|diesel|oil)"),
    ("travel", r"trains?|tickets?|taxis?|uber|lyft|cabs?|flights?|airfare|hotels?|airbnb|fuel|petrol|gas(?:oline)?|diesel|parking|tolls?|bus|mileage|travel|car\s+hire|rental\s+car"),
    ("office", r"ink|toner|printer|paper|stationery|pens?|notebooks?|envelopes?|desks?|chairs?|lamps?|office|folders?|labels?"),
    ("equipment", r"light\s+stands?|lights?|lighting|tripods?|batter(?:y|ies)|memory\s+cards?|gear|laptops?|computers?|monitors?|screens?|keyboards?|mouse|phones?|cameras?|lens(?:es)?|headphones?|microphones?|tablets?|cables?|chargers?|drives?|router|tools?|equipment"),
    ("ads", r"ads?|adverts?|advertising|marketing|flyers?|leaflets?|business\s+cards?|banners?|posters?|promotion|sponsor\w*"),
    ("fees", r"fees?|commissions?|bank\s+charges?|accountants?|bookkeep\w+|lawyers?|solicitors?|notary|legal|registration"),
    ("phone and internet", r"phone\s+bill|mobile\s+(?:plan|bill|contract)|broadband|internet|wi-?fi|sim\b"),
    ("meals", r"lunch(?:es)?|dinners?|breakfasts?|coffees?|meals?|restaurants?|snacks?|catering"),
    ("training", r"courses?|books?|workshops?|conferences?|training|webinars?|lessons?"),
    ("rent", r"rent|co-?working|studio\s+hire|room\s+hire"), ("insurance", r"insurance"), ("tax", r"tax(?:es)?|vat"), ("postage", r"postage|stamps?|shipping|courier|parcels?|delivery"),
    ("materials", r"materials?|supplies|wood|timber|fabric|paint|parts|ingredients|stock|clay|glazes?|tiles?|plaster|cement|sand|soil|compost|seeds?|plants?|bulbs?|glue|brush(?:es)?|screws?|nails?|yarn|wool|leather|beads?|wax|flour|sugar"))
_NOTE = r"(?:please\s+)?(?:(?:can|could)\s+you\s+)?(?:please\s+)?(?:note(?:\s+down)?|log|record|add|book|enter|save|track|register|put(?:\s+down)?|write\s+down)"
_CLIENT = r"(?P<client>[A-Z0-9][^,.!?;:]{1,60}?)"
#: A thing bought is a few plain words; "a dinner that was awful" is a story.
_STORY = re.compile(r"(?i)\b(?:i|we|he|she|they|it|was|were|is|are|that|which|because|but|so|and\s+then|when|while|invoice|hours?|per\s+(?:hour|month|day))\b")
_FOR_WORK = re.compile(r"(?i)\b(?:business|work|client|office|company|shop|studio)\b")
_LATE_WORD = r"(?:just\s+|also\s+|now\s+|finally\s+|already\s+)?"


def category(words: str) -> str:
    """The expense's category from what was bought: "printer ink" is office, "Adobe" software; "other" when nothing tells."""
    low = words.casefold()
    return next((name for name, pattern in _CATEGORIES if re.search(rf"\b(?:{pattern})\b", low)), "other")


def _amount(match: re.Match[str]) -> tuple[str, str]:
    amount = match["amount"].replace(",", "")
    unit = (match["sign"] or match["unit"] or "").casefold().rstrip(".") or ("rs" if re.search(r"(?i)\brs\.?\s?\d", match[0]) else "")
    return amount, _MONEY_WORDS.get(unit, "")


def _tidy(words: str) -> str:
    return re.sub(r"\s+([,.;])", r"\1", " ".join(words.split())).strip(" ,.;:-–—!")


def _hours_said(text: str) -> tuple[float, str] | None:
    """"2.5 hours", "2 hours and 30 minutes", "90 minutes", "an hour and a half", "half an hour", "2h30"."""
    if match := re.search(r"(?i)\b(?P<h>\d{1,2})\s*h(?:ours?|rs?)?\s*(?:and\s+)?(?P<m>\d{1,2})\s*(?:m(?:in(?:ute)?s?)?)?\b(?!\s*(?:am|pm))", text):
        return int(match["h"]) + int(match["m"]) / 60, match[0]
    if match := re.search(r"(?i)\b(?:(?P<one>an?|one)\s+hour\s+and\s+a\s+half|(?P<half>half\s+an\s+hour)|(?P<n>\d{1,2}(?:[.,]\d{1,2})?|one|two|three|four|five|six|seven|eight|nine|ten|an?)(?P<and>\s+and\s+a\s+half)?\s*(?:hours?|hrs?|h)\b)", text):
        if match["one"]:
            return 1.5, match[0]
        if match["half"]:
            return .5, match[0]
        said = match["n"].casefold().replace(",", ".")
        words = {word: number for number, word in enumerate(("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"), 1)} | {"a": 1, "an": 1}
        return float(words.get(said, said if said.replace(".", "").isdigit() else 0)) + (.5 if match["and"] else 0), match[0]
    if match := re.search(r"(?i)\b(\d{1,3})\s*min(?:ute)?s?\b", text):
        return round(int(match[1]) / 60, 4), match[0]
    return None


def _when(said: str, today: date) -> tuple[str, str, date]:
    """(the sentence without the day, the day as the tools want it, the day)."""
    if found := past_day(said, today):
        day, words = found
        return _tidy(said.replace(words, " ", 1)), day.isoformat(), day
    return said.rstrip(" .!"), today.isoformat(), today


def _day_words(day: date, today: date) -> str:
    return "today" if day == today else "yesterday" if day == today - timedelta(days=1) else shown(day.isoformat())


def _hour_words(hours: float) -> str:
    return f"{shown(round(hours, 2))} {'hour' if hours == 1 else 'hours'}"


#: A second amount or a second time inside the words of an entry.
_TWO = re.compile(rf"(?i)[$€£₹]\s?\d|\d\s?(?:[$€£₹]|(?:{_UNIT})\b)|\d\s*(?:hours?|hrs?)\b|\band\s+\d[\d.,]*\s+(?:on|for)\b")


def noted(text: str, today: date | None = None, clients: Sequence[str] = (), going_on: bool = False) -> dict[str, Any] | None:
    """The entry a sentence reports: {"tool", "arguments", "ask": whether to offer it first, "words": the entry in words}, or None.

    ``going_on``: the talk is about the books already, so a purchase of any kind may be meant for them."""
    said = " ".join(str(text or "").replace("’", "'").split()).strip()
    said = re.sub(r"(?i)^(?:(?:hey|hi|ok(?:ay)?|so)[\s,]+)?(?:hayat[\s,.!:-]+)?", "", said).strip()
    asks_me = re.match(r"(?i)(?:can|could|would)\s+you\s", said) is not None
    rest = re.sub(r"(?i)^(?:can|could|would)\s+you\b", "", said)
    if not said or len(said) > 260 or said.endswith("?") and not asks_me or re.search(r"(?i)\b(?:would|if|should|wish|want|will|going\s+to|wallet|remind|every)\b", rest):
        return None
    said = said.rstrip("?")
    for name in clients:                                                 # "harbour cafe has paid": the name as the books spell it
        said = re.sub(rf"(?i)(?<!\w){re.escape(name)}(?!\w)", lambda _match, name=name: name, said)
    today = today or date.today()
    entry = _payment(said, today, clients) or _client_rate(said, clients) or _time(said, today) or _expense(said, today, going_on) or _income(said, today, going_on) or _new_client(said) or _details(said) or _my_rate(said, clients)
    # "12 pounds on paper and 30 pounds on ink" was one expense of £12 for "paper and 30 pounds on ink" (2026-12-24): two things are no single entry.
    return None if entry and _TWO.search(" · ".join(str(entry["arguments"].get(key) or "") for key in ("client", "source", "description"))) else entry


#: "I spent", "we've just paid", and "bought" alone, as people note things down.
_WE = r"(?:(?:i|we)(?:'ve|\s+have)?\s+)?"


def _expense(said: str, today: date, going_on: bool = False) -> dict[str, Any] | None:
    rest, day, on = _when(said, today)
    second = _SUM.replace("P<sign>", "P<sign2>").replace("P<amount>", "P<amount2>").replace("P<unit>", "P<unit2>")
    order = re.fullmatch(rf"(?i){_NOTE}\s+(?:an?\s+|this\s+|the\s+|my\s+)?(?:new\s+)?(?:business\s+)?(?:expense|cost|purchase)s?\s*(?:of|for|:|-|–)?\s*(?:{_SUM}\s*(?:on|for|:|-|–)?\s*(?P<what>.+)|(?P<first>.+?)\s*(?:for|at|:|-|–|,)?\s+{second})", rest)
    if order is None and re.search(r"(?i)\b(?:spent|paid|expenses?|books)\b", rest):
        order = re.fullmatch(rf"(?i){_NOTE}\s+(?:that\s+)?(?:i\s+(?:spent|paid)\s+)?{_SUM}\s+(?:on|for)\s+(?P<what>.+?)(?:\s+(?:as\s+(?:an?\s+)?(?:business\s+)?expense|(?:to|in|into|under)\s+(?:my\s+|the\s+)?(?:expenses|books)))?", rest)
    match = order or re.fullmatch(rf"(?i){_WE}{_LATE_WORD}(?:spent|paid)\s+{_SUM}\s+(?:on|for)\s+(?P<what>.+)", rest) \
        or re.fullmatch(rf"(?i){_WE}{_LATE_WORD}(?:bought|got|ordered)\s+(?:an?\s+|some\s+|the\s+)?(?P<what>.+?)\s+for\s+{_SUM}(?P<place>\s+(?:at|from|in)\s+.+)?", rest)
    if match is None:
        return None
    groups = match.groupdict()
    if groups.get("amount2"):
        amount, currency = groups["amount2"].replace(",", ""), _MONEY_WORDS.get((groups["sign2"] or groups["unit2"] or "").casefold().rstrip("."), "")
        what = _tidy(groups["first"])
    else:
        amount, currency = _amount(match)
        what = _tidy(groups["what"] + (groups.get("place") or ""))
    what = re.sub(r"(?i)^(?:an?|the|some|my)\s+", "", what)
    named = re.search(r"(?i)[,;]?\s*(?:\(|in\s+|under\s+|as\s+)?(?:the\s+)?category\s*:?\s*(?P<name>[\w &-]{2,30})\)?$", what)
    if named:
        what = _tidy(what[:named.start()])
    if not what or len(what.split()) > 12 or float(amount) <= 0 or _STORY.search(what):
        return None
    what = re.sub(r"^(?P<thing>.+?)\s+(?:at|from)\s+(?P<place>[A-Z][\w&' .-]{1,40})$", lambda found: f"{found['thing']} ({found['place']})", what)
    kind = _tidy(named["name"] if named else "").casefold() or category(what)
    if order is None and kind in ("other", "meals", "rent", "tax", "insurance") and not (going_on or _FOR_WORK.search(what)):
        return None                                                      # dinner or a sofa: private, as far as anybody can tell
    arguments = {"amount": amount, "category": kind, "description": re.sub(r"(?i)\s+for\s+(?:the\s+|my\s+)?(?:business|work)$", "", what), "spent_on": day, **({"currency": currency} if currency else {})}
    return {"tool": "expense_record", "arguments": arguments, "ask": order is None, "words": f"{shown(float(amount), _SIGN.get(currency, currency))} for {arguments['description']}, {_day_words(on, today)}", "under": kind}


def _income(said: str, today: date, going_on: bool = False) -> dict[str, Any] | None:
    """Money that came in without an invoice: "I got 500 pounds from Upwork for a logo"."""
    rest, day, on = _when(said, today)
    match = re.fullmatch(rf"(?i:(?P<order>{_NOTE}\s+(?:an?\s+|the\s+|my\s+)?(?:income|payment|earnings?)\s+of\s+)|{_WE}{_LATE_WORD}(?:earned|made|got|received)\s+){_SUM}(?i:\s+from\s+)(?P<source>{'(?:(?:the|an?|my|our) +)?' if going_on else ''}[A-Z0-9{'a-z' if going_on else ''}][^,.!?;:]{{1,60}}?)(?i:\s+(?:for|on)\s+(?P<what>.+))?", rest)
    if match is None:                                                    # "Client Fenwick Bakery paid me 250 pounds", from somebody the books don't know yet
        match = re.fullmatch(rf"(?i:(?P<order>{_NOTE}\s+that\s+)?(?:(?:my|our|the|a|new)\s+)*(?P<role>client\s+|customer\s+)?)(?P<source>[A-Z0-9][^,.!?;:]{{1,60}}?)(?i:(?:\s+has|\s+have|'s)?\s+{_LATE_WORD}(?:paid|sent|transferred)\s+(?:me|us)\s+){_SUM}(?i:\s+(?:for|on)\s+(?P<what>.+))?", rest)
        if match is None or re.fullmatch(r"(?i)(?:i|we|you|he|she|they|it|nobody|someone|who|(?:the|my|a)\s+\w+)", match["source"]) or not (match["role"] or match["what"] or len(match["source"].split()) > 1):
            return None                                                  # "Sam paid me 20 dollars" may be a friend with a debt
    if re.search(r"(?i)\binvoice\b", rest) or _STORY.search(match["what"] or ""):
        return None
    amount, currency = _amount(match)
    source, what = _tidy(match["source"]), re.sub(r"(?i)^(?:an?|the|some|my)\s+", "", _tidy(match["what"] or "")) or "work"
    arguments = {"amount": amount, "source": source, "description": what, "received_on": day, **({"currency": currency} if currency else {})}
    return {"tool": "wallet_record_income", "arguments": arguments, "ask": not match["order"], "words": f"{shown(float(amount), _SIGN.get(currency, currency))} from {source}{f' for {what}' if match['what'] else ''}, {_day_words(on, today)}", "under": "income"}


def _time(said: str, today: date) -> dict[str, Any] | None:
    long = r"(?=.*(?:\b(?:hours?|hrs?|h|min(?:ute)?s?)\b|\d\s*h\b|\d+h\d+))"
    order = re.match(rf"(?i){_NOTE}\s+{long}", said)
    told = re.match(rf"(?i){_WE}{_LATE_WORD}(?:worked|did|spent)\s+{long}", said)
    if not (order or told):
        return None
    rest, day, on = _when(said[(order or told).end():], today)           # type: ignore[union-attr]
    found = _hours_said(rest)
    if found is None or not 0 < found[0] <= 24:
        return None
    hours, words = found
    rest = _tidy(re.sub(r"(?i)^(?:of\s+)?(?:work(?:ing)?\s+)?", "", _tidy(rest.replace(words, " ", 1))))
    match = re.search(rf"\b[Ff]or\s+{_CLIENT}(?=\s+(?:on|working|doing|about|to|designing|writing|building|fixing|making)\b|\s*[,:;(–-]|$)", rest)
    if match is None:
        return None
    client = _tidy(match["client"])
    work = _tidy(re.sub(r"(?i)^(?:on|working\s+on|doing|about|:|-|–|,)\s+", "", _tidy(f"{rest[:match.start()]} {rest[match.end():]}")))
    work = _tidy(re.sub(rf"(?i)(?<!\w){re.escape(client)}(?:'s|')?(?!\w)", " ", work))        # "pruned Mrs Okafor's hedges", for Mrs Okafor
    work = re.sub(r"(?i)^(?:the|a|an|some)\s+(?=\S)", "", re.sub(r"(?i)^(?:on|working\s+on)\s+", "", work))
    arguments = {"client": client, "hours": f"{round(hours, 4):g}", "description": work or "work", "work_date": day}
    return {"tool": "time_log", "arguments": arguments, "ask": order is None, "words": f"{_hour_words(hours)} for {client}{f', {work}' if work else ''}, {_day_words(on, today)}"}


def _payment(said: str, today: date, clients: Sequence[str] = ()) -> dict[str, Any] | None:
    rest, day, on = _when(said, today)
    number = r"(?P<number>(?:INV|inv)-\d{4}-\d{3,6})"
    match = re.fullmatch(rf"(?i:(?:{_NOTE}|mark|set)\s+(?:that\s+)?(?:invoice\s+)?){number}(?i:\s+(?:as\s+|is\s+|was\s+)?paid)", rest) or re.fullmatch(rf"(?i:(?:the\s+)?(?:invoice\s+)?){number}(?i:\s+(?:is|was|has\s+been|got)\s+{_LATE_WORD}paid)", rest)
    if match:
        return {"tool": "invoice_record_payment", "arguments": {"number": match["number"].upper(), "paid_on": day}, "ask": False, "words": f"invoice {match['number'].upper()} paid {_day_words(on, today)}"}
    whose = r"(?:the\s+|their\s+|its\s+|his\s+|her\s+|my\s+|our\s+)?(?:last\s+|open\s+)?"
    match = re.fullmatch(rf"(?i:(?:{_NOTE}\s+that\s+)?){_CLIENT}(?i:(?:\s+has|\s+have|'s)?\s+{_LATE_WORD}(?:paid|settled)\s+(?:me\s+|us\s+)?{whose}invoice)(?:\s+{number})?(?i:\s*(?:,|of|with|in\s+part,?|-|–)?\s*{_SUM})?", rest) \
        or re.fullmatch(rf"(?i:{_WE}{_LATE_WORD}(?:got|received)\s+{_SUM}\s+from\s+){_CLIENT}(?i:\s+for\s+{whose}invoice)(?:\s+{number})?", rest)
    if match is None and clients:                                        # "Harbour Cafe paid me 270 pounds": a client of the books
        match = re.fullmatch(rf"(?i:(?:{_NOTE}\s+that\s+)?)(?P<client>{'|'.join(re.escape(name) for name in clients)})(?i:(?:\s+has|\s+have|'s)?\s+{_LATE_WORD}paid(?:\s+(?:me|us))?)(?i:\s+(?:{_SUM}|(?:(?:the|their)\s+)?(?:rest|remainder|remaining\s+(?:amount|sum|balance|money)|balance|full\s+amount)|in\s+full|it\s+all|everything|all\s+of\s+it|it|that))?(?P<number>\b\B)?", rest)
    if match is None and clients:                                        # "I received 32 euros from Harbour Cafe": the same, told from this side
        match = re.fullmatch(rf"(?i:(?:{_NOTE}\s+that\s+)?{_WE}{_LATE_WORD}(?:got|received|have)\s+)(?i:{_SUM})(?i:\s+from\s+)(?P<client>{'|'.join(re.escape(name) for name in clients)})(?i:\s+(?:for|on)\s+.+)?(?P<number>\b\B)?", rest)
    if match is None or re.fullmatch(r"(?i)(?:i|we|you|he|she|they|it|nobody|no\s+one|who|(?:the|my|a)\s+(?:client|customer))", match["client"].strip()):
        return None
    amount, currency = _amount(match) if match["amount"] else ("", "")
    client = _tidy(match["client"])
    arguments = {**({"number": match["number"].upper()} if match["number"] else {"client": client}), **({"amount": amount} if amount else {}), "paid_on": day}
    paid = f" {shown(float(amount), _SIGN.get(currency, currency))}" if amount else ""
    listed = f"{paid.strip() or 'the invoice paid'}{' from' if amount else ' by'} {client}, {_day_words(on, today)}"
    return {"tool": "invoice_record_payment", "arguments": arguments, "ask": False, "listed": listed, "words": f"{client} paid{paid}{'' if on == today else ' on' if day and _day_words(on, today)[:1].isdigit() else ''} {_day_words(on, today)}", "client": client, "currency": currency, "day": _day_words(on, today)}


def _client_rate(said: str, clients: Sequence[str]) -> dict[str, Any] | None:
    """"Charge Harbour Cafe 35 pounds an hour", "Harbour Cafe pays 35 an hour", "my rate for Harbour Cafe is £35": what their hour costs."""
    known, per = f"(?P<client>{'|'.join(re.escape(name) for name in sorted(clients, key=len, reverse=True))})", r"\s*(?:an?|per|/|the)\s*(?:hour|hr|h)\b"
    # Two capital words for somebody the books don't know yet: "my rate for Fenwick Bakery is 40", and never "my rate for Monday is 40".
    new = r"(?-i:(?P<client>[A-Z][\w&'-]*(?:\s+(?:and|of|the|&|[A-Z][\w&'-]*))*\s+[A-Z][\w&'-]*))"
    match = next((found for client in ([known] if clients else []) + [new] for pattern in (
        rf"(?i)(?:please\s+)?(?:(?:i|we)\s+)?(?:charge|bill)\s+{client}\s+(?:at\s+)?{_SUM}{per}(?:\s+from\s+now\s+on)?", rf"(?i){client}\s+pays?(?:\s+(?:me|us))?\s+{_SUM}{per}",
        rf"(?i)(?:please\s+)?(?:set\s+)?(?:the\s+|my\s+|our\s+)?(?:hourly\s+)?rate\s+(?:for|of|with)\s+{client}\s+(?:is|to|at|:|=)\s+{_SUM}(?:{per})?",
        rf"(?i)(?:please\s+)?(?:set\s+)?{client}'s\s+(?:hourly\s+)?rate\s+(?:is|to|:|=)\s+{_SUM}(?:{per})?") if (found := re.fullmatch(pattern, said.rstrip(" .!")))), None)
    if match is None or float(match["amount"].replace(",", "")) <= 0:
        return None
    amount, currency = _amount(match)
    name = next((one for one in clients if one.casefold() == match["client"].casefold()), "")
    if not name:
        name = _tidy(match["client"])
        return {"tool": "client_add", "arguments": {"name": name, "hourly_rate": amount, **({"currency": currency} if currency else {})}, "ask": True, "words": name, "listed": f"the new client {name} at {shown(float(amount), _SIGN.get(currency, currency))} an hour",
                "question": f"“{name}” isn't among your clients yet. Shall I add it at {shown(float(amount), _SIGN.get(currency, currency))} an hour?"}
    return {"tool": "client_add", "arguments": {"name": name, "hourly_rate": amount, **({"currency": currency} if currency else {})}, "ask": False, "words": f"{name} at {shown(float(amount), _SIGN.get(currency, currency))} an hour"}


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


_WON = r"(?:got|found|won|landed|signed(?:\s+up)?|picked\s+up|took\s+on|taken\s+on|gained|started\s+with)"


def _new_client(said: str) -> dict[str, Any] | None:
    match = re.fullmatch(rf"(?i:(?:(?:{_NOTE}|create)\s+(?:a\s+|the\s+|this\s+|my\s+)?(?:new\s+)?(?:client|customer)|(?:(?:a|my|our)\s+)?new\s+(?:client|customer)|(?P<told>(?:(?:i|we)(?:'ve|\s+have)?\s+{_LATE_WORD}(?:{_WON}|have)?|{_LATE_WORD}{_WON})\s*(?:an?|our|my)\s+(?:first\s+|another\s+)?(?:new\s+)?(?:client|customer)(?:\s+(?:today|yesterday|this\s+(?:morning|week|month)|just\s+now))?))"
                         rf"(?:\s+(?:called|named|is))?\s*[:,-]?\s+){_CLIENT}(?P<more>\s*(?:,|;|\bat\b|\bwith\b|\bcontact\b|\(|–|-\s).*)?", said.rstrip(" .!"))
    if match is None:
        return None
    more = match["more"] or ""
    arguments: dict[str, Any] = {"name": _tidy(match["client"])}
    if email := _EMAIL.search(more):
        arguments["email"] = email[0].rstrip(".")
        more = more.replace(email[0], " ")
    if rate := re.search(rf"(?i){_SUM}\s*(?:an?|per|/|the)\s*(?:hour|hr|h)\b", more):
        amount, currency = _amount(rate)
        arguments["hourly_rate"] = amount
        if currency:
            arguments["currency"] = currency
        more = more.replace(rate[0], " ")
    notes = re.sub(r"(?i)\b(?:with\s+)?(?:the\s+|an?\s+)?(?:e-?mail(?:\s+address)?|hourly\s+rate|rate)\b\s*(?:is|of|:)?|\b(?:at|with|and)\s*(?=[,;]|$)", " ", more)
    notes = _tidy(re.sub(r"(?:\s*,)+", ",", re.sub(r"\s+,", ",", notes)).strip(" ,()"))
    if notes:
        arguments["notes"] = notes[:400]
    asked = f"Shall I add {arguments['name']} to your clients{f' ({email[0]})' if email else ''}?"
    return {"tool": "client_add", "arguments": arguments, "ask": match["told"] is not None, "question": asked, "words": f"client {arguments['name']}", "listed": f"the new client {arguments['name']}{f' ({email[0]})' if email else ''}"}


_FIRM = r"(?:business|company|firm|studio|shop|store|agency|salon|bakery|caf[eé]|restaurant|garage|workshop|practice|consultancy|start-?up|gallery|farm)"


def _our_firm(said: str) -> dict[str, Any] | None:
    """"We're a photo studio called Brightline, based at 4 Quay Street, Bristol": told, so HAYAT asks whether it belongs on the invoices."""
    match = re.fullmatch(rf"(?i:(?:i|we)(?:'re|'m|\s+are|\s+am|(?:'ve|\s+have)?\s+(?:just\s+)?(?:run|own|have|got|started|opened|founded))\s+(?:an?\s+|the\s+|(?:our|my)\s+(?:own\s+)?)?(?:[\w-]+\s+){{0,3}}?{_FIRM}\s*,?\s+(?:called|named)\s+)"
                         r"(?P<name>[A-Z0-9][\w&'. -]{1,60}?)(?i:(?:\s*,)?\s+(?:and\s+)?(?:(?:we\s+are\s+|we're\s+|it's\s+)?(?:based|located)\s+)?(?:at|in)\s+(?P<address>.+?))?", said.rstrip(" .!"))
    if match is None:
        return None
    name, address = _tidy(match["name"]), _tidy(match["address"] or "")
    address = address if re.search(r"\d", address) else ""              # a town alone is no address for an invoice
    return {"tool": "business_profile_set", "arguments": {"business_name": name, **({"address": address} if address else {})}, "ask": True, "question": f"Shall I put {name}{f', {address}' if address else ''} on your quotes and invoices?", "words": f"{name}{f', {address}' if address else ''}",
            "listed": f"{name}{f', {address}' if address else ''} on your quotes and invoices"}


def _details(said: str) -> dict[str, Any] | None:
    """"My business is called Northlight Design, the address is 12 Mill Lane, Leeds and the email is …": what stands on the invoices."""
    if firm := _our_firm(said):
        return firm
    of = r"(?:business|company|firm|studio|shop|agency)"
    name = re.search(rf"(?i:\b(?:my|our)\s+{of}(?:'s\s+name|\s+name)?\s+is\s+(?:called\s+|named\s+)?)(?P<name>[A-Z0-9][\w&'. -]{{1,60}}?)(?=\s*[,;!]|\s+and\s+(?:the|my|our|its)\b|\.(?:\s|$)|$)", said)
    if name and not re.search(rf"(?i)\b(?:my|our)\s+{of}(?:'s\s+name|\s+name)\s+is\b|\b{of}\s+is\s+(?:called|named)\b", said):
        name = None                                                      # "my business is Great"
    end = r"(?=\s*[,;]?\s+and\s+(?:the|my|our|its)\s|\s*[,;.]\s*(?:the|my|our|its|e-?mail)\s|[.!]?$)"
    address = re.search(rf"(?i)\b(?:(?:my|our)\s+{of}\s+address|{'(?:the|my|our|its)' if name else '(?:the|my|our)'}\s+(?:business\s+|invoice\s+)?address)\s+is\s+(?P<address>.+?){end}", said) if name or re.search(rf"(?i)\b{of}\s+address\b", said) else None
    email = _EMAIL.search(said) if name or address or re.search(rf"(?i)\b(?:my|our)\s+{of}\s+e-?mail(?:\s+address)?\s+is\b", said) else None
    unit = re.search(rf"(?i)\b(?:i|we)\s+(?:bill|invoice|charge)(?:\s+(?:my|our|all)?\s*(?:clients|customers))?\s+in\s+(?P<unit>{_UNIT})\b", said)
    if len(said.split()) > 45 or not (name or address or email or unit):
        return None
    arguments = {**({"business_name": _tidy(name["name"])} if name else {}), **({"address": _tidy(address["address"])} if address else {}), **({"email": email[0].rstrip(".")} if email else {}),
                 **({"default_currency": _MONEY_WORDS[unit["unit"].casefold()]} if unit else {})}
    return {"tool": "business_profile_set", "arguments": arguments, "ask": False, "words": "your business details"}


_MY_RATE = re.compile(rf"(?i)\b(?:(?:my|our)\s+(?:usual\s+|normal\s+|standard\s+|regular\s+)?(?P<hourly>hourly\s+)?rate(?:\s+is|\s*:)(?:\s+now)?\s+|(?P<charge>i|we)\s+(?:usually\s+|normally\s+|always\s+)?(?:charge|bill|take)\s+(?:my\s+clients\s+)?){_SUM}(?P<per>\s*(?:an?|per|/|the)\s*(?:hour|hr|h)\b)?")


def _my_rate(said: str, clients: Sequence[str]) -> dict[str, Any] | None:
    """"I do gardening for private people, my rate is 30 pounds an hour": what a client without a rate of their own pays. Asked about first."""
    match = _MY_RATE.search(said)
    if match is None or not (match["hourly"] and not match["charge"] or match["per"]) or float(match["amount"].replace(",", "")) <= 0 or _knows(said, clients) or len(said.split()) > 40 \
            or re.match(r"(?i)\s*(?:for|to)\s+[A-Z]", said[match.end():]):
        return None
    amount, currency = _amount(match)
    amount = f"{float(amount):.2f}".removesuffix(".00")
    return {"tool": "business_profile_set", "arguments": {"hourly_rate": amount, **({"default_currency": currency} if currency else {})}, "ask": True, "words": "your usual rate", "listed": f"{shown(float(amount), _SIGN.get(currency, currency))} an hour as your usual rate",
            "question": f"Shall I keep {shown(float(amount), _SIGN.get(currency, currency))} an hour as your usual rate? New clients get it unless you tell me another."}


def at_my_rate(text: str, ledger: Any) -> str:
    """"How many hours would I need for 2000 a month at my rate?", with the usual rate of the books in it."""
    if ledger is None or _AT_MINE.search(str(text or "")) is None or not ledger.path.is_file() or not (rate := (kept := ledger.profile())["hourly_rate"]):
        return text
    unit = next((word for word, code in _MONEY_WORDS.items() if code == kept["default_currency"] and len(word) > 3), kept["default_currency"])
    return _AT_MINE.sub(f"at {rate} {unit} an hour", text)


_AT_MINE = re.compile(r"(?i)\b(?:at|with|on|for)\s+(?:my|our)\s+(?:usual\s+|normal\s+|current\s+|hourly\s+|standard\s+|own\s+)*rate\b(?!\s+(?:is|of|to|was)\b)")


# ------------------------------------------------------------------------------------------------ right after an entry
#: tool -> (what ``books_undo`` calls it, where its number stands in the result)
_ENTRY = {"expense_record": ("expense", "id"), "time_log": ("hours", "entry_id"), "invoice_record_payment": ("payment", "payment_id"), "wallet_record_income": ("income", "id")}
_DAY_OF = {"expense": "spent_on", "hours": "work_date", "payment": "paid_on", "income": "received_on"}
#: Tools whose result is told by ``noted_lines``.
NOTED = frozenset({*_ENTRY, "client_add", "business_profile_set", "books_undo"})
_UNDO = re.compile(r"(?i)\W*(?:(?:no|oops|sorry|wait|actually|please|hayat)[,.!]?\s+)*(?:take\s+(?:that|it|this)(?=\s+(?:back|out)\b)|(?:undo|remove|delete|take\s+(?:back|out)|cancel|scrap|forget)\s+(?:that\s+(?:entry|expense|payment|one)|that|it|this|the\s+last\s+(?:one|entry|expense|payment)))(?:\s+(?:again|back|out|please|from\s+(?:the|my)\s+books))*\W*")
_IT_WAS = re.compile(r"(?i)\W*(?:(?:no|oops|sorry|wait|actually|hang\s+on)[,.!]*\s+)*(?:(?:it|that)\s+(?:was|is|should\s+(?:be|have\s+been))|(?:it|that)'s|i\s+meant|make\s+(?:it|that)|change\s+(?:it|that)\s+to|correct\s+(?:it|that)\s+to|not\s+[\d.,]+[,]?\s+but)\s+(?:actually\s+|only\s+|really\s+)?(?P<rest>.+?)\W*")
_NO = re.compile(r"(?i)\W*(?:no|nope|nah|not\s+now|don't|do\s+not|leave\s+it|never\s+mind|rather\s+not)(?:[\s,.!]+(?:thanks?(?:\s+you)?|please|don't|do\s+not|note\s+(?:it|that)|leave\s+it|it's\s+(?:private|personal|fine|ok(?:ay)?)))*\W*")


_DO_NOTE = re.compile(rf"(?i)\W*(?:(?:yes|yep|yeah|sure|ok(?:ay)?|please|right)[\s,.!]+)*{_NOTE}\s+(?:it|that|this|them|these|those|both|all(?:\s+of\s+(?:it|them))?)(?:\s+(?:down|in|please|too|(?:in|to|into)\s+(?:my\s+|the\s+)?books))*\W*")


def do_note(text: str) -> bool:
    """"Note both", "yes, put that in my books": a yes to the offer, in its own words."""
    return _DO_NOTE.fullmatch(str(text or "").replace("’", "'")) is not None


def client_of(steps: Sequence[tuple[str, dict[str, Any]]]) -> str:
    return next((name for tool, arguments in steps if (name := str(arguments.get("client") or (arguments.get("name") if tool == "client_add" else "") or ""))), "")


def declined(text: str) -> bool:
    return _NO.fullmatch(str(text or "").replace("’", "'")) is not None


def entry_of(event: dict[str, Any]) -> dict[str, Any] | None:
    """What a later "undo that" or "it was 48.50" is about."""
    value, known = (event.get("result") or {}).get("output"), _ENTRY.get(str(event.get("tool")))
    if event.get("tool") in ("invoice_create", "quote_create") and isinstance(value, dict) and value.get("number"):
        return {"tool": event["tool"], "arguments": {}, "entry": str(value.get("kind") or "invoice"), "entry_id": str(value["number"])}
    if known is None or not isinstance(value, dict) or not value.get(known[1]):
        return None
    return {"tool": event["tool"], "arguments": dict(event.get("arguments") or {}), "entry": known[0], "entry_id": int(value[known[1]])}


_UNDO_ALL = re.compile(r"(?i)\W*(?:(?:no|oops|sorry|wait|actually|please|hayat)[,.!]?\s+)*(?:(?:undo|remove|delete|cancel|scrap|forget|take\s+(?:back|out))\s+(?:them|both|all|those|these)(?:\s+(?:both|all|two|three|of\s+(?:them|those|these)|entries|expenses|again|please|back|out))*|take\s+(?:them|both|all|those|these)(?:\s+(?:both|all|of\s+them))?\s+(?:back|out)(?:\s+again)?)\W*")


_THE_WAS = re.compile(rf"(?i)\W*(?:(?:oh|and|but|no|oops|sorry|wait|actually|btw|by\s+the\s+way|hang\s+on)[,.!]*\s+)*(?:(?:the|my|those|that)\s+)?(?P<thing>[^\W\d][\w' -]{{1,40}}?)\s+(?:was|were|cost)\s+(?:actually\s+|really\s+|only\s+|in\s+fact\s+)?{_SUM}(?:\s*,?\s*not\s+.+?)?\W*")


def _same_thing(said: str, noted_as: str) -> bool:
    words, there = ({re.sub(r"s$", "", word) for word in re.findall(r"[^\W\d_]{3,}", text.casefold())} - {"the", "new", "some"} for text in (said, noted_as))
    return bool(words) and (words <= there or bool(there) and there <= words)


def after(text: str, session: Any, today: date | None = None) -> dict[str, Any] | None:
    """"Undo that", "it was 48.50", "it was on Monday" in the message right after an entry."""
    last = dict(getattr(session, "last_entry", None) or {})
    said, right_after = " ".join(str(text or "").replace("’", "'").split()), last.get("asked") == " ".join(str(getattr(session, "last_user_input", "") or "").split())
    if not last or not right_after and not talk(session):
        return None
    if _UNDO_ALL.fullmatch(said) or _UNDO.fullmatch(said):               # "undo that" may come a question or two later, while the talk is about the books
        them = [*(last.get("earlier") or ()), last] if _UNDO_ALL.fullmatch(said) else [last]
        steps = [("invoice_void", {"number": one["entry_id"], "reason": "made by mistake"}) if one["entry"] == "invoice" else ("books_undo", {"entry": one["entry"], "entry_id": one["entry_id"]}) for one in them if one["entry"] != "quote"]
        return {"steps": steps} if steps else {"say": f"Quote {last['entry_id']} is only an offer: no figure in your books counts it. Just don't send it."}
    if (match := _THE_WAS.fullmatch(said)) and (one := next((one for one in (last, *(last.get("earlier") or ())) if one["entry"] == "expense" and _same_thing(match["thing"], str(one["arguments"].get("description") or ""))), None)):
        amount, currency = _amount(match)                                # "oh, and the treats were actually 7.50", a question or two after they were noted
        if float(amount) > 0 and amount != str(one["arguments"].get("amount")):
            return {"steps": [("books_undo", {"entry": "expense", "entry_id": one["entry_id"]}), (one["tool"], {**one["arguments"], "amount": amount, **({"currency": currency} if currency else {})})]}
    if not right_after or last["entry"] in ("invoice", "quote"):
        return None
    undo = ("books_undo", {"entry": last["entry"], "entry_id": last["entry_id"]})
    if (match := _IT_WAS.fullmatch(said)) is None and (match := re.fullmatch(r"(?i)\W*(?:no|sorry|oops|actually)[,.!]*\s+(?P<rest>.+?)\W*", said)) is None:
        return None
    rest, today, arguments = re.sub(r"(?i),?\s+not\s+.+$", "", match["rest"]).strip(), today or date.today(), dict(last["arguments"])
    day, amount, hours = past_day(rest, today), re.fullmatch(_SUM, rest, re.I), _hours_said(rest)
    if day and _tidy(rest.replace(day[1], "", 1)) == "":
        arguments[_DAY_OF[last["entry"]]] = day[0].isoformat()
    elif last["entry"] == "hours" and (hours and _tidy(rest.replace(hours[1], "", 1)) == "" or amount and not (amount["sign"] or amount["unit"])):
        arguments["hours"] = f"{round(hours[0], 4):g}" if hours else amount["amount"]       # type: ignore[index]
    elif last["entry"] != "hours" and amount:
        said_amount, currency = _amount(amount)
        arguments.update({"amount": said_amount, **({"currency": currency} if currency and last["entry"] != "payment" else {})})
    elif last["entry"] == "expense" and (name := _tidy(re.sub(r"(?i)^(?:for\s+|the\s+)?(?:category\s+)?", "", rest)).casefold()) in {kind for kind, _pattern in _CATEGORIES}:
        arguments["category"] = name
    else:
        return None
    return {"steps": [undo, (last["tool"], arguments)]}


#: Without one of these no sentence is about the books: most messages end here, before the ledger is opened for the clients' names.
_HINT = re.compile(rf"(?i)\b(?:{_FIRM}\s*,?\s+(?:called|named)|spen[dt]\w*|pa(?:y|ys|id)|payments?|invoic\w+|bills?|billed|billable|unbilled|expenses?|costs?|purchase\w*|bought|clients?|customers?|ow(?:e|es|ed|ing)|hours?|hrs?|minutes?|mins?|\d+h\d*|work(?:ed)?|earn\w*|income|revenue|turnover|"
                   r"profits?|loss|quotes?|quotation|estimates?|offer|remind\w*|chase|accepted|approved|leads?|outstanding|got|received|ma[dk]e|settled|money|charge|(?:my|our)\s+(?:business|company|firm|studio|shop|agency))\b")


# ------------------------------------------------------------------------------------------------ the talk so far
_THEY = re.compile(r"(?i)\b(?:(?P<whose>their|his|her(?=\s+(?:last\s+|open\s+|hourly\s+)?(?:invoices?|quotes?|bills?|rate|hours|payments?)\b))|they|them|he|him|she|her)\b")


def talk(session: Any) -> dict[str, Any]:
    """{"client", "open"} while the message before was about the books too: whom the talk is about, and what was told but isn't noted yet."""
    kept = dict(getattr(session, "books_talk", None) or {})
    return kept if kept and kept.get("asked") == " ".join(str(getattr(session, "last_user_input", "") or "").split()) else {}


def lately(session: Any) -> dict[str, Any]:
    """The talk about the books of the last quarter of an hour, also when a message about something else came between: for what is asked about first."""
    kept = dict(getattr(session, "books_talk", None) or {})
    return kept if kept and (talk(session) or time.time() - float(kept.get("at") or 0) < 900) else {}


_THANKS = re.compile(r"(?i)\W*(?:(?:thanks?(?:\s+(?:you|a\s+lot|so\s+much|very\s+much))?|thank\s+you(?:\s+(?:so|very)\s+much)?|ok(?:ay)?|great|perfect|good|nice|cool|super|wow|excellent|brilliant|lovely|got\s+it|i\s+see|alright|all\s+right|fine|right|hayat|that's\s+(?:great|good|right|perfect|nice))[\s,.!]*)+")


def thanked(text: str, session: Any) -> None:
    """"Thanks!" between two sentences about the books doesn't end the talk: "they" are the same people after it."""
    if talk(session) and _THANKS.fullmatch(str(text or "").replace("’", "'")):
        session.books_talk = {**session.books_talk, "asked": " ".join(str(text or "").split())}


def _with_the_name(said: str, client: str, clients: Sequence[str]) -> str:
    """"They paid 200 pounds" after an answer about Harbour Cafe: the sentence with the name in it. It was only chatted about (2026-12-23)."""
    if not client or _knows(said, clients) or _THEY.search(said) is None:
        return said
    return _THEY.sub(lambda match: f"{client}'s" if match["whose"] else client, said, count=1)


def _about(steps: Sequence[tuple[str, dict[str, Any]]], text: str, clients: Sequence[str], ledger: Any, before: str) -> str:
    """The client these steps concern, for "they" and "them" in the next message."""
    for tool, arguments in reversed(steps):
        if name := str(arguments.get("client") or (arguments.get("name") if tool == "client_add" else "") or ""):
            return _knows(name, clients) or name
        if arguments.get("number") and ledger is not None:
            return next((str(row["client"]) for row in ledger.invoices()["documents"] if row["number"] == arguments["number"]), before)
    return _knows(text, clients) or before


#: Which entries a question is about: what isn't noted yet matters for "how much have I spent?", not for "who owes me money?".
_CONCERNS = {"spent": {"expense_record"}, "earned": {"expense_record", "wallet_record_income", "invoice_record_payment"}, "worked": {"time_log"}, "owed": {"invoice_record_payment", "wallet_record_income"}}


def _concern(asked: str, entry: dict[str, Any], today: date | None) -> bool:
    found, tool = usual(_plain(asked), today or date.today()), entry["step"][0]
    if found and found[0] == "months":
        named = " ".join(found[1].values())
        return tool == "time_log" if named.strip().endswith("hours") and " " not in named.strip() else tool != "time_log" or "hours" in named
    if found:
        return tool in _CONCERNS.get(found[0], ())
    return re.search({"expense_record": r"(?i)spen[dt]|expens|cost|profit|paid", "time_log": r"(?i)hour|work|time"}.get(tool, r"(?i)earn|income|profit|money|received"), asked) is not None


def _hears_the_currency(text: str, ledger: Any) -> None:
    """"I walk dogs for a living, 12 euros a walk": what they are paid later on is no dollars, although the books are still empty (2026-12-24)."""
    said = str(text or "")
    if ledger is None or len(said) > 400 or "?" in said or _OWN.search(said) is None:
        return
    words = [found.strip().casefold().rstrip(".") for found in re.findall(rf"(?i)[$€£₹](?=\s?\d)|(?<=\d)\s?[$€£₹]|(?<=\d)\s?(?:{_UNIT})\b", said)]
    codes = {_MONEY_WORDS[word] for word in words if word in _MONEY_WORDS}
    if len(codes) == 1:
        ledger.said_currency = codes.pop()


def routed(text: str, session: Any = None, ledger: Any = None, today: date | None = None) -> dict[str, Any] | None:
    """What a sentence about the owner's books asks for: {"steps"} to run, {"say", "offer"} to ask first, or None. "talk" is what the next message may go on from."""
    _hears_the_currency(text, ledger)
    kept, waiting = talk(session), dict(getattr(session, "pending_offer", None) or {})
    if (changed := after(text, session, today)) is not None:
        return {**changed, "talk": {"client": kept.get("client") or "", "open": kept.get("open") or [], "question": kept.get("question") or ""}}
    if _HINT.search(str(text or "")) is None and not kept and waiting.get("kind") != "document":
        return None
    clients = tuple(ledger.client_names()) if ledger is not None else ()
    said, before = _with_the_name(str(text or ""), str(kept.get("client") or ""), clients), str(kept.get("client") or "")
    open_entries = [dict(one) for one in (waiting.get("entries") if waiting.get("kind") == "books" else None) or kept.get("open") or ()]
    found = _asked_for(said, ledger, today, clients, waiting, open_entries, kept)
    if found is None:
        return None
    steps = found.get("steps") or (found.get("offer") or {}).get("steps") or []
    still = (found.get("offer") or {}).get("entries") or open_entries
    asked = next((str(arguments["question"]) for tool, arguments in steps if tool == "books_question"), str(kept.get("question") or ""))
    return {**found, "talk": {"client": _about(steps, said, clients, ledger, before), "open": still, "question": asked}}


def steps_of(entries: Sequence[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """The steps of several entries, each after what has to come first: hours for a new client after the client."""
    steps: list[tuple[str, dict[str, Any]]] = []
    for one in entries:
        steps += [step for step in one.get("first") or () if step not in steps]
        steps.append(one["step"])
    return steps


def waiting_clients(entries: Sequence[dict[str, Any]]) -> tuple[str, ...]:
    """The clients that a yes would add."""
    return tuple(str(arguments["name"]) for one in entries for tool, arguments in (*(one.get("first") or ()), one["step"]) if tool == "client_add")


def offered(entries: Sequence[dict[str, Any]], said: str = "", question: str = "") -> dict[str, Any]:
    """One yes for all that was told: nobody answers every question at once, and what they told four sentences ago is still theirs (2026-12-24).

    ``question``: how to ask when it is the only entry."""
    entries = list(entries)[-12:]
    offer = {"kind": "books", "steps": steps_of(entries), "entries": entries}
    if len(entries) == 1:
        under = f", under “{entries[0]['under']}”" if entries[0].get("under") else ""
        return {"say": question or f"{said} Shall I note that in your books{under}?".strip(), "offer": offer}
    if len(entries) == 2:
        return {"say": f"{said} Shall I note both in your books: {listed(entries)}?".strip(), "offer": offer}
    return {"say": f"{said} Shall I note all {len(entries)} in your books?\n\n{listed(entries)}".strip(), "offer": offer}


def listed(entries: Sequence[dict[str, Any]]) -> str:
    """"A and B", or a line for each of three and more: they have commas of their own."""
    lines = [one["words"] + (f" (“{one['under']}”)" if one.get("under") else "") for one in entries]
    return _joined(lines) if len(lines) < 3 else "\n".join(f"- {line[:1].upper()}{line[1:]}" for line in lines)


def as_told(entry: dict[str, Any], stored: Sequence[str], open_entries: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """An entry as it stands in that list, or None for a payment by somebody the books don't know."""
    arguments = dict(entry["arguments"])
    one, client = {"words": entry.get("listed") or entry["words"], "under": entry.get("under") or "", "step": (entry["tool"], arguments)}, str(arguments.get("client") or "")
    if not client or _named_client(client, stored):
        return one
    if waiting := next((name for name in waiting_clients(open_entries) if _named_client(client, (name,))), ""):
        arguments["client"] = waiting
        return one
    return {**one, "words": f"{one['words']} ({client} is new)", "first": [("client_add", {"name": client})]} if entry["tool"] == "time_log" else None


def in_their_currency(entry: dict[str, Any], ledger: Any, open_entries: Sequence[dict[str, Any]] = ()) -> dict[str, Any]:
    """"The fuel was 11.20": the question names the currency that would be noted."""
    if ledger is None or entry["tool"] not in ("expense_record", "wallet_record_income") or entry["arguments"].get("currency"):
        return entry
    unit = next((str(code) for one in reversed(open_entries) if (code := one["step"][1].get("default_currency") or one["step"][1].get("currency"))), "") or ledger._default_currency()
    amount = shown(float(entry["arguments"]["amount"]))
    return {**entry, "arguments": {**entry["arguments"], "currency": unit}, "words": re.sub(rf"(?<![\w.]){re.escape(amount)}(?![\w.]\d|\w)", shown(float(entry["arguments"]["amount"]), _SIGN.get(unit, unit)), entry["words"], count=1)}


def _asked_for(text: str, ledger: Any, today: date | None, stored: Sequence[str], waiting: dict[str, Any], open_entries: list[dict[str, Any]], kept: dict[str, Any]) -> dict[str, Any] | None:
    from app import own_documents
    going_on, clients = bool(kept), (*stored, *(name for name in waiting_clients(open_entries) if name not in stored))
    if (made := own_documents.asked(text, clients, ledger, waiting)) is not None:      # an invoice, a quote, a payment reminder
        return _with_what_was_told(made, open_entries) or made
    entry = noted(text, today, clients, going_on)
    if entry is None:
        asked = question(text, clients, going_on)
        whole = _goes_on(text, kept, today or date.today(), clients) if asked is None and going_on else ""      # "and how much on software?" after the entries were noted
        if whole:
            asked, text = {"question": whole}, whole
        if asked and (missing := [one for one in open_entries if _concern(text, one, today)]):      # "I spent 38.50 on ink", then "how much did I spend this month?"
            it = "it" if len(missing) == 1 else "both" if len(missing) == 2 else "them"
            return {"steps": [("books_question", asked)], "offer": {"kind": "books", "steps": steps_of(open_entries), "entries": open_entries,
                                                                   "asks": f"You told me of {_joined([one['words'] for one in missing])}, which I haven't noted. Shall I note {it}?"}}
        return {"steps": [("books_question", asked)], **({"whole": True} if whole else {})} if asked else None
    if entry["tool"] == "business_profile_set" and entry["ask"] and ledger is not None:
        there, told = ledger.profile(), entry["arguments"]
        if "business_name" in told and there["business_name"].casefold() == told["business_name"].casefold():
            return None                                                  # it stands there already
        if "hourly_rate" in told and there["hourly_rate"] == told["hourly_rate"] and told.get("default_currency", there["default_currency"]) == there["default_currency"]:
            return {"say": f"{shown(float(there['hourly_rate']), _SIGN.get(there['default_currency'], there['default_currency']))} an hour is your usual rate already. New clients get it unless you tell me another."}
        if (unit := told.get("default_currency")) and "hourly_rate" in told and unit != ledger._default_currency():
            entry["question"] = entry["question"].replace(" as your usual rate?", f" as your usual rate, and {_CALLED.get(unit, unit)} as your currency?")
    entry = in_their_currency(entry, ledger, open_entries)
    step, client = (entry["tool"], entry["arguments"]), str(entry["arguments"].get("client") or "")
    if client and ledger is not None and not _named_client(client, stored):
        if entry["tool"] == "time_log":
            if entry["ask"] and not (clients or going_on or len(client.split()) > 1):
                return None                                              # "I worked 2 hours for Ana" may be anything
            return offered([*open_entries, as_told(entry, stored, open_entries)], _sentence(entry["words"]), f"“{client}” isn't among your clients yet. Shall I add it and note {entry['words']}?")
        if _named_client(client, clients):                               # told of, and not added yet
            client = next(name for name in clients if _named_client(client, (name,)))
            return _beyond_the_invoice(entry, client, ledger, open_entries)
        known = f"Your {'client is' if len(clients) == 1 else 'clients are'} {_joined(clients[:12])}." if clients else f"Say “add a client: {client}” and then “create an invoice for {client} for 3 hours at 40 pounds”, and I keep track of it."
        return {"say": f"“{client}” isn't among your clients, so I can't tell which invoice was paid. {known}"}
    if entry["tool"] == "invoice_record_payment" and client and entry["arguments"].get("amount") and ledger is not None and (other := _beyond_the_invoice(entry, _knows(client, clients) or client, ledger, open_entries)):
        return other
    if entry["tool"] == "time_log":                                      # hours for a client of the books are never private: noted, and easy to take back
        return {"steps": [step]}
    if entry["ask"]:                                                      # a purchase; a new client, the name of the business, the usual rate
        return offered([*open_entries, as_told(entry, stored, open_entries)], "" if entry.get("question") else _sentence(entry["words"]), entry.get("question") or "")
    return {"steps": [step]}


def _sentence(words: str) -> str:
    return f"{words[:1].upper()}{words[1:]}."


def _with_what_was_told(made: dict[str, Any], open_entries: list[dict[str, Any]]) -> dict[str, Any] | None:
    """"Invoice them for that" after "I did 4 hours on their tiles": hours that were told and not noted yet belong on the bill."""
    bill = made.get("bill") or next((arguments for tool, arguments in made.get("steps") or () if tool == "invoice_create" and arguments.get("include_unbilled_time")), None)
    theirs = [one for one in open_entries if one["step"][0] in ("time_log", "invoice_record_payment") and bill and str(one["step"][1].get("client") or "").casefold() == str(bill["client"]).casefold()]
    if not theirs:
        return None
    # The payment comes after the invoice it is for; whatever else was told goes with them.
    paid = [one for one in theirs if one["step"][0] == "invoice_record_payment"]
    others = [one for one in open_entries if one not in paid]
    if len(open_entries) == len(paid) == 1:                               # the hours are noted; only the money isn't
        money = str(paid[0]["words"]).split(f" from {bill['client']}")[0]
        return {"say": f"Shall I write the invoice to {bill['client']} for the logged hours and note the {money} on it?", "offer": {"kind": "books", "steps": [("invoice_create", bill), paid[0]["step"]], "entries": open_entries}}
    it = "it" if len(open_entries) == 1 else "both" if len(open_entries) == 2 else "them"
    return {"say": f"You told me of {_joined([one['words'] for one in open_entries])}, which I haven't noted. Shall I note {it} and write the invoice?",
            "offer": {"kind": "books", "steps": [*steps_of(others), ("invoice_create", bill), *(one["step"] for one in paid)], "entries": open_entries}}


def _hours_waiting(client: str, ledger: Any, open_entries: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """{"hours", "cents", "currency"} of a client's work that no invoice has yet: noted, or told and still to be noted."""
    row = next((one for one in ledger.unbilled_time()["unbilled"] if one["client"].casefold() == client.casefold()), None) or {}
    known, profile = next((one for one in ledger.clients()["clients"] if one["name"].casefold() == client.casefold()), None) or {}, ledger.profile()
    new = {key: value for one in open_entries for tool, arguments in (*(one.get("first") or ()), one["step"]) if tool == "business_profile_set" or tool == "client_add" and str(arguments["name"]).casefold() == client.casefold() for key, value in arguments.items()}
    rate = known.get("rate_cents") or round(float(new.get("hourly_rate") or profile["hourly_rate"] or 0) * 100)
    told = [float(one["step"][1].get("hours") or 0) for one in open_entries if one["step"][0] == "time_log" and str(one["step"][1].get("client") or "").casefold() == client.casefold()]
    return {"hours": round((row.get("hours") or 0) + sum(told), 2), "cents": int(row.get("value_cents") or 0) + round(sum(told) * rate), "told": len(told),
            "currency": row.get("currency") or known.get("currency") or new.get("currency") or new.get("default_currency") or ledger._default_currency()}


def _beyond_the_invoice(entry: dict[str, Any], client: str, ledger: Any, open_entries: Sequence[dict[str, Any]] = ()) -> dict[str, Any] | None:
    """"They paid 200 pounds" when no invoice is open, or only 122.50 of it: where the money belongs, as a question."""
    waiting = [row for row in ledger.invoices("unpaid")["documents"] if row["client"].casefold() == client.casefold()]
    hours = _hours_waiting(client, ledger, open_entries)
    currency = entry.get("currency") or (waiting[0]["currency"] if waiting else hours["currency"])
    paid, money = round(float(entry["arguments"]["amount"]) * 100), lambda cents: shown(cents / 100, _SIGN.get(currency, currency))
    income = {"source": client, "received_on": entry["arguments"]["paid_on"], "currency": currency}
    day = "" if entry["day"] == "today" else f" {entry['day']}"
    if not waiting and hours["currency"] == currency and paid <= hours["cents"]:       # "she gave me 40 in cash already", for hours that no invoice has yet
        one = {"words": f"{money(paid)} from {client}{f',{day}' if day else ''} on a new invoice for the hours", "under": "", "first": [("invoice_create", {"client": client, "include_unbilled_time": True})],
               "step": ("invoice_record_payment", {"client": client, "amount": entry["arguments"]["amount"], "paid_on": entry["arguments"]["paid_on"]})}
        return offered([*open_entries, one], f"{client} has no invoice yet, and {_hour_words(hours['hours'])} of yours, worth {money(hours['cents'])}, {'is' if hours['hours'] == 1 else 'are'} waiting to be billed.",
                       f"{client} has no invoice yet, and {_hour_words(hours['hours'])} of yours, worth {money(hours['cents'])}, {'is' if hours['hours'] == 1 else 'are'} waiting to be billed. Shall I write that invoice and note the {money(paid)} on it?")
    if not waiting:
        one = {"words": f"{money(paid)} from {client}{day}, as other income", "under": "", "step": ("wallet_record_income", {**income, "amount": entry["arguments"]["amount"], "description": "payment without an invoice"})}
        return offered([*open_entries, one], f"{client} has no open invoice in your books.", f"{client} has no open invoice in your books. Shall I note {money(paid)} from {client}, {entry['day']}, as other income?")
    if len(waiting) > 1 or waiting[0]["currency"] != currency or paid <= waiting[0]["balance_cents"]:
        return None
    due, more = waiting[0], paid - waiting[0]["balance_cents"]
    first = f"{client} owes you {money(due['balance_cents'])} on invoice {due['number']}, so {money(paid)} is {money(more)} more."
    one = {"words": f"invoice {due['number']} as paid and {money(more)} from {client} as other income", "under": "", "first": [("invoice_record_payment", {"number": due["number"], "paid_on": entry["arguments"]["paid_on"]})],
           "step": ("wallet_record_income", {**income, "amount": f"{more / 100:.2f}", "description": f"paid on top of invoice {due['number']}"})}
    return offered([*open_entries, one], first, f"{first} Shall I note the invoice as paid and the {money(more)} as other income?")


def _named_client(said: str, clients: Sequence[str]) -> bool:
    low = said.casefold()
    return any(name.casefold() == low for name in clients) or sum(low in name.casefold() for name in clients) == 1


# ------------------------------------------------------------------------------------------------ what was noted, in a sentence
def _money(said: Any) -> str:
    """"38.50 GBP", as the ledger writes it, as people do: "£38.50"."""
    amount, _space, currency = str(said).rpartition(" ")
    sign = _SIGN.get(currency)
    return shown(float(amount.replace(",", "")), sign) if sign else f"{amount.removesuffix('.00')} {currency}"


def noted_lines(tool: str, arguments: dict[str, Any], value: dict[str, Any]) -> str:
    """The reply after an entry: what stands in the books now."""
    day = lambda said: _day_words(date.fromisoformat(said), date.today())
    if tool == "expense_record":
        if value.get("duplicate"):
            return "That expense is in your books already; I haven't noted it twice."
        return f"Noted in your books: {_money(value['amount'])} for {arguments.get('description')}, {day(value['date'])}, category {value['category']}. Say “undo that” if it doesn't belong there."
    if tool == "time_log":
        worth = f", worth {_money(value['value'])}" if not str(value["value"]).startswith("0.00") else ""
        return f"Noted: {_hour_words(float(value['hours']))} for {value['client']}, {arguments.get('description')}, {day(value['date'])}{worth}." + (" Say “undo that” if it doesn't belong there." if worth else f" Give me an hourly rate, for example “add client {value['client']} at 40 an hour”, and I can work out what they are worth.")
    if tool == "wallet_record_income":
        if value.get("duplicate"):
            return "That income is in your books already; I haven't noted it twice."
        return f"Noted in your books: {_money(value['amount'])} received from {arguments.get('source')}, {arguments.get('description')}, {day(value['date'])}. Say “undo that” if it doesn't belong there."
    if tool == "books_undo":
        amount = _money(value["amount"]) if value.get("amount") else _hour_words(float(value.get("hours") or 0))
        return f"Taken out of your books again: {amount} {value.get('what') or ''}".rstrip() + "."
    if tool == "invoice_record_payment":
        if value.get("duplicate"):
            return f"That payment on {value['number']} is in your books already; I haven't counted it twice."
        left = "It is paid in full." if value.get("status") == "paid" else f"{_money(value['balance'])} is still open."
        return f"Noted: {_money(value['paid'])} received{f' from {sender}' if (sender := value.get('client')) else ''} on invoice {value['number']}. {left} I go by what you tell me; I can't see your bank account."
    if tool == "client_add":
        client = value.get("client") or {}
        rate = f"{_money(client['hourly_rate'])} an hour" if client.get("rate_cents") else ""
        details = ", ".join(part for part in (client.get("email") or "", rate, client.get("notes") or "") if part)
        return f"{'Updated' if value.get('updated') else 'Added'} the client {client.get('name')}{f': {details}' if details else ''}." + ("" if rate or arguments.keys() <= {"name", "currency"} else f" If you bill by the hour, give me the rate, for example “add client {client.get('name')} at 40 an hour”.")
    if tool == "business_profile_set":
        profile = value.get("profile") or {}
        names = {"business_name": "name", "address": "address", "email": "e-mail", "owner_name": "your name", "payment_instructions": "how to pay", "default_currency": "currency", "hourly_rate": "usual rate"}
        if (rate := profile.get("hourly_rate")) and "hourly_rate" in (value.get("saved") or ()):
            profile = {**profile, "hourly_rate": f"{shown(float(rate), _SIGN.get(profile['default_currency'], profile['default_currency']))} an hour"}
        return f"Saved for your quotes and invoices: {', '.join(f'{names.get(key, key)} {profile.get(key)}' for key in value.get('saved') or ())}."
    return ""


_HINT_UNDO = " Say “undo that” if it doesn't belong there."


def together(lines: Sequence[str]) -> str:
    """Several entries of one turn: a line for each, and once how to take them back."""
    if len(lines) < 2 or not any(_HINT_UNDO in line for line in lines):
        return "\n".join(lines)
    return "\n".join([*(line.replace(_HINT_UNDO, "") for line in lines), f"Say “undo that” to take back the last one, or “undo {'both' if len(lines) == 2 else 'all'}”."])


def without_example(text: str) -> str:
    """"No expense is noted in your books yet." without how to note one, where the entries that were told of follow."""
    return re.sub(r" (?:Tell me (?:about one|when a client pays), for example “[^”]*”, and I keep it|Say “[^”]*” when you have worked)\.", "", text)


def report_lines(value: dict[str, Any]) -> str:
    return str(value.get("text") or "")


def register_books_tools(registry: Any, ledger: Any, model: Callable[[], Any]) -> OwnBooks:
    text = {"type": "string", "maxLength": 1200}
    asks = OwnBooks(ledger, model)
    registry.register("books_question", "Answer a question about the owner's own business books with exact figures from every record: what was spent, earned, billed, worked or is still owed, by period, client or category, "
                      "best clients and months, averages, comparisons, also as a chart. Reads only; pass the question as the owner put it.",
                      {"type": "object", "properties": {"question": text, "chart": {"type": "boolean"}, "before": {"type": "object", "properties": {"question": text, "sql": {"type": "string", "maxLength": 2000}}}},
                       "required": ["question"], "additionalProperties": False}, "low", "filesystem_write_project", asks.ask)
    registry.register("books_undo", "Take back an entry just noted in the business books: an expense, logged hours, a payment or other income, by its kind and number. A copy stays in the ledger.",
                      {"type": "object", "properties": {"entry": {"enum": ["expense", "hours", "payment", "income"]}, "entry_id": {"type": "integer", "minimum": 1}}, "required": ["entry", "entry_id"], "additionalProperties": False},
                      "low", "filesystem_write_project", ledger.undo_entry)
    return asks
