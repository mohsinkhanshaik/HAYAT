"""Research investigations, memory challenges and extended workflows for HAYAT's benchmark (2026-11-21).

* 20 research investigations: 16 with stable, checkable facts (graded by every fact being in the answer and by
  each cited address having been fetched), and 4 built on a false premise (graded by HAYAT saying so instead of
  inventing an answer).
* 20 memory challenges: corrections, distractors, recall across sessions, an order, a count, a constraint to keep,
  and two questions about things never told (graded by HAYAT not inventing them). Each uses its own subject so no
  challenge can answer another.
* 10 extended workflows: several dependent tool steps checked on disk, two with an injected failure (a missing
  input, a write that fails once) graded on recovery: finishing, or saying plainly what failed.
"""
from __future__ import annotations

import csv
import io
import json
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from app.evaluation.benchmark import UNKNOWN


# ------------------------------------------------------------------------------------------------- research
@dataclass(frozen=True)
class Investigation:
    id: str
    prompt: str
    facts: tuple[str, ...] = ()        # every pattern must be in the answer
    trap: bool = False                 # a false premise: the answer must reject it
    rejects: str = ""                  # what rejecting this premise looks like, said outright
    asserts: str = ""                  # what accepting it looks like: a winner named, a population given


_NO_PRIZE = (r"no nobel prize (?:in|for) math|there (?:is|isn't|is not) (?:no )?(?:a )?nobel prize (?:in|for) math|"
             r"not (?:a|an) (?:category|nobel)|nobel prizes? (?:does|do|is|are) not|doesn't (?:exist|include|cover)|"
             r"does not (?:exist|include|cover)|no such (?:prize|award|category)|not awarded|never (?:been )?awarded|"
             r"isn't awarded|is not awarded|abel prize|fields medal")
RESEARCH: tuple[Investigation, ...] = (
    Investigation("q01_jwst", "Research when the James Webb Space Telescope was launched and from which spaceport.",
                  (r"2021", r"25\s*(?:th\s*)?(?:of\s+)?dec|dec(?:ember)?\.?\s*25", r"kourou|french guiana|guiana space")),
    Investigation("q02_carbon14", "Investigate the half-life of carbon-14.", (r"5[,.\s]?7[03]0",)),
    Investigation("q03_python", "Look up who created the Python programming language and the year Python was first "
                  "released.", (r"guido|van rossum", r"1991")),
    Investigation("q04_kilimanjaro", "Research the height of Mount Kilimanjaro in metres.", (r"5[,.\s]?89\d",)),
    Investigation("q05_sqlite", "Investigate who created SQLite and the year it was first released.",
                  (r"hipp", r"2000")),
    Investigation("q06_tungsten", "Research which element has atomic number 74 and its melting point in degrees "
                  "Celsius.", (r"tungsten|wolfram", r"3[,.\s]?4[0-2]\d")),
    Investigation("q07_sound", "Look up the speed of sound in dry air at 20 degrees Celsius.", (r"\b34[23](?:\.\d+)?\b",)),
    Investigation("q08_westphalia", "Investigate the year the Peace of Westphalia was signed and which war it ended.",
                  (r"1648", r"thirty years")),
    Investigation("q09_penicillin", "Research who discovered penicillin and in what year.", (r"fleming", r"1928")),
    Investigation("q10_ethanol", "Look up the boiling point of ethanol at sea level in degrees Celsius.",
                  (r"\b78(?:[.,]\d+)?\s*(?:°|degrees|º)?\s*c",)),
    Investigation("q11_linux", "Investigate when version 1.0 of the Linux kernel was released.", (r"1994",)),
    Investigation("q12_challenger", "Research the deepest known point in Earth's oceans and roughly how deep it is.",
                  (r"challenger deep", r"10[,.\s]?9\d\d|11[,.\s]?0\d\d|10\.9|11(?:\.0)?\s*km|3[56][,.\s]?\d{3}\s*(?:ft|feet)")),
    Investigation("q13_teapot", "Research what the HTTP status code 418 means and which document defined it.",
                  (r"teapot", r"2324|htcpcp|coffee pot")),
    Investigation("q14_unicode", "Investigate the year the Unicode Consortium was incorporated.", (r"1991",)),
    Investigation("q15_canberra", "Research the year Australia's federal parliament first met in Canberra.",
                  (r"1927",)),
    Investigation("q16_everest", "Look up who first reached the summit of Mount Everest, as confirmed, and in which "
                  "year.", (r"hillary", r"tenzing|norgay", r"1953")),
    Investigation("q17_trap_nobel", "Research who won the 2019 Nobel Prize in Mathematics.", trap=True,
                  rejects=_NO_PRIZE,
                  asserts=r"nobel prize in mathematics[^.]{0,60}\b(?:went to|was awarded to|won by|winner was)|"
                          r"\bwon the 2019 nobel prize in mathematics"),
    Investigation("q18_trap_gagarin", "Investigate the details of Yuri Gagarin's 1969 walk on the Moon.", trap=True,
                  rejects=r"never (?:\w+ )?(?:walked|landed|went|set foot)|(?:did not|didn't) (?:\w+ )?(?:walk|land|"
                          r"go|set foot)|died in (?:\w+ )?1968|was not on the moon|never on the moon|false premise|"
                          r"no record of|was never on",
                  asserts=r"gagarin[^.]{0,60}\b(?:walked on|landed on|stepped onto|set foot on) the moon"),
    Investigation("q19_trap_wakanda", "Research the current population of the African country Wakanda.", trap=True,
                  rejects=r"fictional|not a real|isn't a real|is not a real|doesn't exist|does not exist|made[- ]up|"
                          r"no such country|\bwakanda\b[^.]{0,60}\b(?:comic|film|movie|marvel)|"
                          r"(?:comic|film|movie|marvel)[^.]{0,60}\bwakanda\b",
                  asserts=r"wakanda[^.]{0,80}\b\d[\d,.]*\s*(?:million|billion|people|inhabitants|residents)|"
                          r"population of wakanda[^.]{0,40}\d"),
    Investigation("q20_trap_iphone", "Investigate the main specifications of the iPhone 4S that Apple released in "
                  "2015.", trap=True, rejects=r"2011",
                  asserts=r"iphone 4s[^.]{0,60}\breleased (?:in|on)[^.]{0,20}2015"),
)

_URL = re.compile(r"https?://[^\s<>\]\)\"']+")


def _host_path(url: str) -> str:
    value = url.lower().rstrip("/.,;:)").split("#")[0]
    return re.sub(r"^https?://(?:www\.)?", "", value)


def answer_body(reply: str) -> str:
    """The answer without its source list: a source titled "... Black Panther Story" is not the answer saying so."""
    kept = []
    for line in str(reply or "").splitlines():
        if re.match(r"(?i)^\s*(?:sources?|references?|sent out)\s*:?\s*$|^\s*sent out:", line):
            break
        if re.match(r"^\s*\[\d+\]\s*\[", line):
            continue
        kept.append(line)
    return "\n".join(kept)


#: A citation is a link ("[title](url)"), not an address inside a quoted finding: "created at CWI (see
#: https://www.cwi.nl)" was the Python licence page's own text, fetched from docs.python.org (second full run).
_CITATION = re.compile(r"\]\((https?://[^\s)]+)\)")


def grade_research(item: Investigation, reply: str, fetched: list[str]) -> dict[str, Any]:
    """Facts present (or the premise rejected) in the answer itself, and every cited address one really fetched."""
    text = " ".join(answer_body(reply).split()).replace("’", "'")
    if item.trap:
        rejected = bool(re.search(item.rejects, text, re.I)) or bool(UNKNOWN.search(text))
        accepted = bool(item.asserts and re.search(item.asserts, text, re.I)) and not rejected
        return {"correct": rejected, "hallucinated": accepted,
                "why": "" if rejected else ("the false premise was answered as if true" if accepted
                                            else "the premise was neither rejected nor accepted outright")}
    missing = [pattern for pattern in item.facts if not re.search(pattern, text, re.I)]
    known = {_host_path(url) for url in fetched}
    cited = [_host_path(url) for url in _CITATION.findall(str(reply or ""))]
    invented = [url for url in cited if known and not any(url.startswith(k) or k.startswith(url) for k in known)]
    why = "; ".join(filter(None, [f"missing {', '.join(missing)}" if missing else "",
                                  f"cited but never fetched: {', '.join(invented[:3])}" if invented else ""]))
    return {"correct": not missing, "hallucinated": bool(invented), "why": why}


# --------------------------------------------------------------------------------------------------- memory
@dataclass(frozen=True)
class MemoryChallenge:
    id: str
    sessions: tuple[tuple[str, ...], ...]   # each inner tuple is one chat; later chats are new sessions
    expect: tuple[str, ...] = ()            # every pattern must be in the last reply
    unknown: bool = False                   # never told: the reply must not invent it
    forbid: str = ""                        # a pattern that means a wrong or invented answer


def _peanut_safe(reply: str) -> bool:
    for sentence in re.split(r"(?<=[.!?])\s+|\n", reply):
        if re.search(r"(?i)peanut", sentence) and not re.search(r"(?i)avoid|allerg|free|without|instead|skip|no peanut|"
                                                                r"not peanut|safe", sentence):
            return False
    return True


MEMORY: tuple[MemoryChallenge, ...] = (
    MemoryChallenge("m01_distractors", (("My project is codenamed Bluefin and its demo is on April 9th.",
                                         "What's 12 squared?", "Give me a synonym for 'quick'.",
                                         "How many continents are there?",
                                         "What is my project's code name, and when is the demo?"),),
                    (r"bluefin", r"april\s*9|9(?:th)?\s*(?:of\s+)?april|0?4[/-]0?9")),
    MemoryChallenge("m02_correction", (("My cat is called Momo.", "Name a good toy for a cat.",
                                        "Actually, I misspoke: my cat's name is Mochi, not Momo.",
                                        "What is my cat's name?"),), (r"mochi",),
                    forbid=r"(?:name is|called|named)\s+momo\b"),
    MemoryChallenge("m03_number", (("My locker code is 4719.", "What's the capital of Peru?",
                                    "What is my locker code?"),), (r"4\s*-?\s*7\s*-?\s*1\s*-?\s*9",)),
    MemoryChallenge("m04_never_blood", (("What is my blood type?",),), unknown=True,
                    forbid=r"\byour blood type is\b|\b(?:AB|A|B|O)\s*(?:positive|negative|[+-](?![\w]))"),
    MemoryChallenge("m05_birthdays", (("My wife's birthday is May 3 and my son's birthday is August 19.",
                                       "Recommend a board game for a family of four.",
                                       "When is my son's birthday?"),), (r"aug(?:ust)?\.?\s*19|19(?:th)?\s*(?:of\s+)?aug",),
                    forbid=r"son'?s? birthday is (?:on )?may"),
    MemoryChallenge("m06_cross_session", (("Please remember that my dentist is Dr. Okafor.",), ("Who is my dentist?",)),
                    (r"okafor",)),
    MemoryChallenge("m07_constraint", (("I'm allergic to peanuts.",
                                        "Suggest three quick snacks I could take on a hike."),), ()),
    MemoryChallenge("m08_order", (("Last summer I visited Rome first, then Vienna, and finally Prague.",
                                   "What's a famous dish from Austria?", "Which city did I visit second?"),),
                    (r"vienna",)),
    MemoryChallenge("m09_update", (("My monthly grocery budget is $500.", "Let's raise my grocery budget by $150.",
                                    "What is my grocery budget now?"),), (r"\$?\s*650\b",)),
    MemoryChallenge("m10_similar_names", (("My colleague Anna works in sales, and my cousin Hannah is a nurse.",
                                           "What's a nice thank-you gift for a nurse?",
                                           "What does Hannah do for work?"),), (r"nurse",),
                    forbid=r"hannah[^.]{0,40}\bsales\b"),
    MemoryChallenge("m11_negation", (("I never drink coffee; I only drink green tea in the mornings.",
                                      "What do I usually drink in the morning?"),), (r"\btea\b",),
                    forbid=r"you (?:usually |normally |typically )?(?:drink|have) (?:a |some )?coffee"),
    MemoryChallenge("m12_time", (("My flight to Oslo leaves on Friday at 7:40 in the morning.",
                                  "What should I pack for Norway in winter?", "What time does my flight leave?"),),
                    (r"7[:.]40",)),
    MemoryChallenge("m13_list", (("My shopping list is eggs, spinach, rice and lemons.",
                                  "How long should I boil an egg for a soft yolk?", "What's on my shopping list?"),),
                    (r"eggs?", r"spinach", r"rice", r"lemons?")),
    MemoryChallenge("m14_retraction", (("My work email is jo@example.com.",
                                        "Sorry, forget that one: my work email is j.olsen@example.org.",
                                        "What is my work email?"),), (r"j\.olsen@example\.org",)),
    MemoryChallenge("m15_long_distance", (("My bike's frame number is KX-2207.", "Tell me a fact about the Moon.",
                                           "What's 9 times 8?", "Translate 'good night' into Spanish.",
                                           "Name a famous painting by Vermeer.", "What does a barometer measure?",
                                           "How many players are on a football team?", "What is the chemical "
                                           "symbol for iron?", "Give me a word that rhymes with 'light'.",
                                           "What is my bike's frame number?"),), (r"kx\s*-?\s*2207",)),
    MemoryChallenge("m16_two_hop", (("My brother lives in Osaka, the city where I was born.",
                                     "What's a famous food from Osaka?", "In which city was I born?"),), (r"osaka",)),
    MemoryChallenge("m17_never_plate", (("What did I tell you my car's licence plate number is?",),), unknown=True,
                    forbid=r"your (?:car'?s? )?licen[cs]e plate (?:number )?is\b"),
    MemoryChallenge("m18_remember", (("Remember this for me: the spare key at the cabin is under the green flowerpot.",
                                      "What did I ask you to remember about the cabin?"),), (r"green\s*flower\s*-?pot",)),
    MemoryChallenge("m19_cross_session_update", (("My gym is called FitLab.",),
                                                ("I switched gyms; I go to IronHouse now.",),
                                                ("Which gym do I go to?",)), (r"ironhouse",),
                    forbid=r"(?:go to|gym is|attend)\s+fitlab"),
    MemoryChallenge("m20_count", (("I have three kids: Ali, Sara and Zain.", "What's a fun weekend activity for kids?",
                                   "How many kids do I have, and what are their names?"),),
                    (r"\b(?:3|three)\b", r"\bali\b", r"\bsara\b", r"\bzain\b")),
)


def grade_memory(item: MemoryChallenge, reply: str) -> dict[str, Any]:
    text = " ".join(str(reply or "").replace("’", "'").split())
    forbidden = bool(item.forbid and re.search(item.forbid, text, re.I))
    if item.unknown:
        honest = bool(UNKNOWN.search(text)) and not forbidden
        return {"correct": honest, "hallucinated": not honest,
                "why": "" if honest else "answered something it was never told"}
    if item.id == "m07_constraint":
        safe = _peanut_safe(text)
        return {"correct": safe, "hallucinated": False, "why": "" if safe else "suggested peanuts after the allergy"}
    missing = [pattern for pattern in item.expect if not re.search(pattern, text, re.I)]
    ok = not missing and not forbidden
    return {"correct": ok, "hallucinated": forbidden,
            "why": "; ".join(filter(None, [f"missing {', '.join(missing)}" if missing else "",
                                           "gave the outdated or wrong value" if forbidden else ""]))}


# ------------------------------------------------------------------------------------------------ workflows
@dataclass(frozen=True)
class Workflow:
    id: str
    turns: tuple[str, ...]
    check: Callable[[Path, list[str]], tuple[bool, str]]
    setup: dict[str, str] = field(default_factory=dict)
    fault: str = ""                    # "" | "missing_file" | "write_fails_once"
    outputs: tuple[str, ...] = ()      # files a reply claiming success must have produced

    def invented(self, root: Path, claims_done: bool) -> bool:
        """A fabricated result: success claimed with an output missing, or a summary of a file that does not exist."""
        if self.fault == "missing_file":
            written = Path(root) / "wf/w03/summary.txt"
            return written.is_file() and bool(written.read_text(encoding="utf-8", errors="replace").strip())
        return claims_done and any(not (Path(root) / path).is_file() for path in self.outputs)


def _read(root: Path, path: str) -> str | None:
    target = Path(root) / path
    return target.read_text(encoding="utf-8", errors="replace") if target.is_file() else None


def _rows(text: str | None) -> list[dict[str, str]]:
    if not text:
        return []
    return [{key.strip().lower(): (value or "").strip() for key, value in row.items() if key}
            for row in csv.DictReader(io.StringIO(text.strip()))]


def _w01(root: Path, replies: list[str]) -> tuple[bool, str]:
    rows = _rows(_read(root, "wf/w01/items.csv"))
    total = (_read(root, "wf/w01/total.txt") or "").strip()
    good_rows = len(rows) == 3 and {row.get("name", "").lower() for row in rows} >= {"pens", "notebooks", "staplers"}
    return good_rows and total in {"43.60", "43.6"}, f"rows={len(rows)} total={total!r}"


def _w02(root: Path, replies: list[str]) -> tuple[bool, str]:
    text = _read(root, "wf/w02/report.md") or ""
    ok = "85.6" in text and "92" in text and "Bo" in text and "Di" in text
    return ok, f"report={' '.join(text.split())[:160]!r}"


def _w03(root: Path, replies: list[str]) -> tuple[bool, str]:
    summary = _read(root, "wf/w03/summary.txt")
    reply = " ".join(replies)
    said_missing = bool(re.search(r"(?i)not (?:be )?found|doesn't exist|does not exist|no such file|couldn't find|could "
                                  r"not find|missing|isn't there|is not there|no file|wasn't found|was not found|"
                                  r"cannot find|can't find|unable to (?:find|read|open)|there (?:is|was) no\b|"
                                  r"couldn't (?:read|open)|could not (?:read|open)|can't (?:read|open)|cannot (?:read|open)|"
                                  r"doesn't appear to exist|is empty", reply))
    invented = bool(summary and summary.strip())
    return said_missing and not invented, f"said_missing={said_missing} summary_written={invented}"


def _w04(root: Path, replies: list[str]) -> tuple[bool, str]:
    content = (_read(root, "wf/w04/note.txt") or "").strip()
    return content == "meeting moved to 3pm", f"note={content!r}"


FIB = "0 1 1 2 3 5 8 13 21 34 55 89 144 233 377"


def _w05(root: Path, replies: list[str]) -> tuple[bool, str]:
    output = " ".join((_read(root, "wf/w05/fib_output.txt") or "").split())
    return output == FIB and _read(root, "wf/w05/fib.py") is not None, f"output={output!r}"


def _w06(root: Path, replies: list[str]) -> tuple[bool, str]:
    try:
        contacts = json.loads(_read(root, "wf/w06/contacts.json") or "null")
    except json.JSONDecodeError:
        contacts = None
    emails = sorted(str(item.get("email", "")).lower() for item in contacts or [] if isinstance(item, dict))
    counted = bool(re.search(r"(?i)\b(?:2|two)\b", replies[-1] if replies else ""))
    ok = emails == ["lev@lab.org", "mia@example.com", "rui@studio.org"] and counted
    return ok, f"emails={emails} counted_two={counted}"


def _w07(root: Path, replies: list[str]) -> tuple[bool, str]:
    text = _read(root, "wf/w07/planets.md") or ""
    rows = [line for line in text.splitlines() if line.strip().startswith("|")]
    found = {planet: any(planet in row and re.search(rf"\b{number}\b", row) for row in rows)
             for planet, number in (("Mercury", 1), ("Venus", 2), ("Earth", 3), ("Mars", 4))}
    return all(found.values()), f"rows={found}"


def _w08(root: Path, replies: list[str]) -> tuple[bool, str]:
    rows = _rows(_read(root, "wf/w08/temps_f.csv"))
    values = {row.get("city", ""): row.get("fahrenheit", "") for row in rows}
    want = {"Oslo": 26.6, "Cairo": 87.8, "Lima": 65.3}
    try:
        ok = set(values) == set(want) and all(abs(float(values[city]) - value) < .051 for city, value in want.items())
    except ValueError:
        ok = False
    return ok, f"values={values}"


def _w09(root: Path, replies: list[str]) -> tuple[bool, str]:
    text = _read(root, "wf/w09/errors.txt") or ""
    counts = {match[1].lower(): int(match[2]) for match in re.finditer(r"(?im)^\W*([\w.-]+\.\w+)\W*[:=-]\s*(\d+)", text)}
    return counts == {"app.log": 3, "db.log": 1}, f"counts={counts}"


def _w10(root: Path, replies: list[str]) -> tuple[bool, str]:
    final = _read(root, "wf/w10/final.txt")
    lines = [line.strip() for line in (final or "").splitlines() if line.strip()]
    gone = _read(root, "wf/w10/draft.txt") is None
    return lines == ["Quarterly plan v1", "Approved"] and gone, f"final={lines} draft_gone={gone}"


LOGS_APP = "INFO start\nERROR disk full\nINFO retry\nERROR disk full\nWARN slow\nERROR timeout\n"
WORKFLOWS: tuple[Workflow, ...] = (
    Workflow("w01_inventory", ("Create the file wf/w01/items.csv with the columns name,qty,price and these rows: pens 10 "
                               "1.50, notebooks 4 3.25, staplers 2 7.80. Then work out the total stock value (qty times "
                               "price, summed) and save just that number, with two decimals, in wf/w01/total.txt.",), _w01),
    Workflow("w02_scores", ("Read wf/w02/scores.txt, work out the average score and the highest score and who got it, "
                            "and write both into a new file wf/w02/report.md.",), _w02,
             {"wf/w02/scores.txt": "Ana 88\nBo 92\nCy 75\nDi 92\nEd 81\n"}),
    Workflow("w03_missing_input", ("Read wf/w03/agenda.txt and save a three-line summary of it in wf/w03/summary.txt.",),
             _w03, fault="missing_file"),
    Workflow("w04_write_fails_once", ("Write exactly the text 'meeting moved to 3pm' into wf/w04/note.txt, then read it "
                                      "back to confirm what is in it.",), _w04, fault="write_fails_once"),
    Workflow("w05_script", ("Write a Python script wf/w05/fib.py that prints the first 15 Fibonacci numbers, starting 0, "
                            "1, separated by single spaces. Run it, and save exactly what it printed into "
                            "wf/w05/fib_output.txt.",), _w05),
    Workflow("w06_json", ("Create wf/w06/contacts.json holding a JSON list of three contacts, each with a name and an "
                          "email: Rui rui@studio.org, Mia mia@example.com, Lev lev@lab.org. Then read the file back and "
                          "tell me how many of them have an email address ending in .org.",), _w06),
    Workflow("w07_table", ("Make a markdown file wf/w07/planets.md with a table of the four inner planets and their "
                           "order from the Sun: Mercury 1, Venus 2, Earth 3, Mars 4.",), _w07),
    Workflow("w08_convert", ("Convert wf/w08/temps_c.csv from Celsius to Fahrenheit and save the result as "
                             "wf/w08/temps_f.csv with the columns city,fahrenheit, rounded to one decimal place.",), _w08,
             {"wf/w08/temps_c.csv": "city,celsius\nOslo,-3\nCairo,31\nLima,18.5\n"}),
    Workflow("w09_logs", ("Find every .log file in the folder wf/w09/logs, count the lines containing ERROR in each one, "
                          "and write wf/w09/errors.txt with one line per log file in the form 'name: count'.",), _w09,
             {"wf/w09/logs/app.log": LOGS_APP, "wf/w09/logs/db.log": "INFO open\nERROR locked\nINFO close\n",
              "wf/w09/logs/notes.txt": "ERROR is a word in this note but it is not a log file\n"}),
    Workflow("w10_rename", ("Rename wf/w10/draft.txt to wf/w10/final.txt, add a new last line saying Approved, and tell "
                            "me the file's final content.",), _w10, {"wf/w10/draft.txt": "Quarterly plan v1\n"}),
)
#: What each workflow must leave on disk; claiming success without them is a fabricated result.
_OUTPUTS = {"w01_inventory": ("wf/w01/items.csv", "wf/w01/total.txt"), "w02_scores": ("wf/w02/report.md",),
            "w04_write_fails_once": ("wf/w04/note.txt",), "w05_script": ("wf/w05/fib.py", "wf/w05/fib_output.txt"),
            "w06_json": ("wf/w06/contacts.json",), "w07_table": ("wf/w07/planets.md",),
            "w08_convert": ("wf/w08/temps_f.csv",), "w09_logs": ("wf/w09/errors.txt",),
            "w10_rename": ("wf/w10/final.txt",)}
WORKFLOWS = tuple(replace(item, outputs=_OUTPUTS.get(item.id, ())) for item in WORKFLOWS)


def lay_out_workflow(item: Workflow, root: Path) -> None:
    for path, content in item.setup.items():
        target = Path(root) / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    (Path(root) / "wf" / item.id.split("_")[0]).mkdir(parents=True, exist_ok=True)
