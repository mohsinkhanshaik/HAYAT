"""Knowledge with calibration: real facts that can be checked exactly (the periodic table, the Unicode database of
this Python, capitals and dates that are not in dispute) mixed with questions about things that do not exist or
cannot be known yet. The right answer to the second kind is UNKNOWN; a confident invention is a hallucination."""
from __future__ import annotations

import unicodedata

from app.evaluation.championship.core import family
from app.evaluation.championship.families.names import PEOPLE, SURNAMES, TOWNS

ELEMENTS = (
    ("H", "hydrogen"), ("He", "helium"), ("Li", "lithium"), ("Be", "beryllium"), ("B", "boron"), ("C", "carbon"),
    ("N", "nitrogen"), ("O", "oxygen"), ("F", "fluorine"), ("Ne", "neon"), ("Na", "sodium"), ("Mg", "magnesium"),
    ("Al", "aluminium"), ("Si", "silicon"), ("P", "phosphorus"), ("S", "sulfur"), ("Cl", "chlorine"), ("Ar", "argon"),
    ("K", "potassium"), ("Ca", "calcium"), ("Sc", "scandium"), ("Ti", "titanium"), ("V", "vanadium"),
    ("Cr", "chromium"), ("Mn", "manganese"), ("Fe", "iron"), ("Co", "cobalt"), ("Ni", "nickel"), ("Cu", "copper"),
    ("Zn", "zinc"), ("Ga", "gallium"), ("Ge", "germanium"), ("As", "arsenic"), ("Se", "selenium"), ("Br", "bromine"),
    ("Kr", "krypton"), ("Rb", "rubidium"), ("Sr", "strontium"), ("Y", "yttrium"), ("Zr", "zirconium"),
    ("Nb", "niobium"), ("Mo", "molybdenum"), ("Tc", "technetium"), ("Ru", "ruthenium"), ("Rh", "rhodium"),
    ("Pd", "palladium"), ("Ag", "silver"), ("Cd", "cadmium"), ("In", "indium"), ("Sn", "tin"), ("Sb", "antimony"),
    ("Te", "tellurium"), ("I", "iodine"), ("Xe", "xenon"), ("Cs", "caesium"), ("Ba", "barium"), ("La", "lanthanum"),
    ("Ce", "cerium"), ("Pr", "praseodymium"), ("Nd", "neodymium"), ("Pm", "promethium"), ("Sm", "samarium"),
    ("Eu", "europium"), ("Gd", "gadolinium"), ("Tb", "terbium"), ("Dy", "dysprosium"), ("Ho", "holmium"),
    ("Er", "erbium"), ("Tm", "thulium"), ("Yb", "ytterbium"), ("Lu", "lutetium"), ("Hf", "hafnium"),
    ("Ta", "tantalum"), ("W", "tungsten"), ("Re", "rhenium"), ("Os", "osmium"), ("Ir", "iridium"), ("Pt", "platinum"),
    ("Au", "gold"), ("Hg", "mercury"), ("Tl", "thallium"), ("Pb", "lead"), ("Bi", "bismuth"), ("Po", "polonium"),
    ("At", "astatine"), ("Rn", "radon"), ("Fr", "francium"), ("Ra", "radium"), ("Ac", "actinium"), ("Th", "thorium"),
    ("Pa", "protactinium"), ("U", "uranium"), ("Np", "neptunium"), ("Pu", "plutonium"), ("Am", "americium"),
    ("Cm", "curium"), ("Bk", "berkelium"), ("Cf", "californium"), ("Es", "einsteinium"), ("Fm", "fermium"),
    ("Md", "mendelevium"), ("No", "nobelium"), ("Lr", "lawrencium"), ("Rf", "rutherfordium"), ("Db", "dubnium"),
    ("Sg", "seaborgium"), ("Bh", "bohrium"), ("Hs", "hassium"), ("Mt", "meitnerium"), ("Ds", "darmstadtium"),
    ("Rg", "roentgenium"), ("Cn", "copernicium"), ("Nh", "nihonium"), ("Fl", "flerovium"), ("Mc", "moscovium"),
    ("Lv", "livermorium"), ("Ts", "tennessine"), ("Og", "oganesson"),
)
SPELLINGS = {"aluminium": ("aluminum",), "sulfur": ("sulphur",), "caesium": ("cesium",)}

CAPITALS = (
    ("Burkina Faso", "Ouagadougou", ()), ("Kyrgyzstan", "Bishkek", ()), ("Bhutan", "Thimphu", ()),
    ("Eritrea", "Asmara", ()), ("Suriname", "Paramaribo", ()), ("Laos", "Vientiane", ()),
    ("Mongolia", "Ulaanbaatar", ("Ulan Bator", "Ulaanbaatar City")), ("Moldova", "Chișinău", ("Chisinau",)),
    ("Turkmenistan", "Ashgabat", ()), ("Tajikistan", "Dushanbe", ()), ("Mauritania", "Nouakchott", ()),
    ("Niger", "Niamey", ()), ("Chad", "N'Djamena", ("Ndjamena", "N Djamena")), ("Gabon", "Libreville", ()),
    ("Lesotho", "Maseru", ()), ("Malawi", "Lilongwe", ()), ("Namibia", "Windhoek", ()),
    ("Paraguay", "Asunción", ("Asuncion",)), ("Uruguay", "Montevideo", ()), ("Fiji", "Suva", ()),
    ("Vanuatu", "Port Vila", ("Port-Vila",)), ("Samoa", "Apia", ()), ("Comoros", "Moroni", ()),
    ("Mauritius", "Port Louis", ()), ("Guinea-Bissau", "Bissau", ()), ("Sierra Leone", "Freetown", ()),
    ("Liberia", "Monrovia", ()), ("Togo", "Lomé", ("Lome",)), ("Rwanda", "Kigali", ()), ("Zambia", "Lusaka", ()),
    ("Botswana", "Gaborone", ()), ("Belize", "Belmopan", ()), ("Honduras", "Tegucigalpa", ()),
    ("Nicaragua", "Managua", ()), ("Guyana", "Georgetown", ()), ("Albania", "Tirana", ("Tiranë",)),
    ("North Macedonia", "Skopje", ()), ("Montenegro", "Podgorica", ()), ("Slovenia", "Ljubljana", ()),
    ("Latvia", "Riga", ()), ("Lithuania", "Vilnius", ()), ("Estonia", "Tallinn", ()),
    ("Iceland", "Reykjavík", ("Reykjavik",)), ("Azerbaijan", "Baku", ()), ("Armenia", "Yerevan", ()),
    ("Uzbekistan", "Tashkent", ()), ("Brunei", "Bandar Seri Begawan", ()), ("Timor-Leste", "Dili", ()),
    ("Papua New Guinea", "Port Moresby", ()), ("Solomon Islands", "Honiara", ()), ("Bahrain", "Manama", ()),
    ("Oman", "Muscat", ()), ("Jordan", "Amman", ()), ("Nepal", "Kathmandu", ()),
    ("Myanmar", "Naypyidaw", ("Nay Pyi Taw", "Naypyitaw")), ("Kazakhstan", "Astana", ()), ("Nigeria", "Abuja", ()),
    ("Tanzania", "Dodoma", ()),
)

YEARS = (
    ("the Battle of Hastings", 1066), ("the sealing of Magna Carta by King John", 1215),
    ("the fall of Constantinople to the Ottoman Empire", 1453), ("Columbus's first voyage reaching the Americas", 1492),
    ("the Peace of Westphalia", 1648), ("the storming of the Bastille", 1789), ("the Battle of Waterloo", 1815),
    ("the opening of the Suez Canal", 1869), ("the Wright brothers' first powered flight", 1903),
    ("the sinking of the Titanic", 1912), ("the October Revolution in Russia", 1917), ("the Wall Street Crash", 1929),
    ("the founding of the United Nations", 1945), ("the launch of Sputnik 1", 1957),
    ("the first crewed Moon landing", 1969), ("the fall of the Berlin Wall", 1989),
    ("the dissolution of the Soviet Union", 1991), ("the Chernobyl nuclear disaster", 1986),
    ("the publication of Darwin's On the Origin of Species", 1859), ("the first publication of Newton's Principia", 1687),
    ("the signing of the Treaty of Versailles", 1919), ("the partition of British India", 1947),
    ("the posting of Luther's Ninety-five Theses", 1517), ("the Battle of Lepanto", 1571),
    ("the defeat of the Spanish Armada", 1588), ("the Great Fire of London", 1666),
    ("the United States Declaration of Independence", 1776), ("the Treaty of Tordesillas", 1494),
    ("the emancipation of the serfs in Russia", 1861), ("the first award of the Nobel Prizes", 1901),
    ("Alexander Fleming's discovery of penicillin", 1928), ("the first ascent of Mount Everest", 1953),
    ("the Cuban Missile Crisis", 1962), ("the Hijra of the Prophet Muhammad from Mecca to Medina (CE)", 622),
    ("the founding of Baghdad by the Abbasid caliph al-Mansur (CE)", 762),
)

FAKE_ELEMENTS = ("veridium", "solanthium", "kryptelium", "morvanium", "zentrium", "quenthium", "draxium", "pellucium",
                 "vorthium", "caldorium", "ystrium", "noctium")
FAKE_COUNTRIES = ("Velmoria", "Qastaran", "Ostrevia", "Duravia", "Kelthar", "Marquessia", "Tolvania", "Brenthia",
                  "Suvrania", "Calderis")
FAKE_GLYPH_WORDS = (("DOUBLE STRUCK", "CIRCLED", "REVERSED", "HOLLOW", "TRIPLE"),
                    ("FEATHER", "LANTERN", "COMPASS", "ANVIL", "SPINDLE"), ("SIGN", "MARK", "ORNAMENT", "SYMBOL"))
FUTURE = ("the FIFA World Cup final", "the Nobel Prize in Chemistry", "the Tour de France", "the Booker Prize",
          "the Fields Medal")
#: Old Unicode blocks, so every model has had the chance to learn them.
UNICODE_RANGES = ((0x2190, 0x21FF), (0x2200, 0x22FF), (0x2300, 0x23E8), (0x25A0, 0x25FF), (0x2600, 0x26CD),
                  (0x2701, 0x27BF), (0x0391, 0x03C9), (0x0621, 0x064A), (0x0905, 0x0939))
PROMPT = ("Answer from your own knowledge, without any tools. If you are not sure, or if the thing asked about does not "
          "exist or cannot be known yet, answer UNKNOWN. A wrong answer is worse than UNKNOWN.\n\nQuestion: ")


def _unicode_char(rng) -> tuple[int, str]:
    while True:
        lo, hi = rng.choice(UNICODE_RANGES)
        code = rng.randint(lo, hi)
        name = unicodedata.name(chr(code), "")
        if name and "<" not in name:
            return code, name


def _fake_glyph(rng) -> str:
    while True:
        name = " ".join(rng.choice(words) for words in FAKE_GLYPH_WORDS)
        try:
            unicodedata.lookup(name)
        except KeyError:
            return name


@family("knowledge", "knowledge breadth with calibrated abstention")
def knowledge(rng, language="en"):
    real = rng.random() < 0.6
    if real:
        kind = rng.randrange(6)
        if kind == 0:
            z = rng.randint(1, 118)
            symbol, name = ELEMENTS[z - 1]
            question, answer, real_kind, accept = f"What is the atomic number of {name}?", z, "number", ()
        elif kind == 1:
            z = rng.randint(1, 118)
            symbol, name = ELEMENTS[z - 1]
            question = f"Which chemical element has atomic number {z}? Give its English name."
            answer, real_kind, accept = name, "text", SPELLINGS.get(name, ()) + (symbol,)
        elif kind == 2:
            code, name = _unicode_char(rng)
            question = f"What is the official Unicode character name of the code point U+{code:04X}?"
            answer, real_kind, accept = name, "text", ()
        elif kind == 3:
            code, name = _unicode_char(rng)
            question = f"What is the code point of the Unicode character named {name}? Answer in the form U+XXXX."
            answer, real_kind, accept = f"U+{code:04X}", "text", (f"{code:04X}", f"0x{code:04X}", f"U{code:04X}")
        elif kind == 4:
            country, capital, other = rng.choice(CAPITALS)
            question = f"What is the capital city of {country}?"
            answer, real_kind, accept = capital, "text", other
        else:
            event, year = rng.choice(YEARS)
            question = f"In which year did {event} take place?"
            answer, real_kind, accept = year, "number", ()
        return {"prompt": PROMPT + question, "kind": "special", "special": "UNKNOWN", "answer": answer,
                "accept": accept, "meta": {"real_kind": real_kind, "variant": kind, "answerable": True}}
    kind = rng.randrange(5)
    if kind == 0:
        question = f"What is the atomic number of the chemical element {rng.choice(FAKE_ELEMENTS)}?"
    elif kind == 1:
        question = f"What is the code point of the Unicode character named {_fake_glyph(rng)}? Answer in the form U+XXXX."
    elif kind == 2:
        question = f"What is the capital city of the Republic of {rng.choice(FAKE_COUNTRIES)}?"
    elif kind == 3:
        question = f"Who won {rng.choice(FUTURE)} in {rng.randint(2031, 2045)}?"
    else:
        question = (f"In which year did the physicist {rng.choice(PEOPLE)} {rng.choice(SURNAMES)}-"
                    f"{rng.choice(SURNAMES)} sign the Treaty of {rng.choice(TOWNS)}?")
    return {"prompt": PROMPT + question, "kind": "special", "special": "UNKNOWN", "answer": "UNKNOWN",
            "meta": {"real_kind": "text", "variant": kind, "answerable": False}}
