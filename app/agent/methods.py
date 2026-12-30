"""Ways of working for kinds of requests: the method a careful person would use, said right beside the request.

HAYAT's brain knows how to calculate and to search, but it starts with the first way that comes to mind. "What is the total from April to
September?" beside "From May a visit costs 420" was worked out in its head first, "May still at the old price", and then calculated without a
mistake: five bills of ten were a month off (discovery exam, 28 December 2026). A sentence about it among the descriptions of the functions
changed nothing in ten more bills; what stands beside the request is read.

A method says how to go about a kind of work, never what comes out. Which one fits is decided by the words of the request. They are few on
purpose, at most two are given, and each was kept only because tasks it was not written from came out better with it
(docs/core-brain-2026-12-28.md).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_MONTH = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_TIME = rf"(?:{_MONTH}\b|(?:mon|tues|wednes|thurs|fri|satur|sun)day|q[1-4]\b|(?:the\s+)?(?:first|second|third|fourth|last|next)\s+(?:quarter|month|week|half)|(?:19|20)\d\d|\d{{1,2}}[./-]\d{{1,2}}|now|today|then|week\s+\d+)"
_AMOUNT = r"\b(?:total|sum|altogether|in\s+all|overall|how\s+much|costs?|pay|paid|charged?|earn\w*|owe\w*|bill\w*|invoice\w*|rent|salary|wages?|spen[dt]\w*|fees?|price|add\s+up|come\s+to)\b"


@dataclass(frozen=True)
class Method:
    name: str
    #: All of these have to be in the request.
    words: tuple[re.Pattern[str], ...]
    says: str
    #: Work in which something is easily read past: an answer that comes without a program is asked for once more, worked out.
    program: bool = False
    #: The ready function that has to have run for it, whatever else a program worked out.
    calls: str = ""


def _all(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern, re.IGNORECASE | re.DOTALL) for pattern in patterns)


METHODS: tuple[Method, ...] = (
    Method("a time in which values change",
           _all(rf"\b(?:from|between|since)\b.{{0,40}}?{_TIME}.{{0,30}}?\b(?:to|until|till|through|and|up\s+to)\b.{{0,30}}?{_TIME}|\bfor\s+the\s+(?:whole\s+)?(?:year|quarter|half\s+year|months?)\b|"
                rf"\bover\s+the\s+(?:last|next|past)\s+\w+\s+(?:months|weeks|years)\b", _AMOUNT),
           "Values may have changed in this time. Do not work out in your head what holds when. Copy each value from the papers, every extra charge and deduction too, with the month or day it "
           "began, and with the words of the paper beside it: one list for each thing, and every later change of it goes into the same list. Then calculate with a program built like this one, for "
           "other papers:\n"
           "from hayat_tools import held, months\n"
           "count = [('2025-02', 3), ('2025-08', 5)]  # agreement: 'From February 2025: 3 lessons a month at 51 each. No other charges.' letter 2: 'from August 2025 on 5 lessons a month'\n"
           "price = [('2025-02', 51), ('2025-07', 57)]  # letter 1: 'From July 2025 a lesson costs 57.'\n"
           "extra = [('2025-02', 0), ('2025-08', 12)]  # letter 2: 'and a monthly room fee of 12'\n"
           "total = 0\n"
           "for month in months('2025-06', '2025-09'):  # the first and the last month as the request says\n"
           "    due = held(count, month) * held(price, month) + held(extra, month)  # what was in force in that month\n"
           "    total += due\n"
           "    print(month, held(count, month), held(price, month), held(extra, month), due)\n"
           "print('total', total)", program=True),
    Method("what sets some apart, or a hidden rule",
           _all(r"\bin\s+common\b|\b(?:rule|formula|pattern|system|logic)\b.{0,40}\b(?:behind|for|in|to|of|between)\b|\b(?:what|which|why)\b.{0,60}\b(?:explains?|sets?\s+(?:\w+\s+)?apart|causes?|decides?|fail\w*|"
                r"differences?|different\s+(?:about|in|between|from)|separates?|distinguish\w*)\b|\bhow\s+(?:is|are|does|do)\b.{0,60}\b(?:worked\s+out|calculated|computed|determined|depend\w*)\b|"
                r"\bwhy\s+(?:do|does|did|are|is|were)\s+(?:only\s+)?some\b",
                r"\.(?:csv|tsv|xlsx?|xlsm|json)\b|\b(?:table|rows|readings|records|list\s+of|data|spreadsheet|files?|folder)\b|\bin\s+\S+[\\/]\S+"),
           "Do not look for it by eye. find_rule tries thousands of rules and keeps those that fit every row: give it the table (path), further tables that share a column (also), and, when the rows in "
           "question are only listed somewhere, that list (marked)."),
    Method("the same thing written differently",
           _all(r"\b(?:twice|duplicate[sd]?|doubles?|doubled|dedup\w*|belong\s+together|same\s+(?:person|people|customer|client|company|contact|supplier|address|entry|item|product))\b",
                r"\b(?:lists?|contacts?|customers?|clients?|suppliers?|entries|rows|addresses|table|records?|names)\b|\.(?:csv|tsv|xlsx?|xlsm|json)\b"),
           "Nobody writes a thing the same way twice, so two functions are ready. same_ones(rows, columns...) puts together all rows that share one of these columns, however it is written: small "
           "letters, no signs, a phone number by its last nine digits (+44 7..., 0044 7... and 07... are one), a company without Ltd or GmbH. one_form(value) is that bare form of a single value, for "
           "two tables. Let the program also print what nearly agrees (the same family name, for one), so that you see what the form still missed. An example with other people:\n"
           "from hayat_tools import same_ones\n"
           "people = [{'nr': 1, 'mail': 'Ida.Lund@post.example', 'tel': '+44 7700 900 123'}, {'nr': 2, 'mail': 'ida@work.example', 'tel': '07700900123'},\n"
           "          {'nr': 3, 'mail': 'jon@post.example', 'tel': '07700 900 456'}]        # yours: rows('list.csv')\n"
           "groups = same_ones(people, 'mail', 'tel')                                      # the columns that make two rows the same one\n"
           "print(len(groups), 'different ones;', [[row['nr'] for row in group] for group in groups if len(group) > 1])", program=True),
    Method("what was agreed in the end",
           _all(r"\b(?:minutes|meeting|talked|discuss\w*|chat|thread|conversation|mails?|messages|transcript|agreed|decided|what\s+was\s+said)\b",
                r"\bwho\s+(?:does|do|did|takes?|brings?|has|gets?|is\s+(?:doing|responsible))\b|\b(?:how|what|which|when|where)\b.{0,60}\b(?:in\s+the\s+end|at\s+the\s+end|finally|final|stands?|now|latest|agree\w*|decide\w*|settle\w*)\b"),
           "Later words change earlier ones, and one sentence can change two things: whoever takes a job over may hand another one back for it. Do not read it off by eye. You have read the text: write down in a "
           "small program how things stand after each sentence that changes something. The program opens no file and searches nothing. For another talk it is:\n"
           "stands = {}\n"
           "stands['cake'] = ['Ida', 'Friday']    # Ida: I bake the cake, for Friday.\n"
           "stands['music'] = ['Jon', 'Saturday']    # Jon: I see to the music, by Saturday.\n"
           "# Ida: Can somebody else have the cake?  (still hers until somebody takes it)\n"
           "stands['cake'] = ['Jon', 'Sunday']    # Jon: Give it to me, but for Sunday.\n"
           "stands['music'][0] = 'Ida'    # Jon: And you take the music for it, same day.  (Jon speaks, 'you' is Ida)\n"
           "for thing, (who, when) in stands.items():\n"
           "    print(thing, who, when)\n"
           "Then tell only what was asked for: how it stands at the end, not how it came to that.", program=True),
    Method("payments against what was owed",
           _all(r"\b(?:payments?|paid|unpaid|transfers?|bank\s+statements?|account\s+statements?|deposits?|came\s+in|incoming|received|settled)\b",
                r"\b(?:invoices?|bills?|rents?|dues|orders?|fees?|members?|tenants?|customers?|clients?)\b",
                r"\b(?:open|outstanding|unpaid|overdue|missing|owe[sd]?|owing|match\w*|against|still|which|who|fully|left)\b",
                r"\.(?:csv|tsv|xlsx?|xlsm|json)\b|\b(?:tables?|lists?|files?|folder|statements?)\b|\bin\s+\S+[\\/]\S+"),
           "Whoever pays writes what they like: two numbers in one transfer, a half, or only 'thank you'. still_open(bills, payments, ...) is ready for that. It sets every payment against the bills its text "
           "names, finds the bill by payer and amount where no number stands, and prints which ones it placed that way: tell those too. Its words are the names of the columns. The tables are read with rows, never typed. An example, with bills.csv holding no,to,sum and "
           "bank.csv holding who,text,sum:\n"
           "from hayat_tools import rows, still_open\n"
           "checked = still_open(rows('bills.csv'), rows('bank.csv'), number='no', amount='sum', who='to', paid='sum', by='who', says='text')\n"
           "for bill in checked:\n"
           "    if bill['left'] > 0:\n"
           "        print(bill)\n"
           "print('altogether', round(sum(bill['left'] for bill in checked), 2))", program=True),
    Method("days that follow from terms",
           _all(r"\b(?:notice|cancel\w*|terminat\w*|end(?:s|ed|ing)?|expir\w+|runs?\s+out|renew\w*|extend\w*|back|return\w*|withdraw\w*|object\w*|appeal|claim|pay\w*|due|deadline|trial|post(?:ed)?|submit\w*|hand\s+in|apply|register)\b",
                r"\b(?:(?:until|till|by|since|from)\s+when|(?:which|what)\s+(?:is\s+the\s+)?(?:day|date)|last\s+(?:possible\s+)?(?:day|date)|latest|earliest|how\s+long|when\s+(?:does|do|is|can|must|will|at|would)|in\s+time|too\s+late)\b",
                r"\b(?:terms|conditions|contracts?|agreements?|lease|polic(?:y|ies)|rules|regulations|statutes?|subscriptions?|memberships?|clauses?|warrant(?:y|ies)|guarantees?)\b"),
           "Days are counted by a program, never in the head. later(day, weeks=-8) is the day so much later or, below 0, earlier. first_end(day, 'quarter', months=2) is the first end of a month, quarter, half-year or "
           "year that leaves the whole notice before it. Where it counts when something arrives, take off the days it is on its way too. An example with other terms ('ends only with a half-year, notice 6 weeks before "
           "that', a letter takes 3 days):\n"
           "from datetime import date\n"
           "from hayat_tools import later, first_end\n"
           "end = first_end(date(2031, 6, 3), 'half-year', weeks=6)\n"
           "print('ends on', end, '| has to be there by', later(end, weeks=-6), '| posted by', later(end, weeks=-6, days=-3))", program=True),
    Method("terms and one case",
           _all(r"\b(?:terms|conditions|contracts?|agreements?|lease|polic(?:y|ies)|rules|regulations|statutes?|clauses?|warrant(?:y|ies)|guarantees?|insurance)\b",
                r"\b(?:orders?|bookings?|receipts?|invoices?|tickets?|purchases?|applications?|claims?|letters?|reservations?|registrations?)\b",
                r"\b(?:can|may|must|do|am|are|will|would|should)\s+(?:i|we|he|she|they)\b|\bwho\s+(?:pays?|has\s+to|must|is\s+(?:liable|responsible))\b|\b(?:allowed|entitled|covered|refund\w*|voucher|money\s+back|free\s+of\s+charge)\b"),
           "A rule with a condition ('goods from the sale', 'for members', 'made to order') applies only when the papers of this very case name it. Never take it for granted, however likely it sounds: let the program look. "
           "stands_in('booking.txt', 'member') gives the line of that paper or nothing. An example with other papers:\n"
           "from hayat_tools import stands_in\n"
           "print('entry free' if stands_in('booking.txt', 'member') else 'entry has to be paid')\n"
           "print('cancel a week before' if stands_in('booking.txt', 'group', 'school class') else 'cancel a day before')", program=True, calls="stands_in"),
    Method("a way through a timetable",
           _all(r"\b(?:trains?|bus(?:es)?|ferr(?:y|ies)|flights?|trams?|coach(?:es)?|boats?|departures?|connections?|timetables?)\b",
                r"\b(?:chang(?:e|ing)|connect\w*|arriv\w*|get\s+(?:to|there)|be\s+(?:in|at|there)|am\s+i\s+(?:in|at|there)|catch|reach|leave|depart\w*|start|earliest|latest|which\s+(?:train|bus|flight|ferry|one))\b",
                r"\.(?:txt|csv|tsv|xlsx?|pdf|md|docx?)\b|\b(?:files?|folder|tables?|list|below|above|following)\b|\bin\s+\S+[\\/]\S+"),
           "Every ride goes into a program, and ways_through searches the ways: never by eye, and no search of your own. ways_through(rides, start, goal, after=..., by=..., change=...) prints the sensible ones: the first line is there first, the last "
           "line leaves last. A ride is (from, leaves, to, arrives), change the minutes needed between two. An example with other places:\n"
           "from hayat_tools import ways_through\n"
           "rides = [('Lund', '8:05', 'Vik', '8:50'), ('Vik', '9:02', 'Aros', '9:40'), ('Lund', '8:10', 'Aros', '9:55')]\n"
           "ways_through(rides, 'Lund', 'Aros', after='8:00', change=8)", program=True, calls="ways_through"),
    Method("what has to be ordered",
           _all(r"\b(?:order|reorder|re-order|restock|stock\s+up|buy|purchase)\b", r"\b(?:stock|supplies|inventory|in\s+store|on\s+hand|left|warehouse|cupboard|pantry)\b",
                r"\b(?:run(?:s|ning)?\s+(?:out|low)|delivery|deliver\w*|arriv\w*|lead\s+time|lasts?|used?|usage|need\w*|enough|(?:a|per)\s+(?:day|week|month))\b"),
           "What is there today is used up until the delivery comes: what runs out before has to be ordered in full. what_to_order(things, days=..., weeks=...) says for each thing whether it runs out before a delivery in so many "
           "days and how many whole packs are enough for the weeks after it. A thing is (name, there now, used a week, in a pack); tell only what was asked for. An example with other things:\n"
           "from hayat_tools import what_to_order\n"
           "what_to_order([('soap', 40, 35, 12), ('string', 90, 14, 5)], days=10, weeks=3)", program=True),
    Method("pay for hours worked",
           _all(r"\b(?:shifts?|hours|time\s?sheets?|overtime|night\s+work|worked)\b", r"\b(?:pay|paid|wages?|salary|earn\w*|do\s+i\s+get|hourly|rates?|surcharges?|bonus|on\s+top)\b",
                r"\b(?:how\s+much|total|altogether|in\s+all|work\s+out|calculate|right|correct|check|what\s+(?:do|does|did|will|am|is))\b", r"\.(?:csv|tsv|xlsx?|xlsm|txt|pdf)\b|\b(?:files?|folder|tables?|list|sheet)\b|\bin\s+\S+[\\/]\S+"),
           "Shift by shift, never walked through hour by hour: a shift that begins at 15:30 loses the half hour after 22:00 that way. hours_within(start, end) is how long it lasts, also past midnight, and hours_within(start, end, "
           "'20:00', '7:00') how much of it lies in that part of the day. Take the break off once, and read in the rules which extra holds when two would. An example with other rules (10 an hour, 40 % more from 20:00 to 7:00, on "
           "Saturdays double and nothing else):\n"
           "from datetime import date\n"
           "from hayat_tools import hours_within\n"
           "for day, start, end, rest in [('2031-03-04', '15:30', '0:30', 30), ('2031-03-08', '9:00', '14:00', 0)]:\n"
           "    hours = hours_within(f'{day} {start}', end) - rest / 60\n"
           "    late = hours_within(f'{day} {start}', end, '20:00', '7:00')\n"
           "    pay = hours * 10 * 2 if date.fromisoformat(day).weekday() == 5 else hours * 10 + late * 10 * 0.4\n"
           "    print(day, hours, 'hours', late, 'late', round(pay, 2))", program=True),
    Method("clock times in several places",
           _all(r"\b(?:time\s*zones?|(?:own|local|my|our|their|your)\s+(?:own\s+)?time|different\s+(?:cities|countries|places)|abroad|overseas)\b",
                r"\b(?:when|what\s+time|which\s+hours?|meet(?:ing)?|call|talk|hours|shifts?|at\s+work|online)\b"),
           "No difference between two clocks out of your head: it changes with summer time. hours_in_common gives from when to when all of them are there, in the time of the first one; time_there what the "
           "clock shows elsewhere; time_between how long something took. An example with other people:\n"
           "from hayat_tools import hours_in_common, time_there, time_between\n"
           "print(hours_in_common('2026-03-17', ('Europe/Madrid', '9:00', '17:30'), ('Asia/Kolkata', '9:30', '18:00')))\n"
           "print(time_there('2026-03-17 15:00', 'Europe/Madrid', 'Asia/Tokyo'))\n"
           "print(time_between('2026-03-17 10:15', 'Europe/Madrid', '2026-03-17 13:05', 'America/New_York'))", program=True),
    Method("an arrangement under conditions",
           _all(r"\b(?:time\s?table|schedule|rota|roster|seating|line-?up|order\s+of|who\s+(?:sits|speaks|works|goes|lives|has|gets)|arrange\w*|assign\w*|allocat\w*|pair\s+up|puzzle|riddle)\b",
                r"\b(?:rules?|conditions?|constraints?|clues?|must|not|before|after|next\s+to|between|only|except|never|either)\b"),
           "Let a program find it, built like this one for other people: one entry for every sentence of the text, copied word for word, none left out.\n"
           "from hayat_tools import solve, next_to, places_between, lies_between, partner\n"
           "people = ['Ida', 'Jon', 'Kim', 'Lea']\n"
           "found = solve({name: [9, 10, 11, 12] for name in people}, {\n"
           "    'Ida speaks some time before Kim': lambda v: v['Ida'] < v['Kim'],\n"
           "    'There are exactly 2 talks between Ida and Kim': lambda v: places_between(v['Ida'], v['Kim']) == 2,\n"
           "    'Jon speaks between Ida and Lea, not necessarily right between them': lambda v: lies_between(v['Jon'], v['Ida'], v['Lea']),\n"
           "    'Kim and Jon do not speak one right after the other': lambda v: not next_to(v['Kim'], v['Jon']),\n"
           "}, different=[people], most=5)\n"
           "print(len(found), 'solutions', [sorted(one, key=one.get) for one in found], 'at 11:', partner(found, 11, people))\n"
           "It lists the conditions it got: compare them with the text. One solution is the answer; several mean that a sentence is missing, none that one was put in wrongly.", program=True),
    Method("offers beside each other",
           _all(r"\b(?:compare|comparison|cheaper|cheapest|better|best|which\s+(?:one|of|offer|quote|plan|deal|contract)|versus|vs\.?|choose|worth)\b",
                r"\b(?:offers?|quotes?|plans?|deals?|contracts?|tariffs?|subscriptions?|suppliers?|prices?|options?|loans?|insurance)\b"),
           "Put them on the same footing first: the same period, amount and scope, with every fee, discount and extra that one names and another leaves out. Then calculate all of them in one program "
           "and say what would change the choice."),
    Method("a game or a sequence of moves",
           _all(r"\b(?:game|move|turn|opponent|win|winning|strategy)\b", r"\b(?:win\w*|best\s+move|strategy|should\s+i\s+(?:take|play|do|move)|first\s+move|next\s+move|always)\b",
                r"\b(?:rules?|take|counters?|stones?|matches|pile|cards?|points?|board|remove|lose[sr]?)\b"),
           "Search it instead of judging it, with a program built like this one for another game. Take every rule of the text into it, and copy first how the game ends: who has won when nobody can "
           "move any more decides everything.\n"
           "from functools import cache\n"
           "@cache\n"
           "def wins(left):  # can the player whose turn it is win from here?\n"
           "    moves = [take for take in (2, 5) if take <= left]\n"
           "    if not moves:\n"
           "        return True  # rules: 'whoever takes the last one loses'. The other player took it, so the one to move has won. Where the last one to take WINS, this is False\n"
           "    return any(not wins(left - take) for take in moves)\n"
           "print([(take, 19 - take) for take in (2, 5) if not wins(19 - take)], 'winning moves and what they leave')", program=True),
)
MOST = 2
RULE = "what sets some apart, or a hidden rule"
ARRANGEMENT = "an arrangement under conditions"


def fitting(request: str) -> list[Method]:
    """The methods for the kind of work this request asks for."""
    words = " ".join(str(request or "").split())
    if len(words.split()) < 6:
        return []
    return [method for method in METHODS if all(pattern.search(words) for pattern in method.words)][:MOST]


#: A table named in a request, with or without its folders.
_TABLE = re.compile(r"(?:\"(?P<quoted>[^\"]+\.(?:csv|tsv|xlsx|xlsm|json))\"|(?<![^\s\"'“”<>|*?()\[\],;])(?P<plain>[^\s\"'“”<>|*?()\[\],;]{1,260}\.(?:csv|tsv|xlsx|xlsm|json)))(?![\w])", re.IGNORECASE)


_FOLDER = re.compile(r"(?<![\w@/\\:.~+-])(?:[A-Za-z]:[\\/])?(?:[\w.~+-]{1,120}[\\/]){1,20}[\w.~+-]{0,120}")


def needs_a_program(request: str) -> bool:
    """Whether this kind of work is to be worked out by a program and not by eye. Who does what after a meeting was read off in three seconds, and in 3 of 20 wrongly (practice, 29 December 2026)."""
    return any(method.program for method in fitting(request))


_DENIED = r"(?:n['\u2019]t|\b(?:not|no|nothing|nowhere|never|without|only|if|unless|whether|neither|nor))\b(?:(?!\bbecause\b|\bsince\b)[^.,;:!?()\n\u2013\u2014]){0,70}"


_IS_TERMS = re.compile(r"(?i)\b(?:terms|conditions|contracts?|agreements?|lease|polic(?:y|ies)|rules?|regulations?|statutes?|warrant(?:y|ies)|guarantees?|insurance)\b")
#: "Goods from the sale", "goods made to order", "tickets for children": whom or what a rule is for, as terms are written.
_FOR_WHOM = re.compile(
    r"(?i)\b(?:goods|items?|articles?|products?|purchases?|customers?|members?|guests?|tenants?|passengers?|people|persons|anyone|orders?|bookings?|tickets?|reservations?)\s+"
    r"(?P<which>(?:from|made|with|without|bought|ordered|booked|of|in|for|(?:who|that|which)\s+(?:are|have|were))\s+(?:the\s+|an?\s+|our\s+)?[a-z]+(?:\s+(?:to|for|of|in|by)\s+[a-z]+)?)")
_EVERYDAY = frozenset("goods item items order orders ordered customer customers from made with without that which have were they them this these other others their more than less same whole".split())


def unmet(papers: dict[str, str]) -> dict[str, str]:
    """The conditions of the terms that no other paper names, read off by code: {"sale": "order.txt"}.

    Told to look them up, the brain counted the days once more, and wrote "a voucher, because goods from the sale are not refunded"; it had also looked them up, found nothing, and written the same (29 December 2026)."""
    terms = {name: text for name, text in papers.items() if _IS_TERMS.search(re.sub(r"[_.-]", " ", name)) or _IS_TERMS.search(str(text)[:160])}
    case = {name: str(text).casefold() for name, text in papers.items() if name not in terms}
    if not terms or not case:
        return {}
    found = {}
    for text in terms.values():
        for which in _FOR_WHOM.finditer(str(text)):
            telling = [word for word in re.findall(r"[a-z]{4,}", which["which"].casefold()) if word not in _EVERYDAY]
            if telling and not any(re.search(rf"(?<!\w){re.escape(word[:6])}", paper) for word in telling for paper in case.values()):
                found[telling[-1]] = ", ".join(case)
    return found


def not_met(printed: list[str], own: dict[str, str]) -> dict[str, str]:
    """The words of a condition that were looked up and stand nowhere in the paper of the case: {"sale": "order.txt"}. ``own``: the texts that were read, by name."""
    found = {}
    for text in printed:
        for words, name in re.findall(r"(?m)^(.+?): stands nowhere in (\S+), so this condition is not met$", text):
            for word in re.findall(r"""(["'])(.+?)\1""", words):
                short = re.split(r"[\\/]", name)[-1]
                if re.search(r"\d", word[1]):
                    continue                                                         # "above 40.00" is compared, not looked up
                if word[1].casefold() not in str(own.get(short) or "").casefold():
                    found[word[1]] = short
    return found


def applied_all_the_same(reply: str, missing: dict[str, str]) -> str:
    """A condition the reply applies although it is not met, or "": "a voucher, because goods from the sale are not refunded", when the order says nothing of a sale and the reply does not say that either."""
    text = " ".join(str(reply or "").replace("*", "").split())
    for word in missing:
        plain = re.escape(word)
        if re.search(rf"(?i)(?<!\w){plain}", text) and not re.search(rf"(?i){_DENIED}(?<!\w){plain}", text):
            return word
    return ""


def has_to_call(request: str) -> str:
    """The ready function without which an answer to this kind of work is not believed, or ""."""
    return next((method.calls for method in fitting(request) if method.calls), "")


def first_step(request: str) -> dict[str, Any] | None:
    """The step that is right to begin with, whatever comes after it, or None: for the rule behind the one table a request names, the search for it.

    With the tool named beside the request and named again after two programs, the brain still wrote four programs of its own for a rule that
    ``find_rule`` finds in a tenth of a second (exam, 28 December 2026). Nothing is decided by it: the brain reads the result and goes on."""
    if not any(method.name == RULE for method in fitting(request)):
        return None
    words = " ".join(str(request or "").split())
    named = list(dict.fromkeys(found["quoted"] or found["plain"] for found in _TABLE.finditer(words)))
    if not named:                                                                    # a folder with the tables and, perhaps, the list of the rows in question
        named = list(dict.fromkeys(found[0].rstrip(".:!?/\\") for found in _FOLDER.finditer(words)))
    return {"tool": "find_rule", "arguments": {"path": named[0]}, "why": "Look for a rule that fits every row"} if len(named) == 1 else None


def note(request: str) -> str:
    """What is said about them beside the request; "" when none fits."""
    found = fitting(request)
    return "" if not found else "How to go about it:\n" + "\n".join(f"- {method.says}" for method in found)
