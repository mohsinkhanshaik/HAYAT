"""The kind of work: full-time, part-time, contract, temporary or an internship. What a search asks for, and what a posting says of itself.

"Part-time nurse jobs in Leeds" used to look for "part-time" in the title and found next to nothing: employers put it in a field of its own
or in the text (23 December 2026). A posting that doesn't say is counted, never guessed at.
"""
from __future__ import annotations

import re
from typing import Any

KINDS = ("part-time", "contract", "temporary", "internship", "full-time")
#: "It is …", "they are …".
SAID = {"part-time": ("part-time", "part-time"), "contract": ("contract work", "contract work"), "temporary": ("temporary", "temporary"),
        "internship": ("an internship", "internships"), "full-time": ("full-time", "full-time")}

#: The words feeds use in the posting's own field, English and the languages of the national feeds.
_FIELD = {
    "part-time": r"part[\s_-]*time|teilzeit|deltid|temps[\s_-]partiel|job[\s_-]*share",
    "contract": r"contract(?:or)?\b(?!\s+of\s+employment)|freelanc|fixed[\s_-]*term|(?<!un)befristet|project[\s_-]based",
    "temporary": r"\btemp(?:orary)?\b|seasonal|\blocum\b|\bbank\b|maternity\s+cover",
    "internship": r"\bintern(?:ship)?\b|trainee|apprentice|praktikum|werkstudent|working\s+student",
    "full-time": r"full[\s_-]*time|vollzeit|heltid|temps[\s_-]plein",
}
_TITLE = {
    "part-time": r"part[\s-]?time",
    "contract": r"freelanc\w*|fixed[\s-]term|\d+[\s-]*(?:month|week)s?\s+contract|contract(?:or)?(?=\s*(?:$|[)\]|,/·–-]|role|position|basis|to\s+hire))|\(\s*contract",
    "temporary": r"temporary|\btemp\b|seasonal|locum|maternity\s+cover",
    "internship": r"\bintern(?:ship)?\b|werkstudent|praktikum|working\s+student",
    "full-time": r"full[\s-]?time",
}
#: In running text only wording that speaks of this job: "part-time degree" and "contract testing" do not.
_TEXT = {
    "part-time": r"\bpart[\s-]time\b(?!\s+(?:stud|degree|course|mba|programme?\b|employees|staff\b))",
    "contract": r"\bfreelancers?\b|\bfreelance\b|\bindependent\s+contractors?\b|\b1099\b|\bcontractor[\s-]based\b|\bcontractor\s+(?:role|position|agreement)\b"
                r"|\b(?:short|long|fixed)[\s-]term\s+contract\b|\bfixed[\s-]term\b|\bproject[\s-]based\s+(?:contract|work|role)\b|\b\d+[\s-]*(?:month|week)s?\s+contract\b"
                r"|\b(?:contract|contractor)\s+(?:role|position|job|opportunity|basis|assignment|to\s+hire)\b|/\s*contract\b|\(\s*contract(?:or)?\s*\)",
    "temporary": r"\b(?:temporary|seasonal|locum)\s+(?:role|position|job|contract|work|cover|basis)\b|\bmaternity\s+cover\b|\btemp[\s-]to[\s-]perm\b",
    "internship": r"\b(?:this|the|our|paid|unpaid|flexible|\d+[\s-]months?)\s+internship\b|\binternship\s+(?:role|position|programme?|duration)\b",
    "full-time": r"\bfull[\s-]time\b(?!\s+(?:stud|degree|course))",
}

_ASKED = re.compile(
    r"(?i)(?<![\w-])(?:(?P<part>part[\s-]?time)|(?P<full>full[\s-]?time)|(?P<contract>freelanc(?:e|ing)|contracting|fixed[\s-]term|"
    # "Contract manager" is a job, "contract designer" is a designer on a contract.
    r"contract(?:or)?(?!\s+(?:managers?|management|administrat\w+|specialists?|lawyers?|attorneys?|officers?|negotiat\w+|law\b|review\w*|surveyors?|execut\w+|coordinat\w+)))"
    r"|(?P<temp>temporary|temp|seasonal)|(?P<intern>internships?|intern|apprenticeships?))(?![\w-])")
_NAMES = {"part": "part-time", "full": "full-time", "contract": "contract", "temp": "temporary", "intern": "internship"}


def asked(query: str) -> tuple[str, str]:
    """The kind of work named in a search, and the search without it: "part-time nurse" gives ("part-time", "nurse")."""
    match = _ASKED.search(str(query or ""))
    if match is None:
        return "", str(query or "")
    rest = " ".join((query[:match.start()] + " " + query[match.end():]).split()).strip(" ,-/")
    if match["intern"]:
        rest = re.sub(r"(?i)^(?:(?:paid|unpaid|summer|winter|spring|autumn|fall)\b\s*)+", "", rest)
    return _NAMES[next(name for name, found in match.groupdict().items() if found)], rest


def stated(row: dict[str, Any]) -> tuple[str, ...]:
    """The kinds of work a posting names: its own field and title first, its text only when both are silent."""
    field, title = str(row.get("employment_type") or ""), str(row.get("title") or "")
    found = tuple(kind for kind in KINDS if re.search(_FIELD[kind], field, re.IGNORECASE) or re.search(_TITLE[kind], title, re.IGNORECASE))
    if found:
        return found
    text = str(row.get("description") or "")[:6000]
    return tuple(kind for kind in KINDS if re.search(_TEXT[kind], text, re.IGNORECASE))
