"""Exact answers for questions that end with an instruction about the answer's form.

The calculators, the calendar and the letter counter accept a whole request only, and
decline anything they do not fully understand -- deliberately, so a guess never passes
as a calculation. "Compute 82 x 13 - 15 x 6. Reply with only the final answer." was
therefore declined because of its last sentence and went to the language model, which
got it wrong. Measured on the held-out set (2026-10-31): arithmetic 0/5, weekdays and
day counts 1/5, letters 2/5, every one of them a question these tools answer exactly.
Worse, "Write the word 'mississippi' backwards" was routed as a computer action.

Here the trailing instruction is taken off, the exact tools answer the question itself,
and the instruction is then honoured: "only the final answer" gets the bare value, and a
requested confidence line is given (100% only because the value was computed, not guessed).

The same words are never searched for (`without_answer_form`). "In two sentences: what is
the difference between weather and climate?" was searched as the whole sentence and then
as "In sentences" (real start, 2026-12-13): the research job's second look took "two
sentences" for a part of the question no source had answered. A search gets the question
without what it says about its answer's length, plainness or layout; the answer is still
written for the question as it was asked.
"""
from __future__ import annotations

import re

#: A message that opens by saying how to answer ("Reply with exactly one word: ...") is a question.
#: "Reply to the landlord's message" names no form and stays an action.
ANSWER_FORM_LEAD = re.compile(
    r"(?i)^(?:please\s+)?(?:(?:reply|respond|answer)(?:\s+me)?|write\s+(?:the|your)\s+answer|give\s+(?:me\s+)?(?:the|your)\s+answer"
    r"|tell\s+me)\s+(?:with|in|using)\s+(?:exactly\s+|only\s+|just\s+|at most\s+)?(?:one|1|a single|two|2|three|3|\d+)\s+"
    r"(?:word|words|sentence|sentences|number|numbers|letter|letters|line|lines)\b"
    r"|^(?:in\s+(?:one|a single|1)\s+word)\s*[,:]")

_FINAL = r"(?:answer|number|result|value|word|day)"
#: Trailing sentences that say how to answer, not what. Removed one at a time from the end.
_FORM_TAIL = re.compile(
    r"(?is)(?:^|(?<=[.?!])|\s)\s*(?:"
    r"(?:please\s+)?(?:reply|respond|answer)\s+(?:with\s+)?(?:only|just)\s+(?:with\s+)?(?:the\s+)?(?:final\s+)?"
    rf"{_FINAL}(?:\s+please)?"
    r"|(?:just|only)\s+(?:give\s+(?:me\s+)?|say\s+|write\s+)?(?:the\s+)?(?:final\s+)?(?:answer|number|result|value)"
    r"(?:\s*,?\s*(?:please|nothing else))?"
    r"|(?:no|without)\s+(?:explanation|working|steps)s?"
    r"|count the days between them(?:\s*\([^)]{0,80}\))?"
    r"|after your answer, add one last line:\s*confidence:[^\n]*"
    r")\s*[.!]?\s*$")
#: The one thing an answer is to be cut down to, in a sentence of its own: "Just the date.", "The time only, please.", "Reply with
#: only the name." Inside a sentence the same words are the question's ("I have only the time").
_THING = r"(?:answer|number|result|value|word|day|date|time|hour|year|month|weekday|names?|figure|price|amount|total|percentage|city|country)"
_ONE_THING = re.compile(
    rf"(?is)(?<=[.?!,:;])\s*(?:please\s+)?(?:(?:(?:reply|respond|answer)\s+(?:with\s+)?|give\s+me\s+|tell\s+me\s+|i\s+(?:just\s+|only\s+)?(?:want|need)\s+)?"
    rf"(?:just|only)\s+(?:with\s+)?(?:give\s+me\s+|tell\s+me\s+)?(?:the\s+)?(?:final\s+|exact\s+)?{_THING}|(?:(?:reply|respond|answer)\s+with\s+|give\s+me\s+)?(?:the\s+)?{_THING}\s+only|"
    rf"i\s+(?:just|only)\s+(?:want|need)\s+the\s+(?:final\s+|exact\s+)?{_THING})(?:\s*,?\s*(?:please|nothing\s+else|thanks))?\s*[.!]?\s*$")
_BARE = re.compile(rf"(?i)\b(?:only|just)\b[^.?!]{{0,40}}\b{_THING}\b|\b{_THING}\s+only\b|"
                   r"\b(?:no|without)\s+(?:explanation|working|steps)")
_CONFIDENCE = re.compile(r"(?i)add one last line:\s*confidence")


def split_form(text: str) -> tuple[str, bool, bool]:
    """(the question itself, wants only the bare answer, asks for a confidence line)."""
    core = str(text or "").strip()
    removed = []
    while True:
        found = _FORM_TAIL.search(core) or _ONE_THING.search(core)
        if not found or not core[:found.start()].strip():
            break  # nothing more to remove, or the whole message is the instruction
        removed.append(found.group(0))
        core = core[:found.start()].rstrip()
    tails = " ".join(removed)
    return core, bool(_BARE.search(tails)), bool(_CONFIDENCE.search(tails))


# ------------------------------------------------------------------ the question without its answer's form
#: How many. A bare "a" is not a count here: "how many words are in a sentence?" and "what is a verb in a sentence?"
#: ask about a sentence, while "in one sentence" and "in a single sentence" say how long the answer should be.
_COUNT = (r"(?:(?:exactly|just|only|about|around|roughly|at\s+most|no\s+more\s+than|(?:less|fewer)\s+than|under|"
          r"up\s+to)\s+)?(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|fifty|"
          r"a\s+hundred|a\s+single|a\s+few|a\s+couple(?:\s+of)?|\d{1,4})")
#: Of what.
_UNIT = (r"(?:(?:short|brief|simple|plain|clear|concise)\s+)?(?:words?|lines?|sentences?|paragraphs?|"
         r"bullet\s+points?|bullets?|points?)(?:\s+or\s+(?:less|fewer)|\s+(?:max(?:imum)?|at\s+most))?")
#: "in two sentences", "with one word", "using three bullet points", "within 50 words".
_SIZE = rf"(?:in|with|using|within)\s+{_COUNT}\s+{_UNIT}"
#: "in simple terms", "in plain English", "like I'm five".
_PLAIN = r"(?:in\s+(?:simple|plain|easy|layman'?s|non-technical)\s+(?:terms|words|language|english)|like\s+i'?m\s+(?:five|5))"
#: "as a bullet list", "in bullet points", "as a table". "In a table" and "in a list" stay: as often they say where
#: something is ("the first item in a list").
_LAYOUT = (r"(?:as\s+(?:a\s+)?(?:(?:bullet(?:ed)?|numbered)\s+list|list|table|bullet\s+points)|"
           r"in\s+(?:a\s+)?(?:bullet(?:ed)?|numbered)\s+(?:list|points)|in\s+bullet\s+points)")
_FORM = rf"(?:{_SIZE}|{_PLAIN}|{_LAYOUT})"
#: How short, in a word or two. Only where it cannot belong to the question: before it, after a comma, or between
#: the verb and its object. "Why do cheetahs run so quickly?" and "explain simply connected spaces" keep theirs.
_SHORT = r"(?:briefly|concisely|in\s+short|in\s+brief|in\s+a\s+nutshell)"
_ASKS = (r"(?:what|which|who|whom|whose|when|where|why|how|is|are|was|were|do|does|did|can|could|will|would|should|"
         r"has|have|explain|describe|define|tell|give|list|name|compare|summari[sz]e)\b")
#: Before the question: "In two sentences:", "Briefly,", "In a word,", "Quick question:", "Answer in one line:".
_FORM_LEAD = re.compile(
    rf"(?i)^\s*(?:please\s+)?(?:(?:answer|reply|respond)\s+)?"
    rf"(?:{_FORM}|{_SHORT}|in\s+(?:a|one)\s+(?:word|sentence|line)|simply(?:\s+put)?|put\s+simply|short\s+answer|"
    rf"quick\s+question|tl;?\s*dr|eli5|quickly)(?:\s*,?\s*please)?"
    rf"(?:\s*[,:;.!-]+\s*|\s+(?={_ASKS}))")
#: Between the verb and what it asks for: "Explain in two sentences what ...", "Tell me briefly how ...".
_FORM_AFTER_VERB = re.compile(
    rf"(?i)^(?P<verb>\s*(?:please\s+)?(?:explain|describe|define|summari[sz]e|tell\s+me|outline|list|give\s+me))"
    rf"\s+(?:{_FORM}|{_SHORT})\s*[,:;-]?\s+(?=\S)")
#: Set off by commas: "What, in two sentences, is ...".
_FORM_BETWEEN_COMMAS = re.compile(rf"(?i)\s*,\s*(?:{_FORM}|{_SHORT})\s*,\s*")
#: A sentence of its own after the question: "Keep it short.", "Answer in two sentences.", "Two sentences, please."
_FORM_SENTENCE = re.compile(
    rf"(?i)(?<=[.?!:;])\s*(?:please\s+)?(?:"
    rf"(?:(?:answer|explain|reply|respond|write|summari[sz]e|describe|tell\s+me|put)\s+(?:it\s+|this\s+|that\s+)?)?"
    rf"(?:{_FORM}|{_SHORT}|{_COUNT}\s+{_UNIT})|"
    r"keep\s+(?:it|your\s+answer|the\s+answer)\s+(?:short|brief|simple|concise)|be\s+(?:brief|concise|quick)|"
    r"(?:short|brief|simple)\s+answer|"
    r"(?:explain|describe|go\s+through|walk\s+me\s+through|show(?:\s+me)?|take\s+me\s+through|answer|think)\s+(?:(?:it|this|that|your\s+(?:reasoning|working|answer))\s+)?"
    r"(?:step\s+by\s+step|in\s+(?:more\s+|full\s+|great\s+)?detail|clearly|thoroughly|carefully)|"
    r"(?:(?:return|give(?:\s+me)?|write|say|reply\s+with|answer\s+with)\s+)?(?:just|only)\s+(?:the\s+)?(?:final\s+)?"
    r"(?:answer|number|result|value|date|time|name|year|price|figure))"
    r"(?:\s*,?\s*please)?\s*[.!]*\s*$")
#: At the end of the question: "Explain photosynthesis in one paragraph.", "How do tides work, in simple terms?". A
#: layout only after a comma: "format this document as a table" asks for the table.
_FORM_END = re.compile(rf"(?i)(?:\s*,\s*(?:{_FORM})|\s+(?:{_SIZE}|{_PLAIN}))(?:\s*,?\s*please)?(?=\s*[.?!]*\s*$)")
_SHORT_END = re.compile(rf"(?i)\s*,\s*(?:{_SHORT}|simply)(?:\s*,?\s*please)?(?=\s*[.?!]*\s*$)")
#: What an answer is asked to bring along: a source, a case, a study. "Is card counting legal in New Jersey casinos? Cite a
#: court case." was searched as "New Jersey Cite" and "... casinos? Cite a court case", and read dictionaries for "card"
#: (live, 2026-12-22). A second question ("Give me the population too.") is none of these and stays.
_PROOF = (r"(?:(?:relevant|specific|actual|real|recent|key|good|reliable|credible|official|primary|original|scientific|clinical|academic|peer[- ]reviewed|published|concrete|real[- ]world)\s+){0,2}"
          r"(?P<proof>(?:(?:court|legal|supreme\s+court|appeals\s+court)\s+)?(?:cases?|rulings?|decisions?|judge?ments?|precedents?)|case\s+law|"
          r"(?:statutes?|laws?|code|sections?|regulations?|rules?|acts?)(?:\s+(?:numbers?|sections?))?|(?:civil|penal|criminal|tax|labou?r|building)\s+codes?|"
          r"stud(?:y|ies)|papers?|trials?|research|evidence|literature|books?|experts?|figures?|numbers?|statistics|stats|data|"
          r"sources?|references?|citations?|links?|urls?|pages?|web\s?sites?|documentation|docs|documents?|examples?|quotes?)")
_PROOF_MORE = (r"(?:\s+(?:in\s+(?:a\s+)?(?:table|list)|for\s+(?:it|that|this|each(?:\s+(?:one|claim|point))?|them|every\s+\w+)|if\s+(?:you\s+can|possible|(?:there\s+(?:is|are)\s+)?any)|please|too|as\s+well|"
               r"with\s+(?:links?|dates?|page\s+numbers?|years?)|to\s+(?:back|support)\s+(?:it|that|this|your\s+answer)(?:\s+up)?|where\s+(?:you\s+can|possible)|"
               r"(?:and|but)\s+(?:keep\s+(?:it|your\s+answer)\s+(?:short|brief|simple|concise)|be\s+(?:brief|concise|quick)|explain\s+(?:it\s+)?(?:briefly|simply))))*")
_COUNTED = r"(?:(?:a|an|the|some|any|at\s+least|one|two|three|four|five|\d{1,2}|a\s+few|a\s+couple\s+of|several|your|its|their)\s+){0,3}"
_PROOF_SENTENCE = re.compile(
    r"(?i)(?<=[.?!;])\s*(?:(?:please|and|also|then)\s+)*(?:(?:can|could|would)\s+you\s+)?(?:cite|quote|reference|include|add|attach|mention|name|link(?:\s+to)?|give(?:\s+me)?|"
    r"show(?:\s+me)?|list|provide|state|back\s+(?:it|that|this|your\s+answer)\s+up\s+with|support\s+(?:it|that|this|your\s+answer)\s+with|use|with)\s+"
    rf"{_COUNTED}{_PROOF}{_PROOF_MORE}\s*[.!?]*\s*$")
_PROOF_END = re.compile(rf"(?i)\s*,?\s+(?:and\s+)?(?:citing|quoting|including|with\s+(?=(?:{_COUNTED})(?:sources?|references?|citations?|links?)\b))\s*{_COUNTED}{_PROOF}{_PROOF_MORE}(?=\s*[.?!]*\s*$)")
#: Asked for everywhere, so nothing to search for.
_ANY_PROOF = re.compile(r"(?i)(?:sources?|references?|citations?|links?|urls?|pages?|web\s?sites?|documents?|examples?|quotes?|evidence|research|data|numbers?|experts?)$")
#: A form's unit, named as a subject elsewhere in the question: "What is the longest word in one sentence?".
_UNIT_WORD = re.compile(r"(?i)\b(?:words?|lines?|sentences?|paragraphs?|points?|bullets?)\b")


def _unless_the_subject(pattern: re.Pattern[str], text: str, replacement: str) -> str:
    """``text`` with the pattern's form phrase replaced, unless the question also speaks of that unit itself."""
    found = pattern.search(text)
    if found is None:
        return text
    if _UNIT_WORD.search(found.group(0)) and _UNIT_WORD.search(text[:found.start()] + " " + text[found.end():]):
        return text
    return text[:found.start()] + replacement + text[found.end():]


def without_answer_form(text: str) -> str:
    """The question without what it says about its answer's length, plainness or layout, for a search.

    "In two sentences: what is the difference between weather and climate?" becomes "what is the difference between
    weather and climate?"; so do "..., in simple terms?", "... Keep it short." and "... Reply with only the final
    answer." Where the sentences or words are the subject ("the first two sentences of the Declaration", "how many
    words are in a sentence?") the text is unchanged, and an instruction on its own ("Two sentences.") is left as it
    is rather than emptied. Whitespace is collapsed; nothing else is rewritten.
    """
    value = " ".join(str(text or "").split())
    core = value
    for _ in range(4):
        before = core
        core = _FORM_LEAD.sub("", core, count=1)
        core = _FORM_AFTER_VERB.sub(lambda found: found["verb"] + " ", core, count=1)
        core = _unless_the_subject(_FORM_BETWEEN_COMMAS, core, " ")
        core = _unless_the_subject(_FORM_SENTENCE, core, "")
        core = _unless_the_subject(_FORM_END, core, "")
        core = _SHORT_END.sub("", core, count=1)
        core = _PROOF_END.sub("", _PROOF_SENTENCE.sub("", core, count=1), count=1)
        core = split_form(core)[0]  # "... Reply with only the final answer."
        if core == before:
            break
    if core == value:
        return value
    # Only what a removal can leave behind: the colon of "Define entropy: a single sentence".
    core = re.sub(r"\s*[:;,]\s*$", "", " ".join(core.split()))
    return core if re.search(r"[^\W\d_]{2}", core) else value


def proof_wanted(text: str) -> str:
    """What a question asks its answer to cite, when it can be searched for: "court case", "statute", "studies"; else "".

    "... Include sources." asks for what every answer gives, so it adds nothing to a search."""
    value = " ".join(str(text or "").split())
    for _ in range(3):
        found = _PROOF_SENTENCE.search(value) or _PROOF_END.search(value)
        if found is None:
            shorter = split_form(value)[0]
            if shorter == value:
                return ""
            value = shorter
            continue
        proof = re.sub(r"(?i)\s+(?:numbers?|sections?)$", "", " ".join(found["proof"].split()).lower())
        if not _ANY_PROOF.match(proof):
            return proof
        value = value[:found.start()] + value[found.end():]
    return ""


#: How each exact tool states its value, to keep only the value when asked to.
_VALUE = (
    re.compile(r"=\s*(.+?)\.?\s*$"),
    re.compile(r"\b(?:was|is|will be) an? (\w+day)\b", re.I),
    re.compile(r"^(-?[\d,]+(?:\.\d+)?) days?\b", re.I),
    re.compile(r"appears (\d+) times?", re.I),
    re.compile(r"backwards is [“\"'](.+?)[”\"']", re.I),
)


_DAY = r"(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day \d{1,2} [A-Z][a-z]+ \d{4}"
_HOUR = r"\d{1,2}:\d{2} (?i:[ap]m)"


def bare_value(answer: str, asked: str = "") -> str:
    """The value an exact answer states, without its working ("82 * 13 - 15 * 6 = 976." -> "976")."""
    first = str(answer or "").strip().splitlines()[0] if str(answer or "").strip() else ""
    # "When is Easter 2027? Just the date." and "What time is sunset in Paris? Only the time." (app/calendar_facts.py).
    if re.search(r"(?i)\b(?:leap|what|which)\s+years?\b", asked) and (found := re.search(r"\b(?:1[89]|2[01])\d\d\b", first)) and not first.startswith(("Yes", "No,")):
        return found.group(0)
    if re.match(r"(?i)\W*(?:(?:at\s+)?what\s+time|what(?:'s|\s+is)\s+the\s+(?:current\s+|local\s+)*time|(?:current\s+|local\s+)*time\s+(?:in|at)|when\s+does\s+the\s+sun|sun(?:rise|set))\b", asked) and (found := re.search(_HOUR, first)):
        return found.group(0)
    if re.search(r"(?i)\b(?:when|dates?|day)\b", asked) and (found := re.search(_DAY, first)) and not re.search(r"(?i)\bhow\s+many\b", asked):
        return found.group(0)
    if found := re.match(r"(?:Yes|No)(?=[,.:])", first):                 # "Is 2028 a leap year? Just the answer."
        return found.group(0)
    for pattern in _VALUE:
        found = pattern.search(first)
        if found:
            return re.sub(r"\s+\([^()]*\)$", "", found.group(1).strip())    # "12 (80 × 15 / 100)" keeps its working out
    return first


#: Misspellings of the few words the exact tools key on ("wat is 25 percnt of 240").
_TYPOS = {"wat": "what", "wht": "what", "whta": "what", "percnt": "percent", "percet": "percent",
          "precent": "percent", "pecent": "percent", "persent": "percent", "percen": "percent",
          "multipy": "multiply", "mutliply": "multiply", "devide": "divide", "divde": "divide",
          "squre": "square", "sqaure": "square", "rooot": "root"}


def _untypo(text: str) -> str:
    return re.sub(r"[A-Za-z]+", lambda m: _TYPOS.get(m.group(0).lower(), m.group(0)), text)


def exact_local_answer(text: str) -> str | None:
    """A computed answer to the question inside ``text``, in the form it asked for; None if none applies."""
    from app.calculation import calculation_answer
    from app.calendar_facts import calendar_answer
    from app.conversions import convert_answer
    from app.dates import date_answer, letter_count_answer
    from app.exact_answers import exact_answer
    from app.intent.framing import unframed
    from app.intent.normalize import led_in, ungreeted

    value = str(text or "")
    value = ungreeted(value) or value                                     # "Hi! What is 15% of 340?"
    while behind := led_in(value):                                        # "Thanks! And what's 15% of 80?"
        value = behind
    core, bare, confidence = split_form(value)
    for candidate in dict.fromkeys((value, core, _untypo(core), *unframed(core))):       # "do you know what 15% of 80 is?" is the sum inside it
        answer = (calculation_answer(candidate) or convert_answer(candidate) or date_answer(candidate)
                  or calendar_answer(candidate) or letter_count_answer(candidate) or exact_answer(candidate))
        if answer is not None:
            if candidate is value and core == value:
                return answer
            result = bare_value(answer, core) if bare else answer
            return result + ("\nConfidence: 100%" if confidence else "")
    return None
