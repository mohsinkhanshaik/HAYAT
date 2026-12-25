"""Understanding how Mohsin actually talks, rather than how a parser wishes he did.

Every intent pattern in this project expects a tidy sentence starting with a
verb. Real input is not that. Speech arrives as "HAYAT. Open Notepad and
search the web" -- the recogniser punctuates the name as its own sentence, the
verb is no longer first, and the whole request routes to conversation. HAYAT
then chats about opening Notepad instead of opening it. Typed input arrives as
"bro can u open chrome n check mail", with the address in front, "u" for you,
and "n" for and.

Both fail the same way and for the same reason: the request is in there, with
something wrapped around it. So this strips the wrapping and repairs the
spelling before the router looks, and returns what it removed so nothing is
silently discarded.

Two rules keep this honest. It only ever removes an address or a filler that
it can name -- it does not rewrite the request itself, because a normaliser
that paraphrases is a normaliser that can change what was asked. And every
substitution is a whole-word match, so "u" becomes "you" while "ubuntu" is
left alone.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.intent.emoji import contains_emoji, translate


#: How Mohsin addresses HAYAT. Stripped from the front so the verb can lead,
#: and from the end because "open notepad hayat" is just as common in speech.
#: Names HAYAT answers to (both wake words) and the ways it is addressed; "Jarvis, what's 15% of 240?" was routed with
#: the name still in it.
_ADDRESS = r"(?:hayat|hyatt|hayaat|haiyat|high at|jarvis|jervis|jarvas|ai|assistant|bro|dude|man|buddy|mate)"

#: A leading address, with whatever punctuation the recogniser attached to it.
#: The recogniser reliably emits "HAYAT." as its own sentence, which is what
#: pushed the verb out of first position and broke routing.
_LEADING_ADDRESS = re.compile(
    rf"^(?:(?:hey|hi|hello|yo|ok|okay|listen|so)\s+)?{_ADDRESS}\b[\s,.!?:-]*",
    re.IGNORECASE,
)
_TRAILING_ADDRESS = re.compile(rf"[\s,]*\b{_ADDRESS}\b[\s.!?]*$", re.IGNORECASE)

#: "hello, what time is it in Samoa?", "Good morning HAYAT! Remind me to call Sam": a greeting before a request.
_GREETED = re.compile(
    r"(?is)^\s*(?:hi+|hello+|hey+|hiya|heya|hallo|howdy|greetings|salaa?m|assalamu?[ '-]*o?[ -]*alaikum|good *(?:morning|afternoon|evening|day)|(?:morning|afternoon|evening)(?= *[,!]))"
    rf"(?: +(?:there|again|everyone|all|to you)\b(?!'))?(?:[ ,]+{_ADDRESS}\b(?!'))?"
    r"(?: *[,.!:;…–—-]+ *| +(?=(?:please|can|could|would|will|what|what's|whats|which|who|who's|whose|when|when's|where|where's|why|how|how's|is|are|was|were|do|does|did|has|have|had|"
    r"should|shall|may|tell|show|open|close|start|stop|play|set|remind|create|make|write|draw|find|search|look|give|get|check|calculate|convert|translate|turn|switch|add|note|send|read|"
    r"list|explain|summari[sz]e|help|i|i'm|i'd|i've|my|let|let's|and|so|just|quick|one)\b))(?P<rest>[^\n]{4,400})$")
#: "Hello, how are you? in Arabic": the greeting is what is to be translated.
_IN_ANOTHER_LANGUAGE = re.compile(r"(?i)\b(?:in|into|to)\s+(?P<language>[a-z]+)\W*$")


def ungreeted(text: str) -> str | None:
    """The request behind a greeting; None when there is no greeting, or nothing but small talk after it.

    "hi, open notepad" reached no tool, and "hello, what time is it in Samoa?" was searched on the web for 14 s, because every
    rule for a request begins at its first word (2026-12-24)."""
    match = _GREETED.match(str(text or ""))
    if match is None or len(match["rest"].split()) < 2:
        return None
    from app.languages import language_code

    named = _IN_ANOTHER_LANGUAGE.search(match["rest"])
    return None if named and language_code(named["language"]) else match["rest"].strip()


#: What leads into a request and is no part of it: "ok, ...", "thanks! ...", "never mind, ...", "actually, ...", "one more thing: ...". Of fifty such openers before
#: seven plain requests ("what's the weather in Leeds?", "open calculator") 244 of 350 reached no tool: the brain or a web search took them (2026-12-24).
_LEAD = (r"never\s*mind(?:\s+(?:that|it|about\s+(?:that|it)))?|forget\s+(?:about\s+)?(?:it|that|this)|(?:scratch|strike)\s+that|on\s+second\s+thoughts?|(?:(?:oh|no|but)[\s,]+)?wait(?:\s+a\s+(?:second|sec|moment|minute))?|"
         r"(?:hang|hold)\s+on(?:\s+a\s+(?:second|sec|moment|minute))?|actually|anyways?|by\s+the\s+way|btw|also|and|but|so|then|now|oh|well|ok(?:ay)?(?:\s+(?:then|so|now|cool|great|good|fine))?|alright(?:\s+then)?|"
         r"thank(?:s|\s+you)(?:\s+(?:a\s+lot|so\s+much|very\s+much|again|for\s+(?:that|this)))?|thx|cheers|(?:a\s+)?quick\s+question|(?:one|another|next|new|different)\s+(?:more\s+)?(?:thing|question)|(?:sorry[\s,]+)?i\s+mean")
#: These lead in only with a comma or another mark after them ("right, open ..." but not "right turn ..."), and "yes" and "no" only before a request.
_LEAD_WITH_A_MARK = (r"great|good|cool|nice|perfect|awesome|excellent|wonderful|lovely|brilliant|super|fine|right|all\s+right|h+m+|u+m+|u+h+|e+r+m*|a+h+|got\s+it|i\s+see|understood|noted|sorry|my\s+mistake|instead|listen|look|next|k")
_REQUEST = (r"(?:please|can|could|would|will|what|what's|whats|which|who|who's|whose|when|when's|where|where's|why|how|how's|is|are|was|were|do|does|did|has|have|had|should|shall|may|tell|show|open|close|start|stop|play|pause|"
            r"set|remind|create|make|write|draw|find|search|look|give|get|check|calculate|convert|translate|turn|switch|add|note|log|send|read|list|explain|summari[sz]e|help|delete|remove|cancel|save|rename|copy|move|run|scan|"
            r"measure|compare|plot|count|mute|unmute|lock|take|call|text|email|message|forget|remember|schedule|define|spell|test|i|i'm|i'd|i've|my|let|let's)")
_LED_IN = re.compile(
    rf"(?is)^\s*(?:(?:{_LEAD}|{_LEAD_WITH_A_MARK})(?:[ ,]+{_ADDRESS}\b(?!'))?\s*[,.!:;…–—-]+\s*|(?:yes|yeah|yep|yup|sure|no|nope|nah)\s*[,.!:;…–—-]+\s*(?=(?:{_LEAD}|{_REQUEST})\b)"
    rf"|(?:{_LEAD})\s+(?=(?:{_LEAD}|{_REQUEST})\b)|(?:(?:sorry|no|oh)[\s,]+)?i\s+meant\s+(?:to\s+(?:say|ask)\s+)?)(?P<rest>[^\n]{{4,400}})$")


def led_in(text: str) -> str | None:
    """The message without the first word or phrase that only leads into it; None when it begins with none, or too little follows.

    The router uses it only for a message that reached nothing as a whole, and only when the rest reaches something, so "no, Lisbon is in
    Portugal" and "actually, I live in Leeds" stay what they are."""
    match = _LED_IN.match(str(text or ""))
    return match["rest"].strip() if match is not None and len(match["rest"].split()) >= 2 else None


#: Politeness and hedging that carries no instruction.
_FILLER = re.compile(
    r"^(?:please|pls|plz|kindly|just|quickly|now|can you|could you|would you|will you|"
    r"i want you to|i need you to|i want to|i need to|help me|lets|let's|go ahead and)\s+",
    re.IGNORECASE,
)

#: Shorthand and habitual misspellings, matched whole-word only so that
#: "ubuntu" survives "u" and "android" survives "n".
_SUBSTITUTIONS = {
    "u": "you", "ur": "your", "r": "are", "n": "and", "nd": "and", "&": "and",
    "pls": "please", "plz": "please", "thx": "thanks", "ty": "thanks",
    "y": "why", "k": "ok", "cuz": "because", "coz": "because", "bcz": "because",
    "wat": "what", "wht": "what", "wat's": "what's", "hw": "how", "wen": "when",
    "wher": "where", "wich": "which", "shud": "should", "wud": "would",
    "cud": "could", "dont": "don't", "cant": "can't", "wont": "won't",
    "im": "I'm", "ive": "I've", "isnt": "isn't", "didnt": "didn't",
    "doesnt": "doesn't", "wasnt": "wasn't", "couldnt": "couldn't",
    "shouldnt": "shouldn't", "wouldnt": "wouldn't", "thats": "that's",
    "whats": "what's", "hows": "how's",
    "gonna": "going to", "wanna": "want to", "gotta": "got to",
    "abt": "about", "acc": "account", "acess": "access", "acsess": "access",
    "recieve": "receive", "seperate": "separate", "occured": "occurred",
    "definately": "definitely", "teh": "the", "adn": "and", "taht": "that",
    "opne": "open", "opem": "open", "serach": "search", "searh": "search",
    "chekc": "check", "downlaod": "download", "instal": "install",
    "screenshoot": "screenshot", "sceen": "screen", "camra": "camera",
    "immage": "image", "voideo": "video", "vedio": "video",
    "cn": "can", "shw": "show", "tel": "tell", "mke": "make",
    # Swapped letters in everyday words ("waht is teh capitl of france?").
    "waht": "what", "whta": "what", "hwat": "what", "hwo": "how", "whcih": "which", "wehre": "where",
    "wheer": "where", "whne": "when", "wiht": "with", "wnat": "want", "knwo": "know", "cna": "can",
    "becuase": "because", "beacuse": "because", "becasue": "because", "pleae": "please", "plase": "please",
    "tommorow": "tomorrow", "tomorow": "tomorrow", "tommorrow": "tomorrow", "yesturday": "yesterday",
    "freind": "friend", "beleive": "believe", "wierd": "weird", "untill": "until",
}

#: Real words that are also texting shorthand, read from the words around them: "its raining" is "it's", "in its
#: original order" is not (the goal planned for "keeping each in its original order" read "it's", red-team audit,
#: 2026-11-29); "ok lets go" is "let's", "he lets me" is not; "id like a coffee" is "I'd", "show my user id" is not.
_IT_IS_NEXT = frozenset(
    "a an the not so very too really just ok okay fine all over here there now been about time going gonna getting "
    "still already almost always never my your his her our their this that done finished broken ready true false late "
    "early cold hot good bad great nice cool weird possible impossible important easy hard free open closed fair "
    "funny".split())
_LETS_AFTER = frozenset("ok okay so then now and alright yes yeah well right cool great".split())
_LETS_OBJECTS = frozenset("me him her them us you it".split())
_I_WOULD_NEXT = frozenset("like love rather prefer say be have need want go suggest recommend think guess appreciate "
                          "imagine hate never really better also just".split())
_CONTEXTUAL = frozenset({"its", "lets", "id"})


def _shorthand_in_context(bare: str, previous: str, following: str) -> str | None:
    """What an ambiguous word stands for here, or None to keep it as written."""
    low = bare.lower()
    before, after = previous.lower().strip(".,!?;:\"'"), following.lower().strip(".,!?;:\"'")
    if low == "its":
        return "it's" if after in _IT_IS_NEXT or (len(after) > 4 and after.endswith("ing")) else None
    if low == "lets":
        starts = not previous or previous[-1:] in ".!?,;:" or before in _LETS_AFTER
        return "let's" if starts and after not in _LETS_OBJECTS else None
    if low == "id":
        return "I'd" if after in _I_WOULD_NEXT else None
    return None


#: Runs of the same letter that are emphasis rather than spelling.
# Letters only: "1,000 seconds" once became "1,00 seconds" and "₹5,000" "₹5,00".
_STRETCHED = re.compile(r"([^\W\d_])\1{2,}")
_ROMAN = re.compile(r"(?i)M{0,3}(?:CM|CD|D?C{0,3})(?:XC|XL|L?X{0,3})(?:IX|IV|V?I{0,3})")


def _calmed(bare: str) -> str:
    """A word drawn out for emphasis as it is spelled: "soooo" is "so", "goood" is "good", "NOOOO" is "NO".

    Three of one letter also stand in words that are another word with two. Shortened blindly, "who was Henry VIII?" was
    read as Henry VII, "phase III trials" was searched as phase II, AAA batteries as AA, WWIII as WWII, and every address
    typed with www. went to ww. (found 2026-12-22). So a word is only shortened to one that exists; a Roman numeral, a
    run of one letter, an acronym and anything with a digit, dot or slash in it stay as typed.
    """
    if not bare.isalpha() or len(set(bare.lower())) == 1 or _ROMAN.fullmatch(bare) or not _STRETCHED.search(bare):
        return bare
    from app.intent.spelling import _frequency, _known

    readings = [""]
    end = 0
    for run in _STRETCHED.finditer(bare):
        readings = [kept + bare[end:run.start()] + run.group(1) * times for kept in readings[:16] for times in (1, 2)]
        end = run.end()
    words = [kept + bare[end:] for kept in readings]
    words = [word for word in words if len(word) > 1 and _known(word.lower())]
    # The doubled spelling is the nearer one ("toooo much" is "too much"), unless it is a rare word ("theeee").
    return max(words, key=lambda word: _frequency(word.lower()) * 40 ** sum(word.count(run.group(1) * 2) for run in _STRETCHED.finditer(bare)),
               default=bare)

#: Markers after which the words are content to be reproduced, not a request
#: to be parsed. Everything from here on is left exactly as spoken.
#:
#: This is not a precaution -- it is a bug that shipped. "Write a note in
#: Notepad saying: Hello from my AI." had "AI." stripped off the end, because
#: "ai" is a way of addressing the assistant and the sentence happened to end
#: with it. The note would have been written with the last word missing, and
#: the whole point of this module is that it removes wrapping without ever
#: altering what was asked for.
_DICTATION = re.compile(
    r"\b(?:saying|says|say|type|typing|write|writing|note that|message|text|"
    r"content|contents|containing|titled|named|called)\b\s*[:\-\"']?\s*",
    re.IGNORECASE,
)


@dataclass
class Normalized:
    """The cleaned request, and an honest account of what was taken off it."""

    text: str
    original: str
    address_removed: str = ""
    filler_removed: str = ""
    corrections: list[tuple[str, str]] = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return self.text != self.original

    @property
    def was_addressed(self) -> bool:
        """Whether HAYAT was spoken to by name. Useful for wake-word handling."""
        return bool(self.address_removed)

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text, "original": self.original,
            "address_removed": self.address_removed, "filler_removed": self.filler_removed,
            "corrections": [list(pair) for pair in self.corrections],
            "changed": self.changed, "was_addressed": self.was_addressed,
        }


def _fix_word(word: str, previous: str = "", following: str = "") -> str:
    """Repair one token, preserving the capitalisation the writer used."""
    bare = word.strip(".,!?;:\"'")
    if not bare:
        return word
    if bare.lower() in _CONTEXTUAL:
        replacement = _shorthand_in_context(bare, previous, following)
        if replacement is None:
            return word
    else:
        replacement = _SUBSTITUTIONS.get(bare.lower())
    if replacement is None:
        collapsed = _calmed(bare)
        return word.replace(bare, collapsed) if collapsed != bare else word
    if bare.isupper() and len(bare) > 1:
        replacement = replacement.upper()
    elif bare[0].isupper():
        replacement = replacement[0].upper() + replacement[1:]
    return word.replace(bare, replacement)


def normalize(text: str) -> Normalized:
    """Strip the wrapping and repair the spelling. Never rewrite the request.

    The order matters: the address comes off first, because "HAYAT, please
    open notepad" hides the filler behind the name, and the filler comes off
    before the verb is looked for.
    """
    original = " ".join(str(text).strip().split())
    working = original

    # Anything after a dictation marker is content, and is carried through
    # untouched: not de-addressed, not spell-corrected, not trimmed -- and not
    # stripped of its emoji. "Create hello.txt containing exactly: ... café
    # crème ☕ 490" lost its ☕ to the emoji step below, which used to run first,
    # and a brain that copied the cleaned request wrote the file without it
    # (red-team T01, 2026-12-05).
    dictation = _DICTATION.search(working)
    payload = ""
    if dictation:
        payload = working[dictation.start():]
        working = working[: dictation.start()].rstrip()

    # Emoji next, in the instruction only: "📷 what's this" is a request to look
    # through the camera, and a bare "👍" is an answer. Left in place they
    # break verb-first patterns exactly the way a leading "HAYAT." did.
    if contains_emoji(working):
        translated = translate(working)
        if translated or not payload:
            working = translated or working

    address = ""
    match = _LEADING_ADDRESS.match(working)
    if match and len(working) > match.end():
        address = match.group(0).strip()
        working = working[match.end():].lstrip()

    # Only when there is no dictated payload: a request that ends in content
    # must keep its last word, whatever that word happens to be.
    if not payload:
        trailing = _TRAILING_ADDRESS.search(working)
        if trailing and trailing.start() > 0:
            address = (address + " " + trailing.group(0).strip()).strip()
            working = working[: trailing.start()].rstrip()

    filler = ""
    while True:
        match = _FILLER.match(working)
        if not match or len(working) <= match.end():
            break
        filler = (filler + " " + match.group(0).strip()).strip()
        working = working[match.end():].lstrip()

    corrections: list[tuple[str, str]] = []
    words = []
    tokens = working.split()
    for index, word in enumerate(tokens):
        fixed = _fix_word(word, tokens[index - 1] if index else "", tokens[index + 1] if index + 1 < len(tokens) else "")
        if fixed != word:
            corrections.append((word, fixed))
        words.append(fixed)
    working = " ".join(words)

    if payload:
        working = f"{working} {payload}".strip() if working else payload

    if working and working[0].islower() and original[:1].isupper():
        working = working[0].upper() + working[1:]

    return Normalized(
        text=working or original, original=original,
        address_removed=address, filler_removed=filler, corrections=corrections,
    )


def normalized_text(text: str) -> str:
    """Just the cleaned request, for callers that do not need the account."""
    return normalize(text).text
