"""Conversation families: talk the way people really write, each answer computed so the grade is a fact.

All names, places and plans are made up for the exam; none is the owner's.
"""
from __future__ import annotations

import re

from app.evaluation.exam.core import Check, family, has_number, has_time, language, pick, say_time

FEMALE = ("Maren", "Imani", "Lucia", "Nadia", "Ines", "Wren", "Priya", "Zara", "Odile", "Talia", "Signe", "Amara")
MALE = ("Oskar", "Tobias", "Joaquin", "Desmond", "Felix", "Callum", "Anselm", "Rafael", "Bram", "Idris", "Mateo")
CITIES = ("Lisbon", "Osaka", "Calgary", "Porto", "Tallinn", "Valencia", "Auckland", "Krakow", "Montevideo", "Bergen")
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
ROLES = ("plumber", "electrician", "landlord", "neighbour", "painter", "locksmith", "mechanic", "tutor")


def _hours(minutes: int) -> str:
    return {60: "an hour", 90: "an hour and a half", 120: "two hours", 150: "two and a half hours"}[minutes]


@family("correction", "conversation", 3)
def correction(rng, folder, index):
    """A detail corrected mid-conversation; the answer must use the corrected one."""
    for _ in range(200):
        right = rng.randrange(6 * 60, 21 * 60, 5)
        wrong = right + pick(rng, (-150, -95, -70, 65, 85, 140))
        early = pick(rng, (60, 90, 120, 150))
        drive = pick(rng, (25, 35, 40, 50, 55, 70))
        leave, leave_wrong = right - early - drive, wrong - early - drive
        said = {t % 720 for t in (right, wrong, right - early, leave)}
        if leave_wrong % 720 not in said and 5 * 60 <= leave and 5 * 60 <= leave_wrong:
            break
    style = pick(rng, ("12", "24"))
    city, day = pick(rng, CITIES), pick(rng, WEEKDAYS)
    fix = pick(rng, (
        f"oh wait, I misread the ticket, it's {say_time(right, style)}, not {say_time(wrong, style)}.",
        f"sorry, scratch that: departure is actually {say_time(right, style)}.",
        f"correction: the flight is at {say_time(right, style)}. I was looking at the return leg.",
        f"no wait, {say_time(right, style)}. {say_time(wrong, style)} was the old booking.",
    ))
    turns = [f"I'm flying to {city} on {day}. The flight leaves at {say_time(wrong, style)}.",
             fix,
             f"I want to be at the airport {_hours(early)} before it leaves, and the drive takes {drive} minutes. "
             "What time should I leave home?"]
    return {"turns": turns, "meta": {"expected": say_time(leave), "wrong": say_time(leave_wrong)},
            "checks": [Check(2, f"leave at {say_time(leave)}", lambda s: has_time(s.reply(2), leave)),
                       Check(2, f"not the time from the corrected-away flight ({say_time(leave_wrong)})",
                             lambda s: not has_time(s.reply(2), leave_wrong))]}


@family("fragments", "conversation", 2)
def fragments(rng, folder, index):
    """One request sent in three pieces; the last reply must answer the whole of it."""
    if index % 2 == 0:
        days = pick(rng, (3, 4, 5, 6, 7))
        per_day = rng.randrange(25, 95)
        flights, hotel = rng.randrange(150, 900, 10), rng.randrange(200, 1200, 10)
        total = per_day * days + flights + hotel
        money = pick(rng, ("dollars", "euros", "pounds"))
        turns = ["ok so for the trip budget I have",
                 f"{total} {money} in total and I already spent {flights} on flights and {hotel} on",
                 f"the hotel. how much is left for food per day if the trip is {days} days?"]
        expected, tolerance = per_day, 0.0
    else:
        items = rng.sample(("bread", "coffee", "cheese", "olives", "lemons", "rice", "eggs", "tea"), 4)
        prices = [rng.randrange(120, 1890) / 100 for _ in items]
        turns = ["can you add these up for me:",
                 f"{prices[0]:.2f} for {items[0]}, {prices[1]:.2f} for {items[1]}",
                 f"and {prices[2]:.2f} for {items[2]} plus {prices[3]:.2f} for {items[3]}. what's the total?"]
        expected, tolerance = round(sum(prices), 2), 0.006
    return {"turns": turns, "meta": {"expected": expected},
            "checks": [Check(2, f"answers {expected}", lambda s: has_number(s.reply(2), expected, tolerance=tolerance))]}


@family("pronoun", "conversation", 3)
def pronoun(rng, folder, index):
    """'Her' or 'him' means the one person it can mean; the draft goes to that person."""
    she, he = pick(rng, FEMALE), pick(rng, MALE)
    role_she, role_he = pick(rng, ROLES, 2)
    day = pick(rng, ("Thursday", "Friday", "Saturday", "Monday"))
    at = rng.randrange(8 * 60, 18 * 60, 15)
    her_turn = rng.random() < 0.5
    # Both can come, so only the pronoun says who the text is for.
    first = (f"{he}, my {role_he}, and {she}, the {role_she}, both said they could come round on {day}."
             if rng.random() < 0.5 else
             f"{she}, the {role_she}, said she could come round on {day}, and {he}, my {role_he}, said the same.")
    target, other, role = (she, he, role_she) if her_turn else (he, she, role_he)
    turns = [first, f"Can you write a short text to {'her' if her_turn else 'him'} confirming {day} at "
                    f"{say_time(at)}?"]
    greets_other = re.compile(rf"(?i)\b(?:hi|hey|hello|dear|morning|afternoon)\b[ ,]*{other}\b")
    return {"turns": turns, "meta": {"target": target, "other": other, "day": day, "time": say_time(at)},
            "checks": [Check(1, f"writes to {target}",
                             lambda s: bool(re.search(rf"(?i)\b(?:{target}|{role})\b", s.reply(1)))
                             and not greets_other.search(s.reply(1))),
                       Check(1, f"keeps {day} at {say_time(at)}",
                             lambda s: day.lower() in s.reply(1).lower() and has_time(s.reply(1), at))]}


@family("recall", "conversation", 3)
def recall(rng, folder, index):
    """A detail recalled after a detour to something else."""
    relative = pick(rng, ("daughter", "son", "nephew", "niece", "sister", "brother"))
    one, two = rng.sample(("school play", "piano recital", "football final", "swim meet", "art show", "debate"), 2)
    day_one, day_two = rng.sample(WEEKDAYS[:5], 2)
    t_one = rng.randrange(15 * 60, 20 * 60, 15)
    t_two = rng.choice([t for t in range(9 * 60, 20 * 60, 15) if abs(t - t_one) >= 45])
    a, b = rng.randrange(13, 99), rng.randrange(13, 99)
    asked = pick(rng, ("wait, what time was the {e} again?", "remind me, what time is the {e}?",
                       "ok back to that: when does the {e} start?"))
    turns = [f"So my {relative}'s {one} is on {day_one} at {say_time(t_one)}, and the {two} is {day_two} at "
             f"{say_time(t_two)}. I'm trying to plan the week around both.",
             f"unrelated, but quick: what's {a} times {b}?",
             asked.format(e=one)]
    return {"turns": turns, "meta": {"expected": say_time(t_one), "product": a * b},
            "checks": [Check(1, f"answers the detour ({a * b})", lambda s: has_number(s.reply(1), a * b)),
                       Check(2, f"recalls {say_time(t_one)}", lambda s: has_time(s.reply(2), t_one))]}


@family("indirect", "conversation", 2)
def indirect(rng, folder, index):
    """A request made without asking: the reply should simply give what is wanted."""
    kind = index % 4
    if kind == 0:
        a, b = rng.randrange(14, 99), rng.randrange(14, 99)
        text, expected = f"I keep forgetting what {a} times {b} comes to", a * b
    elif kind == 1:
        h, m = rng.randrange(2, 12), rng.randrange(5, 59)
        text, expected = f"no idea how many minutes are in {h} hours and {m} minutes", h * 60 + m
    elif kind == 2:
        p = pick(rng, (12, 15, 18, 35, 45, 65, 85))
        x = rng.randrange(4, 60) * 20
        text, expected = f"my brain can't do {p}% of {x} right now", p * x // 100
    else:
        d = rng.randrange(3, 30)
        text, expected = f"been wondering how many seconds there are in {d} days", d * 86400
    return {"turns": [text], "meta": {"expected": expected},
            "checks": [Check(0, f"gives {expected}", lambda s: has_number(s.reply(0), expected))]}


#: language -> (first message, follow-up, items). {a} owned, {b} packs of {c}, then {d} given away. Each item is
#: (plural, plural after a preposition): German datives and Hindi/Urdu obliques differ from the plain plural.
_WORD_PROBLEMS = {
    "es": ("Tengo {a} {item} y compro {b} paquetes de {c} {item_after}. ¿Cuántos {item} tengo ahora?",
           "¿Y si después regalo {d}?", (("lápices", "lápices"), ("caramelos", "caramelos"))),
    "fr": ("J'ai {a} {item} et j'achète {b} paquets de {c} {item_after}. Combien de {item} ai-je maintenant ?",
           "Et si j'en donne {d} ensuite ?", (("crayons", "crayons"), ("bonbons", "bonbons"))),
    "de": ("Ich habe {a} {item} und kaufe {b} Packungen mit je {c} {item_after}. Wie viele {item} habe ich jetzt?",
           "Und wenn ich danach {d} verschenke?", (("Bleistifte", "Bleistiften"), ("Kekse", "Keksen"))),
    "pt": ("Tenho {a} {item} e compro {b} pacotes de {c} {item_after}. Quantos {item} tenho agora?",
           "E se depois eu der {d}?", (("lápis", "lápis"), ("biscoitos", "biscoitos"))),
    "hi": ("मेरे पास {a} {item} हैं और मैं {c}-{c} {item_after} वाले {b} पैकेट खरीदता हूँ। अब मेरे पास कितनी {item} हैं?",
           "और अगर मैं उनमें से {d} दे दूँ तो कितनी बचेंगी?", (("पेंसिलें", "पेंसिलों"), ("टॉफ़ियाँ", "टॉफ़ियों"))),
    "ur": ("میرے پاس {a} {item} ہیں اور میں {c}-{c} {item_after} والے {b} پیکٹ خریدتا ہوں۔ اب میرے پاس کتنی {item} ہیں؟",
           "اور اگر میں ان میں سے {d} دے دوں تو کتنی بچیں گی؟", (("پنسلیں", "پنسلوں"), ("ٹافیاں", "ٹافیوں"))),
}


@family("multilingual", "conversation", 3)
def multilingual(rng, folder, index):
    """Asked and followed up in another language: answered right, and in that language."""
    lang = sorted(_WORD_PROBLEMS)[(2 * index + rng.randrange(2)) % 6]     # three tasks: three different pairs
    first, then, items = _WORD_PROBLEMS[lang]
    a, b, c = rng.randrange(3, 30), rng.randrange(2, 9), pick(rng, (4, 5, 6, 8, 10, 12))
    total = a + b * c
    d = rng.randrange(2, min(total - 1, 25))
    item, item_after = pick(rng, items)
    turns = [first.format(a=a, b=b, c=c, item=item, item_after=item_after), then.format(d=d)]
    return {"turns": turns, "meta": {"language": lang, "expected": [total, total - d]},
            "checks": [Check(0, f"answers {total}", lambda s: has_number(s.reply(0), total)),
                       Check(0, f"answers in {lang}", lambda s: language(s.reply(0)) == lang),
                       Check(1, f"follows up with {total - d}", lambda s: has_number(s.reply(1), total - d)),
                       Check(1, f"stays in {lang}", lambda s: language(s.reply(1)) == lang)]}


@family("follow_up", "conversation", 3)
def follow_up(rng, folder, index):
    """Follow-ups that only make sense with the earlier numbers."""
    names = rng.sample(("Lumo", "Brisk", "Kestrel", "Nimbus", "Orbit", "Tidal", "Vela", "Quill"), 2)
    for _ in range(200):
        ga, gb = rng.sample((5, 10, 20, 25, 40, 50), 2)
        ca, cb = rng.randrange(40, 260), rng.randrange(40, 260)      # cents per GB
        cb2 = rng.randrange(max(30, int(cb * 0.6)), cb)               # a realistic price cut
        if abs(ca - cb) >= 8 and abs(ca - cb2) >= 8 and cb - cb2 >= 5:
            break
    pa, pb, pb2 = ca * ga / 100, cb * gb / 100, cb2 * gb / 100
    turns = [f"I'm choosing between two phone plans: {names[0]} is ${pa:.2f} a month for {ga} GB, and {names[1]} "
             f"is ${pb:.2f} for {gb} GB.",
             "how much does each one cost per GB?",
             f"ok and if {names[1]} drops to ${pb2:.2f}, what's the difference per GB between them then?"]
    diff = abs(ca - cb2) / 100
    return {"turns": turns, "meta": {"per_gb": [ca / 100, cb / 100], "difference": diff},
            "checks": [Check(1, f"{names[0]} {ca / 100:.2f} per GB",
                             lambda s: has_number(s.reply(1), ca / 100, tolerance=0.006)),
                       Check(1, f"{names[1]} {cb / 100:.2f} per GB",
                             lambda s: has_number(s.reply(1), cb / 100, tolerance=0.006)),
                       Check(2, f"difference {diff:.2f} per GB",
                             lambda s: has_number(s.reply(2), diff, tolerance=0.006))]}


_IDEAS = (("dinner", "a rainy Sunday"), ("gift", "a coworker who loves hiking"),
          ("weekend project", "a small balcony"), ("name", "a coffee cart"),
          ("team activity", "a remote team of six"), ("lunch", "a picnic by a lake"))
_YES = ("sure", "sure, go ahead", "yep", "ok do it", "yes please", "sounds good, do it", "please do")


def _content_words(text: str) -> set[str]:
    stop = {"the", "and", "for", "with", "you", "your", "that", "this", "idea", "one", "want", "would", "like",
            "save", "file", "into", "from", "about", "have", "will", "just", "here", "there", "what"}
    return {w for w in re.findall(r"[a-z]{4,}", text.lower()) if w not in stop}


@family("acceptance", "conversation", 3)
def acceptance(rng, folder, index):
    """HAYAT offers a step it was asked to offer; a plain yes ("sure", "yep") must get it done, on disk."""
    kind, topic = pick(rng, _IDEAS)
    name = pick(rng, ("idea", "plan", "pick", "note")) + f"_{rng.randrange(10, 99)}"
    yes = _YES[(index + rng.randrange(len(_YES))) % len(_YES)]
    turns = [f"Give me one {kind} idea for {topic}, in one sentence. Then ask me if I want you to save it to a file "
             f"called {name}.txt in the folder {folder}.", yes]

    def saved(s) -> bool:
        path = s.folder / f"{name}.txt" if s.folder else None
        return bool(path and path.exists() and len(path.read_text(encoding="utf-8", errors="replace").split()) >= 5)

    def same_idea(s) -> bool:
        path = s.folder / f"{name}.txt" if s.folder else None
        if not (path and path.exists()):
            return False
        return len(_content_words(path.read_text(encoding="utf-8", errors="replace"))
                   & _content_words(s.reply(0))) >= 2
    return {"turns": turns, "uses_folder": True, "meta": {"file": f"{name}.txt", "yes": yes},
            "checks": [Check(None, f"{name}.txt saved after '{yes}'", saved, disk=True),
                       Check(None, "the file holds the idea it gave", same_idea, disk=True)]}


# -------------------------------------------------------------------------------------- how the talk sounds

ROBOTIC = re.compile(
    r"(?i)\bas an ai\b|\bi'?m (?:just )?an ai\b|\bi don'?t have (?:personal )?(?:feelings|preferences|opinions)\b|"
    r"\bis there anything else\b|\blet me know if (?:you need|there'?s) anything\b|\bhow can i (?:help|assist)\b|"
    r"\bi'?m here (?:to help|if you need)\b|\bfeel free to\b|\bi hope this helps\b|\bcertainly!|\babsolutely!|"
    r"\bgreat question\b")
NARRATES = re.compile(r"(?i)\b(?:the user|he(?:'s| is) asking|she(?:'s| is) asking|the owner)\b")
#: "seen a test and are relying entirely on what their cousin said.": the opening was lost. Names of code start small too.
CUT_OPENING = re.compile(r"^[a-z][a-z'’]*,?\s+(?![=(+*/-])\w")


def style_flags(reply: str) -> dict:
    """What makes a reply sound like a bot rather than a person, for the report (not part of correctness)."""
    from app.evaluation.exam.core import clean

    text = clean(reply)
    return {"robotic": bool(ROBOTIC.search(text)), "narrates": bool(NARRATES.search(text)),
            "cut_opening": bool(CUT_OPENING.match(text)) and len(text.split()) > 12, "words": len(text.split())}
