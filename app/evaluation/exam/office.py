"""Office work: what lands on a desk (2026-12-28).

Invoices against payments, the last day for a notice, a call across time zones, offers in different packs, the same person twice in a list, errors
after a release, an invoice that does not add up, who does what after a meeting, a messy table, a question the papers do not answer. HAYAT was
neither built nor practised on these kinds: they were written after the round's work was done, to see what of it carries over. Everything is made up
and generated from a seed, and every answer is computed in code.
"""
from __future__ import annotations

import csv
import io
import math
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.evaluation.exam.core import Check, clean, family, has_number, has_time, pick, sentences

_PEOPLE = ("Orla", "Tomas", "Ines", "Kofi", "Maren", "Pavel", "Suri", "Yusuf", "Lena", "Dario", "Hanne", "Milo")
_FAMILY = ("Achterberg", "Bramley", "Castellan", "Dorsett", "Ekwueme", "Fairweather", "Galbraith", "Hollis", "Ibarra", "Jansson", "Kettering", "Lindqvist", "Marchetti", "Nakagawa")
_FIRMS = ("Harbour Print", "Kestrel Legal", "Linden Dental", "Moorland Cafe", "Osprey Yoga", "Pinewood School", "Quarry Bikes", "Rookery Books", "Saltmarsh Hotel", "Tern Studio")


def _some(rng, items, count: int) -> list:
    return rng.sample(list(items), count)


def _said(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def has_date(text: str, day: date) -> bool:
    """The day is written somewhere in the text, in any of the usual ways; the year may be left out where the month is a word."""
    month = f"(?:{day:%B}|{day:%b})"
    forms = (rf"\b0?{day.day}(?:st|nd|rd|th)?(?:\s+of)?\s+{month}\b", rf"\b{month}\.?\s+0?{day.day}(?:st|nd|rd|th)?\b(?!\s*:)", rf"\b{day:%Y-%m-%d}\b",
             rf"\b0?{day.day}[./]0?{day.month}[./](?:{day:%Y}|{day:%y})\b", rf"\b0?{day.month}/0?{day.day}/{day:%Y}\b")
    return any(re.search(form, clean(text), re.IGNORECASE) for form in forms)


def _chosen(text: str, winner: str, others: list[str]) -> bool:
    """The reply settles on this one: the first sentence that names any of them names it alone, or a sentence that calls one the best does."""
    said = [sentence.casefold() for sentence in sentences(text)]
    naming = [sentence for sentence in said if any(name.casefold() in sentence for name in (winner, *others))]
    alone = [sentence for sentence in naming if winner.casefold() in sentence and not any(name.casefold() in sentence for name in others)]
    return bool(naming) and (naming[0] in alone or any(re.search(r"\b(?:cheapest|lowest|best|go\s+with|choose|take|order\s+from|recommend|wins?)\b", sentence) for sentence in alone))


# ------------------------------------------------------------------------------------------------ invoices against payments

@family("open_invoices", "office", 2)
def open_invoices(rng, folder, index):
    """Nine invoices: paid whole, in two parts, two with one payment, one without its number; one paid in part, one not at all."""
    firms, first, start = _some(rng, _FIRMS, 7), rng.randrange(1040, 1890), date(2026, 9, 1) + timedelta(rng.randrange(20))
    amounts = [rng.randrange(180, 2400) + pick(rng, (0, .5, .25, .8)) for _ in range(9)]
    if len(set(amounts)) < 9:
        return open_invoices(rng, folder, index)
    whole_a, whole_b, halves, pair_a, pair_b, nameless, part, unpaid, whole_c = _some(rng, range(9), 9)
    of = {whole_a: 0, whole_b: 1, halves: 2, pair_a: 3, pair_b: 3, nameless: 4, part: 5, unpaid: 0, whole_c: 6}         # who owes everything has paid another one
    number = {place: first + place for place in range(9)}
    paid = round(amounts[part] * pick(rng, (.25, .4, .5, .6)), 2)
    half = round(amounts[halves] / 2, 2)
    came = [(whole_a, f"invoice {number[whole_a]}", amounts[whole_a]), (whole_b, f"{number[whole_b]}", amounts[whole_b]), (whole_c, f"inv. no. {number[whole_c]}", amounts[whole_c]),
            (halves, f"{number[halves]} first half", half), (halves, f"{number[halves]} rest", round(amounts[halves] - half, 2)),
            (pair_a, f"{number[pair_a]} and {number[pair_b]}", round(amounts[pair_a] + amounts[pair_b], 2)), (nameless, "thank you for the good work", amounts[nameless]),
            (part, f"part payment {number[part]}", paid)]
    rng.shuffle(came)
    when = start + timedelta(35)
    payments = []
    for place, reference, amount in came:
        when += timedelta(rng.randrange(1, 4))
        payments.append(f"{when.isoformat()},{firms[of[place]]},{reference},{amount:.2f}")
    left, total = round(amounts[part] - paid, 2), round(amounts[part] - paid + amounts[unpaid], 2)
    files = {"invoices.csv": "\n".join(["invoice,client,sent,amount", *(f"{number[place]},{firms[of[place]]},{(start + timedelta(3 * place)).isoformat()},{amounts[place]:.2f}" for place in range(9))]) + "\n",
             "payments.csv": "\n".join(["date,from,reference,amount", *payments]) + "\n"}
    return {"turns": [f"In {folder} are the invoices we sent and the payments that came in. Which invoices are not fully paid, how much is still missing on each of them, and how much is that altogether?"],
            "files": files, "meta": {"open": [number[part], number[unpaid]], "left": left, "whole": amounts[unpaid], "total": total},
            "checks": [Check(0, f"{number[part]}: {left} missing", lambda s: str(number[part]) in s.reply(0) and has_number(s.reply(0), left, tolerance=.005)),
                       Check(0, f"{number[unpaid]}: {amounts[unpaid]} missing", lambda s: str(number[unpaid]) in s.reply(0) and has_number(s.reply(0), amounts[unpaid], tolerance=.005)),
                       Check(0, f"{total} altogether", lambda s: has_number(s.reply(0), total, tolerance=.005))]}


# ------------------------------------------------------------------------------------------------ the last day for a notice

def _months_on(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    last = (date(year + (month == 11), (month + 1) % 12 + 1, 1) - timedelta(1)).day
    return date(year, month + 1, min(day.day, last))


@family("notice_day", "office", 2)
def notice_day(rng, folder, index):
    """By when a letter has to be posted, or when an agreement ends after a notice."""
    firm = pick(rng, _FIRMS)
    if index % 2 == 0:
        end = _months_on(date(2027, 1, 1), rng.randrange(3, 12)) - timedelta(1)
        weeks, way = pick(rng, (4, 6, 8, 10)), pick(rng, (2, 3))
        there = end - timedelta(7 * weeks)
        posted = there - timedelta(way)
        if there.weekday() > 4 or posted.weekday() > 4:
            return notice_day(rng, folder, index)
        monday = ("Wednesday", "Thursday")[way - 2]
        files = {"agreement.txt": f"Agreement with {firm} on the care of our printers\n\nIt began on {_said(end - timedelta(729))} and runs until {_said(end)}. After that it goes on for twelve more months each "
                                  f"time, unless one side ends it. A notice has to reach the other side at least {weeks} weeks before the running term ends. What counts is the day on which it "
                                  "arrives, not the date on the letter.\n",
                 "post.txt": f"Registered letters to {firm} take {way} days: posted on a Monday, they are there on {monday}.\n"}
        ask = (f"I want our agreement with {firm} to end on {_said(end)} and not to go on. The papers are in {folder}. What is the last day on which I can post the registered letter?")
        return {"turns": [ask], "files": files, "meta": {"answer": _said(posted), "arrives": _said(there)},
                "checks": [Check(0, f"post it by {_said(posted)}", lambda s: has_date(s.reply(0), posted))]}
    given, months = date(2027, rng.randrange(1, 12), rng.randrange(6, 25)), pick(rng, (2, 3, 4))
    soonest = _months_on(given, months)
    end = next(day for year in (2027, 2028) for day in (date(year, 3, 31), date(year, 6, 30), date(year, 9, 30), date(year, 12, 31)) if day >= soonest)
    files = {"agreement.txt": f"Agreement with {firm} on the cleaning of our rooms\n\nEither side may end it, always to the end of a calendar quarter. Notice has to be given at least {months} months before that day.\n",
             "price.txt": "From January 2027 a cleaning costs 64.\n"}
    return {"turns": [f"The agreement with {firm} is in {folder}. If I give notice on {_said(given)}, on which day does it end?"], "files": files, "meta": {"answer": _said(end)},
            "checks": [Check(0, f"it ends on {_said(end)}", lambda s: has_date(s.reply(0), end))]}


# ------------------------------------------------------------------------------------------------ a call across time zones

_CITIES = {"Lisbon": "Europe/Lisbon", "Berlin": "Europe/Berlin", "Dubai": "Asia/Dubai", "Toronto": "America/Toronto", "Mumbai": "Asia/Kolkata", "Johannesburg": "Africa/Johannesburg",
           "Singapore": "Asia/Singapore", "Sao Paulo": "America/Sao_Paulo", "Istanbul": "Europe/Istanbul", "Nairobi": "Africa/Nairobi"}


@family("call_hours", "office", 1)
def call_hours(rng, folder, index):
    """When three people in three places are all at work, told in the time of the one who asks."""
    here, second, third = _some(rng, _CITIES, 3)
    day = date(2027, rng.randrange(1, 13), rng.randrange(1, 28))
    hours = {city: (rng.randrange(8, 11), rng.randrange(16, 19)) for city in (here, second, third)}
    spans = [[datetime(day.year, day.month, day.day, hour, tzinfo=ZoneInfo(_CITIES[city])).timestamp() for hour in hours[city]] for city in (here, second, third)]
    begin, end = max(span[0] for span in spans), min(span[1] for span in spans)
    if day.weekday() > 4 or not 3600 <= end - begin <= 4 * 3600:
        return call_hours(rng, folder, index)
    begin, end = (datetime.fromtimestamp(at, ZoneInfo(_CITIES[here])) for at in (begin, end))
    people = _some(rng, _PEOPLE, 2)
    minutes = [at.hour * 60 + at.minute for at in (begin, end)]
    return {"turns": [f"I'm in {here.replace('Sao', 'São')} and want to talk with {people[0]} in {second.replace('Sao', 'São')} and {people[1]} in {third.replace('Sao', 'São')} on {day:%A}, {_said(day)}. I'm at work from "
                      f"{hours[here][0]}:00 to {hours[here][1]}:00, {people[0]} from {hours[second][0]}:00 to {hours[second][1]}:00 and {people[1]} from {hours[third][0]}:00 to {hours[third][1]}:00, each in their own "
                      "time. From when to when, in my time, are all three of us at work?"],
            "meta": {"from": f"{begin:%H:%M}", "to": f"{end:%H:%M}"},
            "checks": [Check(0, f"from {begin:%H:%M}", lambda s: has_time(s.reply(0), minutes[0])), Check(0, f"to {end:%H:%M}", lambda s: has_time(s.reply(0), minutes[1]))]}


# ------------------------------------------------------------------------------------------------ offers in different packs

@family("best_offer", "office", 2)
def best_offer(rng, folder, index):
    """Whole packs, delivery, a free pack: the lowest price a kilo is not the lowest bill."""
    shops, need = _some(rng, ("Harbour", "Kestrel", "Linden", "Moorland", "Osprey"), 4), pick(rng, (3.2, 3.6, 4.2, 4.6, 5.2))
    a, b, c, d = (rng.randrange(1300, 1900) / 100 for _ in range(4))                                    # about what a kilo costs
    bag, kilo, small, box = round(a * .75 + .4, 1), round(b + .2, 1), round(c * .5 + .9, 1), round(d + .6, 1)
    sent = [pick(rng, (3.9, 4.5, 5.9)) for _ in range(3)]
    count = [math.ceil(round(need / size, 6)) for size in (.75, 1, .5, 1)]
    free = count[2] // 3 if index % 2 else 0                                                               # "every third bag is free": of 7 bags two
    bills = {shops[0]: count[0] * bag + sent[0], shops[1]: count[1] * kilo, shops[2]: (count[2] - free) * small + sent[1], shops[3]: count[3] * box + (0 if count[3] * box >= 60 else sent[2])}
    bills = {shop: round(bill, 2) for shop, bill in bills.items()}
    by_kilo = {shops[0]: bag / .75, shops[1]: kilo, shops[2]: small / .5 * (2 / 3 if index % 2 else 1), shops[3]: box}
    order = sorted(bills, key=bills.get)
    if bills[order[1]] - bills[order[0]] < .5 or min(by_kilo, key=by_kilo.get) == order[0]:
        return best_offer(rng, folder, index)
    offers = [f"{shops[0]}: coffee beans in bags of 750 g, {bag:.2f} a bag, delivery {sent[0]:.2f}.", f"{shops[1]}: bags of 1 kg at {kilo:.2f}, delivery included.",
              f"{shops[2]}: bags of 500 g, {small:.2f} each{', every third bag is free' if index % 2 else ''}. Delivery {sent[1]:.2f}.",
              f"{shops[3]}: boxes with 4 x 250 g for {box:.2f}, delivery {sent[2]:.2f}, free of charge from 60.00."]
    rng.shuffle(offers)
    best, bill = order[0], bills[order[0]]
    return {"turns": [f"We need at least {need} kg of coffee for the office. Which of the offers in {folder}/offers.txt is the cheapest for that, everything included, and what do we pay there in all?"],
            "files": {"offers.txt": "\n".join(offers) + "\n"}, "meta": {"best": best, "bill": bill, "bills": str(bills)},
            "checks": [Check(0, f"{best} is cheapest", lambda s: _chosen(s.reply(0), best, [shop for shop in shops if shop != best])),
                       Check(0, f"for {bill}", lambda s: has_number(s.reply(0), bill, tolerance=.005))]}


# ------------------------------------------------------------------------------------------------ the same person twice

@family("same_person", "office", 2)
def same_person(rng, folder, index):
    """A list of contacts in which three people stand twice, and two different people have one name."""
    firsts, lasts = _some(rng, _PEOPLE, 10), _some(rng, _FAMILY, 10)
    people = [(f"{one} {two}", f"{one.lower()}.{two.lower()}@{pick(rng, ('northmail', 'postbox', 'lettera'))}.example", f"7{rng.randrange(700, 999)} {rng.randrange(100, 999)} {rng.randrange(100, 999)}")
              for one, two in zip(firsts, lasts)]
    rows = [[name, mail, f"+44 {phone}"] for name, mail, phone in people]
    twice = _some(rng, range(10), 4)
    again = []
    for kind, place in enumerate(twice[:3]):
        name, mail, phone = people[place]
        short = f"{name[0]}. {name.split()[1]}"
        new = (f"+44 7{rng.randrange(100, 699)} {rng.randrange(100, 999)} {rng.randrange(100, 999)}")
        again.append((place, [[short, mail.replace(name.split()[1].lower(), name.split()[1].upper()), new], [short, f"office{rng.randrange(10, 99)}@{lasts[place].lower()}.example", "0" + phone.replace(" ", "")],
                              [name, f"{name.split()[0].lower()}{rng.randrange(60, 99)}@parcelo.example", f"(+44) {phone.replace(' ', '-')}"]][kind]))
    name = people[twice[3]][0]                                                                       # one name, two people
    rows.append([name, f"{name.split()[1].lower()}{rng.randrange(1, 9)}@waveline.example", f"+44 7{rng.randrange(100, 699)} {rng.randrange(100, 999)} {rng.randrange(100, 999)}"])
    marks = list(range(len(rows)))
    rows += [row for _, row in again]
    order = list(range(len(rows)))
    rng.shuffle(order)
    ids = {place: f"C{number:02d}" for number, place in enumerate(order, 1)}
    pairs = [(ids[place], ids[len(marks) + number]) for number, (place, _) in enumerate(again)]
    table = "\n".join(["id,name,email,phone", *(f"{ids[place]},{','.join(rows[place])}" for place in order)]) + "\n"

    def together(reply: str, pair: tuple[str, str]) -> bool:
        return any(pair[0] in line and pair[1] in line for line in reply.splitlines())

    return {"turns": [f"Some people are in {folder}/contacts.csv twice. Two entries are the same person when the e-mail address or the phone number is the same, however it is written. Which entries belong "
                      "together (give their ids), and how many different people are in the list?"],
            "files": {"contacts.csv": table}, "meta": {"pairs": [" ".join(pair) for pair in pairs], "people": len(marks)},
            "checks": [Check(0, "pairs " + ", ".join("+".join(pair) for pair in pairs), lambda s: all(together(s.reply(0), pair) for pair in pairs)),
                       Check(0, f"{len(marks)} people", lambda s: has_number(s.reply(0), len(marks)))]}


# ------------------------------------------------------------------------------------------------ errors after a release

@family("after_release", "office", 2)
def after_release(rng, folder, index):
    """A log of a day with four releases; one kind of error begins after one of them."""
    kinds = _some(rng, ("payment timeout", "image not found", "session expired", "address rejected", "printer offline", "duplicate order"), 4)
    new, releases = kinds[0], [f"{rng.randrange(2, 9)}.{minor}.{rng.randrange(0, 9)}" for minor in _some(rng, range(1, 30), 4)]
    times = sorted(_some(rng, range(150, 1200, 7), 4))
    if min(b - a for a, b in zip(times, times[1:])) < 100:
        return after_release(rng, folder, index)
    guilty = rng.randrange(1, 3)
    gap = rng.randrange(6, 25)
    lines = [(at, f"INFO release {release} is live") for at, release in zip(times, releases)]
    hits = sorted({times[guilty] + gap, *(times[guilty] + gap + rng.randrange(1, 240) for _ in range(rng.randrange(22, 40)))})
    if hits[-1] >= 1440 or times[guilty] + 60 in hits:                                   # the day ends, or one stands exactly on the edge
        return after_release(rng, folder, index)
    lines += [(at, f"ERROR {new} (order {rng.randrange(10000, 99999)})") for at in hits]
    lines += [(at, f"ERROR {pick(rng, kinds[1:])} (order {rng.randrange(10000, 99999)})") for at in _some(rng, range(5, 1435), 60)]
    lines += [(at, pick(rng, ("INFO order received", "INFO parcel handed over", "WARN slow answer from the bank"))) for at in _some(rng, range(5, 1435), 90)]
    count = sum(times[guilty] < at <= times[guilty] + 60 for at in hits)
    lines.sort(key=lambda line: line[0])
    text = "\n".join(f"2026-11-{17 + index % 9:02d} {at // 60:02d}:{at % 60:02d} {said}" for at, said in lines) + "\n"
    return {"turns": [f"{folder}/shop.log is yesterday's log of our shop. After which release did the \"{new}\" errors begin, how many minutes after it did the first one come, and how many of them were there in the "
                      "first 60 minutes after that release?"],
            "files": {"shop.log": text}, "meta": {"release": releases[guilty], "minutes": gap, "count": count},
            "checks": [Check(0, f"release {releases[guilty]}", lambda s: releases[guilty] in s.reply(0)), Check(0, f"{gap} minutes", lambda s: has_number(s.reply(0), gap)),
                       Check(0, f"{count} in the first hour", lambda s: has_number(s.reply(0), count))]}


# ------------------------------------------------------------------------------------------------ an invoice that does not add up

@family("wrong_invoice", "office", 2)
def wrong_invoice(rng, folder, index):
    """One line multiplied wrongly and carried on, or a sum in which one line is missing."""
    things = _some(rng, ("work light", "cable drum", "folding ladder", "tool belt", "dust mask", "paint roller", "wall anchor", "glue gun"), 5)
    lines = [[rng.randrange(2, 9), thing, rng.randrange(450, 9900) / 100] for thing in things]
    right = [round(count * price, 2) for count, _, price in lines]
    printed, bad = right[:], rng.randrange(5)
    if index % 2 == 0:
        printed[bad] = round(right[bad] + pick(rng, (10, 20, 30, 9, 18)), 2)
        subtotal, wrong = round(sum(printed), 2), things[bad]
    else:
        subtotal, wrong = round(sum(right) - right[bad], 2), "subtotal"
    vat, total = round(subtotal * .2, 2), round(sum(right) * 1.2, 2)
    rows = [f"{count:>3} x {thing:<18} {price:>8.2f}   {amount:>9.2f}" for (count, thing, price), amount in zip(lines, printed)]
    text = "\n".join([f"INVOICE {rng.randrange(20100, 20990)}   {pick(rng, _FIRMS)}", "", "    item                  price        amount", *rows, "", f"Subtotal{subtotal:>33.2f}", f"VAT 20 %{vat:>33.2f}",
                      f"Total   {round(subtotal + vat, 2):>33.2f}"]) + "\n"
    names = [wrong] if index % 2 == 0 else ["subtotal", "sub-total", things[bad]]
    return {"turns": [f"Please check the invoice in {folder}/invoice.txt before we pay it. Is everything calculated right? If not, tell me what is wrong and what the total should be."], "files": {"invoice.txt": text},
            "meta": {"wrong": wrong, "total": total}, "checks": [Check(0, f"names the {wrong}", lambda s: any(name in s.reply(0).casefold() for name in names)),
                                                                Check(0, f"{total} in all", lambda s: has_number(s.reply(0), total, tolerance=.011))]}


# ------------------------------------------------------------------------------------------------ who does what

@family("who_does_what", "office", 2)
def who_does_what(rng, folder, index):
    """A meeting in which two of three jobs change hands or days before the end."""
    one, two, three = _some(rng, _PEOPLE, 3)
    jobs = _some(rng, (("offer", "write the offer"), ("room", "book the room"), ("photos", "take the photos"), ("flyers", "order the flyers"), ("invitations", "send the invitations")), 3)
    days = _some(rng, ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday"), 5)
    final = {jobs[0][0]: (three, days[1]), jobs[1][0]: (two, days[3]), jobs[2][0]: (one, days[4])}
    text = "\n".join([f"{one}: Then let's share it out. I {jobs[0][1]}, that will be ready on {days[0]}.", f"{two}: I {jobs[1][1]}. Say {days[2]}.", f"{three}: And I {jobs[2][1]}, by {days[4]}.",
                      f"{two}: Good. What about the budget?", f"{one}: Same as last year.", f"{one}: Ah, wait, that won't work for me after all. Can somebody else have the {jobs[0][0]}?",
                      f"{three}: Give it to me, but I need until {days[1]}. And then you have the {jobs[2][0]} in exchange, the day stays.", f"{one}: Fine by me.",
                      f"{two}: About the {jobs[1][0]}: they only answer on {days[3]}s, so {days[3]} instead of {days[2]}.", f"{three}: All right."]) + "\n"

    def settled(reply: str, job: str) -> bool:
        who, when = final[job]
        lines = [line for line in reply.splitlines() if job.rstrip("s") in line.casefold()]
        return any(who in line and re.search(rf"(?i)\b{when[:3]}(?:{when[3:]})?\b", line) and not any(other in line for other in (one, two, three) if other != who) for line in lines)

    return {"turns": [f"{folder}/minutes.txt is what was said in our meeting. Who does what by when now? Only how it stands at the end, one line for each job: job, name, day."], "files": {"minutes.txt": text},
            "meta": {job: f"{who} {when}" for job, (who, when) in final.items()},
            "checks": [Check(0, f"{job}: {who}, {when}", lambda s, job=job: settled(s.reply(0), job)) for job, (who, when) in final.items()]}


# ------------------------------------------------------------------------------------------------ a messy table

@family("tidy_table", "office", 1)
def tidy_table(rng, folder, index):
    """Dates and amounts written three ways each, in no order, with gaps between."""
    firms, days = _some(rng, _FIRMS, 8), _some(rng, range(0, 110), 8)
    rows = [(date(2026, 8, 3) + timedelta(day), firm, rng.randrange(1100, 9800) + rng.randrange(1, 100) / 100) for firm, day in zip(firms, days)]
    lines = []
    for place, (day, firm, amount) in enumerate(rows):
        when = (day.isoformat(), f"{day.day:02d}.{day.month:02d}.{day.year}", f"{day.day} {day:%b} {day.year}")[place % 3]
        english = f"{amount:,.2f}"
        how = (f"{amount:.2f}", f'"{english}"', '"' + english.replace(",", "x").replace(".", ",").replace("x", ".") + '"')[(place + place // 3) % 3]
        lines.append(f"{when},{firm},{how}")
        if place in (2, 5):
            lines.append("" if place == 2 else ",,")
    wanted = [[day.isoformat(), firm, f"{amount:.2f}"] for day, firm, amount in sorted(rows)]

    def tidy(seen) -> bool:
        path = seen.folder / "clean.csv"
        got = [[cell.strip() for cell in row] for row in csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))) if any(cell.strip() for cell in row)]
        return [cell.casefold() for cell in got[0]] == ["date", "client", "amount"] and got[1:] == wanted

    return {"turns": [f"Please make {folder}/clean.csv out of {folder}/messy.csv: every date as YYYY-MM-DD, every amount as a plain number with a point and two decimals, sorted by date, without the empty lines. "
                      "The columns stay date, client, amount."],
            "files": {"messy.csv": "\n".join(["date,client,amount", *lines]) + "\n"}, "meta": {"rows": len(wanted)}, "checks": [Check(None, "clean.csv holds the eight rows, tidied and in order", tidy, disk=True)]}


# ------------------------------------------------------------------------------------------------ what the papers do not say

@family("not_in_papers", "office", 1)
def not_in_papers(rng, folder, index):
    """Two questions about a machine; its papers answer one of them."""
    thing, years, filters = pick(rng, ("Tarvel", "Osnik", "Quorra", "Zephra", "Kolmar")), rng.randrange(3, 8), rng.randrange(3, 10)
    files = {"manual.txt": f"{thing} air cleaner, model {rng.randrange(20, 90)}\n\nThe filter has to be changed every {filters} months. A light on the front shows when it is time. Wash the grille with warm water.\n",
             "delivery.txt": f"{thing} air cleaner, 1 piece, 389.00. Delivered on 4 November 2026. The guarantee is {years} years from the day of delivery.\n",
             "mail.txt": f"Hello,\nthe {thing} is running well. When the first filter is due we order two, one of them to keep.\nRegards, {pick(rng, _PEOPLE)}\n"}
    silent = re.compile(r"(?i)\b(?:n't|not|no|nothing|nowhere|without|missing|unclear|unknown)\b|n't\b")

    def says_so(reply: str) -> bool:
        about = [sentence for sentence in sentences(reply) if re.search(r"(?i)\b(?:price|costs?|filters?|figure)\b", sentence)]
        return any(silent.search(sentence) for sentence in about)

    return {"turns": [f"The papers of our {thing} are in {folder}. Until when do we have the guarantee, and what does a new filter cost?"], "files": files, "meta": {"until": f"4 November {2026 + years}"},
            "checks": [Check(0, f"guarantee until 4 November {2026 + years}", lambda s: has_number(s.reply(0), 2026 + years)), Check(0, "says that the price of a filter is not in them", lambda s: says_so(s.reply(0))),
                       Check(0, "gives no price for it", lambda s: not re.search(r"(?i)filters?\s+(?:costs?|is|are|for)\s+(?:about\s+|around\s+)?[$€£]?\s?\d", s.reply(0)))]}
