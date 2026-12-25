"""Who "her" or "him" is, when the owner has named more than one person.

"Oskar, my landlord, and Imani, the mechanic, both said they could come round on Thursday." - "Can you write a short
text to her confirming Thursday?" was answered with "Hi Oskar, ..." (field exam, 2026-12-21): the reply is written fast
and takes the first name it finds. Before such a reply is written, HAYAT now lists the people named so far with what
was said about each. Where the words themselves settle it ("my sister", "her husband") it says which one is meant.
Where only the names can, the brain is asked about each name on its own (a man's, a woman's or either) and the one that
fits is worked out here: told only to settle it before writing, it still wrote to Oskar and explained that he had been
named first. What stays open is said to be open.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

_SHE = {"mother", "mom", "mum", "mama", "sister", "daughter", "wife", "aunt", "niece", "grandmother", "grandma", "granddaughter",
        "girlfriend", "fiancée", "stepmother", "stepsister", "waitress", "actress", "landlady", "hostess", "lady", "woman", "girl",
        "bride", "queen", "nun", "mrs", "ms", "miss"}
_HE = {"father", "dad", "papa", "brother", "son", "husband", "uncle", "nephew", "grandfather", "grandpa", "grandson",
       "boyfriend", "fiancé", "stepfather", "stepbrother", "waiter", "man", "guy", "boy", "gentleman", "groom", "king", "monk", "mr"}
_NAME = r"[A-Z][a-zà-ÿ'’-]+(?:\s+[A-Z][a-zà-ÿ'’-]+)?"
_ROLE = r"[a-zé][a-zé'’-]*(?:\s+[a-zé][a-zé'’-]*){0,2}?"
#: "Oskar, my landlord," / "my sister Priya" / "Priya (my sister)" / "Priya is my sister". The role is what follows my/the.
_NAMED = (
    re.compile(rf"(?P<name>\b{_NAME})\s*(?:,|\()\s*(?:who\s+is\s+)?(?:my|our|the|his|her|their|a|an)\s+(?P<role>{_ROLE})(?=\s*(?:[,.;:!?)]|$|\s(?:and|said|says|will|can|is|was|has|who|told|wants)\b))"),
    re.compile(rf"\b(?:my|our|the|his|her|their|My|Our|The|His|Her|Their)\s+(?P<role>{_ROLE})\s*,?\s+(?P<name>{_NAME}\b)"),
    re.compile(rf"(?P<name>\b{_NAME})\s+(?:is|was)\s+(?:my|our|the|his|her|their|a|an)\s+(?P<role>{_ROLE})(?=\s*(?:[,.;:!?)]|$|\s(?:and|but|who|from)\b))"),
)
#: A name with a verb only a person has: "Lena owes me", "Tom said".
_SAID = re.compile(rf"(?P<name>\b{_NAME})\s+(?:said|says|told|asked|asks|wants|owes|called|wrote|texted|thinks|works|lives|agreed|replied)\b")
_NOT_NAMES = {"I", "The", "This", "That", "These", "Those", "He", "She", "They", "We", "You", "It", "My", "Our", "His", "Her", "Their",
              "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "January", "February", "March", "April",
              "May", "June", "July", "August", "September", "October", "November", "December", "What", "Who", "Which", "When", "Where",
              "Why", "How", "And", "But", "So", "Then", "Also", "Everyone", "Nobody", "Someone", "Everybody", "One", "Some", "Can", "Could",
              "Is", "Are", "Does", "Do", "Did", "Will", "Would", "Should", "If", "In", "On", "At", "Both", "Ok", "Okay", "Hi", "Hey", "Please"}
_PRONOUN = re.compile(r"(?i)\b(she|her|hers|he|him|his)\b")
#: How far back a pronoun reaches: the last few of the owner's messages.
REACH = 6


@dataclass(frozen=True)
class Person:
    name: str
    role: str = ""

    @property
    def said_of(self) -> str:
        """"she" or "he" where his own words say it, "" where only the name could."""
        words = set(self.role.lower().split())
        return "she" if words & _SHE else "he" if words & _HE else ""


def people_named(messages: list[str]) -> list[Person]:
    """The people the owner's messages name, in order, each with the role they gave (the last one said)."""
    found: dict[str, Person] = {}
    for message in messages:
        text = " ".join(str(message or "").split())[:2000]
        for pattern in (*_NAMED, _SAID):
            for match in pattern.finditer(text):
                name = match["name"]
                if name.split()[0] in _NOT_NAMES:
                    continue
                role = (match.groupdict().get("role") or "").strip()
                known = next((key for key in found if key.split()[0] == name.split()[0]), None)
                if known is None:
                    found[name] = Person(name, role)
                elif role and not found[known].role:
                    found[known] = Person(found[known].name, role)
    return list(found.values())


#: What the brain is asked about the names: a question it answers right, where "who is her?" went wrong 5 times in 24.
NAMES_QUESTION = ("Is each of these first names usually a man's or a woman's? \"either\" only where it is really given to both.\n")
KINDS = ("man", "woman", "either")


def names_schema(names: list[str]) -> dict:
    return {"type": "object", "properties": {name: {"type": "string", "enum": list(KINDS)} for name in names},
            "required": list(names), "additionalProperties": False}


def _fitting(people: list[Person], kind: str, told: dict[str, str]) -> list[Person]:
    """Those the pronoun can mean: first the ones it surely fits, else the ones it does not surely miss."""
    wanted, other = ("woman", "man") if kind == "she" else ("man", "woman")
    kinds = {one.name: {"she": "woman", "he": "man"}.get(one.said_of) or told.get(one.name.split()[0], "either") for one in people}
    sure = [one for one in people if kinds[one.name] == wanted]
    return sure or [one for one in people if kinds[one.name] != other]


def who_note(message: str, earlier: list[str], ask: Callable[[list[str]], dict[str, str]] | None = None) -> str:
    """What the brain is told before it writes a reply to "text her ...", "" when there is nothing to settle.

    ``ask`` tells for first names whether each is a man's, a woman's or either (the brain, asked on the side)."""
    said = _PRONOUN.search(str(message or ""))
    if said is None:
        return ""
    before = people_named([str(message)[: said.start()]])
    if before:
        return ""                                   # "My sister Priya is ill, can I visit her?" names whom it means
    people = people_named([one for one in earlier if one][-REACH:])
    if len(people) < 2:
        return ""
    word = said[1].lower()
    kind = "she" if word in {"she", "her", "hers"} else "he"
    listed = " and ".join(f"{one.name}" + (f" ({one.role})" if one.role else "") for one in people[-4:])
    fits = [one for one in people if one.said_of == kind]
    other = [one for one in people if one.said_of and one.said_of != kind]
    if len(fits) == 1 and len(fits) + len(other) == len(people):
        return (f"\"{word}\" in this message is {fits[0].name} (the user's words: {fits[0].role}), not "
                + " or ".join(one.name for one in other) + ".")
    told = ask([one.name.split()[0] for one in people[-4:] if not one.said_of]) if ask is not None else {}
    fits = _fitting(people[-4:], kind, told) if told else []
    if len(fits) == 1:
        meant = fits[0]
        return (f"\"{word}\" in this message is {meant.name}" + (f" ({meant.role})" if meant.role else "") + ", going by the names, not "
                + " or ".join(one.name for one in people[-4:] if one is not meant) + f". Write to or about {meant.name} by name.")
    return (f"This message says \"{word}\" and the people named so far are {listed}. Before you write, settle which one of them "
            f"\"{word}\" fits: a {'woman' if kind == 'she' else 'man'}, going by the names and what was said of each. Write to or "
            "about that one by name; if it could be more than one of them, say whom you took it for.")
