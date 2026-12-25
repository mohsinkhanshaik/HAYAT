"""Saving what HAYAT just wrote: the very text he saw, and where he wants to be asked first, only after his yes.

"Give me one lunch idea for a picnic, then ask me if I want you to save it to plan.txt" was read as file work: the file
was written at once and the reply was "Wrote file: ...", with no idea shown and no question asked. The "yep" that
followed was answered with a party emoji (field exam, 2026-12-09). So:

- a message that wants to be asked before something is saved is answered as the request it is without that part, the
  reply ends with the question, and the yes saves the text that was shown;
- an offer HAYAT makes itself ("Want me to save it to lunch.txt?") is kept the same way, so a yes to it does it;
- "save that to groceries.txt", "put that poem in a file" saves the reply it means, word for word. The planner never saw
  the conversation, so it wrote an empty file for a shopping list, a poem of its own for the one he liked, and another
  function than the one shown (live, 2026-12-09).

The text is taken from the reply as it stands, without its opening line and its closing question. Nothing here writes a
file: the assistant plans the save as ordinary file work, with the same permissions, backup and check as any other.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from app.intent.local_files import FILE_EXTENSIONS, named_folder

_VERB = r"(?:save|saving|write|writing|put|putting|store|storing|export|exporting|keep|keeping|add|adding)"
_THING = (r"(?:it|that|this|them|these|those|your\s+(?:answer|reply)|"
          r"(?:the|that|this)\s+(?:[\w-]+\s+){0,2}?[\w-]+)")
#: To the end of the sentence; the dot inside "plan_85.txt" does not end one.
_REST = r"(?:[^.!?\n]|[.!?](?=\S))*"
_YES_WORDS = (r"i\s+(?:say\s+(?:so|yes|ok(?:ay)?)|tell\s+you(?:\s+to)?|agree|approve|confirm|like\s+it|want\s+(?:it|that|to)|"
              r"give\s+(?:you\s+)?(?:the|my)\s+(?:ok|okay|go[- ]?ahead)|(?:am|['’]m)\s+(?:happy|ok|okay|fine)(?:\s+with\s+it)?)")
#: Where the part about asking begins: a new sentence, or after "and", "then", "but".
_LEAD = (r"(?:(?:^|(?<=[.!?;,:]))\s*|\s+(?=(?:and|then|but)\b))"
         r"(?:(?:and|then|but|only|just|after(?:wards|\s+that)|finally|also|please|first|when\s+you(?:['’]re|\s+are)\s+done)[\s,]+)*")
_ASK_FIRST = re.compile(
    rf"(?i){_LEAD}(?:"
    rf"(?:ask|check\s+with|confirm\s+with)\s+me(?:\s+first)?,?\s+(?:if|whether|before)\s+[^.!?\n]*?\b{_VERB}\s+{_THING}"
    rf"(?P<a>{_REST})"
    rf"|{_VERB}\s+{_THING}(?P<b>{_REST}?),?\s+(?:but\s+)?(?:only\s+)?(?:if|when|once|after)\s+{_YES_WORDS}{_REST}"
    rf"|(?:only\s+)?(?:if|once|when|after)\s+{_YES_WORDS},?\s+(?:then\s+)?{_VERB}\s+{_THING}(?P<c>{_REST})"
    rf"|(?:do\s*n['’]?t|do\s+not|never)\s+{_VERB}\s+{_THING}(?P<d>{_REST}?)\s+(?:until|till|unless|before)\s+"
    rf"(?:{_YES_WORDS}|(?:you\s+)?(?:ask|asking|check|checking)\b){_REST}"
    r")[.!?]*")
#: An offer HAYAT makes: "Want me to save it to lunch.txt?", "Shall I put this in a file called plan.md?"
_OFFER = re.compile(
    r"(?i)\b(?:(?:do\s+you\s+)?want\s+me\s+to|would\s+you\s+like\s+me\s+to|shall\s+i|should\s+i|(?:i\s+can|can\s+i|may\s+i))\s+"
    rf"(?:go\s+ahead\s+and\s+)?(?:save|write|put|store|export)\s+{_THING}(?P<where>{_REST})\?")

_FILE = re.compile(rf"(?i)[\"'“‘](?P<quoted>[^\"'“”‘’\n]{{1,120}}\.(?:{FILE_EXTENSIONS}))[\"'”’]"
                   rf"|(?<![\w@])(?P<plain>(?:[a-z]:[\\/])?[\w.\\/-]*\w\.(?:{FILE_EXTENSIONS}))\b")

_ASSENT = (r"(?:yes|yep|yup|yeah|yea|yh|ya|aye|ok(?:ay)?|okie|kk?|sure(?:\s+thing)?|please|alright|all\s+right|fine|absolutely|"
           r"definitely|certainly|of\s+course|sounds?\s+(?:good|great|fine|perfect)|that\s+works|works\s+for\s+me|why\s+not|"
           r"go\s+(?:ahead|on|for\s+it)|do\s+(?:it|that|so)|(?:please\s+)?do|save\s+(?:it|that|this)|yes\s+please|"
           r"proceed|confirm(?:ed)?|"
           r"ja|oui|s[ií]|haan?|haa|ji|jee|theek\s+hai|thik\s+hai|avunu|naam)")
_PLEASANT = (r"(?:(?:that|it)(?:['’]s|\s+is|\s+looks|\s+sounds)\s+(?:good|great|perfect|fine|lovely|nice)|(?:i\s+)?(?:love|like)\s+(?:it|that)|"
             r"great(?:\s+idea)?|good(?:\s+idea)?|perfect|nice(?:\s+one)?|cool|lovely|awesome|excellent|thanks(?:\s+a\s+lot)?|thank\s+you|"
             r"thx|ty|then|now|hayat|bro|mate|man|buddy)")
_YES = re.compile(rf"(?i)^[\W_]*(?:(?:{_PLEASANT})[\W_]+)*{_ASSENT}(?:[\W_]+(?:{_ASSENT}|{_PLEASANT}|(?:to\s+)?(?:both|everything|all(?:\s+(?:of\s+)?(?:it|them|that))?)|to\s+(?:it|that)))*[\W_]*$")
#: "Yes, but call it lunch.txt", "ok, put it in the notes folder instead".
_YES_BUT = re.compile(rf"(?i)^[\W_]*(?:(?:{_ASSENT}|{_PLEASANT})[\W_]+)+(?:but\s+|and\s+)?(?:please\s+)?"
                      r"(?:(?:call|name)\s+(?:it|that|the\s+file)\s+|(?:save|put|store|write)\s+(?:it|that|this)\s+(?:(?:as|to)\s+)?|"
                      r"(?=(?:in|into|on|to|under)\s))"
                      r"(?P<where>.{2,160}?)[\s.!?]*$")


@dataclass(frozen=True)
class AskFirst:
    """A request, and where he wants its answer saved once he says yes: a file, a folder ("x/"), or "" when he named
    neither."""

    rest: str
    path: str


def where(words: str) -> str:
    """The file those words name, with the folder they name: "a file called plan.txt in the folder a/b" is a/b/plan.txt."""
    found = _FILE.search(words or "")
    if found is None:
        return ""
    name = (found["quoted"] or found["plain"]).strip()
    around = words[:found.start()] + " " + words[found.end():]
    folder = named_folder(around)
    if folder and not re.match(r"(?i)[a-z]:[\\/]", name) and not name.startswith(("/", "\\")):
        return f"{folder}/{name}"
    return name


def asks_first(text: str) -> AskFirst | None:
    """The request and where its answer may be saved, when he wants to be asked before that; None otherwise."""
    value = str(text or "").strip()
    found = _ASK_FIRST.search(value)
    if found is None:
        return None
    words = next((found[name] for name in "abcd" if found[name]), "")
    path = where(words) or (f"{folder}/" if (folder := named_folder(words)) else "")
    if not path and not re.search(r"(?i)\b(?:file|document|disk|folder|desktop|documents)\b", words):
        return None             # "ask me if you should keep it short": nothing is to be saved
    rest = " ".join((value[:found.start()] + " " + value[found.end():]).split()).strip(" ,;")
    rest = re.sub(r"(?i)[\s,;]+(?:and|then|but)$", "", rest)
    return AskFirst(rest, path) if len(re.findall(r"\w+", rest)) >= 2 else None


def said_yes(text: str) -> bool:
    """A yes and nothing else: "yep", "sure, go ahead", "love it, do it". "Nice" and "thanks" alone say neither."""
    return bool(_YES.match(" ".join(str(text or "").split())))


def accepted(text: str, path: str) -> str | None:
    """Where to save after his answer to the offer: the offered path, or the one he gave instead; None if no yes."""
    value = " ".join(str(text or "").split())
    if said_yes(value):
        return path
    other = _YES_BUT.match(value)
    if other is None:
        return None
    named = where(other["where"])
    offered = Path(path) if path else None
    if named:
        bare = not re.search(r"[\\/]", named)
        return (offered.parent / named).as_posix() if bare and offered is not None and str(offered.parent) != "." else named
    folder = named_folder(other["where"]) or named_folder("in " + other["where"])
    if folder and offered is not None:
        return f"{folder}/{offered.name}"
    word = re.fullmatch(r"(?i)[\"'“‘]?([\w-]{2,60})[\"'”’]?(?:\s+instead)?", other["where"])
    if word and offered is not None:                             # "yes, but call it lunch"
        return offered.with_name(word[1] + offered.suffix).as_posix()
    return None


def offered_path(reply: str) -> str | None:
    """Where a reply offers to save itself, "" when it names no file, None when it offers no such thing."""
    tail = str(reply or "").strip()[-400:]
    offers = list(_OFFER.finditer(tail))
    if not offers or tail[offers[-1].end():].strip(" \n*_)\"'”’😊🙂👍"):
        return None                                              # an offer in passing, or not the last thing said
    words = offers[-1]["where"]
    path = where(words)
    return path if path or re.search(r"(?i)\b(?:file|document|disk)\b", words) else None


def question(path: str) -> str:
    """The question itself, for a reply that left it out."""
    if not path:
        return "Want me to save it to a file?"
    shown = Path(path)
    folder = shown.parent.as_posix()
    return f"Want me to save it to {shown.name}{f' in {folder}' if folder not in ('.', '') else ''}?"


def asks_to_save(reply: str, path: str) -> bool:
    """Whether the reply already ends by asking about saving, in any language."""
    tail = str(reply or "").strip()[-300:]
    if "?" not in tail and "؟" not in tail and "？" not in tail:
        return False
    return (offered_path(reply) is not None or bool(path and Path(path).name.lower() in tail.lower())
            or bool(re.search(r"(?i)\bsav(?:e|ing)\b", tail)))


# ------------------------------------------------------------------------------------- "save that to groceries.txt"
_SAVE_THAT = re.compile(
    r"(?i)^\W*(?:(?:ok(?:ay)?|great|perfect|nice|thanks?|thank\s+you|cool|now|please|and|so|then|hayat|hey|yes|yep|yeah|good|"
    r"lovely|awesome|excellent|wonderful|brilliant|(?:i\s+)?(?:love|like)\s+(?:it|that))\b[\s,.!:-]*)*"
    r"(?:(?:can|could|would|will)\s+(?:you|u)\s+)?(?:please\s+)?(?:just\s+|also\s+)?(?:save|put|write|store|export|keep)\s+"
    r"(?:(?P<that>(?:all\s+(?:of\s+)?)?(?:it|that|this|them|those|these)|your\s+(?:last\s+)?(?:answer|reply|response))"
    r"|(?:the|that|this|your|those|these)\s+(?P<thing>(?:[\w-]+\s+){0,3}?[\w-]+?))(?:\s+down)?\s+"
    r"(?P<where>(?:to|in|into|as|on|onto|inside|under)\s+.{2,220}?)(?:[\s,]+(?:please|for\s+me|thanks|thank\s+you|now|too|as\s+well))*[\s.!?]*$")
_KIND = re.compile(
    r"(?i)\b(?:as|to|in|into)\s+(?:an?\s+)?(?:new\s+)?(?P<kind>pdf|word|docx|markdown|md|text|txt|csv|json|html|python)"
    r"(?:\s+(?:file|document|doc))?\b")
_SUFFIX = {"pdf": ".pdf", "word": ".docx", "docx": ".docx", "markdown": ".md", "md": ".md", "text": ".txt", "txt": ".txt",
           "csv": ".csv", "json": ".json", "html": ".html", "python": ".py"}
_CODE_THING = re.compile(r"(?i)^(?:code|functions?|scripts?|programs?|snippets?|class(?:es)?|query|queries|regex|commands?|method|module|"
                         r"html|css|json|yaml|sql)$")
_LISTED_THING = re.compile(r"(?i)^(?:list|lists|checklist|steps|table|items|ideas|names|points|questions|options|tips|instructions)$")
_ANY_THING = re.compile(r"(?i)^(?:answer|reply|response|text|one|thing|stuff|result|results|output|info|information|draft|version|words|lot)$")
_OTHER_THING = re.compile(
    r"(?i)^(?:summary|essay|article|plan|schedule|email|explanation|analysis|comparison|translation|overview|outline|report|"
    r"description|conclusion|breakdown|research|findings|budget|calculation|working|paragraphs?|notes?|post|card|proposal)$")
_ONLY_A_FILE = re.compile(rf"(?i)^(?:i(?:['’]ve|\s+have)?\s+)?(?:saved|wrote|created|took|captured|downloaded|exported|recorded|"
                          rf"generated|rendered|made|moved|copied|renamed)\b[^\n]*(?:\.(?:{FILE_EXTENSIONS}|png|jpe?g|gif|mp4|mp3|wav|zip)\b)")
_SAVED_THAT = re.compile(r"(?i)^saved it to \S")


@dataclass(frozen=True)
class SaveThat:
    """"Save that poem to rain.txt": the file or folder ("x/", "" for "a file"), what he calls it, and "as a pdf"."""

    path: str
    thing: str = ""
    suffix: str = ""


def saves_that(text: str) -> SaveThat | None:
    """A request to save something HAYAT said to a file, and nothing else; None for everything else."""
    found = _SAVE_THAT.match(" ".join(str(text or "").split()))
    if found is None:
        return None
    words = found["where"]
    thing = (found["thing"] or "").lower().split()[-1:] or [""]
    if found["thing"] and not (any(kind.match(thing[0]) for kind in (_CODE_THING, _LISTED_THING, _ANY_THING, _OTHER_THING))
                               or _piece(thing[0])):
        return None                                   # "save the screenshot to my desktop", "put the car in the garage"
    path = where(words)
    beyond = _FILE.sub(" ", words)
    if re.search(r"(?i)\b(?:and|then|but|also|after|before|when|if|every|instead)\b|[;,]", beyond):
        return None                                   # "... and email it to Sam": more than a save
    if path:
        return SaveThat(path, thing[0])
    folder, kind = named_folder(words), _KIND.search(words)
    if not (folder or kind or re.search(r"(?i)\b(?:file|document|disk)\b", words)):
        return None                                   # "save that to memory", "put it in my notes"
    return SaveThat(f"{folder}/" if folder else "", thing[0], _SUFFIX[kind["kind"].lower()] if kind else "")


def _piece(word: str) -> bool:
    from app.intent.writing import piece_wanted

    return bool(piece_wanted(f"write a {word}"))


def reply_meant(wanted: SaveThat, messages: Iterable[dict[str, Any]]) -> tuple[str, str]:
    """(what he had asked, the reply) that "that" or "that poem" stands for, newest first; ("", "") when none fits.

    ``messages`` are the conversation's, oldest first, each with "role" and "content"."""
    from app.answers import is_acknowledgement

    asked, pairs = "", []
    for message in messages:
        content = str(message.get("content") or "").strip()
        if message.get("role") == "user":
            asked = content
        elif message.get("role") == "assistant" and content:
            pairs.append((asked, content))
    for asked, reply in reversed(pairs[-12:]):
        if is_acknowledgement(asked) and len(reply.split()) < 25:
            continue                                  # "thanks, lovely" / "Anytime!"
        if _SAVED_THAT.match(reply) or (offered_path(reply) is not None and len(reply.split()) < 20):
            continue                                  # what saving it came to, or only the question about saving it
        if not wanted.thing or _ANY_THING.match(wanted.thing):
            return ("", "") if _ONLY_A_FILE.match(reply) and len(reply.split()) < 40 else (asked, reply)
        if _fits(wanted.thing, asked, reply):
            return asked, reply
    return "", ""


def _fits(thing: str, asked: str, reply: str) -> bool:
    if _CODE_THING.match(thing):
        return bool(_FENCE.search(reply))
    if _LISTED_THING.match(thing) and len(re.findall(r"(?m)^\s*(?:[-*•+]|\d+[.)]|\|)\s*\S", reply)) >= 2:
        return True
    stem = re.sub(r"(?:ies|es|s|y)$", "", thing.lower())
    return bool(re.search(rf"(?i)\b{re.escape(stem)}", asked + "\n" + reply[:200]))


def path_for(wanted: SaveThat, asked: str, reply: str) -> str:
    """The file to write: the one he named, or a name made from what he had asked."""
    if wanted.path and not wanted.path.endswith("/"):
        return wanted.path
    return name_for(asked, reply, wanted.path or "data/artifacts", wanted.suffix)


# ------------------------------------------------------------------------------------------------ what is saved
_FENCE = re.compile(r"(?ms)^[ \t]*```[ \t]*(?P<lang>[\w+#.-]*)[^\n]*\n(?P<code>.*?)^[ \t]*```[ \t]*$")
_CODE_FILE = re.compile(r"(?i)\.(?:py|pyi|js|jsx|ts|tsx|java|kt|c|h|cpp|hpp|cs|go|rs|rb|php|sh|ps1|bat|sql|css|html?|json|"
                        r"jsonl|ya?ml|toml|ini|cfg|conf|env|xml|csv|tsv)$")
_TO_HIM = re.compile(
    r"(?i)\b(?:want|would\s+you|do\s+you|shall\s+i|should\s+i|let\s+me\s+know|anything\s+else|how\s+does\s+(?:that|it)|"
    r"does\s+(?:that|this)|sound\s+(?:good|ok|okay|right)|ready\s+to|happy\s+with|(?:can|may)\s+i|is\s+(?:that|this)\s+(?:ok|okay|what)|"
    r"just\s+say)\b|\bsav(?:e|ing)\b")
#: "Sure!", "Here's one:", "Here you go, a shopping list for four:" before the text itself.
_OPENING = re.compile(r"(?i)^(?:(?:sure|of\s+course|certainly|absolutely|okay|ok|alright|got\s+it|great|no\s+problem|happy\s+to)\b[^\n.!?:]{0,40}"
                      r"[.!:—-]+\s*)?(?:(?:here|this)(?:['’]s|\s+(?:is|are|you\s+go))\b[^\n.!?:]{0,90}(?::|[.!](?=\s*\n))\s*)?")


def content_of(reply: str, path: str) -> str | None:
    """The text of a reply as it goes into ``path``: no opening line, no closing question; None when that is unclear."""
    text = str(reply or "").strip()
    if not text:
        return None
    if _CODE_FILE.search(path or ""):
        blocks = [found["code"] for found in _FENCE.finditer(text)]
        return blocks[0].rstrip("\n") + "\n" if len(blocks) == 1 else None
    text = _without_closing(text)
    opening = _OPENING.match(text)
    if opening and opening.end() and text[opening.end():].strip():
        text = text[opening.end():]
    text = text.strip()
    if not text:
        return None
    if not re.search(r"(?i)\.(?:md|markdown|pdf|docx)$", path or ""):
        text = _plain(text)
    return text + "\n" if "\n" in text else text


def _without_closing(text: str) -> str:
    """The text without the sentences at its end that talk to him about it ("Want me to save it to plan.txt?")."""
    while True:
        cut = re.search(r"(?s)(?:^|(?<=[.!?…:*)\]])\s+|\n)\s*(?P<last>[^\n.!?…]*(?:[.!?](?=\S)[^\n.!?…]*)*[.!?…]+[\s*_)\"”’😊🙂👍🎉]*)$", text)
        if cut is None or "?" not in cut["last"] and not re.search(r"(?i)\b(?:let\s+me\s+know|just\s+say)\b", cut["last"]):
            return text
        if not _TO_HIM.search(cut["last"]) or not text[:cut.start()].strip():
            return text
        text = text[:cut.start()].rstrip()


def _plain(text: str) -> str:
    """Markdown marks taken off for a plain text file; its lines and bullets stay."""
    text = re.sub(r"(?m)^[ \t]*```[^\n]*\n?", "", text)
    text = re.sub(r"(?m)^#{1,6}[ \t]+", "", text)
    text = re.sub(r"(?m)^[ \t]*(?:-{3,}|\*{3,}|_{3,})[ \t]*$\n?", "", text)
    text = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"\1", text)
    text = re.sub(r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])", r"\1", text)
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    text = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s]+)\)", r"\1 (\2)", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


_BY_LANGUAGE = {"python": ".py", "py": ".py", "javascript": ".js", "js": ".js", "typescript": ".ts", "ts": ".ts", "bash": ".sh",
                "sh": ".sh", "powershell": ".ps1", "html": ".html", "css": ".css", "sql": ".sql", "json": ".json", "yaml": ".yaml",
                "csv": ".csv", "java": ".java", "rust": ".rs", "go": ".go", "c": ".c", "cpp": ".cpp"}


def name_for(request: str, reply: str = "", folder: str = "data/artifacts", suffix: str = "") -> str:
    """A file name for something he did not name, from the words of his request, in ``folder``."""
    words = re.findall(r"[^\W_]+", str(request or "").lower())
    skip = {"a", "an", "the", "me", "my", "for", "of", "to", "and", "in", "on", "with", "please", "can", "you", "could", "give", "write",
            "make", "create", "tell", "show", "some", "one", "i", "is", "it", "that", "this", "then", "ask", "if", "want", "what", "how",
            "by", "at", "from", "short", "quick", "hayat", "hey", "hi", "ok", "okay", "need", "would", "like", "do", "does", "get", "about",
            "sentence", "sentences", "word", "words", "line", "lines", "just", "only", "each", "two", "three", "four", "five", "s", "t",
            "are", "small", "each"}
    kept = [word for word in words if word not in skip][:5] or words[:4] or ["note"]
    if not suffix:
        code = list(_FENCE.finditer(str(reply or "")))
        suffix = _BY_LANGUAGE.get(code[0]["lang"].lower(), "") if len(code) == 1 else ""
    if not suffix:
        suffix = ".md" if re.search(r"(?m)^\s*(?:```|\|.+\||#{1,6}\s)", str(reply or "")) else ".txt"
    return f"{folder.rstrip('/')}/{'-'.join(kept)[:60]}{suffix}"
