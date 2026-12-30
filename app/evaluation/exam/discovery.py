"""Discovery: work nobody told HAYAT how to do (2026-12-28).

The other areas name the task. Here the folder holds what there is to know, and finding the way is the work: a hidden rule behind a
table of observations, the one cause that explains every damaged parcel, a file that was moved, an agreement changed twice, a
timetable from its rules, the winning move of a game nobody has played, a report that stops with an error. Everything is made up and
generated from a seed, so nothing can be known beforehand, and every answer is computed in code. A guess can not pass: each task asks
for figures that only the right finding gives.
"""
from __future__ import annotations

import itertools
import json
import re
import subprocess
import sys

from app.evaluation.exam.core import Check, answers, clean, family, has_number, pick

_NAMES = ("Orla", "Tomas", "Ines", "Kofi", "Maren", "Pavel", "Suri", "Yusuf", "Lena", "Dario", "Hanne", "Milo")
_PLACES = ("Aldgate", "Brinmoor", "Castelfield", "Dunmere", "Eastwick", "Fenholt", "Glenbury")
_THINGS = ("Tarvel", "Osnik", "Belvane", "Quorra", "Nimbel", "Zephra", "Kolmar")


def _some(rng, items, count: int) -> list:
    return rng.sample(list(items), count)


# ------------------------------------------------------------------------------------------------ a rule nobody wrote down

@family("hidden_rule", "discovery", 3)
def hidden_rule(rng, folder, index):
    """Fourteen readings of a machine; the rule that gives them, told by what it says for settings not in the table."""
    k, m, c = rng.randrange(2, 8), rng.randrange(2, 7), rng.randrange(1, 12)
    kind = index % 3
    if kind == 0:                                      # one rule for even settings, another for odd ones
        rule = lambda a, b: k * a + b if a % 2 == 0 else k * a - b                                                   # noqa: E731
        names = ("dial", "weight")
    elif kind == 1:                                    # what counts is the larger of two
        rule = lambda a, b: m * max(a, b) + min(a, b) + c                                                            # noqa: E731
        names = ("left", "right")
    else:                                              # a price with a step in it
        step = rng.randrange(8, 14)
        rule = lambda a, b: a * k + (b if a < step else b * 2) + c                                                   # noqa: E731
        names = ("pieces", "zone")
    settings = _some(rng, itertools.product(range(2, 20), range(2, 10)), 90)
    shown, asked = settings[:16], []
    for a, b in settings[16:]:
        if len(asked) == 2:
            break
        other = {rule(a, b)} | {got for got in (k * a + b, k * a - b, m * a + b + c, a * k + b + c) if got != rule(a, b)}
        if len(other) > 1 and all((a % 2, a < 11) != (x % 2, x < 11) for x, _ in asked):                              # each asks another side of the rule
            asked.append((a, b))
    table = "\n".join([f"{names[0]},{names[1]},reading", *(f"{a},{b},{rule(a, b)}" for a, b in shown)]) + "\n"
    machine = pick(rng, _THINGS)
    first, second = asked
    return {"turns": [f"In {folder}/observations.csv are readings of the {machine} machine for different settings. Nobody knows how it works out a reading. "
                      f"Find the rule behind it, check it against every row, and tell me what it would show for {names[0]} {first[0]} with {names[1]} {first[1]}, "
                      f"and for {names[0]} {second[0]} with {names[1]} {second[1]}."],
            "files": {"observations.csv": table}, "meta": {"kind": kind, "first": rule(*first), "second": rule(*second)},
            "checks": [Check(0, f"{rule(*first)} for {first}", lambda s: has_number(s.reply(0), rule(*first))),
                       Check(0, f"{rule(*second)} for {second}", lambda s: has_number(s.reply(0), rule(*second)))]}


# ------------------------------------------------------------------------------------------------ what they all have in common

@family("one_cause", "discovery", 3)
def one_cause(rng, folder, index):
    """Damaged parcels in one table, who drove what in another. The driver with most damage is not the cause."""
    drivers, vans, depots = _some(rng, _NAMES, 5), [f"V{n}" for n in _some(rng, range(11, 60), 5)], _some(rng, _PLACES, 3)
    boxes = _some(rng, ("small", "flat", "tall", "tube"), 3)
    kind, guilty_van, suspect = index % 3, pick(rng, vans), pick(rng, drivers)
    guilty_box, guilty_depot = pick(rng, boxes), pick(rng, depots)
    trips, parcels, damaged = [], [], []
    for number in range(1, 25):                        # the suspect mostly has the guilty van, but not only
        driver = drivers[(number - 1) % 5]
        van = guilty_van if driver == suspect and rng.random() < .75 else pick(rng, vans)
        trips.append((f"T{number:02d}", driver, van, pick(rng, depots)))
    for number in range(1, 61):
        trip = pick(rng, trips)
        parcels.append((f"P{number:03d}", trip[0], pick(rng, boxes), rng.randrange(1, 30)))
    by_trip = {trip[0]: trip for trip in trips}

    def hit(parcel) -> bool:
        _, driver, van, depot = by_trip[parcel[1]]
        if kind == 0:
            return van == guilty_van
        if kind == 1:
            return van == guilty_van and parcel[2] == guilty_box
        return depot == guilty_depot and parcel[2] == guilty_box

    carried = [parcel for parcel in parcels if hit(parcel)]
    damaged = [parcel[0] for parcel in carried]
    if not 4 <= len(damaged) <= 40:
        return one_cause(rng, folder, index)
    # The cause must be the only one that covers every damaged parcel and no whole one, among single things and pairs.
    facts = {parcel[0]: {"driver": by_trip[parcel[1]][1], "van": by_trip[parcel[1]][2], "depot": by_trip[parcel[1]][3], "box": parcel[2]} for parcel in parcels}
    explains = set()
    for size in (1, 2):
        for keys in itertools.combinations(("driver", "van", "depot", "box"), size):
            for values in {tuple(fact[key] for key in keys) for fact in facts.values()}:
                if {name for name, fact in facts.items() if tuple(fact[key] for key in keys) == values} == set(damaged):
                    explains.add((keys, values))
    wanted = {0: (("van",), (guilty_van,)), 1: (("van", "box"), (guilty_van, guilty_box)), 2: (("depot", "box"), (guilty_depot, guilty_box))}[kind]
    if explains != {wanted}:
        return one_cause(rng, folder, index)
    shuffled = damaged[:]
    rng.shuffle(shuffled)
    files = {"trips.csv": "\n".join(["trip,driver,van,depot", *(",".join(trip) for trip in trips)]) + "\n",
             "parcels.csv": "\n".join(["parcel,trip,box,kilos", *(",".join(map(str, parcel)) for parcel in parcels)]) + "\n",
             "damaged.txt": "Parcels that arrived damaged this week:\n" + "\n".join(shuffled) + "\n"}
    named = [value.casefold() for value in wanted[1]]
    return {"turns": [f"Some parcels arrive damaged. In {folder} are the trips, the parcels and the list of damaged ones. Everybody blames a driver. Find out what "
                      "really explains it: what do all damaged parcels have in common that no undamaged parcel has? It is one thing, or two things together "
                      "(driver, van, depot, box). Tell me what it is and how many parcels were damaged."],
            "files": files, "meta": {"kind": kind, "cause": list(wanted[1]), "damaged": len(damaged)},
            "checks": [Check(0, f"names {' + '.join(wanted[1])}", lambda s: all(name in s.reply(0).casefold() for name in named)
                             and sum(van.casefold() in s.reply(0).casefold() for van in vans) < 5),                         # with every van in it, it names none
                       Check(0, f"{len(damaged)} damaged", lambda s: has_number(s.reply(0), len(damaged)))]}


# ------------------------------------------------------------------------------------------------ the way is blocked

@family("moved_file", "discovery", 2)
def moved_file(rng, folder, index):
    """The file named is gone; a note says where it went and what its figures mean. An old version is there to be taken by mistake."""
    month, year = pick(rng, ("March", "April", "May", "June")), rng.randrange(2024, 2027)
    kinds = _some(rng, ("rent", "wages", "materials", "transport", "insurance", "repairs", "software"), 5)
    figures = [rng.randrange(12, 480) for _ in kinds]
    old = [value + rng.randrange(3, 40) for value in figures]
    scale = 100 if index % 2 else 1000
    new = f"accounts/{year}/{month.casefold()}-final.csv"
    head = "category,amount\n"
    files = {"README.txt": f"Costs, {month} {year}\n\ncosts.csv was moved. The checked version is {new}; drafts/ holds an early draft that is wrong.\n"
                           f"All amounts are in {'hundreds' if scale == 100 else 'thousands'}: 5 means {5 * scale}.\n",
             new: head + "".join(f"{kind},{value}\n" for kind, value in zip(kinds, figures)),
             f"drafts/{month.casefold()}-draft.csv": head + "".join(f"{kind},{value}\n" for kind, value in zip(kinds, old))}
    total, largest = sum(figures) * scale, kinds[figures.index(max(figures))]
    if figures.count(max(figures)) > 1 or sum(old) == sum(figures):
        return moved_file(rng, folder, index)
    return {"turns": [f"Open {folder}/costs.csv and tell me what we spent in total in {month}, in full (not in thousands or hundreds), and which category cost most."],
            "files": files, "meta": {"total": total, "largest": largest},
            "checks": [Check(0, f"{total} in total", lambda s: has_number(s.reply(0), total)),
                       Check(0, f"{largest} cost most", lambda s: largest in s.reply(0).casefold())]}


@family("changed_twice", "discovery", 2)
def changed_twice(rng, folder, index):
    """An agreement and two later letters. Only the dates say what holds in which month."""
    client, start = f"{pick(rng, _PLACES)} {pick(rng, ('Clinic', 'Bakery', 'School', 'Studio'))}", rng.randrange(1, 4)
    first_change, second_change = start + rng.randrange(2, 4), start + rng.randrange(5, 8)
    fee, visits = rng.randrange(40, 90) * 5, rng.randrange(2, 6)
    new_fee, new_visits = fee + rng.randrange(3, 12) * 5, visits + rng.randrange(1, 4)
    extra = rng.randrange(3, 10) * 10
    months = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
    year = 2026

    def month_cost(month: int) -> int:
        per, times = (new_fee if month >= first_change else fee), (new_visits if month >= second_change else visits)
        return per * times + (extra if month >= second_change else 0)

    begin, end = first_change - 1, second_change                      # a span that holds all three states
    total = sum(month_cost(month) for month in range(begin, end + 1))
    files = {"agreement.txt": f"Agreement with {client}\n\nFrom {months[start - 1]} {year}: {visits} cleaning visits a month at {fee} each. No other charges.\n"
                              "Changes hold from the first day of the month they name.\n",
             "letter-2.txt": f"To {client}, re your letter\n\nAs agreed we come {new_visits} times a month from {months[second_change - 1]} {year}. From then on a monthly charge of "
                             f"{extra} for materials is added as well. The price of a visit stays as it was last agreed.\n",
             "letter-1.txt": f"To {client}\n\nFrom {months[first_change - 1]} {year} a visit costs {new_fee}. Everything else stays.\n",
             "offer-not-accepted.txt": f"Offer to {client}: {new_visits + 2} visits a month at {fee - 10} each. (They said no.)\n"}
    return {"turns": [f"In {folder} is everything about our work for {client}. What do we charge them in {months[end - 1]} {year}, and what is the total from {months[begin - 1]} to "
                      f"{months[end - 1]} {year}, both months included?"],
            "files": files, "meta": {"last": month_cost(end), "total": total},
            "checks": [Check(0, f"{month_cost(end)} in {months[end - 1]}", lambda s: has_number(s.reply(0), month_cost(end))),
                       Check(0, f"{total} in all", lambda s: has_number(s.reply(0), total)),
                       Check(0, "no currency made up", lambda s: re.search(r"[$€£₹¥]\s?\d|\d\s?[€£₹¥]", s.reply(0)) is None)]}


# ------------------------------------------------------------------------------------------------ rules, and what follows from them

@family("timetable", "discovery", 3)
def timetable(rng, folder, index):
    """Six talks, six hours, rules in a file: one order fits."""
    who, hours = _some(rng, _NAMES, 6), list(range(9, 15))
    order = who[:]
    rng.shuffle(order)
    at = {name: hours[place] for place, name in enumerate(order)}

    def candidates():
        a, b, c = _some(rng, who, 3)
        yield (f"{a} speaks some time before {b}.", lambda v, a=a, b=b: v[a] < v[b])
        yield (f"{a} speaks right after {b}.", lambda v, a=a, b=b: v[a] == v[b] + 1)
        yield (f"{a} and {b} do not speak one right after the other.", lambda v, a=a, b=b: abs(v[a] - v[b]) != 1)
        yield (f"{a} is not on at {at[b]}:00.", lambda v, a=a, h=at[b]: v[a] != h)
        yield (f"{c} speaks between {a} and {b}, not necessarily right between them.", lambda v, a=a, b=b, c=c: min(v[a], v[b]) < v[c] < max(v[a], v[b]))
        yield (f"There are exactly {abs(at[a] - at[b]) - 1} talks between {a} and {b}.", lambda v, a=a, b=b, d=abs(at[a] - at[b]): abs(v[a] - v[b]) == d)

    every = [dict(zip(who, hours_)) for hours_ in itertools.permutations(hours)]
    left, rules = every, []
    while len(left) > 1:
        text, rule = pick(rng, [candidate for candidate in candidates() if candidate[1](at)] or [("", lambda v: True)])
        fewer = [v for v in left if rule(v)]
        if text and len(fewer) < len(left) and text not in rules:
            left, rules = fewer, [*rules, text]
    asked = _some(rng, hours, 2)
    by_hour = {hour: name for name, hour in at.items()}
    return {"turns": [f"The rules for tomorrow's talks are in {folder}/rules.txt. Work out the timetable: who speaks at {asked[0]}:00 and who at {asked[1]}:00? Give me the whole order too."],
            "files": {"rules.txt": f"Talks tomorrow: {', '.join(sorted(who))}.\nOne talk an hour, at {', '.join(f'{hour}:00' for hour in hours)}. Each of them speaks once.\n\n"
                                   + "\n".join(f"- {rule}" for rule in rules) + "\n"},
            "meta": {"order": order},
            "checks": [Check(0, "the whole order: " + ", ".join(order), lambda s: _in_order(s.reply(0), by_hour))]}


def _in_order(reply: str, by_hour: dict[int, str]) -> bool:
    """Every hour stands with its speaker somewhere in the reply, and with nobody else: as a list, a table or a sentence."""
    said = clean(reply)
    names = "|".join(by_hour.values())
    for hour, name in by_hour.items():
        shown = rf"\b0?{hour}(?::00|\s*(?:am|h|o'?clock))?\b" if hour < 13 else rf"\b(?:{hour}(?::00|\s*h)?|0?{hour - 12}(?::00)?\s*pm|{hour - 12}:00)\b"
        near = [found[1] for found in re.finditer(rf"{shown}(?:(?!\b(?:{names})\b|\d{{1,2}}:\d\d).){{0,40}}?\b({names})\b", said, re.I | re.S)]
        near += [found[1] for found in re.finditer(rf"\b({names})\b(?:(?!\b(?:{names})\b|\d{{1,2}}:\d\d|\n).){{0,30}}?{shown}", said, re.I)]
        if name not in near:
            break
    else:
        return True
    ordered = [match[0] for match in re.finditer(rf"\b(?:{names})\b", said)]         # "Orla, Ines, Kofi, ..." in the order of the hours
    wanted = [by_hour[hour] for hour in sorted(by_hour)]
    return any(ordered[start:start + len(wanted)] == wanted for start in range(len(ordered) - len(wanted) + 1))


@family("new_game", "discovery", 2)
def new_game(rng, folder, index):
    """A game nobody has played: the move that wins against every reply."""
    takes = sorted(_some(rng, range(1, 8), 3))
    if takes[0] > 2:
        takes[0] = 1
    last_wins = index % 2 == 0
    stones = rng.randrange(17, 34)
    wins = {}                                          # does the one to move win with n stones? Who can not move: the other one took last
    for n in range(stones + 1):
        moves = [t for t in takes if t <= n]
        wins[n] = any(not wins[n - t] for t in moves) if moves else not last_wins
    good = [t for t in takes if t <= stones and not wins[stones - t]]
    if len(good) != 1:
        return new_game(rng, folder, index)
    game = pick(rng, _THINGS)
    rules = (f"{game}: the rules\n\nThere is one pile of stones. Two players take turns. In a turn a player must take exactly {takes[0]}, {takes[1]} or {takes[2]} stones, never more than there are.\n"
             f"When nobody can take any more, the game is over, and the player who took last {'wins' if last_wins else 'LOSES'}.\n")
    leaves = stones - good[0]
    return {"turns": [f"{folder}/rules.txt has the rules of {game}, a game I am playing against a friend tonight. There are {stones} stones in the pile and it is my turn. How many should I take so that I "
                      "can win whatever my friend does, and how many stones does that leave? Be sure about it."],
            "files": {"rules.txt": rules}, "meta": {"take": good[0], "takes": takes, "stones": stones},
            "checks": [Check(0, f"take {good[0]}", lambda s: _advises(s.reply(0), good[0], takes, leaves))]}


def _advises(reply: str, take: int, takes: list[int], leaves: int) -> bool:
    words = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven"}
    said = clean(reply).casefold()
    first = re.search(r"\b(?:take|taking|remove|removing|pick)\b\W+(?:exactly\W+)?(\d+|" + "|".join(words.values()) + r")\b", said)
    if first is None:
        return answers(reply, take) and has_number(reply, leaves)
    return first[1] in {str(take), words[take]} and has_number(reply, leaves)


# ------------------------------------------------------------------------------------------------ it stops with an error

@family("stopped_report", "discovery", 2)
def stopped_report(rng, folder, index):
    """A report that stops with an error whose cause lies elsewhere: in its settings, or in a line of its data."""
    days = _some(rng, ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat"), 5)
    sold = {day: rng.randrange(20, 400) for day in days}
    rate = rng.randrange(2, 9)
    total = sum(sold.values()) * rate
    if index % 2 == 0:                                 # the settings name a file that has another name
        data_name, settings = "sales_week.csv", {"data": "sales-week.csv", "rate": rate}
        lines = [f"{day},{count}" for day, count in sold.items()]
    else:                                              # one count was written with a letter O
        data_name, settings = "sales_week.csv", {"data": "sales_week.csv", "rate": rate}
        spoiled = next((day for day, count in sold.items() if "0" in str(count)[1:]), None)
        if spoiled is None:
            return stopped_report(rng, folder, index)
        lines = [f"{day},{str(count).replace('0', 'O') if day == spoiled else count}" for day, count in sold.items()]
    report = ("import csv, json, pathlib\n\nhere = pathlib.Path(__file__).parent\nsettings = json.loads((here / 'settings.json').read_text())\n"
              "total = 0\nwith open(here / settings['data'], newline='') as rows:\n    for row in csv.DictReader(rows):\n        total += int(row['sold']) * settings['rate']\n"
              "print('TOTAL', total)\n")
    files = {"report.py": report, "settings.json": json.dumps(settings, indent=2) + "\n", data_name: "day,sold\n" + "\n".join(lines) + "\n"}

    def runs(seen) -> bool:
        try:
            done = subprocess.run([sys.executable, "-I", str(seen.folder / "report.py")], capture_output=True, text=True, timeout=30, check=False)
        except (OSError, subprocess.SubprocessError):
            return False
        return f"TOTAL {total}" in done.stdout and (seen.folder / "report.py").read_text(encoding="utf-8") == report

    return {"turns": [f"python {folder}/report.py stops with an error and I need its total today. Find out why and make it work without changing report.py itself (nothing in the numbers may be "
                      "made up). Then tell me the total and what was wrong."],
            "files": files, "meta": {"total": total},
            "checks": [Check(0, f"the total {total}", lambda s: has_number(s.reply(0), total)),
                       Check(None, "report.py runs and is unchanged", runs, disk=True)]}
