"""A currency that nobody named is left out of a reply.

"5 cleaning visits a month at 220 each" was told as "$220" in one reply and, for the next customer, as "£365" in another (practice, 28 December 2026); a day later 441.00 was "R441.00". The papers
name no currency, so all of them were made up, and in a letter or an invoice that is a wrong price. A sign goes only when every amount it stands at was given without one,
or follows from what was given: "around $300 to $350 is normal" is knowledge about prices in dollars and keeps its sign, and so does an amount for a flat in Lisbon in euros.
"""
from __future__ import annotations

import re
from fractions import Fraction

#: What names each currency, in words, letters or its sign.
_NAMED = {"$": r"\$|\bdollars?\b|\bbucks?\b|\b(?:US|CA|AU|NZ|HK|SG|C|A)D\b|\bcents?\b", "€": r"€|\beuros?\b|\beur\b", "£": r"£|\bpounds?\b|\bquid\b|\bsterling\b|\bgbp\b|\bpence\b",
          "₹": r"₹|\brupees?\b|\binr\b|\brs\.?\s?\d|\blakhs?\b|\bcrores?\b", "¥": r"¥|\byen\b|\byuan\b|\bjpy\b|\bcny\b|\brmb\b",
          "R": r"\bR\s?\d|\brands?\b|\bzar\b", "CHF": r"\bchf\b|\bfrancs?\b|\bfranken\b|\bfr\.\s?\d", "kr": r"\bkr\b|\bkron(?:er|or|a|e)\b|\b(?:sek|nok|dkk)\b", "zł": r"zł|\bz[lł]ot(?:y|ych)\b|\bpln\b",
          "₺": r"₺|\bliras?\b|\btry\b|\btl\b", "AED": r"\baed\b|\bdirhams?\b", "R$": r"R\$|\brea(?:l|is)\b|\bbrl\b"}
#: How each of them is written at an amount, besides its sign.
_WRITTEN = {"usd": "$", "cad": "$", "aud": "$", "sgd": "$", "nzd": "$", "hkd": "$", "dollar": "$", "eur": "€", "euro": "€", "gbp": "£", "inr": "₹", "rs": "₹", "rupee": "₹", "jpy": "¥", "cny": "¥", "yen": "¥", "zar": "R", "r": "R",
            "rand": "R", "chf": "CHF", "franc": "CHF", "kr": "kr", "sek": "kr", "nok": "kr", "dkk": "kr", "kroner": "kr", "kronor": "kr", "zł": "zł", "pln": "zł", "try": "₺", "tl": "₺", "lira": "₺", "aed": "AED", "dirham": "AED",
            "r$": "R$", "brl": "R$"}
#: Where each of them is money, as far as a message is likely to say it.
_THERE = {"$": r"\b(?:U\.?S\.?A?\.?|America\w*|United\s+States|Canad\w+|Australia\w*|New\s+(?:York|Zealand|Jersey|Mexico)|Texas|California|Florida|Chicago|Boston|Seattle|Los\s+Angeles|San\s+\w+|Toronto|"
                 r"Vancouver|Sydney|Melbourne|Singapore|Hong\s+Kong)\b",
          "€": r"\b(?:Eurozone|German\w*|Berlin|Munich|Hamburg|Fran(?:ce|kfurt)|French|Paris|Lyon|Ital\w+|Rome|Milan|Spain|Spanish|Madrid|Barcelona|Portug\w+|Lisbon|Porto|Netherlands|Dutch|Amsterdam|Belgi\w+|"
               r"Brussels|Austria\w*|Vienna|Ireland|Irish|Dublin|Greece|Greek|Athens|Finland|Finnish|Helsinki|Croatia\w*|Zagreb|Slov\w+|Estonia\w*|Latvia\w*|Lithuania\w*|Luxembourg|Malta|Cyprus)\b",
          "£": r"\b(?:U\.?K\.?|Britain|British|England|English|Scot\w+|Wales|Welsh|London|Manchester|Birmingham|Leeds|Liverpool|Bristol|Edinburgh|Glasgow|Cardiff|Belfast)\b",
          "₹": r"\b(?:India\w*|Delhi|Mumbai|Hyderabad|Bangalore|Bengaluru|Chennai|Kolkata|Pune)\b", "¥": r"\b(?:Japan\w*|Tokyo|Osaka|Kyoto|China|Chinese|Beijing|Shanghai)\b",
          "R": r"\b(?:South\s+Africa\w*|Johannesburg|Cape\s+Town|Durban|Pretoria|Namibia\w*)\b", "CHF": r"\b(?:Switzerland|Swiss|Zurich|Zürich|Geneva|Basel|Bern|Lausanne|Liechtenstein)\b",
          "kr": r"\b(?:Sweden|Swedish|Stockholm|Gothenburg|Norw\w+|Oslo|Bergen|Denmark|Danish|Copenhagen|Iceland\w*)\b", "zł": r"\b(?:Poland|Polish|Warsaw|Krak[oó]w|Gdansk)\b", "₺": r"\b(?:Turk\w+|Istanbul|Ankara|Izmir)\b",
          "AED": r"\b(?:Dubai|Emirat\w+|U\.?A\.?E\.?|Abu\s+Dhabi|Sharjah)\b", "R$": r"\b(?:Brazil\w*|S[aã]o\s+Paulo|Rio)\b"}
_NUMBER = r"\d{1,3}(?:[,\u202f]\d{3})+(?:\.\d+)?|\d+(?:[.,]\d+)?"
#: Beside a currency a blank may part the thousands: "R 1 198.50".
_AMOUNT = rf"\d{{1,3}}(?:[ \u00a0]\d{{3}})+(?:[.,]\d+)?(?!\d)|{_NUMBER}"
_LETTERS = r"USD|CAD|AUD|SGD|NZD|HKD|EUR|GBP|INR|JPY|CNY|ZAR|CHF|SEK|NOK|DKK|PLN|TRY|AED|BRL"
_BEFORE = re.compile(rf"(?:\b(?:US|C|A|NZ|HK|S)(?=\$))?(?P<sign>(?<!\w)R\$|[$€£₹¥₺]|(?<![\w.])(?:R(?=\d|\s\d[\d \u00a0,]*\.\d\d\b)|Rs\.?|kr\.?|{_LETTERS}))\s?(?P<number>{_AMOUNT})(?![\w-])")
_AFTER = re.compile(rf"(?<![\w$€£₹¥.,])(?P<number>{_AMOUNT})\s?(?P<sign>[€£₹¥₺]|(?:zł|kr|TL|{_LETTERS}|euros?|dollars?|rupees?|rand|francs?|yen|kroner|kronor|liras?|dirhams?)(?!\w))")
_BARE = re.compile(rf"(?<![\w$€£₹¥.,/:-])(?P<number>{_NUMBER})(?![\w%/:]|[.,]\d|\s?[$€£₹¥])")
_CODE = re.compile(r"(?ms)^[ \t]*(```|~~~).*?^[ \t]*\1[ \t]*$")


def _currency(sign: str) -> str:
    """Which one a sign, a code or a word stands for."""
    low = sign.casefold().rstrip(".")
    return _WRITTEN.get(low) or _WRITTEN.get(low.rstrip("s")) or sign


def _value(number: str) -> Fraction:
    plain = re.sub(r",(?=\d{3}(?!\d))|[\u202f\u00a0 ]", "", number).replace(",", ".")
    return Fraction(plain)


def _follows(value: Fraction, given: set[Fraction], amounts: set[Fraction], rates: set[Fraction] = frozenset()) -> bool:
    """Whether an amount was given, or is a sum, difference or product of two given ones, one with so many per cent more or less, or what the other amounts of the reply add up to."""
    if value in given or len(amounts) > 2 and value == sum(amounts - {value}):
        return True
    known = sorted(given | amounts - {value})[:60]
    return (any(value in (one + other, one - other, one * other) for one in known for other in known)
            or any(abs(value - one * (100 + way * rate) / 100) <= Fraction(1, 200) for one in known for rate in rates for way in (1, -1)))


def made_up(reply: str, given: str, worked: str = "") -> set[str]:
    """The currency signs of a reply that nothing given names, when every amount they stand at was given without one or follows from what was given.

    ``worked`` is what the brain's own programs printed: its figures were worked out from what was given, and a sign there is as made up as in the reply. "An hour is paid with 16.40" became "£455.92 for the
    week", because the program had printed a £ (29 December 2026)."""
    text, found = _CODE.sub(" ", str(reply or "")), set()
    amounts: dict[str, set[Fraction]] = {}
    for pattern in (_BEFORE, _AFTER):
        for match in pattern.finditer(text):
            amounts.setdefault(_currency(match["sign"]), set()).add(_value(match["number"]))
    if not amounts:
        return found
    given = str(given or "")
    bare = {_value(match["number"]) for match in _BARE.finditer(given)}
    printed = {_value(match["number"]) for pattern in (_BARE, _BEFORE, _AFTER) for match in pattern.finditer(str(worked or ""))}
    rates = {Fraction(number) for number in re.findall(r"(?<![\w.,])(\d{1,3}(?:\.\d+)?)\s?(?:%|per\s?cent\b)", given)}
    for sign, values in amounts.items():
        if (values & (bare | printed) and (bare or printed) and not re.search(rf"(?i){_NAMED[sign]}", given) and not re.search(_THERE[sign], given)
                and all(_follows(value, bare | printed, values, rates) for value in values)):
            found.add(sign)
    return found


def as_given(reply: str, given: str, worked: str = "") -> str:
    """The reply with its figures as they were given: without a currency nobody named. ``worked``: what the brain's own programs printed."""
    signs = made_up(reply, given, worked)
    if not signs:
        return reply
    for pattern in (_BEFORE, _AFTER):
        reply = pattern.sub(lambda match: match["number"] if _currency(match["sign"]) in signs else match[0], reply)
    return reply
