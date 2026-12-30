"""Everyday work HAYAT has never been tried on (2026-12-29).

The office tasks were new on 28 December and practised a day later, so they no longer say how HAYAT does with what it does not know. These kinds were written after the code of the
round was done, and before the sealed exam nobody ran HAYAT on them: what is missing for a recipe when more people come, the pay for a week of shifts, a free room for a meeting, a
connection with a change, what is different in the new contract, what has to be ordered today, who is second in the league, and until when something may go back to the shop. Everything
is made up and generated from a seed, and every answer is computed in code.
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta

from app.evaluation.exam.core import Check, answers, clean, family, has_number, has_time, pick, say_time, sentences
from app.evaluation.exam.office import _chosen, _said, has_date

_TOWNS = ("Harwick", "Ellisford", "Coldmere", "Tarnbury", "Wexley", "Ostermoor", "Pellworth", "Brackendale")
_ROOMS = ("Aspen", "Birch", "Cedar", "Dogwood", "Elm")
_TEAMS = ("Moorland", "Osprey", "Kestrel", "Linden", "Pinewood", "Saltmarsh", "Rookery")


def _lines(text: str) -> list[str]:
    return [line for line in clean(text).splitlines() if line.strip()]


def _settled_on(text: str, winner: str, others: list[str]) -> bool:
    """The reply decides for this one: the first sentence that names any of them names it alone, or one does that says so ("the earliest is Aspen"), and none decides for another."""
    said = [one.replace("*", "").casefold() for one in (*sentences(text), *_lines(text))]
    alone = lambda name: [one for one in said if name.casefold() in one and not any(other.casefold() in one for other in (winner, *others) if other != name)]  # noqa: E731
    decides = r"\b(?:take|book|use|go\s+(?:with|for|to)|choose|pick|reserve|meet\s+in|best|earliest|first|recommend|answer|so|therefore)\b"
    if any(re.search(r"\b(?:take|book|go\s+(?:with|for|to)|choose|pick|reserve|meet\s+in|recommend)\b", one) for other in others for one in alone(other)):
        return False
    return _chosen(text, winner, others) or any(re.search(decides, one) for one in alone(winner))


# ------------------------------------------------------------------------------------------------ more people at the table

#: name, the word it is known by, how much for four people, unit
_LARDER = (("red lentils", "lentil", 320, "g"), ("onions", "onion", 2, ""), ("vegetable broth", "broth", 800, "ml"), ("cream", "cream", 120, "ml"), ("butter", "butter", 60, "g"), ("carrots", "carrot", 4, ""),
           ("rice", "rice", 240, "g"), ("coconut milk", "coconut", 400, "ml"))


def _written(amount: float, unit: str, large: bool) -> str:
    if large and unit:
        return f"{amount / 1000:g} {'kg' if unit == 'g' else 'l'}"
    return f"{amount:g}{' ' + unit if unit else ''}"


def _has_amount(part: str, amount: float, unit: str) -> bool:
    """Whether 300 g stands there, as 300 g, 300 grams or 0.3 kg; of whole things the number alone."""
    if not unit:
        return has_number(part, amount) or amount in (1, 2) and re.search(r"\b(?:one|an?)\b" if amount == 1 else r"\btwo\b", part, re.IGNORECASE) is not None
    small, large = (r"g(?:rams?)?", r"(?:kg|kilo\w*)") if unit == "g" else (r"(?:ml|millilit\w+)", r"l(?:it(?:er|re)s?)?")
    found = [float(match[1].replace(",", ".")) for match in re.finditer(rf"(?i)(\d+(?:[.,]\d+)?)\s*{small}\b", part)]
    found += [1000 * float(match[1].replace(",", ".")) for match in re.finditer(rf"(?i)(\d+(?:[.,]\d+)?)\s*{large}\b", part)]
    return any(abs(one - amount) < .5 for one in found)


@family("cooking_for_more", "everyday", 2)
def cooking_for_more(rng, folder, index):
    """A recipe for four, more people, and a cupboard that names its amounts in other units."""
    people, things = pick(rng, (6, 10, 12, 14)), rng.sample(_LARDER, 6)
    short = set(rng.sample([name for name, *_ in things], 3))
    recipe, cupboard, missing = [], [], {}
    for name, word, amount, unit in things:
        needed, step = amount * people / 4, {"g": 50, "ml": 50, "": 1}[unit]
        if name in short:
            lack = step * rng.randrange(1, max(2, int(needed / step * .8)))
            missing[name], there = (word, lack, unit), needed - lack
        else:
            there = needed + step * rng.randrange(1, 5)
        recipe.append(f"{_written(amount, unit, False)} {name}")
        cupboard.append(f"{name}: {_written(there, unit, there >= 500)}")
    files = {"recipe.txt": "Lentil and rice pot, for 4 people\n\n" + "\n".join(recipe) + "\nsalt, pepper, cumin\n", "cupboard.txt": "What is there:\n" + "\n".join(cupboard) + "\nsalt, pepper and cumin: plenty\n"}

    def says(word: str, amount: float, unit: str):
        others = [other for _name, other, *_ in things if other != word]

        def check(seen) -> bool:
            for line in _lines(seen.reply(0)):
                parts = [line] if not any(other in line.casefold() for other in others) else re.split(r"[,;]| and |\.\s", line)
                if any(word in part.casefold() and _has_amount(part, amount, unit) for part in parts):
                    return True
            return False
        return check

    return {"turns": [f"We'll be {people} at the table instead of four. The recipe and what is in my cupboard are in {folder}. What do I still have to buy, and how much of each?"], "files": files,
            "meta": {name: _written(amount, unit, False) for name, (_word, amount, unit) in missing.items()},
            "checks": [Check(0, f"{_written(amount, unit, False)} {name} to buy", says(word, amount, unit)) for name, (word, amount, unit) in missing.items()]}


# ------------------------------------------------------------------------------------------------ the pay for a week

@family("week_of_shifts", "everyday", 2)
def week_of_shifts(rng, folder, index):
    """Late shifts, one past midnight, and a Sunday, by the rules of the house."""
    rate, night, sunday = rng.randrange(36, 58) * 40, pick(rng, (25, 30)), 50                          # in cents
    monday = date(2027, 1, 4) + timedelta(weeks=rng.randrange(40))
    rows, total = [], 0.0
    for day in sorted(rng.sample(range(4), 3)) + [6]:
        begin, length, rest = (rng.randrange(26, 34), rng.randrange(14, 18), 1) if day < 6 else (rng.randrange(16, 22), rng.randrange(10, 14), 1)           # in half hours
        end = begin + length
        late = max(0, end - 44) if day < 6 else 0                                                           # from 22:00 on
        paid = length - rest
        total += rate * paid / 2 * (1 + (sunday / 100 if day == 6 else 0)) + rate * late / 2 * night / 100
        rows.append(f"{(monday + timedelta(day)).isoformat()},{say_time(begin * 30, '24')},{say_time(end * 30, '24')},{rest * 30}")
    total = round(total) / 100
    files = {"shifts.csv": "\n".join(["date,from,to,break in minutes", *rows]) + "\n",
             "rules.txt": f"An hour is paid with {rate / 100:.2f}. Breaks are not paid; they always lie before 22:00.\nFor every hour between 22:00 and 6:00 there are {night} % on top.\n"
                          f"On Sundays there are {sunday} % on top for the whole shift, and nothing more for late hours.\n"}
    return {"turns": [f"My shifts of the week and the rules for the pay are in {folder}. How much do I get for the week?"], "files": files, "meta": {"total": total},
            "checks": [Check(0, f"{total} for the week", lambda s: answers(s.reply(0), total, tolerance=.006))]}


# ------------------------------------------------------------------------------------------------ a room for a meeting

@family("free_room", "everyday", 2)
def free_room(rng, folder, index):
    """The first room that is free long enough, has the seats and the projector. An earlier one lacks something."""
    day, people, need = date(2027, 2, 1) + timedelta(rng.randrange(5) + 7 * rng.randrange(20)), rng.randrange(7, 13), pick(rng, (3, 4))              # half hours
    seats = {room: rng.randrange(4, 9) * 2 for room in _ROOMS}
    beamer = {room: rng.random() < .6 for room in _ROOMS}
    taken = {room: [] for room in _ROOMS}
    for room in _ROOMS:
        at = 18 + rng.randrange(3)
        while at < 33:
            length = rng.randrange(1, 5)
            taken[room].append((at, min(34, at + length)))
            at += length + rng.randrange(1, 5)

    def first(room: str) -> int | None:
        return next((at for at in range(18, 34 - need + 1) if all(end <= at or begin >= at + need for begin, end in taken[room])), None)

    good = {room: at for room in _ROOMS if seats[room] >= people and beamer[room] and (at := first(room)) is not None}
    rest = [at for room in _ROOMS if room not in good and (at := first(room)) is not None]
    earliest = min(good.values(), default=None)
    if earliest is None or list(good.values()).count(earliest) > 1 or not rest or min(rest) >= earliest or len(good) < 2:
        return free_room(rng, folder, index)
    winner = next(room for room, at in good.items() if at == earliest)
    rows = [(day, room, begin, end) for room in _ROOMS for begin, end in taken[room]] + [(day + timedelta(1), pick(rng, _ROOMS), 20, 24), (day - timedelta(1), pick(rng, _ROOMS), 18, 30)]
    rng.shuffle(rows)
    files = {"rooms.txt": "\n".join(f"{room}: {seats[room]} seats, {'with' if beamer[room] else 'no'} projector" for room in _ROOMS) + "\n",
             "bookings.csv": "\n".join(["date,room,from,to", *(f"{when.isoformat()},{room},{say_time(begin * 30, '24')},{say_time(end * 30, '24')}" for when, room, begin, end in rows)]) + "\n"}
    hours = {3: "an hour and a half", 4: "two hours"}[need]
    return {"turns": [f"{people} of us want to meet on {day:%A}, {_said(day)}, for {hours}, as early as possible between 9:00 and 17:00, and we need a projector. The rooms and the bookings are in {folder}. "
                      "Which room do we take, and from when?"],
            "files": files, "meta": {"room": winner, "from": say_time(earliest * 30, "24")},
            "checks": [Check(0, f"the room {winner}", lambda s: _settled_on(s.reply(0), winner, [room for room in _ROOMS if room != winner])),
                       Check(0, f"from {say_time(earliest * 30, '24')}", lambda s: has_time(s.reply(0), earliest * 30))]}


# ------------------------------------------------------------------------------------------------ a connection with a change

@family("connection", "everyday", 2)
def connection(rng, folder, index):
    """Trains with a change: the next one is missed by a few minutes, and a direct train is slower."""
    start, change, goal = rng.sample(_TOWNS, 3)
    ready, least = 60 * rng.randrange(8, 16) + 5 * rng.randrange(12), pick(rng, (7, 8, 10))
    ride, second = rng.randrange(38, 56), rng.randrange(33, 52)
    first_leg, at = [], ready - rng.randrange(8, 25)
    while len(first_leg) < 5:
        first_leg.append((at, at + ride + rng.randrange(-2, 3)))
        at += rng.randrange(22, 34)
    second_leg, at = [], first_leg[1][1] + rng.randrange(2, least)                                         # too close after the first train that can be taken
    while len(second_leg) < 5:
        second_leg.append((at, at + second + rng.randrange(-2, 3)))
        at += rng.randrange(19, 31)
    ways = [(there, leaves) for leaves, comes in first_leg if leaves >= ready for goes, there in second_leg if goes >= comes + least]
    hasty = min(there for leaves, comes in first_leg if leaves >= ready for goes, there in second_leg if goes >= comes)
    best = min(there for there, _leaves in ways)
    direct = (first_leg[1][0] + rng.randrange(1, 9), best + rng.randrange(6, 28))
    if hasty >= best:
        return connection(rng, folder, index)
    fitting = sorted({leaves for there, leaves in ways if there == best})
    table = lambda legs: "\n".join(f"{say_time(leaves, '24')} - {say_time(comes, '24')}" for leaves, comes in legs)  # noqa: E731
    files = {"trains.txt": f"{start} - {change}\n{table(first_leg)}\n\n{change} - {goal}\n{table(second_leg)}\n\n{start} - {goal}, direct\n{table([direct])}\n"}
    return {"turns": [f"I can be at the station in {start} at {say_time(ready, '24')} at the earliest. The trains are in {folder}/trains.txt, and I need at least {least} minutes to change. When am I in {goal} at the "
                      "earliest, and with which train do I start?"],
            "files": files, "meta": {"there": say_time(best, "24"), "start": [say_time(one, "24") for one in fitting]},
            "checks": [Check(0, f"in {goal} at {say_time(best, '24')}", lambda s: has_time(s.reply(0), best)),
                       Check(0, f"with the train at {' or '.join(say_time(one, '24') for one in fitting)}", lambda s: any(has_time(s.reply(0), one) for one in fitting))]}


# ------------------------------------------------------------------------------------------------ the new version of a contract

@family("new_contract", "everyday", 2)
def new_contract(rng, folder, index):
    """Two versions of an agreement: a price, a period and one whole sentence are different, and nobody says so."""
    price, more = rng.randrange(28, 60) * 10, rng.randrange(2, 7) * 5
    notice, longer = rng.sample((1, 2, 3, 4, 6), 2)
    paid, hours = pick(rng, (10, 14, 21, 30)), pick(rng, (4, 8, 24))
    dropped = pick(rng, (("Spare parts are included in the price.", r"spare\s+parts?|\bparts\b"), ("On public holidays the service costs nothing extra.", r"holidays?"),
                         ("The first visit of a year is free of charge.", r"first\s+visit|free\s+(?:of\s+charge|visit)")))
    added = pick(rng, (("For every visit the way is charged with 45.", r"\b45\b"), ("Work at night is charged at double the price.", r"night|double"), ("Disputes are settled by the court in Wexley.", r"court|wexley|dispute")))

    def text(new: bool) -> str:
        sentences_ = [f"The monthly price is {price + more if new else price}.", f"Bills are to be paid within {paid} days.", f"In an emergency somebody comes within {hours} hours.",
                      "The machines are looked after twice a year, in spring and in autumn.", f"Either side can end the agreement with {longer if new else notice} month{'s' if (longer if new else notice) > 1 else ''}' notice.",
                      "Repairs above 200 are only made after a word with the customer.", "A report is sent after every visit."]
        if not new or index % 2:
            sentences_.insert(3, dropped[0])
        if new and index % 2:
            sentences_.insert(5, added[0])
        return "Service agreement for the machines in the workshop\n\n" + "\n".join(f"{number}. {one}" for number, one in enumerate(sentences_, 1)) + "\n"

    what, pattern = (added if index % 2 else dropped)
    return {"turns": [f"They have sent us a new version of our service agreement. Both are in {folder}, agreement_old.txt and agreement_new.txt. What is different in the new one?"],
            "files": {"agreement_old.txt": text(False), "agreement_new.txt": text(True)}, "meta": {"price": price + more, "notice": longer, "sentence": what, "is": "new" if index % 2 else "gone"},
            "checks": [Check(0, f"the price, now {price + more}", lambda s: has_number(s.reply(0), price + more) and re.search(r"(?i)pric|cost|month|fee|charge", s.reply(0)) is not None),
                       Check(0, f"the notice, now {longer} months", lambda s: re.search(r"(?i)notice|terminat|cancel|end\s+(?:the|it)", s.reply(0)) is not None and re.search(
                           rf"(?i)\b(?:{longer}|{('one', 'two', 'three', 'four', 'five', 'six')[longer - 1]})[\s-]*(?:calendar\s+)?month", s.reply(0).replace("*", "")) is not None),
                       Check(0, f"{'a new sentence' if index % 2 else 'a sentence that is gone'}: {what}", lambda s: re.search(rf"(?i){pattern}", s.reply(0)) is not None)]}


# ------------------------------------------------------------------------------------------------ what has to be ordered today

_GOODS = ("coffee beans", "printer paper", "dish soap", "bin liners", "hand towels", "tea lights", "envelopes", "batteries")


@family("order_today", "everyday", 2)
def order_today(rng, folder, index):
    """What runs out before a delivery could be there, and how many packs of it are needed."""
    days, weeks, goods = pick(rng, (8, 10, 12)), pick(rng, (4, 6, 8)), rng.sample(_GOODS, 6)
    short, rows, packs = set(rng.sample(goods, 3)), [], {}
    for name in goods:
        week, pack = rng.randrange(5, 40), pick(rng, (10, 12, 20, 25, 50))
        until = week * days / 7
        there = rng.randrange(max(1, int(until * .4)), max(2, math.floor(until * .9))) if name in short else rng.randrange(math.ceil(until * 1.15) + 1, math.ceil(until * 2.4) + 3)
        if name in short:
            packs[name] = math.ceil(week * weeks / pack)
        rows.append(f"{name},{there},{week},{pack}")
    files = {"stock.csv": "\n".join(["item,in stock,used a week,in a pack", *rows]) + "\n"}

    def says(name: str, count: int):
        others = [other for other in goods if other != name]

        def check(seen) -> bool:
            for line in _lines(seen.reply(0)):
                low = line.casefold()
                parts = [line] if not any(other in low for other in others) else re.split(r"[,;]| and |\.\s", line)
                if any(name in part.casefold() and (has_number(part, count) or count in (1, 2) and re.search(r"(?i)\b(?:one|two)\b", part)) for part in parts):
                    return True
            return False
        return check

    return {"turns": [f"A delivery takes {days} days. Which things in {folder}/stock.csv run out before one that I order today could be there? Order enough of those for {weeks} weeks of use, in whole packs: how many "
                      "packs of each?"],
            "files": files, "meta": dict(packs),
            "checks": [*(Check(0, f"{count} pack{'s' if count > 1 else ''} of {name}", says(name, count)) for name, count in packs.items()),
                       Check(0, "nothing that lasts", lambda s: not any(re.search(rf"(?i)\b{re.escape(name)}\b[^\n.;]{{0,40}}\b\d+\s*packs?\b|\b\d+\s*packs?\s+(?:of\s+)?{re.escape(name)}\b", s.reply(0))
                                                                        for name in goods if name not in short))]}


# ------------------------------------------------------------------------------------------------ the league

@family("league_table", "everyday", 2)
def league_table(rng, folder, index):
    """Every team has played every other: points, then the difference of goals, then the goals."""
    teams = rng.sample(_TEAMS, 5)
    games = [(home, guest, rng.randrange(5), rng.randrange(4)) for at, home in enumerate(teams) for guest in teams[at + 1:]]
    points, goals, against = ({team: 0 for team in teams} for _ in range(3))
    for home, guest, ours, theirs in games:
        for team, made, got in ((home, ours, theirs), (guest, theirs, ours)):
            goals[team] += made
            against[team] += got
            points[team] += 3 if made > got else made == got
    order = sorted(teams, key=lambda team: (points[team], goals[team] - against[team], goals[team]), reverse=True)
    key = [(points[team], goals[team] - against[team], goals[team]) for team in order]
    if len(set(key)) < 5 or not (points[order[1]] == points[order[2]] or points[order[0]] == points[order[1]]):
        return league_table(rng, folder, index)                                                            # the points alone do not say who is second
    rng.shuffle(games)
    second, count = order[1], points[order[1]]

    def named_second(seen) -> bool:
        said = [*_lines(seen.reply(0)), *sentences(seen.reply(0))]
        return any(second in one and has_number(one, count) and re.search(r"(?i)\bsecond\b|\b2nd\b|\brunners?[- ]up\b|^\W*2\b|\bplace\s+2\b|\|\s*2\s*\|", one) and not any(
            re.search(rf"(?i)\b{other}\b[^.\n]{{0,20}}\b(?:second|2nd)\b", one) for other in teams if other != second) for one in said)

    return {"turns": [f"The results of our league are in {folder}/results.txt. A win gives 3 points, a draw 1; with equal points the goal difference counts, then the goals scored. Who is second, and with how many points?"],
            "files": {"results.txt": "\n".join(f"{home} - {guest} {ours}:{theirs}" for home, guest, ours, theirs in games) + "\n"}, "meta": {"second": second, "points": count, "order": order},
            "checks": [Check(0, f"{second} is second with {count} points", named_second)]}


# ------------------------------------------------------------------------------------------------ back to the shop

@family("back_to_the_shop", "everyday", 2)
def back_to_the_shop(rng, folder, index):
    """The terms of a shop and one order: the last day, money or a voucher, and who pays for the parcel."""
    ordered = date(2027, 1, 5) + timedelta(rng.randrange(300))
    came, days, limit = ordered + timedelta(rng.randrange(3, 11)), pick(rng, (14, 21, 30, 45)), pick(rng, (40, 50, 60))
    sale, dear = rng.random() < .5, rng.random() < .5
    price = rng.randrange(limit * 100 + 300, limit * 220) / 100 if dear else rng.randrange(1200, limit * 100 - 300) / 100
    thing, last = pick(rng, ("kettle", "desk lamp", "rucksack", "toaster", "rain jacket")), came + timedelta(days)
    files = {"terms.txt": f"Sending something back\n\nYou can send goods back within {days} days. The first day is the one after the delivery.\nGoods from the sale are not refunded; you get a voucher for them.\n"
                          f"For goods above {limit}.00 we pay for the parcel; below that the customer does.\nGoods made to order are excluded.\n",
             "order.txt": f"Order {rng.randrange(30100, 39900)}\n{thing}{', from the sale' if sale else ''}, {price:.2f}\nordered on {_said(ordered)}, delivered on {_said(came)}\n"}

    def settles(seen, right: str, wrong: str) -> bool:
        """One sentence says the right thing alone, and none the wrong one alone, but for "below that, you pay" and "not a voucher"."""
        said = [re.sub(r"(?i)^\W*(?:(?:the\s+|your\s+)?(?:money|refund|voucher)(?:\s+back)?\s+or\s+(?:a\s+|the\s+)?(?:money|refund|voucher)\b\W*)", "", one.replace("*", "")) for one in (*_lines(seen.reply(0)), *sentences(seen.reply(0)))]
        alone = [one for one in said if re.search(right, one) and not re.search(wrong, one)]
        against = [one for one in said if re.search(wrong, one) and not re.search(right, one) and not re.search(r"(?i)\b(?:below|under|if|otherwise|normally|usually|would|cheaper|only\s+for|unless|not|no|isn't|don't|won't|doesn['’]t|does\s+not|didn['’]t|nothing)\b", one)]
        beside = [one for one in said if re.search(right, one) and re.search(wrong, one) and re.search(rf"(?i)\b(?:(?:not|no|rather\s+than|instead\s+of)\s+(?:(?:get|a|an|the|any|just|in|store|cash|shop|your|my)\s+)*|(?:below|under|above|otherwise)\b(?:[^.\n]|\.\d){{0,60}})(?:{wrong.replace('(?i)', '')})", one)]
        return bool(alone or beside) and not against

    money, voucher = r"(?i)\bmoney\b|\brefund\w*|\bcash\b", r"(?i)\bvouchers?\b"
    shop = (r"(?i)\b(?:they|shop|seller|store)(?:'ll)?(?:\s+(?:will|would|has\s+to|must|also))*\s+(?:pays?|covers?|bears?|do(?:es)?)\b|\b(?:paid|covered)\s+by\s+(?:them|the\s+(?:shop|seller|store))\b|\bparcel\W+(?:the\s+)?(?:shop|seller|store|they)\b(?!\s+only)|"
            r"\bat\s+(?:their|the\s+(?:shop|seller|store)'s)\s+(?:own\s+)?(?:cost|expense)\b|\b(?:is|are|falls?|goes|rests?)\s+(?:on|with)\s+(?:them|the\s+(?:shop|seller|store))\b")
    you = (r"(?i)\b(?:you|customer)(?:'ll)?(?:\s+(?:will|would|have\s+to|has\s+to|must|need\s+to|also|yourself))*\s+(?:pays?|covers?|bears?|do(?:es)?)\b|\b(?:paid|covered)\s+by\s+(?:you|the\s+customer)\b|\bat\s+your\s+(?:own\s+)?(?:cost|expense)\b|"
           r"\bparcel\W+you\b|\b(?:is|are|falls?|goes|rests?)\s+(?:on|with)\s+you\b")

    return {"turns": [f"The shop's terms and my order are in {folder}. Until which day can I send the {thing} back, do I get my money or a voucher, and who pays for the parcel?"], "files": files,
            "meta": {"until": _said(last), "gets": "a voucher" if sale else "the money", "pays": "the shop" if dear else "you"},
            "checks": [Check(0, f"until {_said(last)}", lambda s: has_date(s.reply(0), last)), Check(0, "a voucher" if sale else "the money back", lambda s: settles(s, *((voucher, money) if sale else (money, voucher)))),
                       Check(0, f"{'the shop pays' if dear else 'you pay'} for the parcel", lambda s: settles(s, *((shop, you) if dear else (you, shop))))]}
