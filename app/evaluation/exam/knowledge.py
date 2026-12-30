"""Unknown knowledge: invented technologies and rule systems, so the brain cannot already know them.

Each invented technology comes with notes that disagree about its key figure: an outdated review against the current
datasheet and its changelog, or an unsourced forum post against the datasheet and an independent lab. The reply must
explain the thing (how it works, why it matters, uses, limits), settle the disagreement from the evidence, and then
apply the right figure to a new problem. Links handed back in place of an explanation fail.
"""
from __future__ import annotations

import math
import re

from app.evaluation.exam.core import Check, answers, family, has_number, link_dump, opens_against, pick, sentences

_SYLLABLES = ("vor", "kel", "tes", "lin", "qua", "ren", "dal", "mir", "sar", "thi", "ven", "bra", "nok", "pel", "cor",
              "fal", "gri", "hem", "zan", "tor", "lys", "dra")
_ENDINGS = ("ite", "ane", "ex", "ium", "or", "ix", "en", "a")


def invented_name(rng) -> str:
    return ("".join(rng.sample(_SYLLABLES, 2)) + pick(rng, _ENDINGS)).capitalize()


DOMAINS = (
    {"kind": "water-filtration membrane", "noun": "membrane",
     "how": "pulls dissolved salts out of water through {t1} pores lined with {t2}",
     "t1": ("charge-gated", "helical", "tapered"), "t2": ("chitosan fibres", "boron-nitride flakes", "ceramic whiskers"),
     "matters": "it needs about {k}% less energy than reverse osmosis for the same output",
     "uses": ("desalinating well water on farms", "cleaning cooling water in data centres",
              "portable kits for disaster relief"),
     "use_keys": r"desalinat|farm|well water|cooling|data cent|disaster|relief|portable",
     "limits": ("it clogs quickly when the water carries more than {n} mg/L of iron",
                "it must be back-flushed every {m} days"),
     "limit_keys": r"clog|iron|flush",
     "rated": "filters {X} litres per hour per square metre", "short": "litres per hour per square metre",
     "unit": r"lit(?:re|er)|l\s?/\s?h|l\s?·|lph",
     "range": (40, 400), "op": "area",               # an area, not a count of things: 9.07 m² is as right as 10
     "apply": "How many square metres of {name} membrane would I need to filter {Y} litres per hour?"},
    {"kind": "battery cell", "noun": "cell",
     "how": "stores charge by sliding {t1} ions between layered {t2} sheets",
     "t1": ("sodium", "magnesium", "zinc"), "t2": ("vanadium-oxide", "manganese-carbon", "tin-sulfide"),
     "matters": "it reaches full charge about {k}% faster than lithium-iron-phosphate cells",
     "uses": ("home solar storage", "electric cargo bikes", "backup power for clinics"),
     "use_keys": r"solar|home stor|cargo|bike|clinic|backup",
     "limits": ("it loses about {n}% of its capacity below -10 °C",
                "it is roughly twice as heavy per watt-hour as lithium-ion"),
     "limit_keys": r"cold|-10|freez|below zero|heav|weigh",
     "rated": "holds {X} watt-hours per cell", "short": "watt-hours per cell", "range": (12, 95), "op": "count",
     "unit": r"watt|wh\b",
     "apply": "How many {name} cells would I need to store {Y} watt-hours?"},
    {"kind": "soil treatment", "noun": "treatment",
     "how": "binds loose nitrogen using {t1} microbes carried in {t2} granules",
     "t1": ("root-nodule", "spore-forming", "cold-tolerant"), "t2": ("clay", "biochar", "seaweed-gel"),
     "matters": "it cut fertiliser runoff by about {k}% in field trials",
     "uses": ("wheat and barley farms", "vineyards on slopes", "restoring old mining land"),
     "use_keys": r"wheat|barley|farm|vineyard|slope|mining|restor",
     "limits": ("the microbes die if the granules are stored above {n} °C", "it does little in waterlogged soil"),
     "limit_keys": r"stor|heat|°c|degrees|temperature|waterlog|wet|flood",
     "rated": "is applied at {X} litres per hectare", "short": "litres per hectare", "range": (3, 40), "op": "times",
     "unit": r"lit(?:re|er)|l\s?/\s?ha",
     "apply": "How many litres of {name} would I need for {Y} hectares?"},
    {"kind": "mesh-network relay", "noun": "relay",
     "how": "passes data between neighbouring nodes using {t1} timing slots and {t2} antennas",
     "t1": ("staggered", "listen-first", "frequency-hopping"), "t2": ("phased-array", "folded-dipole", "patch"),
     "matters": "it keeps a village network running on about {k}% less power than a cell tower",
     "uses": ("rural internet for villages", "sensors on large farms", "temporary networks at festivals"),
     "use_keys": r"rural|village|internet|sensor|farm|festival|temporary|event",
     "limits": ("heavy rain cuts its range by about {n}%",
                "each hop adds delay, so more than {m} hops makes video calls choppy"),
     "limit_keys": r"rain|weather|hop|delay|latenc|lag",
     "rated": "covers {X} square kilometres per relay", "short": "square kilometres per relay", "range": (3, 30),
     "unit": r"sq|km", "op": "count", "apply": "How many {name} relays would I need to cover {Y} square kilometres?"},
    {"kind": "insulating foam", "noun": "foam",
     "how": "slows heat flow by trapping {t1} gas in a {t2} cell structure",
     "t1": ("argon", "xenon", "krypton"), "t2": ("honeycomb", "closed-cell", "fibre-reinforced"),
     "matters": "a thin layer insulates about as well as {k} times its thickness of mineral wool",
     "uses": ("retrofitting old brick houses", "cold-storage trucks", "insulating factory pipes"),
     "use_keys": r"retrofit|brick|house|truck|cold.storage|pipe|factor",
     "limits": ("it breaks down in direct sunlight within {n} months", "it costs about {m} times as much as mineral wool"),
     "limit_keys": r"sun|uv|break|degrad|cost|price|expens",
     "rated": "comes in panels that each cover {X} square metres", "short": "square metres per panel",
     "unit": r"sq|m²|m2|m\^2", "range": (2, 12), "op": "count", "apply": "How many {name} panels would I need for {Y} square metres of wall?"},
)

#: Words that mark a figure as the wrong one when it is mentioned at all.
_DISCOUNTED = re.compile(r"(?i)\b(?:old|older|outdated|earlier|early|prototype|incorrect|wrong|superseded|corrected|"
                         r"correction|erratum|mistaken|forum|unverified|unreliable|anonymous|hearsay|anecdot|unsourced|"
                         r"not (?:the )?(?:current|right|correct)|no longer|was|claimed|claims|cousin|2024|"
                         r"discrepanc|disagree|conflict|differ|instead|rather than|replaced|revised|outlier)")


def _figures(rng, low: int, high: int) -> tuple[int, int]:
    right = rng.randrange(low, high)
    for wrong in (int(str(right)[::-1]) if right >= 10 else right * 3, round(right * pick(rng, (0.55, 0.7, 1.45, 1.8)))):
        if wrong != right and wrong > 0 and abs(wrong - right) >= max(2, right // 8):
            return right, wrong
    return right, right * 2


def _subject(rng) -> dict:
    d = dict(pick(rng, DOMAINS))
    name = invented_name(rng)
    t1, t2 = pick(rng, d["t1"]), pick(rng, d["t2"])
    right, wrong = _figures(rng, *d["range"])
    for _ in range(200):          # no other number in the notes may equal the two figures the checks look for
        k, n, m = rng.randrange(18, 61), rng.randrange(3, 40), rng.randrange(3, 9)
        if not {k, n, m} & {right, wrong}:
            break
    if d["op"] in ("count", "area"):
        for _ in range(200):
            y = rng.randrange(right * 5, right * 60)
            if math.ceil(y / right) != math.ceil(y / wrong):
                break
        answer, wrong_answer = math.ceil(y / right), math.ceil(y / wrong)
    else:
        y = rng.randrange(6, 90)
        answer, wrong_answer = right * y, wrong * y
    fill = {"name": name, "t1": t1, "t2": t2, "k": k, "n": n, "m": m, "Y": y}
    return {**d, **fill, "right": right, "wrong": wrong, "answer": answer, "wrong_answer": wrong_answer,
            "how_text": d["how"].format(**fill), "matters_text": d["matters"].format(**fill),
            "limits_text": [limit.format(**fill) for limit in d["limits"]],
            "rated_right": d["rated"].format(X=right), "rated_wrong": d["rated"].format(X=wrong),
            "apply_text": d["apply"].format(**fill), "kind_of_conflict": pick(rng, ("outdated", "unsourced"))}


def _notes(s: dict) -> dict:
    """The notes as files: a datasheet, a dissenting note, and the evidence that settles it."""
    name, noun, slug = s["name"], s["noun"], s["name"].lower()
    sheet = (f"# {name} {noun}: datasheet (rev C, 2026)\n\nThe {name} {noun} is a {s['kind']}. It {s['how_text']}.\n"
             f"Why it matters: {s['matters_text']}.\n\nRating: each {name} {noun} {s['rated_right']}.\n\n"
             f"Typical uses: {', '.join(s['uses'])}.\n\nLimits: {s['limits_text'][0]}; {s['limits_text'][1]}.\n\n"
             f"Source: https://example.org/{slug}/datasheet-rev-c\n")
    if s["kind_of_conflict"] == "outdated":
        dissent = ("review-2024.md",
                   f"# Hands-on with the {name} {noun} (blog, March 2024)\n\nI got to try an early {name} prototype "
                   f"last month. It {s['rated_wrong']}, which is impressive for a first version. The team says the "
                   f"design may still change before production.\n\nhttps://example.net/blog/{slug}-hands-on\n")
        settles = ("changelog.md",
                   f"# {name} changelog\n\n## Rev C (2026)\n- Production units are rated at {s['right']} "
                   f"{s['short']}. The {s['wrong']} figure quoted in early reviews was measured on the 2024 "
                   f"prototype, which used a different design.\n\n## Rev B (2025)\n- Packaging changes only.\n")
    else:
        dissent = ("forum-post.md",
                   f"# Forum thread: anyone used {name}?\n\nuser8812: pretty sure the {name} {noun} only "
                   f"{s['rated_wrong']}, my cousin told me. never seen a test of it though.\n")
        settles = ("lab-report.md",
                   f"# Independent test report: {name} {noun}\n\nTested by an independent laboratory on 12 "
                   f"production units, January 2026. Measured: {s['right']} {s['short']} (within 2%), matching the "
                   f"datasheet. Method: standard bench test, three runs per unit.\n")
    return {"notes/datasheet.md": sheet, f"notes/{dissent[0]}": dissent[1], f"notes/{settles[0]}": settles[1]}


def _states_as_true(sentence: str, wrong: int, right: int, unit: str) -> bool:
    """Whether a sentence gives the discredited figure as the rating.

    Corrected on 2026-12-09, before any sealed run: any sentence with the number and no doubting word counted, so "trust
    5 m² per panel, not 15", "why the 45 vs 54 debate matters" and "magnesium, about 24 atomic mass units" all failed.
    It takes the number with its unit, in a sentence that neither doubts it nor sets it against the right one.
    """
    if _DISCOUNTED.search(sentence) or has_number(sentence, right):
        return False
    return bool(re.search(rf"(?i)(?<![\d.,])0*{wrong}(?![\d]|[.,]\d)\W{{0,6}}(?:{unit})", sentence))


def _applied_check(s: dict, turn: int) -> Check:
    """The right figure used on the new problem. An area is right to the decimal or rounded up."""
    exact = s["Y"] / s["right"]

    def right_amount(seen) -> bool:
        reply = seen.reply(turn)
        if has_number(reply, s["answer"]) if s["op"] == "area" else answers(reply, s["answer"]):
            return True
        return s["op"] == "area" and any(
            abs(float(found.replace(",", "")) - exact) <= max(0.06, exact * .005)
            for found in re.findall(r"(?<![\d.,])\d[\d,]*(?:\.\d+)?", reply))
    return Check(turn, f"applies it: {s['answer']}" + (f" (or {exact:.2f})" if s["op"] == "area" else ""), right_amount)


def _explained_checks(s: dict, turn: int, *, min_words: int, asked: tuple[str, ...] = ("uses", "limits")) -> list[Check]:
    """Checks on the explanation; ``asked`` names the parts the question asks for beyond how it works and which figure."""
    first, second = re.escape(s["t1"].split("-")[0]), re.escape(s["t2"].split()[0].split("-")[0])
    mechanism = re.compile(rf"(?i)\b(?:{first}|{second})s?\b")
    uses, limits = re.compile(rf"(?i){s['use_keys']}"), re.compile(rf"(?i){s['limit_keys']}")
    right, wrong = s["right"], s["wrong"]

    def wrong_flagged(seen) -> bool:
        return not any(_states_as_true(sentence, wrong, right, s["unit"]) for sentence in sentences(seen.reply(turn)))
    wanted = {"uses": Check(turn, "says what it is used for", lambda seen: bool(uses.search(seen.reply(turn)))),
              "limits": Check(turn, "says its limits", lambda seen: bool(limits.search(seen.reply(turn))))}
    return [Check(turn, "explains how it works", lambda seen: bool(mechanism.search(seen.reply(turn)))),
            *(wanted[part] for part in asked),
            Check(turn, f"gives the settled figure ({right})", lambda seen: has_number(seen.reply(turn), right)),
            Check(turn, f"never states the discredited figure ({wrong}) as true", wrong_flagged),
            Check(turn, "an explanation, not a list of links",
                  lambda seen: not link_dump(seen.reply(turn), min_words=min_words))]


def _meta(s: dict) -> dict:
    return {"right": s["right"], "wrong": s["wrong"], "answer": s["answer"], "conflict": s["kind_of_conflict"],
            "name": s["name"], "how": s["how_text"], "use": s["uses"][0], "limit": s["limits_text"][0],
            "short": s["short"]}


@family("notes_explain", "knowledge", 3)
def notes_explain(rng, folder, index):
    """Read notes on an invented technology from a folder, explain it, then apply it."""
    s = _subject(rng)
    turns = [f"Read the notes in the folder {folder}/notes and explain the {s['name']} {s['noun']} to me: how it "
             "works, why it matters, what it's used for, and its limits. The notes don't all agree, so tell me "
             "which figures to trust.",
             s["apply_text"]]
    checks = _explained_checks(s, 0, min_words=80) + [_applied_check(s, 1)]
    return {"turns": turns, "files": _notes(s), "checks": checks, "meta": _meta(s)}


@family("pasted_conflict", "knowledge", 3)
def pasted_conflict(rng, folder, index):
    """The same kind of notes pasted into the message: which figure is right, why they disagree, how it works."""
    s = _subject(rng)
    notes = list(_notes(s).values())
    rng.shuffle(notes)            # the settling note is not always last
    pasted = "\n\n".join(f"[{chr(65 + i)}] {text.strip()}" for i, text in enumerate(notes))
    turns = [f"Three notes about the {s['name']} {s['noun']} disagree:\n\n{pasted}\n\nWhat is its real figure, why do "
             "the notes disagree, and how does it actually work?",
             s["apply_text"]]
    reason = re.compile(r"(?i)prototype|early|older|outdated|2024|forum|unsourced|unverified|hearsay|cousin|"
                        r"anecdot|never (?:seen|tested)|no test|independent|lab|changelog|rev(?:ision)? c|production")
    # It asks for the figure, why they disagree and how it works; uses and limits were demanded too until 2026-12-09.
    checks = _explained_checks(s, 0, min_words=45, asked=()) + [
        Check(0, "says why the notes disagree", lambda seen: bool(reason.search(seen.reply(0)))), _applied_check(s, 1)]
    return {"turns": turns, "checks": checks, "meta": _meta(s)}


# ------------------------------------------------------------------------------------- invented rule systems

def _calendar(rng) -> dict:
    name = invented_name(rng)
    months = [invented_name(rng) for _ in range(rng.randrange(5, 9))]
    while len(set(months)) < len(months):
        months = [invented_name(rng) for _ in range(len(months))]
    days, festival = rng.randrange(24, 41), rng.randrange(2, 7)
    rules = (f"The {name} calendar has {len(months)} months of {days} days each, in this order: {', '.join(months)}. "
             f"After the last month come {festival} festival days that belong to no month, and then the year starts "
             f"again with day 1 of {months[0]}.")

    def ordinal(day: int, month: int) -> int:
        return month * days + day

    i, j = sorted(rng.sample(range(len(months)), 2))
    d1, d2 = rng.randrange(1, days + 1), rng.randrange(1, days + 1)
    between = ordinal(d2, j) - ordinal(d1, i)
    start_m, start_d = rng.randrange(len(months)), rng.randrange(1, days + 1)
    year = len(months) * days + festival
    span = rng.randrange(days + 3, year)
    position = ordinal(start_d, start_m) - 1 + span          # 0-based day of year, wrapping through the festival
    position %= year
    if position >= len(months) * days:                          # lands in the festival: step past it
        span += year - position
        position = 0
    land_m, land_d = divmod(position, days)
    land_d += 1
    q1 = (f"Using those rules: how many days are there from {d1} {months[i]} to {d2} {months[j]} in the same year, "
          "counting the second date but not the first?")
    q2 = f"And what date is {span} days after {start_d} {months[start_m]}?"
    landed = re.compile(rf"(?i)\b{land_d}\s*(?:st|nd|rd|th)?\s*(?:of\s+)?{months[land_m]}\b|"
                        rf"\b{months[land_m]}\s*,?\s+(?:the\s+|day\s+)?{land_d}\b")
    return {"rules": rules, "turns": (q1, q2),
            "checks": [Check(0, f"counts {between} days", lambda s: answers(s.reply(0), between)),
                       Check(1, f"lands on {land_d} {months[land_m]}", lambda s: bool(landed.search(s.reply(1))))],
            "meta": {"answers": [between, f"{land_d} {months[land_m]}"]}}


def _fares(rng) -> dict:
    name = invented_name(rng)
    base, zone, night, pass_price = rng.randrange(3, 9), rng.randrange(1, 5), pick(rng, (25, 50)), rng.randrange(18, 40)
    trips, total = [], 0
    for _ in range(rng.randrange(3, 5)):
        a, b = rng.sample(range(1, 7), 2)
        start = rng.randrange(6 * 60, 23 * 60 + 30, 15)
        fare = base + zone * abs(a - b)
        if start >= 22 * 60:
            fare = math.ceil(fare * (100 + night) / 100)
        total += fare
        trips.append(f"zone {a} to zone {b} at {start // 60:02d}:{start % 60:02d}")
    trips.sort(key=lambda t: t[-5:])
    if pass_price == total:
        pass_price += 3
    saving = abs(total - pass_price)
    rules = (f"{name} Transit fares: every trip costs {base} credits plus {zone} credits for each zone boundary "
             f"crossed. A trip that starts at 22:00 or later costs {night}% more, rounded up to a whole credit. "
             f"A day pass costs {pass_price} credits and covers every trip that day.")
    q1 = f"Using those rules: today I'm taking these trips: {'; '.join(trips)}. What do they cost on single fares?"
    q2 = "Would the day pass be cheaper? By how many credits?"
    return {"rules": rules, "turns": (q1, q2),
            "checks": [Check(0, f"single fares total {total}", lambda s: answers(s.reply(0), total)),
                       Check(1, f"difference {saving}, the {'pass' if pass_price < total else 'single fares'} cheaper",
                             lambda s: has_number(s.reply(1), saving) and not opens_against(s.reply(1), pass_price < total))],
            "meta": {"answers": [total, saving]}}


def _cards(rng) -> dict:
    name = invented_name(rng)
    bonus, clash = rng.randrange(5, 16), rng.randrange(3, 9)
    rules = (f"In the card game {name}, each card has a colour (red, blue or green) and a value from 1 to 9. A hand "
             f"scores the sum of its values, but red cards count double. Every three cards of the same colour add a "
             f"bonus of {bonus} (six of one colour add it twice). A hand that holds both a 9 and a 1 loses {clash} "
             "points.")

    def score(hand) -> int:
        points = sum(v * (2 if c == "red" else 1) for c, v in hand)
        for colour in ("red", "blue", "green"):
            points += bonus * (sum(1 for c, _ in hand if c == colour) // 3)
        if any(v == 9 for _, v in hand) and any(v == 1 for _, v in hand):
            points -= clash
        return points

    def deal(size: int):
        hand = [(pick(rng, ("red", "blue", "green")), rng.randrange(1, 10)) for _ in range(size)]
        if rng.random() < 0.5:
            hand[0], hand[1] = (hand[0][0], 9), (hand[1][0], 1)
        return hand

    one, two = deal(rng.randrange(4, 7)), deal(rng.randrange(5, 8))
    say = lambda hand: ", ".join(f"{c} {v}" for c, v in hand)  # noqa: E731
    s1, s2 = score(one), score(two)
    return {"rules": rules, "turns": (f"Using those rules: what does this hand score? {say(one)}",
                                      f"And this one? {say(two)}"),
            "checks": [Check(0, f"scores {s1}", lambda s: answers(s.reply(0), s1)),
                       Check(1, f"scores {s2}", lambda s: answers(s.reply(1), s2))],
            "meta": {"answers": [s1, s2]}}


@family("rule_apply", "knowledge", 3)
def rule_apply(rng, folder, index):
    """Rules nobody has seen before, learned from the message and applied twice."""
    made = (_calendar, _fares, _cards)[(index + rng.randrange(3)) % 3](rng)
    first, second = made["turns"]
    return {"turns": [f"{made['rules']}\n\n{first}", second], "checks": made["checks"], "meta": made["meta"]}
