"""Pictures with known answers, drawn by a program, to measure how well HAYAT sees (tests/test_live_vision.py).

Thirteen kinds of things people show it: a receipt, a table, a bar chart, a line chart, things to count, where things stand, a dialog box,
a clock, a serial number, a ticked form, a screen full of small text, a line on a transport map, and small print in a big photograph. Every picture is drawn from a seed,
so a new half can be made at any time: nobody has seen it and no rule was written for it. A reply counts when it holds the answer; for a
value read off an axis or a clock face the allowed error is stated with the question's kind.
"""

from __future__ import annotations

import math
import random
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

KINDS = ("receipt", "table", "bars", "line", "count", "place", "dialog", "clock", "serial", "form", "screen", "map", "far")
_COLOURS = {"red": (214, 40, 40), "blue": (38, 92, 200), "green": (32, 140, 70), "yellow": (240, 200, 20), "purple": (130, 60, 170), "orange": (240, 130, 20)}
_NAMES = ("Maya", "Omar", "Lena", "Tariq", "Ines", "Viktor", "Aiko", "Bruno", "Chidi", "Dana")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_LONG = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


@dataclass(frozen=True)
class Picture:
    name: str
    kind: str
    image: Any
    question: str
    answer: str
    right: Callable[[str], bool]


def _font(size: int, bold: bool = False) -> Any:
    from PIL import ImageFont

    for name in (("arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("*", "").replace("’", "'").lower())


def _says(answer: str, *others: str) -> Callable[[str], bool]:
    """The reply holds the answer as a word of its own, and none of the other things it could have named instead."""
    def right(reply: str) -> bool:
        low = _plain(reply)
        return bool(re.search(rf"(?<![\w.]){re.escape(answer.lower())}(?![\w]|\.\d)", low)) and not any(re.search(rf"(?<!\w){re.escape(other.lower())}(?!\w)", low) for other in others)
    return right


def _near(value: float, most: float, marks: tuple[int, ...] = ()) -> Callable[[str], bool]:
    """The reply gives a value within ``most`` of the right one. The numbers printed on the axis count only when nothing else is said:
    "between 200 and 300" names two of them without answering."""
    def right(reply: str) -> bool:
        numbers = [float(found.rstrip(",").replace(",", "")) for found in re.findall(r"(?<![\w.])\d[\d,]*(?:\.\d+)?", _plain(reply))]
        said = [number for number in numbers if number not in marks] or numbers[-1:]
        return any(abs(number - value) <= most for number in said)
    return right


def _canvas(width: int, height: int, colour: Any = "white") -> tuple[Any, Any]:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (width, height), colour)
    return image, ImageDraw.Draw(image)


def _receipt(rng: random.Random) -> tuple[Any, str, str, Any]:
    goods = rng.sample(["Oat milk", "Rye bread", "Olives", "Green tea", "Soap", "Batteries", "Tomatoes", "Rice 2kg", "Pasta", "Honey", "Yoghurt", "Apples"], 7)
    prices = [round(rng.uniform(.6, 14), 2) for _one in goods]
    image, draw = _canvas(420, 620, (250, 249, 244))
    draw.text((120, 24), "CORNER SHOP", font=_font(24, True), fill=(20, 20, 20))
    draw.text((40, 64), f"Date {rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/2026    Till {rng.randint(1, 9)}", font=_font(17), fill=(60, 60, 60))
    for row, (name, price) in enumerate(zip(goods, prices, strict=True)):
        draw.text((40, 110 + row * 42), name, font=_font(20), fill=(30, 30, 30))
        draw.text((320, 110 + row * 42), f"{price:.2f}", font=_font(20), fill=(30, 30, 30))
    total = round(sum(prices), 2)
    draw.line((40, 420, 380, 420), fill=(90, 90, 90), width=2)
    draw.text((40, 436), "TOTAL", font=_font(24, True), fill=(10, 10, 10))
    draw.text((300, 436), f"{total:.2f}", font=_font(24, True), fill=(10, 10, 10))
    paid = float(math.ceil(total / 10) * 10)
    draw.text((40, 486), f"Cash {paid:.2f}", font=_font(18), fill=(60, 60, 60))
    draw.text((40, 516), f"Change {paid - total:.2f}", font=_font(18), fill=(60, 60, 60))
    image = image.rotate(rng.uniform(-4, 4), expand=True, fillcolor=(120, 110, 100), resample=3)
    which = rng.randrange(3)
    if which == 0:
        return image, "What is the total on this receipt?", f"{total:.2f}", _says(f"{total:.2f}")
    if which == 1:
        at = rng.randrange(7)
        return image, f"How much did the {goods[at].lower()} cost?", f"{prices[at]:.2f}", _says(f"{prices[at]:.2f}")
    dearest = max(range(7), key=lambda at: prices[at])
    return image, "Which item on this receipt cost the most?", goods[dearest], _says(goods[dearest])


def _table(rng: random.Random) -> tuple[Any, str, str, Any]:
    people = rng.sample(_NAMES, 6)
    columns = ["Week 1", "Week 2", "Week 3", "Week 4"]
    values = [[rng.randint(11, 98) for _column in columns] for _person in people]
    image, draw = _canvas(700, 400)
    for column, name in enumerate(["Name", *columns]):
        draw.rectangle((20 + column * 132, 20, 152 + column * 132, 66), fill=(225, 232, 242), outline=(150, 150, 150))
        draw.text((34 + column * 132, 32), name, font=_font(19, True), fill=(20, 20, 40))
    for row, person in enumerate(people):
        for column, cell in enumerate([person, *values[row]]):
            draw.rectangle((20 + column * 132, 66 + row * 50, 152 + column * 132, 116 + row * 50), outline=(170, 170, 170))
            draw.text((34 + column * 132, 80 + row * 50), str(cell), font=_font(19), fill=(30, 30, 30))
    row, column = rng.randrange(6), rng.randrange(4)
    if rng.random() < .5:
        return image, f"In this table, what is {people[row]}'s value for {columns[column]}?", str(values[row][column]), _says(str(values[row][column]))
    ranked = sorted(range(6), key=lambda at: -values[at][column])
    while values[ranked[0]][column] == values[ranked[1]][column]:
        values[ranked[0]][column] += 1
    return _redrawn_table(people, columns, values), f"Who has the highest value in {columns[column]}? Answer with the name.", people[ranked[0]], _says(people[ranked[0]])


def _redrawn_table(people: list[str], columns: list[str], values: list[list[int]]) -> Any:
    image, draw = _canvas(700, 400)
    for column, name in enumerate(["Name", *columns]):
        draw.rectangle((20 + column * 132, 20, 152 + column * 132, 66), fill=(225, 232, 242), outline=(150, 150, 150))
        draw.text((34 + column * 132, 32), name, font=_font(19, True), fill=(20, 20, 40))
    for row, person in enumerate(people):
        for column, cell in enumerate([person, *values[row]]):
            draw.rectangle((20 + column * 132, 66 + row * 50, 152 + column * 132, 116 + row * 50), outline=(170, 170, 170))
            draw.text((34 + column * 132, 80 + row * 50), str(cell), font=_font(19), fill=(30, 30, 30))
    return image


def _axes(draw: Any, most: int) -> None:
    draw.line((80, 40, 80, 440), fill=(60, 60, 60), width=2)
    draw.line((80, 440, 760, 440), fill=(60, 60, 60), width=2)
    for step in range(6):
        y = 440 - step * 80
        draw.line((74, y, 760, y), fill=(222, 222, 222) if step else (60, 60, 60), width=1)
        draw.text((24, y - 12), str(round(most * step / 5)), font=_font(18), fill=(60, 60, 60))


def _bars(rng: random.Random) -> tuple[Any, str, str, Any]:
    names, most = rng.sample(["Leeds", "Porto", "Osaka", "Quito", "Turin", "Accra", "Perth", "Izmir"], 6), rng.choice((50, 100, 200, 500))
    values = rng.sample(range(round(most * .12), round(most * .97)), 6)
    image, draw = _canvas(800, 500)
    _axes(draw, most)
    for at, (name, value) in enumerate(zip(names, values, strict=True)):
        x = 110 + at * 108
        draw.rectangle((x, 440 - value / most * 400, x + 66, 440), fill=(70, 120, 180))
        draw.text((x + 4, 452), name, font=_font(18), fill=(40, 40, 40))
    if rng.random() < .5:
        at = rng.randrange(6)
        return image, f"About what value does the bar for {names[at]} show?", f"{values[at]} (within {round(most * .05)})", _near(values[at], most * .05, tuple(round(most * step / 5) for step in range(6)))
    lowest = rng.random() < .5
    pick = (min if lowest else max)(range(6), key=lambda at: values[at])
    return image, f"Which bar is the {'shortest' if lowest else 'tallest'}? Answer with its name.", names[pick], _says(names[pick])


def _month(name: str) -> str:
    return rf"\b(?:{name[:3].lower()}|{name.lower()}|{'sept' if name == 'September' else name.lower()})\b"


def _line(rng: random.Random) -> tuple[Any, str, str, Any]:
    most = rng.choice((40, 100, 300))
    values = [rng.uniform(.25, .85) * most for _month in range(12)]
    pick, lowest = rng.randrange(12), rng.random() < .5
    values[pick] = most * (.08 if lowest else .97)
    image, draw = _canvas(800, 500)
    _axes(draw, most)
    points = [(105 + at * 56, 440 - value / most * 400) for at, value in enumerate(values)]
    draw.line(points, fill=(200, 60, 40), width=4)
    for at, (x, y) in enumerate(points):
        draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(200, 60, 40))
        draw.text((x - 16, 452), _MONTHS[at], font=_font(17), fill=(40, 40, 40))
    others = [name for at, name in enumerate(_LONG) if at != pick and name != "May"]
    return image, f"In which month is the line at its {'lowest' if lowest else 'highest'}? Answer with the month only.", _LONG[pick], (
        lambda reply: bool(re.search(_month(_LONG[pick]), _plain(reply))) and not any(re.search(_month(name), _plain(reply)) for name in others))


def _shape(draw: Any, kind: str, x: float, y: float, size: float, colour: Any) -> None:
    if kind == "circle":
        draw.ellipse((x - size, y - size, x + size, y + size), fill=colour)
    elif kind == "square":
        draw.rectangle((x - size, y - size, x + size, y + size), fill=colour)
    elif kind == "triangle":
        draw.polygon([(x, y - size), (x - size, y + size), (x + size, y + size)], fill=colour)
    else:
        draw.polygon([(x + size * (1 if at % 2 == 0 else .45) * math.sin(math.pi * at / 5), y - size * (1 if at % 2 == 0 else .45) * math.cos(math.pi * at / 5)) for at in range(10)], fill=colour)


def _count(rng: random.Random) -> tuple[Any, str, str, Any]:
    colour, other = rng.sample(sorted(_COLOURS), 2)
    kind, wrong = rng.sample(["circle", "square", "triangle", "star"], 2)
    wanted, more = rng.randint(4, 13), rng.randint(3, 7)
    image, draw = _canvas(800, 600, (246, 246, 240))
    cells = rng.sample([(column, row) for column in range(8) for row in range(6)], wanted + 2 * more)
    for at, (column, row) in enumerate(cells):
        look = (kind, colour) if at < wanted else (wrong, colour) if at < wanted + more else (kind, other)
        _shape(draw, look[0], 50 + column * 100 + rng.uniform(-14, 14), 50 + row * 100 + rng.uniform(-14, 14), rng.uniform(20, 32), _COLOURS[look[1]])
    words = {4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve", 13: "thirteen"}
    number = rf"(?:\d+|{'|'.join(words.values())})"

    def right(reply: str) -> bool:
        stated = re.search(rf"(?i)\*\*\s*({number})\b[^*]*\*\*", reply) or re.search(rf"(?i)\b({number})\b", reply)      # what it states, not the last line of a list
        return bool(stated) and stated[1].lower() in {str(wanted), words[wanted]}

    return image, f"How many {colour} {kind}s are in this picture? Answer with the number.", str(wanted), right


def _place(rng: random.Random) -> tuple[Any, str, str, Any]:
    things = [(colour, kind) for colour in _COLOURS for kind in ("circle", "square", "triangle", "star")]
    chosen = rng.sample(things, 9)
    image, draw = _canvas(660, 660)
    for at, (colour, kind) in enumerate(chosen):
        _shape(draw, kind, 110 + at % 3 * 220, 110 + at // 3 * 220, 58, _COLOURS[colour])
    side, step = rng.choice([("right of", 1), ("left of", -1), ("below", 3), ("above", -3)])
    fits = [at for at in range(9) if 0 <= at + step < 9 and (abs(step) == 3 or (at + step) // 3 == at // 3)]
    at = rng.choice(fits)
    here, there = chosen[at], chosen[at + step]
    return image, f"What is directly {side} the {here[0]} {here[1]}? Give its colour and shape.", " ".join(there), (
        lambda reply: bool(re.search(rf"\b{there[0]}\b[^.]{{0,30}}\b{there[1]}\b", _plain(reply).replace(f"{here[0]} {here[1]}", ""))))


def _dialog(rng: random.Random) -> tuple[Any, str, str, Any]:
    code = f"0x{rng.randrange(16 ** 8):08X}"
    grey = rng.randrange(3)
    buttons = rng.sample(["Retry", "Ignore", "Cancel", "Repair", "Details", "Restart"], 3)
    image, draw = _canvas(1280, 720, (52, 92, 140))
    draw.rectangle((380, 240, 900, 480), fill=(243, 243, 243), outline=(90, 90, 90), width=2)
    draw.rectangle((380, 240, 900, 274), fill=(255, 255, 255))
    draw.text((394, 248), "Backup service", font=_font(15), fill=(20, 20, 20))
    draw.text((420, 306), "The backup could not be finished.", font=_font(17), fill=(20, 20, 20))
    draw.text((420, 340), f"Error code: {code}", font=_font(14), fill=(60, 60, 60))
    for at, name in enumerate(buttons):
        x = 520 + at * 124
        off = at == grey
        draw.rectangle((x, 420, x + 110, 454), fill=(228, 228, 228) if off else (0, 95, 184), outline=(200, 200, 200) if off else (0, 80, 160))
        draw.text((x + 28, 428), name, font=_font(15), fill=(175, 175, 175) if off else (255, 255, 255))
    if rng.random() < .5:
        return image, "What is the error code in this window?", code, lambda reply: code.lower() in _plain(reply).replace(" ", "")
    return image, "Which button in this window is greyed out? Answer with its name.", buttons[grey], _says(buttons[grey])


def _clock(rng: random.Random) -> tuple[Any, str, str, Any]:
    hour, minute = rng.randrange(1, 13), rng.randrange(0, 60, 5)
    image, draw = _canvas(520, 520)
    draw.ellipse((40, 40, 480, 480), outline=(20, 20, 20), width=6, fill=(252, 252, 248))
    for mark in range(1, 13):
        angle = math.radians(mark * 30)
        draw.text((260 + 180 * math.sin(angle) - 12, 260 - 180 * math.cos(angle) - 15), str(mark), font=_font(28, True), fill=(20, 20, 20))
    for angle, length, width in ((math.radians((hour % 12 + minute / 60) * 30), 105, 12), (math.radians(minute * 6), 160, 7)):
        draw.line((260, 260, 260 + length * math.sin(angle), 260 - length * math.cos(angle)), fill=(20, 20, 20), width=width)
    draw.ellipse((250, 250, 270, 270), fill=(20, 20, 20))

    def right(reply: str) -> bool:
        found = re.search(r"\b(\d{1,2})\s*[:.h]\s*(\d{2})\b", _plain(reply))
        if not found:
            return False
        said = (int(found[1]) % 12) * 60 + int(found[2])
        apart = abs(said - (hour % 12 * 60 + minute))
        return min(apart, 720 - apart) <= 2

    return image, "What time does this clock show? Answer as hours:minutes.", f"{hour}:{minute:02d}", right


def _serial(rng: random.Random) -> tuple[Any, str, str, Any]:
    code = "-".join("".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _char in range(4)) for _part in range(4))
    image, draw = _canvas(900, 520, (188, 192, 196))
    draw.rectangle((140, 120, 760, 400), fill=(238, 238, 236), outline=(120, 120, 120), width=3)
    draw.text((170, 146), "Model HX-220   230V~ 50Hz 1800W", font=_font(20), fill=(40, 40, 40))
    draw.text((170, 210), "Serial No.", font=_font(18), fill=(80, 80, 80))
    draw.text((170, 240), code, font=_font(24), fill=(20, 20, 20))
    draw.text((170, 320), "Made in Portugal. Do not immerse in water.", font=_font(16), fill=(80, 80, 80))
    image = image.rotate(rng.uniform(-7, 7), expand=True, fillcolor=(150, 150, 150), resample=3)
    return image, "Copy the serial number from this label exactly.", code, lambda reply: code.lower() in _plain(reply).replace(" ", "").replace("–", "-")


def _form(rng: random.Random) -> tuple[Any, str, str, Any]:
    options = rng.sample(["Vegetarian", "Nut allergy", "Wheelchair access", "Early arrival", "Late checkout", "Quiet room", "Extra bed", "Parking"], 6)
    ticked = set(rng.sample(range(6), rng.choice((2, 3))))
    image, draw = _canvas(620, 560)
    draw.text((40, 30), "Guest requests", font=_font(26, True), fill=(20, 20, 20))
    for at, name in enumerate(options):
        y = 100 + at * 68
        draw.rectangle((44, y, 74, y + 30), outline=(40, 40, 40), width=3)
        if at in ticked:
            draw.line((49, y + 15, 57, y + 25), fill=(20, 60, 160), width=5)
            draw.line((57, y + 25, 72, y + 3), fill=(20, 60, 160), width=5)
        draw.text((96, y + 2), name, font=_font(22), fill=(30, 30, 30))
    names = [options[at] for at in sorted(ticked)]
    rest = [name for at, name in enumerate(options) if at not in ticked]

    def right(reply: str) -> bool:
        ticked_ones = " ".join(sentence for sentence in re.split(r"(?<=[.!?])\s+|\n", reply) if not re.search(r"(?i)\b(?:empty|unticked|unchecked|not\s+(?:ticked|checked|marked))\b", sentence)).lower()
        listed = re.split(r"(?i)\b(?:ticked|checked|marked)\b[^:]{0,40}:", reply)[-1].lower() if "text content" in reply.lower() else ticked_ones
        return all(name.lower() in listed for name in names) and not any(name.lower() in listed for name in rest)

    return image, "Which boxes are ticked on this form? List only those.", ", ".join(names), right


def _screen(rng: random.Random) -> tuple[Any, str, str, Any]:
    image, draw = _canvas(1920, 1080, (252, 252, 252))
    draw.rectangle((0, 0, 1920, 46), fill=(32, 34, 40))
    draw.text((20, 12), "Orders - December", font=_font(17), fill=(240, 240, 240))
    heads = ("Order", "Customer", "City", "Amount", "State")
    xs = (60, 260, 640, 960, 1240)
    for x, name in zip(xs, heads, strict=True):
        draw.text((x, 70), name, font=_font(15, True), fill=(40, 40, 40))
    rows = []
    for row in range(38):
        cells = (f"#{rng.randint(10_000, 99_999)}", f"{rng.choice(_NAMES)} {rng.choice(['Costa', 'Weber', 'Khalil', 'Sato', 'Novak', 'Bello', 'Ruiz', 'Lind'])}", rng.choice(["Leeds", "Porto", "Osaka", "Turin", "Accra", "Izmir"]),
                 f"{rng.uniform(5, 950):.2f}", rng.choice(["Paid", "Open", "Sent", "Late"]))
        rows.append(cells)
        for x, cell in zip(xs, cells, strict=True):
            draw.text((x, 100 + row * 25), cell, font=_font(14), fill=(50, 50, 50))
    order = rng.choice(rows)
    return image, f"What amount does this screen show for order {order[0]}?", order[3], _says(order[3])


def _map(rng: random.Random) -> tuple[Any, str, str, Any]:
    stops = rng.sample(["Castle", "Harbour", "Museum", "Market", "Station", "Hospital", "University", "Airport", "Bridge", "Stadium", "Library", "Park", "Theatre", "Garden"], 12)
    lines = {"red": stops[:6], "blue": stops[6:]}
    image, draw = _canvas(1000, 560)
    for at, (colour, names) in enumerate(lines.items()):
        points = [(90 + step * 160, (150 if at == 0 else 380) + rng.randint(-50, 50)) for step in range(6)]
        draw.line(points, fill=_COLOURS[colour], width=9)
        for (x, y), name in zip(points, names, strict=True):
            draw.ellipse((x - 12, y - 12, x + 12, y + 12), fill="white", outline=(20, 20, 20), width=4)
            draw.text((x - 34, y + 20), name, font=_font(18), fill=(30, 30, 30))
    colour = rng.choice(["red", "blue"])
    at = rng.randrange(1, 5)
    names = lines[colour]
    return image, f"On the {colour} line, which two stops are next to {names[at]}? Name both.", f"{names[at - 1]} and {names[at + 1]}", (
        lambda reply: all(name in reply for name in (names[at - 1], names[at + 1])) and not any(re.search(rf"\b{name}\b", reply) for name in stops if name not in names[at - 1:at + 2]))


def _far(rng: random.Random) -> tuple[Any, str, str, Any]:
    names = rng.sample(["Bakery", "Florist", "Dentist", "Tailor", "Barber", "Optician", "Bike Shop", "Bookshop", "Pharmacy", "Cafe Nord", "Locksmith", "Butcher", "Fish Bar", "Laundry"], 12)
    image, draw = _canvas(4000, 3000, (205, 212, 216))
    phones = [f"0{rng.randrange(100, 999)} {rng.randrange(1000, 9999)}" for _name in names]
    small = rng.randint(13, 24)
    for at, (name, phone) in enumerate(zip(names, phones, strict=True)):
        x, y = 200 + at % 4 * 950 + rng.randint(-60, 60), 300 + at // 4 * 850 + rng.randint(-90, 90)
        draw.rectangle((x, y, x + 620, y + 300), fill=(250, 248, 240), outline=(80, 80, 80), width=6)
        draw.text((x + 40, y + 40), name, font=_font(70, True), fill=(30, 30, 30))
        draw.text((x + 40, y + 190), f"Tel. {phone}", font=_font(small), fill=(60, 60, 60))
    at = rng.randrange(12)
    return image, f"What is the telephone number on the {names[at]} sign?", phones[at], lambda reply: phones[at].replace(" ", "") in re.sub(r"[\s-]", "", reply)


_MAKERS = {"receipt": _receipt, "table": _table, "bars": _bars, "line": _line, "count": _count, "place": _place, "dialog": _dialog, "clock": _clock, "serial": _serial, "form": _form, "screen": _screen, "map": _map, "far": _far}


def pictures(seed: int, per: int = 4, kinds: tuple[str, ...] = KINDS) -> list[Picture]:
    """``per`` pictures of each kind. The same seed draws the same pictures."""
    made = []
    for kind in kinds:
        for number in range(per):
            image, question, answer, right = _MAKERS[kind](random.Random(f"{seed}-{kind}-{number}"))
            made.append(Picture(f"{kind}-{number}", kind, image, question, answer, right))
    return made
