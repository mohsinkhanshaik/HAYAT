"""What the owner says about the business in their own words, put into a sentence HAYAT's rules can read.

"Clay cost me 62.40 euros", "they transferred 100 yesterday", "give them a nudge about the money": there are a hundred ways to say what the rules of
app/own_books.py, app/own_documents.py and app/plan_in_words.py read in ten, and each of these was only chatted about (2026-12-24). The brain picks the
sentence, in about two seconds. Code then checks that every amount, name, currency and day in it was really said, the usual rules read it, and
whatever would change the books is asked about first.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

from app import own_books, plan_in_words
from app.intent.models import IntentKind, RequestIntent
from app.logging import log_swallowed
from app.models.base import Message
from app.own_books import _MONEY_WORDS, _THEY, _UNIT, _hours_said, _knows
from app.said_period import past_day, said_period

_log = logging.getLogger(__name__)
SYSTEM = Message("system", """You put what the owner of a small business says into the sentences that a bookkeeping program understands. It knows only these:

I spent <sum> on <thing>
I worked <number> hours for <client> on <work>
<client> paid me <sum>
<client> has paid the invoice
I received <sum> from <somebody who is no client> for <thing>
Add a client: <name>, contact <person>, <e-mail>, <sum> an hour
<client> pays <sum> an hour
Create an invoice for <client> for the logged hours
Create an invoice for <client> for <work> <sum> and <work> <number> hours at <sum> and <number> <things> at <sum> each
Make a quote for <client> for <work> <sum> and <number> <things> at <sum> each
<client> accepted the quote
Write a payment reminder to <client>
Undo that
How much does <client> owe me?
Who owes me money?
How much did I spend on <thing>?
How much did I earn from <client>?
How many hours did I work for <client>?
What's my profit?
What if I charge <sum>?
What if I get <number> leads a month?

Put in the numbers, names and currencies as they were said. A day or a period goes to the end of the sentence ("yesterday", "this month") when the message has one, and only then. Leave out what was not said. "They", "them" and "that" stand for what the talk is about, and the contact person of a client for that client; the hours told before are "the logged hours". Two things told at once are two sentences. If the message asks for advice or an opinion, tells about a feeling or a wish, or is about anything else, answer with no sentence.""")
SCHEMA = {"type": "object", "properties": {"sentences": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 260}}}, "required": ["sentences"], "additionalProperties": False}
#: What only looks something up, and what writes into the books.
LOOKS = frozenset({"books_question", "business_report", "invoice_reminder", plan_in_words.PLAY, plan_in_words.SHOW})
WRITES = frozenset({"expense_record", "time_log", "invoice_record_payment", "wallet_record_income", "client_add", "business_profile_set", "invoice_create", "quote_create", "books_undo", "invoice_void", plan_in_words.SAVE})
_KINDS = frozenset({IntentKind.CONVERSATION, IntentKind.QUESTION, IntentKind.RESEARCH, IntentKind.UNKNOWN, IntentKind.ACTION, IntentKind.AUTOMATION})

_A_NUMBER = re.compile(rf"(?i)\d|\b(?:{'|'.join(_word for _word in plan_in_words._WORDS if _word != 'one')}|half|dozen|couple)\b")
_MONEY = re.compile(rf"(?i)[$€£₹]\s?\d|\d\s?(?:[$€£₹]|(?:{_UNIT})\b)")
#: Words of the trade. In a talk about the books one of them is enough; elsewhere a client's name has to stand beside it.
_TRADE = re.compile(r"(?i)\b(?:clients?|customers?|invoic\w+|bill(?:ed|ing|s)?|quot(?:e|es|ed|ation)|offers?|estimate|orders?|ordered|jobs?|gigs?|sold|sales?|books|pa(?:y|ys|id|ying|yments?)|ow(?:e|es|ed|ing)|transfer\w*|wired?|sent|deposit\w*|"
                    r"cost(?:s|ed)?|set\s+(?:me|us)\s+back|spen[dt]\w*|bought|earn\w*|income|profits?|loss|money|cash|hours?|hrs?|minutes|rates?|charg\w+|remind\w*|nudge|chase|chasing|overdue|late|short|outstanding|reciev\w+|receiv\w+|expenses?|fees?|prices?)\b")
_ABOUT_THE_LAST = re.compile(r"(?i)\b(?:scratch|undo|cancel|scrap|remove|delete|forget|revert|same|again|another|also|too|as\s+well|that|those|these|both|it)\b")
_TAKES_BACK = re.compile(r"(?i)\b(?:scratch|undo|cancel|scrap|remove|delete|forget|revert|wrong|mistake|take\b.*\b(?:back|out|off)|never\s+mind|didn't)\b")
#: What nobody asked for is left out when it stands beside something that was told.
_UNASKED = (("(?i)undo", _TAKES_BACK), ("(?i)write a payment reminder", re.compile(r"(?i)remind|chas(?:e|ing)|nudg|push|prod|overdue|late|waiting|follow|money")),
            ("(?i)create an invoice", re.compile(r"(?i)invoic|bill|charg")), ("(?i)make a quote", re.compile(r"(?i)quot|offer|estimat|propos|price")))
_CONTACT = re.compile(r"(?i:\bcontact(?:\s+(?:is|person))?\s*:?\s+)([A-Z][\w'-]+)((?:\s+[A-Z][\w'-]+)*)")
#: "90 minutes less than planned" is no entry of 90 minutes.
_COMPARED = re.compile(r"(?i)\b(?:less|more|fewer|longer|shorter|cheaper|higher|lower|earlier|later)\s+than\b")
_REQUEST = re.compile(r"(?i)^\W*(?:(?:hayat|hey|so|and|ok(?:ay)?|please|then)[\s,]+)*(?:can|could|would|will)\s+(?:you|u)\b|\bplease\b")
_ORDER = re.compile(r"(?i)^(?:create|make|add|write|save|change|set|charge)\b")
_STARTS = frozenset({"I", "How", "Who", "What", "What's", "Which", "Create", "Make", "Add", "Write", "Undo", "Save", "Change", "Set", "Charge", "The", "My", "Our"})
_UNITS = {"USD": "dollars", "EUR": "euros", "GBP": "pounds", "INR": "rupees"}
_FORM = re.compile(r"[<>{}\[\]]")
_CLOCK = re.compile(r"(?i)\b(?:from\s+)?(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\s*(?:to|until|till|-|–)\s*(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?\b")
_EACH = re.compile(rf"(?i)\b(?:each|apiece|a\s+piece|per|a\s+(?:bag|box|pack|bottle|sheet|metre|meter|kilo|litre|liter))\b|\b(?:\d+|{'|'.join(word for word in plan_in_words._WORDS if len(word) > 2)})\s+[^\W\d][\w -]{{1,30}}?\s+(?:at|for|@)\s+[$€£₹]?\d")


def open_to(intent: RequestIntent) -> bool:
    """Whether nothing better than the brain has taken the message."""
    entities = intent.entities or {}
    return intent.intent in _KINDS and not (intent.control or intent.needs_clarification or intent.response or entities.get("plain_steps") or entities.get("modality") or intent.classification_source in {"local_calculation", "plain_request"})


def _goes_on(session: Any, text: str) -> bool:
    before = " ".join(str(getattr(session, "last_user_input", "") or "").split())
    summed = dict(getattr(session, "last_rate_sum", None) or {})
    return bool(own_books.lately(session) or before and summed.get("asked") == before or plan_in_words.fresh(session, text))


def wanted(text: str, session: Any, clients: Callable[[], Sequence[str]]) -> bool:
    """Whether a message is worth two seconds of the brain: about the books by the look of it, and in words no rule has read."""
    said = " ".join(str(text or "").replace("’", "'").split())
    if not 2 <= len(said.split()) <= 60 or "\n\n" in str(text).strip() or re.search(r"(?i)https?://|www\.|```", said) or own_books._THANKS.fullmatch(said) or _COMPARED.search(said) and "?" not in said:
        return False
    from app.languages import detect
    if (language := detect(said)) is not None and language.reliable and language.code != "en":
        return False
    number, trade = _A_NUMBER.search(said) is not None, _TRADE.search(said) is not None
    if _goes_on(session, said):
        return number or trade or _THEY.search(said) is not None or _ABOUT_THE_LAST.search(said) is not None
    if not trade:
        return False
    if re.search(r"(?i)\bnew\s+(?:client|customer)\b", said) and "?" not in said and own_books._OWN.search(f"{said} i" if re.match(r"(?i)\W*(?:got|found|won|landed|signed|picked|took|gained|started)\b", said) else said):
        return True
    # Without a talk before it: a told purchase or payment with its sum, or a client of the books by name. A question about money in general stays one.
    if _MONEY.search(said) and own_books._OWN.search(said) and "?" not in said and re.search(r"(?i)\b(?:spent|bought|paid|cost|sold|received|earned|worked)\b", said):
        return True
    return bool(_knows(said, clients()))


def _codes(text: str) -> set[str]:
    """The currencies named in a text."""
    return {_MONEY_WORDS[word.casefold().rstrip(".")] for word in re.findall(rf"(?i)[$€£₹]|\b(?:{_UNIT})\b", text) if word.casefold().rstrip(".") in _MONEY_WORDS}


def _numbers(text: str) -> set[float]:
    """Every number of a text, also those in words and the hours between two times: "from 9 to 12:30" is 3.5."""
    found = {float(one.replace(",", "")) for one in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text)} | {float(one.replace(",", ".")) for one in re.findall(r"(?<![\d,.])\d+,\d{1,2}(?!\d)", text)}
    found |= {float(plan_in_words._WORDS[word]) for word in re.findall(r"[a-z]+", text.casefold()) if word in plan_in_words._WORDS}
    found |= {value for word, value in (("half", .5), ("dozen", 12.0), ("couple", 2.0), ("a", 1.0), ("an", 1.0)) if re.search(rf"(?i)\b{word}\b", text)}
    if hours := _hours_said(text):
        found.add(round(hours[0], 4))
    for match in _CLOCK.finditer(text):
        first, last = (int(match[hour]) % (12 if match[half] else 24) + int(match[minute] or 0) / 60 + (12 if (match[half] or "").lower() == "pm" else 0) for hour, minute, half in ((1, 2, 3), (4, 5, 6)))
        found.add(round((last - first) % (24 if match[3] or match[6] or last > first else 12), 4))
    return found


def honest(sentences: Sequence[str], text: str, known: str = "", today: date | None = None) -> list[str]:
    """The sentences without what was never said, or [] when one of them can't be trusted. ``known``: the names and the message the talk is about."""
    today, kept, told = today or date.today(), [], " ".join(str(text).split())
    numbers = _numbers(told) | (_numbers(known) if _ABOUT_THE_LAST.search(told) else set())
    times = {round(one * other, 4) for one in _numbers(told) for other in _numbers(told)} if _EACH.search(told) else set()       # "2 bags at 9 euros each" cost 18
    around, currencies, day = f"{told} {known}".casefold(), _codes(told), past_day(told, today)
    for sentence in sentences:
        said = " ".join(str(sentence or "").replace("’", "'").split()).strip()
        if any(re.match(start, said) and asked.search(told) is None and (len(sentences) > 1 or start.endswith("undo")) for start, asked in _UNASKED):
            continue                                                      # "Lena paid me 24 in cash today" came with an "Undo that", or with a reminder to her
        if not said or _FORM.search(said) or len(said) > 260:
            return []
        said = re.sub(r"(?i)\bon\s+(?=(?:this\s+(?:morning|afternoon|evening|week|month)|today|yesterday|tonight)\b)", "", said)
        said = re.sub(r"(?i)^(i worked .+?)\s+on\s+(?:that|it|this|them|(?:the\s+)?work)(?=\s|$)", r"\1", said)
        if re.match(r"(?i)i\s+worked\b", said) and not (_hours_said(told) or _CLOCK.search(told) or _hours_said(known) and _ABOUT_THE_LAST.search(told)):
            return []                                                     # "walked Bruno three times this week" is no three hours
        if re.search(r"(?i)\ban\s+hour\b", said) and re.search(r"(?i)\b(?:hour|hourly|rate|per\s+h)|/\s?h\b", told) is None:
            return []                                                     # "bump the mug price to 28" is nobody's hourly rate
        for word in {found for found in re.findall(rf"(?i)[$€£₹]|\b(?:{_UNIT})\b", said) if _MONEY_WORDS.get(found.casefold().rstrip(".")) not in currencies}:
            said = re.sub(rf"\s?{re.escape(word)}\s?(?=\d)" if len(word) == 1 else rf"(?<=\d)\s+{re.escape(word)}\b", " " if len(word) == 1 else "", said).strip()       # "50 pounds" for "50 more"
        if len(currencies) == 1 and not _codes(said):                     # "2 bags at 9 euros each": 18 euros, not 18 of the usual currency
            said = re.sub(r"(?i)^(i\s+spent|i\s+received|.+?\s+paid\s+me)\s+(\d[\d.,]*)(?=\s|$)", rf"\1 \2 {_UNITS.get(next(iter(currencies)), '')}", said)
        if (when := past_day(said, today)) and when[1].casefold() not in told.casefold() and (day is None or day[0] != when[0]):
            if day is not None:
                return []
            said = " ".join(said.replace(when[1], " ", 1).split())        # nobody said "today"; the books take it anyway
        if (period := said_period(said, today)) and period.words.casefold() not in around:
            said = " ".join(said.replace(period.words, " ", 1).split())
        if not _numbers(re.sub(r"(?i)\b(?:an?|half|couple|dozen|one)\b", " ", said)) <= numbers | times:
            return []
        if any(name.casefold() not in around for name in re.findall(r"\b[A-Z][\w&'-]*", said) if name not in _STARTS):
            return []
        kept.append(re.sub(r"\s+(?=[?.!,])", "", said))
    whole = " ".join(kept)
    if len(kept) == 1 and day is not None and past_day(whole, today) is None and re.match(r"(?i)i\s|.*\bpaid\b", whole) and not whole.endswith("?"):
        kept = [whole := f"{whole.rstrip(' .!')} {day[1]}"]
    # Nothing is dropped in silence: every sum of money that was named stands in one of the sentences.
    sums = [_numbers(re.sub(r"[^\d.,]", "", one).strip(".,")) for one in re.findall(rf"(?i)[$€£₹]\s?\d[\d.,]*|\d[\d.,]*\s?(?:[$€£₹]|(?:{_UNIT})\b)", told)]
    if kept and any(not (readings | {round(one * number, 4) for one in readings for number in _numbers(told) if times}) & _numbers(whole) for readings in sums):
        return []
    # A question stays one, and nothing but a request makes HAYAT write something.
    asks = told.rstrip(" ”\"").endswith("?") and _REQUEST.search(told) is None
    return [] if any(asks != one.endswith("?") and (asks or not re.match(r"(?i)what\s+if|how|who|what", one)) for one in kept) else kept


def _before(session: Any, ledger: Any, client: str) -> str:
    """What the talk is about, in a few lines for the brain."""
    lines = []
    if ledger is not None and ledger.path.is_file():
        rows = ledger.clients()["clients"]
        lines += [f"Clients in the books: {'; '.join(str(row['name']) for row in rows[:20])}."] if rows else []
        about = next((row for row in rows if row["name"] == client), None)
        if about:
            lines.append(f"The talk is about {client}" + (f" ({about['notes'][:120]})" if about.get("notes") else "") + ".")
    if before := " ".join(str(getattr(session, "last_user_input", "") or "").split()):
        answer = " ".join(str(getattr(session, "last_response", "") or "").split("\n\n")[0].split())
        lines.append(f"Before that the owner said “{before[:240]}” and was told “{answer[:240]}”.")
    return "\n".join(lines)


def sentences(text: str, session: Any, ledger: Any, model: Any, today: date | None = None) -> list[str]:
    """The message in sentences the rules know, or []."""
    if model is None or not hasattr(model, "generate"):
        return []
    from app.table_questions import _asked

    said, known = " ".join(str(text).split()), _before(session, ledger, str(own_books.lately(session).get("client") or ""))
    try:
        found = _asked(model, [SYSTEM, Message("user", f"{known}\nMessage: “{said}”".strip())], SCHEMA, 220).get("sentences")
    except Exception:
        log_swallowed(_log, "putting a sentence about the business into HAYAT's words")
        return []
    whole: list[str] = []
    for one in found if isinstance(found, list) else []:
        piece = " ".join(str(one).split()).strip(" .")
        if whole and len(piece.split()) <= 4 and (past_day(piece, today) or said_period(piece, today)):
            whole[-1] = f"{whole[-1].rstrip(' .')} {piece}"               # ["Casa Verde paid me 100 euros", "yesterday"]
        elif piece:
            whole.append(_for_the_client(str(one), ledger))
    return honest(whole, said, known, today) if whole else []


def _for_the_client(sentence: str, ledger: Any) -> str:
    """"Rui paid me 50", when Rui is Casa Verde's contact: the client's money."""
    if ledger is None or not ledger.path.is_file() or re.match(r"(?i)add\b", sentence):
        return sentence
    for row in ledger.clients()["clients"]:
        if person := _CONTACT.search(str(row.get("notes") or "")):
            sentence = re.sub(rf"\b{re.escape(person[1])}(?:{re.escape(person[2])})?\b", lambda _match, name=str(row["name"]): name, sentence) if person[1].casefold() not in str(row["name"]).casefold() else sentence
    return sentence


def _question(sentence: str, steps: Sequence[tuple[str, dict[str, Any]]], ledger: Any, clients: Sequence[str], today: date) -> str:
    """What a yes would do."""
    if steps[-1][0] == "books_undo":
        return "Shall I take the last entry out of your books again?"
    if steps[-1][0] in ("invoice_create", "quote_create", plan_in_words.SAVE) or _ORDER.match(sentence):
        return f"Shall I {sentence[:1].lower()}{sentence[1:].rstrip(' .!')}?"
    entry = own_books.noted(sentence, today, clients, True)
    if entry and entry["tool"] == "invoice_record_payment" and entry["arguments"].get("amount") and not entry["currency"]:       # "50 more": of the currency they are billed in
        unit = next((_UNITS.get(row["currency"], row["currency"]) for row in ledger.clients()["clients"] if row["name"] == entry["client"]), "")
        entry = own_books.noted(re.sub(r"(?<=\s)(\d[\d.,]*)(?=\s|$)", rf"\1 {unit}", sentence, count=1), today, clients, True) or entry
    words = str((entry or {}).get("words") or sentence.rstrip(" .!"))
    return f"{words[:1].upper()}{words[1:]}. Shall I note that in your books?"


def _entries(said: Sequence[str], text: str, session: Any, ledger: Any, clients: Sequence[str], today: date) -> RequestIntent | None:
    """"3 hours at Casa Verde, and I bought tiles for 45 euros": one yes for all of them, and for what was told just before."""
    whole = [dict(one) for one in own_books.lately(session).get("open") or ()]
    for sentence in said:
        entry = own_books.noted(sentence, today, (*clients, *own_books.waiting_clients(whole)), True)
        if entry is None or entry["tool"] not in {"expense_record", "time_log", "invoice_record_payment", "wallet_record_income"}:
            return None
        entry = own_books.in_their_currency(entry, ledger, whole)
        if (one := own_books.as_told(entry, clients, whole)) is None:
            return None
        if entry["tool"] == "invoice_record_payment" and entry["arguments"].get("amount") and (other := own_books._beyond_the_invoice(entry, str(one["step"][1]["client"]), ledger, whole)):
            one = other["offer"]["entries"][-1]
        whole.append(one)
    whole = whole[-12:]
    offer = {"kind": "books", "steps": own_books.steps_of(whole), "entries": whole}
    listed = own_books.listed(whole)
    asks = f"{listed[:1].upper()}{listed[1:]}. Shall I note {'that' if len(whole) == 1 else 'both'} in your books?" if len(whole) < 3 else f"Shall I note all {len(whole)} in your books?\n\n{listed}"
    before = own_books.lately(session)
    talk = {"client": own_books.client_of(offer["steps"]) or str(before.get("client") or ""), "open": whole, "question": str(before.get("question") or "")}
    return RequestIntent(IntentKind.CONVERSATION, 1.0, text, entities={"keeps": {"books_talk": talk}, "offer_request": offer}, response=asks, classification_source="plain_request")


def understood(text: str, intent: RequestIntent, session: Any, ledger: Any, model: Any, route: Callable[[str], RequestIntent], today: date | None = None) -> RequestIntent | None:
    """The intent of a message about the business that no rule could read, or None: then the brain answers it as before."""
    if model is None or ledger is None or not open_to(intent) or not wanted(text, session, ledger.client_names):
        return None
    today = today or date.today()
    said = sentences(text, session, ledger, model, today)
    if not said:
        return None
    clients = tuple(ledger.client_names())
    if all(one.endswith("?") for one in said):
        said = said[:1]
    if len(said) > 1:
        return _entries(said, text, session, ledger, clients, today)
    if " ".join(said[0].casefold().strip(" .!?").split()) == " ".join(str(text).casefold().strip(" .!?").split()):
        return None                                                      # as it was: the rules have read it already
    read = route(said[0])
    entities = read.entities or {}
    steps = entities.get("plain_steps") or []
    if steps and {tool for tool, _arguments in steps} <= LOOKS:
        read.goal = text
        return read
    if len(steps) == 1 and steps[0][0] in {"time_log", "expense_record"} and (one := _entries(said, text, session, ledger, clients, today)) is not None:
        return one
    if steps and {tool for tool, _arguments in steps} <= LOOKS | WRITES:
        kept = dict((entities.get("keeps") or {}).get("books_talk") or {})
        told, asks = [dict(one) for one in own_books.lately(session).get("open") or ()], _question(said[0], steps, ledger, clients, today)
        offer: dict[str, Any] = {"kind": "books", "steps": steps}
        if told and steps[-1][0] in {"invoice_record_payment", "wallet_record_income", "client_add"}:         # a yes counts for what was told before, too
            found = own_books.offered([*told, {"words": re.sub(r"\. Shall I note that in your books\?$|^Shall I |\?$", "", asks), "under": "", "first": steps[:-1], "step": steps[-1]}])
            offer, asks = found["offer"], found["say"]
        return RequestIntent(IntentKind.CONVERSATION, 1.0, text, entities={"keeps": {"books_talk": {"client": kept.get("client") or "", "open": offer.get("entries") or kept.get("open") or [], "question": kept.get("question") or ""}},
                                                                           "offer_request": offer}, response=asks, classification_source="plain_request")
    if read.response and read.classification_source == "plain_request" and {"keeps", "offer_request"} & set(entities):
        read.goal = text
        return read
    return None
