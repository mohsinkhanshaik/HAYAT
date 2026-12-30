"""What a message says itself, and the longer text somebody put into it.

"What should I answer?" over a mail, "Summarise it:" over a log: the question is the person's own, the text is what it is about. Until 2026-12-28
every rule read both alike. One web address anywhere in a pasted mail, and HAYAT opened that address instead of answering, whatever was asked
(34 of 117 combinations of a request and a text went astray that way, tests/test_pasted.py); the word "latest" in it started a web search with
the mail as the search text; a table of names was taken for Lithuanian.

``own_words`` is what the rules read: which tool a request needs, whether it asks for the web, which language somebody writes in, what they say
about themselves. The brain always gets the whole message.
"""
from __future__ import annotations

import re
from functools import lru_cache

#: The most characters of somebody's own words around a text, and the fewest of a text below them.
OWN, LEAST = 420, 40
#: The fewest characters of a text that stands above the question about it, and of one that follows on the same line ("Summarise it: ...").
LEAST_ABOVE, LEAST_ON_A_LINE = 90, 200
#: The fewest of a text above a question that is marked as one ("Question: ...").
LONG_ABOVE = 600
#: Longer than this, and it does not begin the way somebody speaks: a list of numbers, a log or an article pasted without a word about it.
A_WHOLE_PAGE = 2500

_FENCED = re.compile(r"```.*?(?:```|\Z)", re.S)
_BLANK_LINE = re.compile(r"\n[ \t]*\n")
#: How somebody's own words end or begin when they are about a text: a question, "...:", or a request that names it.
_LEADS_IN = re.compile(r"[?？:：]\W{0,3}\Z")
_NAMES_IT = re.compile(
    r"(?i)\b(?:this|that|these|those|it|them|they|here|following|below|above|attached|text|e-?mails?|mails?|messages?|letters?|logs?|lists?|tables?|code|errors?|output|articles?|contracts?|paragraphs?|"
    r"essay|draft|cv|resume|recipes?|data|csv|json|xml|documents?|reports?|notes?|transcript|chat|conversation|poem|lyrics|posts?|comments?|reviews?|offers?|invoices?|quotes?|statements?|agreements?|"
    r"advert|story|script|function|program|traceback|thread|minutes|speech|abstract|clause)\b")
_POLITE = r"^\W*(?:(?:please|pls|plz|hey|hi|hello|ok(?:ay)?|so|now|and|hayat|(?:can|could|would|will)\s+you(?:\s+please)?|i\s+(?:need|want|would\s+like)\s+you\s+to|help\s+me(?:\s+to)?)\b[\s,!.]*)*"
#: Work on a text whose result is words.
_WORKS_ON_IT = re.compile(
    _POLITE + r"(?:summari[sz]e|sum\s+(?:it|this|them|these)?\s*up|shorten|simplify|condense|translate|explain|rewrite|re-?phrase|re-?word|proof-?read|correct|fix|check|review|improve|polish|edit|"
    r"reply|respond|answer|turn|make|convert|format|extract|find|list|count|compare|analy[sz]e|describe|tell|give|show|put|sort|group|complete|continue|finish|expand|critique|critici[sz]e|"
    r"rate|grade|look\s+at|read|write|draft|clean|categori[sz]e|label|classify|pick|choose|highlight|identify|spot|tl;?dr)\b", re.I)
_A_QUESTION = re.compile(_POLITE + r"(?:what|which|who|whom|whose|when|where|why|how|is|are|was|were|do|does|did|should|can|could|would|will|has|have|am)\b", re.I)
#: Own words that need something outside of the text: a file, a person, the web, this computer, HAYAT's memory.
_REACHES_OUT = re.compile(
    r"(?i)\b(?:sav(?:e|ing)|store|send|forward|post|publish|upload|open|launch|start|run|execute|search|web|online|internet|google|look\s+(?:\w+\s+)?up|research|remind\w*|calendar|schedule|appointment|"
    r"files?|folder|disk|print|download|install|play|aloud|out\s+loud|book|buy|weather|news|latest|current(?:ly)?|right\s+now|today['’]?s|remember|memori[sz]e|learn|add|log\s+(?:this|it|these)|record|"
    r"keep|pin|spreadsheet|excel|pdf|word\s+document|picture|image|screen|whatsapp|scam|phishing|safe|fake|real|legit\w*|genuine|charts?|graphs?|plots?|diagrams?|maps?|slides?|presentation|"
    r"flash\s*cards?|quiz|qr|video|song|logo|poster)\b|\b[\w-]+\.(?:txt|md|csv|xlsx|docx|pdf|json|py|html?)\b")
_ADDRESS = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
#: Own words that hand over what stands below them as the request itself: "Do these:", "Your tasks for today:", "Follow these steps:". Then it is no text
#: somebody else wrote. Strict, from the first word to the last: what is told apart here decides what counts as the person's own order ("Turn this into a
#: list of what I have to do:" over a mail hands over nothing).
_WHEN = r"(?:\s+(?:things?|tasks?|steps?|for\s+(?:me|you|today|now|tomorrow)|now|today|please|in\s+(?:this\s+)?order|one\s+(?:by|after)\s+(?:one|another|the\s+other)))*"
_HANDS_OVER = re.compile(_POLITE + "(?:" + "|".join((
    rf"(?:do|take\s+care\s+of)\s+(?:all\s+(?:of\s+)?)?(?:this|these|the\s+following|those|them){_WHEN}",
    rf"follow\s+(?:these|this|the|my)\s+(?:\w+\s+)?(?:steps?|instructions?|orders?|plan|guide|list){_WHEN}",
    rf"(?:here\s+(?:is|are)\s+)?(?:your|my|the|today['’]?s|some|new)?\s*(?:tasks?|to-?dos?|to\s+do\s+list|to\s+do|steps?|instructions?|orders?|jobs?){_WHEN}\s*:",
    r"(?:i\s+(?:want|need|(?:woul|['’])d\s+like)\s+you\s+to|you\s+(?:should|have\s+to|need\s+to|must)|please)\s*:")) + r")\W*\Z", re.I)
#: "Answer the question below.": what stands there, when it is short, is asked by the person themselves.
_ASKS_BELOW = re.compile(_POLITE + r"(?:answer|solve|work\s+out|do)\s+(?:the|this|these|my|all\s+(?:the|these|my))\s+(?:\w+\s+){0,2}(?:questions?|problems?|puzzles?|riddles?|exercises?|sums?)\b", re.I)
#: Own words that are about the addresses in the text themselves.
_ABOUT_LINKS = re.compile(r"(?i)\b(?:links?|urls?|(?:web)?sites?|web\s*pages?|pages?|address(?:es)?|open|visit|browse|go\s+to|scrape|crawl)\b")


#: A question at the end of a message that is about the text above it, although it does not name it.
_ANSWERS_IT = re.compile(r"(?i)\b(?:answer|reply|respond|say|write\s+back|mean|right|wrong|true|correct|missing|better|next)\b")
#: Work that needs a text and names none: standing below one, it is about that.
_NEEDS_A_TEXT = re.compile(_POLITE + r"(?:summari[sz]e|sum\s+up|tl;?dr|translate|proof-?read|shorten|simplify|condense|re-?phrase|re-?word|rewrite)\b", re.I)
#: A mail without a word about it: its head, or a greeting above and a name below.
_MAIL_HEAD = re.compile(r"(?im)^\W*(?:from|to|cc|subject|sent|date|reply-to|von|an|betreff|gesendet|de|para|asunto|objet)\s*:\s*\S")
_GREETS = re.compile(r"(?i)^\W*(?:hi|hello|hey|dear|good\s+(?:morning|afternoon|evening|day)|greetings|hallo|guten\s+tag|liebe[rs]?|sehr\s+geehrte\w*|bonjour|ch[eè]re?|hola|buenos\s+d[ií]as|estimad[oa]s?|ciao|gentile)\b"
                     r"(?![^\n]*\bhayat\b)[^\n]{0,60}(?:\n|\Z)")
_SIGNS_OFF = re.compile(r"(?im)^\W*(?:(?:best|kind|warm|many|with\s+(?:best|kind))\s+(?:regards|wishes|thanks)|regards|best|sincerely|yours(?:\s+\w+)?|cheers|thank\s+you|thanks|thx|mit\s+freundlichen\s+gr[uü](?:ß|ss)en|"
                        r"viele\s+gr[uü](?:ß|ss)e|cordialement|saludos|un\s+saludo|cordiali\s+saluti)\b[^\n]{0,40}(?:\n[^\n]{0,60}){0,6}\s*\Z")


_TEXTS = (r"(?:texts?|e-?mails?|mails?|messages?|letters?|logs?|tables?|code|errors?|output|articles?|contracts?|paragraphs?|essay|draft|cv|resume|data|csv|json|xml|documents?|reports?|transcript|chat|"
          r"conversation|poem|lyrics|posts?|comments?|reviews?|offers?|quotes?|statements?|agreements?|advert|story|script|function|traceback|thread|(?<!\d )minutes|speech|abstract|clause)")
#: Own words that point at a text beside them. "Is it a good time to buy gold?", "this year", "right now", "above sea level" and "sales.csv" point at none.
_POINTS_AT_ONE = re.compile(
    rf"(?i)(?!\A)\blists?\b|(?<![.@/\\\w-])(?<!\bmy ){_TEXTS}\b(?!\s*:\s*\S.{{9}})|\b(?:following|attached|pasted|here)\b|\b(?:above|below)\b(?!\s+(?:sea|zero|average|ground|\d))"
    rf"|\b(?:this|these|those|that)\b(?=\W*(?:\Z|[:,?])|\s+(?:{_TEXTS}|one|ones|means?|says?|is|was|are|were|right|true|real|correct|okay|ok|look|sound|make|for|into|to|up|out|as|please)\b)"
    r"|\b(?:this|these)\s+an?\b|\b(?:he|she|they|it|one)\s+(?:means?|wants?|says?|asks?|needs?)\b|\b(?:does|do|did)\s+(?:he|she|they|it)\b")
#: "Help me write a polite message" asks for a new one.
_MAKES_ONE = re.compile(_POLITE + r"(?:write|create|compose|draft|make|design|build|generate|give)\s+(?:me\s+)?(?:an?|some|\w+teen|two|three|four|five|ten|\d+)\b", re.I)
_ASKS_WHAT_TO_SAY = re.compile(r"(?i)\b(?:answer|reply|respond|write\s+back|mean|right(?!\s+now)|wrong|true|correct|missing|better)\b|\bnext\W*\Z|\b(?:should|could|can|do)\s+i\s+say\b")
#: Somebody going on about themselves or saying how the answer should be.
_OF_THEMSELVES = re.compile(r"(?i)\b(?:i|i['’](?:m|d|ve|ll)|my|mine|me|myself|we|we['’](?:re|ve|ll|d)|our|us)\b")
_HOW_TO_ANSWER = re.compile(
    r"(?i)\b(?:your|the)\s+(?:reply|answer|response)\b|\b(?:answer|reply|respond|explain(?:\s+it)?|write|say\s+it|tell\s+me)\s+(?:only|just|briefly|shortly|simply|in|with|like|as)\b|"
    r"\b(?:keep\s+it|make\s+it|be)\s+(?:short|brief|simple|quick|concise|detailed|exact|precise|honest|specific)\b|\bin\s+(?:\w+\s+){0,2}(?:words?|sentences?|lines?|paragraphs?|bullet\s+points?)\b|"
    r"\b(?:no|without|don['’]?t\s+use)\s+(?:\w+\s+)?(?:tables?|bullets?|bullet\s+points?|jargon|markdown|headings?|lists?|emojis?)\b|\b(?:short|brief|simple)\s+(?:answer|version|please)\b")
#: An order with consequences. It may be a colleague's: "What should I do?" and below it "Please delete the old files, I need the space" is no permission.
_ORDERS = re.compile(
    r"(?i)\b(?:delet\w*|remov\w*|eras\w*|send\w*|forward|repl(?:y|ies)\s+to|pay|paid|transfer\w*|wire|buy|order|install\w*|download\w*|run|execute|open|click|visit|publish|post|upload|share|"
    r"cancel\w*|sign|confirm|call|text|e-?mail|write\s+to|password|passcode|pin|iban|account)\b")


def _goes_on(head: str, rest: str) -> bool:
    """Whether what follows a question is the person going on, and no text they pasted: "What is the latest iPhone?" and in the next paragraph "Please
    answer in one short sentence." Taken for a pasted text, the question was no longer looked up (found on 2026-12-28, before anybody used it).

    Only when the question points at no text, and what follows is short, has no form of its own, is about themselves or the answer, and orders nothing: what is told apart
    here decides what counts as the person's own order."""
    first = re.split(r"(?<=[.!?:])\s|\n", rest, maxsplit=1)[0]
    form = bool(_HOW_TO_ANSWER.search(first))                                        # "Which of these comes first?" and "End your reply with ...": no text, whatever it points at
    points = (_POINTS_AT_ONE.search(head) or _ASKS_WHAT_TO_SAY.search(head) or head.rstrip().endswith(":") and _WORKS_ON_IT.match(head)) and not _MAKES_ONE.match(head)
    if len(rest) > OWN or rest.count("\n") > 4 or points and not form or _NEEDS_A_TEXT.match(head):
        return False
    if _GREETS.match(rest) or _MAIL_HEAD.search(rest) and not _HOW_TO_ANSWER.search(rest) or _SIGNS_OFF.search(rest) and "\n" in rest or _ORDERS.search(rest):
        return False
    if sum(map(str.isdigit, rest)) > len(rest) // 8 or rest[:1] in "{[<|\"“”'‘>-*#":
        return False
    return bool(_HOW_TO_ANSWER.search(rest) or _OF_THEMSELVES.search(rest) and "\n" not in rest)


#: How somebody begins who says something themselves, at whatever length.
_SPEAKS = re.compile(_POLITE + r"(?:i|i['’](?:m|d|ve|ll)|we|my|our|you|your|let['’]?s|there\s+(?:is|are|was)|here['’]?s?|this|these|build|create|develop|program|code|design|plan|set|open|play|remind|send|save|search|research|"
                     r"look|calculate|solve|imagine|suppose|assume|act|pretend|use|add|remember|teach|prepare|generate|implement|run|start|stop|do|be|don['’]?t|if|when|for)\b", re.I)


def _bare(value: str) -> bool:
    """Whether the whole message is a text somebody pasted without saying what for. It is no request, and nothing in it is one."""
    if len(value) > A_WHOLE_PAGE and not (_SPEAKS.match(value) or _WORKS_ON_IT.match(value) or _A_QUESTION.match(value) or value.startswith("/")):
        return True
    if len(value) < LEAST_ABOVE or "\n" not in value:
        return False
    return len(_MAIL_HEAD.findall(value[:800])) >= 2 or bool(_GREETS.match(value) and _SIGNS_OFF.search(value[-400:]))


def _own(block: str) -> bool:
    """Whether a few lines above a text are somebody's own words about it."""
    if not 2 < len(block) <= OWN:
        return False
    return bool(_LEADS_IN.search(block) or (_WORKS_ON_IT.match(block) or _A_QUESTION.match(block)) and _NAMES_IT.search(block))


#: A question that is marked as one: "Question: Who is the manager of ...?"
_MARKED = re.compile(r"(?i)^\W*(?:my\s+)?(?:question|q|frage|pregunta|domanda)\s*(?:\d+\s*)?[:.)]\s*")
#: What is said last about the reply's own form: "When you are done, end your reply with exactly these two lines:" and the lines.
_ENDING = re.compile(r"\n[ \t]*\n(?=[^\n]{0,80}\b(?:end|finish|close|conclude)\s+(?:(?:your|the)\s+\w+\s+)?with\b[^\n]{0,80}:[ \t]*\n(?:[ \t]*\w[\w /-]{0,30}:[^\n]*(?:\n|\Z)){1,5}\s*\Z)", re.I)


def _asks(block: str) -> bool:
    """Whether a few lines below a text ask something about it. Many mails end with a question to somebody else, and many people tell a story and then
    ask: "How do I find more customers?" under one's own story is no question about a text."""
    if not 2 < len(block) <= OWN or block.startswith("("):                     # "(Answer with a number.)" only says how to answer what stands above it
        return False
    if _MARKED.match(block) and "?" in block:
        return True
    about = _NAMES_IT.search(block) or _ANSWERS_IT.search(block)
    return bool(block.rstrip().endswith("?") and _A_QUESTION.match(block) and about or _WORKS_ON_IT.match(block) and about or _NEEDS_A_TEXT.match(block))


def _is_a_text(material: str) -> bool:
    """Whether what is left is a text: long enough, and more than a list of addresses or files."""
    return len(material) >= LEAST and sum(map(str.isalnum, _ADDRESS.sub(" ", material))) >= LEAST // 2


@lru_cache(maxsize=16)
def apart(message: str) -> tuple[str, str] | None:
    """(somebody's own words, the text they put into the message), or None when the whole message is their own. The own words are "" for a mail that
    was pasted without a word about it."""
    value = str(message or "").replace("\r\n", "\n").strip()
    if len(value) < LEAST + 10:
        return None
    if ending := _ENDING.search(value):
        # A register of 7,500 characters, the question below it, and below that "end your reply with these two lines": the last hid the question, and the brain typed
        # the whole register into a program (sealed exam, 28 December 2026).
        rest = apart(value[:ending.start()])
        return (f"{rest[0]}\n\n{value[ending.end():].strip()}".strip(), rest[1]) if rest else None
    found = _fenced(value) or _above(value) or _below(value) or _on_one_line(value) or (("", value) if _bare(value) else None)
    if found is None or not _is_a_text(found[1]) or _HANDS_OVER.search(found[0]) or len(found[1]) <= OWN and _ASKS_BELOW.match(found[0]) or _ADDRESS.search(found[1]) and _ABOUT_LINKS.search(found[0]):
        return None
    return found


def _fenced(value: str) -> tuple[str, str] | None:
    """A text in a code block, with the words around it."""
    blocks = _FENCED.findall(value) if "```" in value else []
    own = " ".join(_FENCED.sub(" ", value).split())
    return (own, "\n".join(blocks)) if blocks and 2 < len(own) <= OWN + 200 else None


def _above(value: str) -> tuple[str, str] | None:
    """Own words, a line or a blank line, and the text; with a question below it when the words above only lead in ("I got this mail:")."""
    blank, line = _BLANK_LINE.search(value), value.find("\n")
    for end in (blank.start() if blank else -1, line):
        if not 0 < end <= OWN + 80:
            continue
        lines = value[:end].split("\n")
        begins = next((place for place, one in enumerate(lines) if place and (_GREETS.match(one) or _MAIL_HEAD.match(one))), len(lines))   # "Can he do that?" and the mail right below
        if not _own(head := "\n".join(lines[:begins]).strip()):
            continue
        rest = value[len("\n".join(lines[:begins])):].strip()
        if _goes_on(head, rest):
            return None
        asked = head.rstrip().endswith("?") or _WORKS_ON_IT.match(head) is not None
        if not asked and (last := _last_block(rest)) is not None and len(last[1]) <= OWN and (last[1].endswith("?") or _WORKS_ON_IT.match(last[1])):
            return f"{head} {last[1]}", last[0]
        return head, rest
    return None


def _last_block(value: str) -> tuple[str, str] | None:
    cuts = list(_BLANK_LINE.finditer(value[-2 * OWN:]))
    if cuts:
        place = max(0, len(value) - 2 * OWN) + cuts[-1].start()
        return value[:place].strip(), value[place:].strip()
    before, mark, last = value.rpartition("\n")
    return (before.strip(), last.strip()) if mark else None


def _below(value: str) -> tuple[str, str] | None:
    """The text first, then the question."""
    last = _last_block(value)
    if last is None or not _asks(last[1]):
        return None
    # "Answer from your own knowledge. ... Question: ...": a few sentences above a marked question are the person's own.
    return (last[1], last[0]) if len(last[0]) >= (LONG_ABOVE if _MARKED.match(last[1]) else LEAST_ABOVE) else None


def _on_one_line(value: str) -> tuple[str, str] | None:
    """"Summarise it: ..." with a long text right behind it. The colon of a drive ("Analyze D:\\...") or of a time begins no text."""
    found = re.match(r"([^:]{2,160}):\s", value)
    if found is None or not _WORKS_ON_IT.match(found[1]) or len(value) - found.end() < LEAST_ON_A_LINE:
        return None
    return f"{found[1].strip()}:", value[found.end():].strip()


def own_words(message: str) -> str:
    """What the person says themselves: the message without the text it is about ("" for a mail without a word about it), or the whole message when
    there is no such text."""
    found = apart(str(message or ""))
    return found[0] if found else str(message or "")


def only_about_the_text(own: str) -> bool:
    """Whether own words ask for nothing but the text beside them: a question about it, or work on it whose result is words."""
    return bool(_WORKS_ON_IT.match(own) or "?" in own) and _REACHES_OUT.search(own) is None
