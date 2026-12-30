"""A light presentation pass for ordinary conversation.

Local models often turn every answer into a miniature document: several `#`
headings, bold labels, and a bullet for each sentence. That is useful in a
report and unnatural in a conversation. This pass removes decorative Markdown
without touching fenced code, URLs, citations, or substantive wording.
"""
from __future__ import annotations

import re


_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+")
_STAR_BULLET = re.compile(r"^(\s*)[*+]\s+")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")
#: Not the names of Python: "the __init__ method" lost its underscores, and `__lt__` in an explanation became `lt` (2026-12-29).
_UNDERLINE = re.compile(r"(?<!\w)__(?![a-z][a-z0-9_]*__(?!\w))(?=\S)(.+?)(?<=\S)__(?!\w)")
_CODE_WORD = re.compile(r"`[^`\n]+`")
_ITALIC = re.compile(r"(?<!\*)\*(?=\S)([^*\n]+?)(?<=\S)\*(?!\*)")


def naturalize(text: str) -> str:
    """Remove ornamental Markdown while preserving code and meaning."""
    lines: list[str] = []
    fenced = False
    for original in str(text or "").splitlines():
        line = original
        if line.lstrip().startswith("```"):
            fenced = not fenced
            lines.append(line)
            continue
        if not fenced:
            code: list[str] = []
            line = _CODE_WORD.sub(lambda match: (code.append(match.group(0)), f"\ue000{len(code) - 1}\ue001")[1], line)       # nothing in it is an ornament
            line = _HEADING.sub("", line)
            line = _STAR_BULLET.sub(r"\1- ", line)
            line = _BOLD.sub(r"\1", line)
            line = _UNDERLINE.sub(r"\1", line)
            line = _ITALIC.sub(r"\1", line)
            line = re.sub("\ue000(\\d+)\ue001", lambda match: code[int(match.group(1))], line)
        lines.append(line.rstrip())
    result = "\n".join(lines).strip()
    return re.sub(r"\n{3,}", "\n\n", result)


#: The owner asks about it, or wants a text that holds one: then a disclaimer is part of the answer.
_ASKS_FOR_ONE = re.compile(r"(?i)\bdisclaimers?\b|\bare\s+you\s+(?:a|an|my)\b|\bshould\s+i\s+(?:see|ask|consult|talk|speak|call|get)\b|"
                           r"\b(?:medical|legal|financial|professional)\s+advice\b|\bterms\s+(?:of|and)\b")
_LABEL = r"(?:\W*(?:(?:important|medical|legal|financial|general|quick|final)\s+)?(?:disclaimer|reminder|note)\W*[:—–-]\s*|\W*please\s+note\s*(?:[:—–-]|that)?\s*)?"
_FIELD = (r"(?:doctor|physician|nurse|pharmacist|lawyer|attorney|solicitor|accountant|therapist|psychologist|vet(?:erinarian)?|"
          r"(?:health\s?care|medical|legal|financial|tax|mental\s+health|qualified|licensed)[\w\s-]{0,30}?(?:professional|adviser|advisor|"
          r"provider|expert|specialist|practitioner|planner)|professional|expert|specialist)s?")
#: A sentence that says only what HAYAT is not, or what "this information" is not.
_STOCK_SURE = re.compile(
    r"(?i)^" + _LABEL + r"(?:(?:as\s+an\s+ai[\w\s-]{0,30},\s*)?i(?:['’]m|\s+am)\s+(?:only\s+|just\s+|not\s+)?(?:an?\s+)?(?:ai|artificial\s+intelligence|"
    r"language\s+model|" + _FIELD + r")\b[^.!?]{0,120}"
    r"|(?:this|the|any|all)\s+(?:information|answer|response|reply|content|guide|overview|above)[^.!?]{0,60}?\bfor\s+(?:general\s+)?(?:educational|informational|information)\b[^.!?]{0,160}"
    r"|(?:this|the\s+above|it)\s+(?:information\s+|answer\s+|response\s+|content\s+)?(?:is\s*n[o'’]?t|is\s+not|does\s*n[o'’]?t|does\s+not|should\s+not|should\s*n['’]t|cannot|can['’]?t)\s+"
    r"(?:intended\s+(?:as|to\s+be)|meant\s+(?:as|to\s+be|to\s+replace)|constitute|be\s+(?:taken|considered|construed|used|treated)\s+as|replace|a\s+substitute|substitute|"
    r"(?:medical|legal|financial|professional|investment|tax)\s+advice)[^.!?]{0,160})[.!]?\W*$")
#: A pointer to "a professional" with nothing of the matter in it: dropped only beside one of the sentences above.
_STOCK_MAYBE = re.compile(
    r"(?i)^" + _LABEL + r"(?:(?:please|always|you\s+should|it(?:['’]s|\s+is)\s+(?:always\s+)?(?:best|wise|advisable|recommended|important)\s+to|if\s+you\s+have\s+(?:any\s+)?(?:questions|concerns)[^,.!?]{0,60},)[\s,]*)*"
    r"(?:consult|seek|speak|talk|check|contact|see|ask|get)\b[^.!?]{0,60}?\b(?:" + _FIELD + r"|advice)\b[^.!?]{0,120}[.!]?\W*$")
#: What makes such a sentence say something after all: "I am not a lawyer, but in Texas this is a felony".
_SAYS_MORE = re.compile(r"\d|\b(?:but|however|though|although|unless|because|except|especially)\b|(?<=[a-z,] )(?!AI\b|I\b)[A-Z][a-z]")


_CHOICE = r"[\"'“”‘’]?[A-Za-z][\w-]{0,14}[\"'“”‘’]?"
#: "Answer only YES or NO", "reply with just true or false", "Answer only YES, NO or UNKNOWN.", "yes or no only".
_ONLY_THESE = re.compile(
    rf"(?i)\b(?:(?:answer|reply|respond)\s+(?:me\s+)?(?:(?:only|just|simply)\s+(?:with\s+)?|with\s+(?:only\s+|just\s+))(?:either\s+|one\s+of\s+)?(?P<said>{_CHOICE}(?:\s*,\s*{_CHOICE}){{0,4}}\s*,?\s*(?:\bor\b|/)\s*{_CHOICE})"
    r"|(?:only|just)\s+(?P<plain>yes\s*(?:or|/)\s*no)|(?P<last>yes\s*(?:or|/)\s*no)\s+only)(?=\s*(?:[.:;,!?)\n—–-]|$)|\s+(?:to|for|please)\b)")
_ONE_WORD_ASKED = re.compile(r"(?i)\b(?:in|with|using|just|only|exactly)\s+(?:only\s+|just\s+|exactly\s+)?(?:one|a\s+single)\s+word\b(?!\s+(?:each|per|for\s+each))|\b(?:one|a\s+single)\s+word\s+only\b")
#: Then more than the word was asked for.
_AND_MORE = re.compile(r"(?i)\b(?:explain|explanation|why|reasons?|because|justify|(?:and|then)\s+(?:tell|say|give|add|describe|list|show))\b")


def only_what_was_asked(text: str, asked: str = "") -> str:
    """"Answer only YES or NO" and "in one word" get that word alone.

    The brain keeps to it 19 times in 20; the twentieth time it said "NO" and explained the solar system below (held-out set, 2026-12-24).
    Only a reply that begins with one of the words asked for is cut; anything else stays as it is.
    """
    value, wish = str(text or "").strip(), " ".join(str(asked or "").split())
    found, single = _ONLY_THESE.search(wish), _ONE_WORD_ASKED.search(wish)
    if not value or not (found or single) or _AND_MORE.search(wish):
        return text
    phrase = (found or single).group(0)
    if re.search(r"\?\s*[\w\"“]", wish.replace(phrase, " ")):                                    # something else is asked after the question
        return text
    if found:
        choices = [one for one in (part.strip(" \"'“”‘’") for part in re.split(r"(?i)\s*(?:,|/|\bor\b)\s*", found["said"] or found["plain"] or found["last"])) if one]
        first = re.match(rf"[\W_]*({'|'.join(map(re.escape, choices))})\b(.*)", value, re.I | re.S)
        if first is None or not re.search(r"\w", first[2]) or re.match(rf"(?i)\s*(?:and|or|/)\s*(?:{'|'.join(map(re.escape, choices))})\b", first[2]):
            return text
        word = next(choice for choice in choices if choice.casefold() == first[1].casefold())
        return first[1] if word.islower() else word
    first = re.match(r"[\W_]*([^\W_][\w'’-]*)[*_\"'”’]*(?:[.!:;—–]|\s*\n)(.*)", value, re.S)
    if first is None or not re.search(r"\w", first[2]) or first[1].casefold() in {"sure", "okay", "ok", "well", "hmm", "certainly", "answer", "so"}:
        return text
    return first[1]


def without_stock_disclaimer(text: str, asked: str = "") -> str:
    """A reply without the paragraph that only says "I am an AI, not a doctor. This is for educational purposes."

    The brain added it under complete answers (2 of 24 plain questions, 2026-12-21), against HAYAT's own standard: it
    tells the owner nothing, and it hides the cautions that do matter. Only a first or last paragraph made of such sentences
    alone goes. A caution that says something about the matter ("ask a doctor first if you have liver problems", "call
    the poison line now") is part of the answer and stays, and so does everything when the question is about advice itself.
    Where the last paragraph has both, the empty sentences before the useful one go (2026-12-24).
    """
    value = str(text or "")
    if "```" in value or _ASKS_FOR_ONE.search(str(asked or "")):
        return value
    parts = re.split(r"\n\s*\n", value.strip())

    def stock(part: str) -> bool:
        said = [one for one in re.split(r"(?<=[.!?])\s+", " ".join(part.replace("*", "").replace("_", "").split())) if re.search(r"\w", one)]
        sure = [bool(_STOCK_SURE.match(one)) for one in said]
        return (bool(said) and any(sure) and all(known or _STOCK_MAYBE.match(one) for one, known in zip(said, sure))
                and not any(_SAYS_MORE.search(one) for one in said))

    kept = list(parts)
    while len(kept) > 1 and stock(kept[-1]):
        kept.pop()
        if len(kept) > 1 and re.fullmatch(r"\W*(?:disclaimer|important\s+note|note|-{3,}|\*{3,})\W*", kept[-1], re.I):
            kept.pop()
    if len(kept) > 1 and stock(kept[0]):
        kept.pop(0)
    if len(kept) > 1:                                                       # "Disclaimer: I am an AI, not a doctor. If you take other medicines, ask ..."
        said, at = re.split(r"(?<=[.!?])\s+|(?<=[.!?][*_])\s+|(?<=[.!?][*_]{2})\s+", kept[-1].strip()), 0
        while at < len(said) - 1 and _STOCK_SURE.match(bare := " ".join(re.sub(r"[*_]", "", said[at]).split())) and not _SAYS_MORE.search(bare):
            at += 1
        if at:
            rest = " ".join(said[at:])
            kept[-1] = rest.replace("*", "") if rest.count("**") % 2 or rest.replace("**", "").count("*") % 2 else rest
    return value if kept == parts else "\n\n".join(kept).rstrip("-* \n")
