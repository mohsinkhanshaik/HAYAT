"""Everyday questions about local files, answered by the file tools.

"list the files in app/voice" used to reach the model as conversation, and the
model wrote a plausible listing of files that do not exist. "read
config/settings.yaml" was taken for a website. A request that names a local
path and asks to list, read or find is recognised here and planned directly
onto list_folder, read_file or search_files, so the answer is what is on disk.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

#: File extensions that make "settings.yaml" a file rather than a host name.
FILE_EXTENSIONS = (
    "txt|md|markdown|rst|py|pyi|ipynb|json|jsonl|yaml|yml|toml|ini|cfg|conf|env|log|csv|tsv|xml|html?|css|"
    "js|jsx|ts|tsx|java|kt|c|h|cpp|hpp|cs|go|rs|rb|php|sh|ps1|bat|sql|pdf|docx?|xlsx?|pptx?"
)
LOCAL_FILE = re.compile(rf"(?i)(?<![\w/.])(?:[a-z]:[\\/])?[\w.\\/-]*\w\.(?:{FILE_EXTENSIONS})\b")

#: "python files" -> *.py, and so on. Only unambiguous kinds.
KINDS = {
    "python": "*.py", "py": "*.py", "markdown": "*.md", "md": "*.md", "text": "*.txt", "txt": "*.txt",
    "json": "*.json", "yaml": "*.yaml", "yml": "*.yml", "csv": "*.csv", "log": "*.log", "pdf": "*.pdf",
    "javascript": "*.js", "typescript": "*.ts", "powershell": "*.ps1", "html": "*.html", "toml": "*.toml",
    "word": "*.docx", "excel": "*.xlsx",
}

#: The owner's own folders, by the names people use for them.
HOME_FOLDERS = {"downloads": "Downloads", "documents": "Documents", "desktop": "Desktop",
                "pictures": "Pictures", "music": "Music", "videos": "Videos"}

_POLITE = r"^(?:(?:now|ok(?:ay)?|so|and|then)[,\s]+)?(?:please\s+)?(?:(?:can|could|would)\s+you\s+)?(?:please\s+)?"
#: "read stress_notes.txt back to me and tell me how many words it contains" was answered as conversation ("I haven't
#: read stress_notes.txt yet ... say 'read stress_notes.txt'"): how he wants it read is not part of the path.
_READ_BACK = r"(?:\s+(?:back|out|aloud|out\s+loud))?(?:\s+(?:to|for)\s+me)?"
_PATH = r"(?P<path>(?:[a-z]:[\\/])?[\w.\\/-]+?)"
_END = r"(?:\s+(?:folder|directory|dir))?\s*[.!?]*$"

_LIST = re.compile(
    _POLITE + r"(?:list|show(?:\s+me)?|what(?:'s|\s+is|\s+are)?|which)\s+(?:all\s+)?(?:the\s+)?"
    r"(?:files|contents|items|things)(?:\s+(?:are\s+)?(?:in|inside|under|of)\s+(?:the\s+|my\s+)?"
    r"(?:folder\s+|directory\s+)?" + _PATH + r")?" + _END,
    re.IGNORECASE,
)
_WHATS_IN = re.compile(
    _POLITE + r"(?:what(?:'s|s|\s+is)\s+in|ls)\s+(?:the\s+|my\s+)?(?:folder\s+|directory\s+)?" + _PATH + _END,
    re.IGNORECASE,
)
_FIND = re.compile(
    _POLITE + r"(?:find|search\s+for|list|show(?:\s+me)?|locate)\s+(?:all\s+|every\s+)?(?:the\s+)?"
    r"(?P<kind>[a-z]+)\s+files\s+(?:in|inside|under|within)\s+(?:the\s+|my\s+)?(?:folder\s+|directory\s+)?"
    + _PATH + _END,
    re.IGNORECASE,
)
_READ = re.compile(
    _POLITE + r"(?:read|show(?:\s+me)?|open\s+and\s+read|print|display|cat|what(?:'s|s|\s+is)\s+in)\s+"
    r"(?:out\s+)?(?:the\s+|my\s+)?(?:file\s+|contents\s+of\s+)?(?P<path>\S+?)" + _READ_BACK + r"\s*[.!?]*$",
    re.IGNORECASE,
)
#: "Read the file D:\x\note.txt and tell me the secret word": a read with a
#: question after it. Without this the trailing question made every pattern
#: miss, the request reached the model as conversation, and the model answered
#: "The secret word is Cipher. I read note.txt directly from your drive" -- it
#: had read nothing; the file said "lighthouse". The file's text is the answer.
_READ_THEN = re.compile(
    _POLITE + r"(?:read|open(?:\s+and\s+read)?|look\s+(?:at|in|into|through)|check|go\s+through|scan|view)\s+"
    r"(?:the\s+|my\s+|this\s+)?(?:file\s+|document\s+|contents\s+of\s+)?"
    rf"(?P<path>\"[^\"\r\n]+\"|'[^'\r\n]+'|(?:[a-z]:[\\/])?[\w.\\/-]*\w\.(?:{FILE_EXTENSIONS}))" + _READ_BACK +
    # "Read minutes.txt. What was decided about the van?" is the same request in two sentences (2026-12-09).
    r"\s*(?:[,.;:]\s*|\s+)(?:and\s+then|and|then|&|to)?\s*(?P<ask>(?:tell|show|say|give|explain|describe|summari[sz]e|find|"
    r"list|name|quote|compare|translate|what|which|who|whose|when|where|why|how|is|are|was|were|does|do|did|has|have|can|could|"
    r"check|count|answer)\b.*)$",
    re.IGNORECASE,
)
#: After "read calc.py, find the bug and ...": more than something to be told. A plain read pasted the file and fixed
#: nothing (found 2026-12-09).
_MORE_THAN_ASKED = re.compile(r"(?i)\b(?:runs?|passes|compiles|works|prints?|outputs?|fix(?:es|ed)?|execute|"
                              r"do\s+(?:what|the|it|them|each|every))\b")
#: "Read note.txt and show me the contents": the text itself, not an answer drawn from it.
_THE_TEXT = re.compile(r"(?i)^(?:(?:show|give|tell|say)\s+(?:it\s+)?(?:to\s+)?(?:me\s+)?)?(?:it|"
                       r"(?:all\s+(?:of\s+)?)?(?:the\s+|its\s+)?(?:whole\s+|full\s+|entire\s+|exact\s+)?(?:contents?|text|file|everything))\W*$")
#: Asked about the file itself (its size, its dates, whether it is there) or for lines by their number.
_THE_FILE_ITSELF = re.compile(
    r"(?i)\bhow\s+(?:big|large|old)\b|\b(?:size|bytes|exists?|modified|created|saved|permissions?|encoding)\b|\blast\s+(?:changed|edited)\b|"
    r"\bwhere\s+(?:is|are)\b|\b(?:which|what)\s+files?\b|\bfiles?\s+(?:that|which|with|containing)\b|\b(?:folder|directory|search|grep)\b|"
    r"\blines?\s+\d|\b(?:first|last|top|bottom)\s+(?:\d+|few|two|three|four|five|ten|twenty)\s+(?:lines?|rows?)\b|"
    r"\b(?:find|locate|look\s+for)\s+(?:me\s+)?(?:(?:the|my|an?)\s+)?(?:files?|documents?)\b|^\W*(?:please\s+)?(?:find|locate)\W*$")
#: Words that ask to be told something. "Open report.pdf" asks for the document on the screen.
_TO_BE_TOLD = re.compile(
    r"(?i)\?|\b(?:what|which|who|whose|whom|when|where|why|how|is|are|was|were|does|do|did|has|have|tell|show|give|say|explain|"
    r"describe|summari[sz]e|list|name|quote|compare|count|find|translate|read|review|look|check|sum|total|average|proofread|"
    r"analy[sz]e|outline|go\s+(?:through|over)|walk\s+(?:me|us)\s+through|quiz|interpret|evaluate|assess|rate|critique|"
    r"verify|compute|calculate|work\s+out|according\s+to)\b")


#: Asked about code in a way that reading it answers; a bug or a result may need a run.
_EXPLAINS = re.compile(
    r"(?i)^\W*(?:(?:please|can\s+you|could\s+you|and|so|now|then|ok(?:ay)?)[\s,]+)*(?:how\s+does\s+FILE\s+work|what\s+does\s+FILE\s+do|"
    r"what(?:['’]s|\s+is)\s+FILE(?:\s+for)?|(?:explain|describe|summari[sz]e|outline|go\s+(?:through|over)|walk\s+me\s+through)\s+"
    r"(?:to\s+me\s+)?(?:(?:the|my|this)\s+)?(?:file\s+|script\s+|code\s+(?:in|of)\s+)?FILE)\W*(?:(?:to|for|with)\s+me\W*)?$")


def _more_than_asked(words: str) -> bool:
    """Whether the words ask for something to be run or repaired. "Tell me how it works" asks to be told."""
    return bool(_MORE_THAN_ASKED.search(re.sub(r"(?i)\bhow\s+(?:\w+\s+){1,4}(?:works?|runs?)\b", " ", _LEAVE_ALONE.sub(" ", words))))


def _read_then(text: str) -> tuple[str, str] | None:
    """(the file, what is said after it) for "read X and tell me Y", unless what is said asks for more than telling."""
    match = _READ_THEN.match(_PROJECT.sub("project", " ".join(str(text or "").split())))
    if not match:
        return None
    path = _clean(match["path"])
    if (not re.search(rf"(?i)\.(?:{FILE_EXTENSIONS})$", path) or asks_for_change(match["ask"])
            or _more_than_asked(request_words(match["ask"]))):
        return None
    return path, match["ask"]


def asked_about(text: str) -> tuple[str, str] | None:
    """(the file, what he wants to be told about it) for "read X and tell me Y"; None when it is the text he wants."""
    asked = _read_then(text)
    return asked if asked and not _THE_TEXT.match(asked[1]) else None


def files_to_read(text: str, work: dict[str, Any] | None = None) -> list[str]:
    """The files a question names, when reading them is all it takes to answer it; [] otherwise.

    "What port is set in conf/app.json?" or "compare a.md and b.md" needs no plan: asked for one, the brain read a long
    file six times over, a piece at a time (2026-12-09)."""
    work = work or local_work_request(text)
    if not work or not work.get("read_only") or work.get("coding") and not _EXPLAINS.search(_marked(text)):
        return []
    words = request_words(text)
    paths = list(work.get("paths") or [])
    if (_THE_FILE_ITSELF.search(words) or _more_than_asked(words) or not _TO_BE_TOLD.search(words) or len(paths) > 6
            or any(not re.search(rf"(?i)\.(?:{FILE_EXTENSIONS})$", path) for path in paths)):
        return []
    return paths


_PROJECT = re.compile(r"(?i)\b(?:this|the|my|our)\s+(?:ai\s+)?project\b")
_QUOTED_OR_DRIVE = r'(?P<path>"[^"\r\n]+"|\'[^\'\r\n]+\'|[a-z]:[\\/][^\r\n]+)'
_READ_SPACED = re.compile(
    _POLITE + r"(?:read|show(?:\s+me)?|open\s+and\s+read|print|display|cat)\s+"
    r"(?:the\s+|my\s+)?(?:file\s+)?" + _QUOTED_OR_DRIVE + r"\s*[.!?]*$", re.I)
_LIST_SPACED = re.compile(
    _POLITE + r"(?:list|show(?:\s+me)?)\s+(?:the\s+|my\s+)?"
    r"(?:files|contents|items)\s+(?:in|inside|under|of)\s+"
    r"(?:the\s+|my\s+)?(?:folder\s+|directory\s+)?" + _QUOTED_OR_DRIVE + r"\s*[.!?]*$", re.I)


def _clean(path: str | None) -> str:
    path = (path or ".").strip().strip("\"'`").rstrip(".,;:!?") or "."
    if path.lower() in {"project", "here", "."}:
        return "."
    if path.lower() in HOME_FOLDERS:
        return str(Path.home() / HOME_FOLDERS[path.lower()])
    return path


_NAMED_FOLDER = re.compile(
    r"(?i)\b(?:in|into|inside|under|to|from)\s+(?:(?:the|my|our|a)\s+)?(?:folder|directory)\s+(?:called\s+|named\s+)?"
    r"[\"'“‘]?(?P<after>(?:[a-z]:[\\/])?[\w.\\/-]*\w)"
    r"|\b(?:in|into|inside|under|to|from)\s+(?:(?:the|my|our)\s+)?(?P<before>(?:[a-z]:[\\/])?[\w.\\/-]*\w)\s+(?:folder|directory)\b"
    r"|\b(?:in|into|inside|under|from)\s+(?P<path>(?:[a-z]:[\\/])?[\w.-]+(?:[\\/][\w.-]+)+)"
    rf"|\b(?:on|to|in|into|from)\s+(?:my|the)\s+(?P<home>{'|'.join(HOME_FOLDERS)})\b")


def named_folder(words: str) -> str:
    """The folder those words name: "in the folder a/b", "in the docs folder", "inside docs/sub", "on my desktop"; else ""."""
    for found in _NAMED_FOLDER.finditer(words or ""):
        name = (found["home"] or found["after"] or found["before"] or found["path"]).rstrip(".\\/")
        if found["path"] and re.search(rf"(?i)\.(?:{FILE_EXTENSIONS})$", name):
            continue                                  # "in docs/plan.txt" names a file
        if name.lower() in {"same", "a", "that", "this", "new", "current"}:
            continue                                  # "in the same folder"
        return (Path.home() / HOME_FOLDERS[name.lower()]).as_posix() if name.lower() in HOME_FOLDERS else name
    return ""


def _plausible_folder(path: str) -> bool:
    """A path, not a web address."""
    return bool(re.fullmatch(r"(?:[a-z]:[\\/])?[\w .\\/-]+", path, re.IGNORECASE)) and not re.search(
        r"(?i)\b(?:http|www)\b", path)


#: Work on local files the owner names by path (benchmark, 2026-11-21): "Create wf/w01/items.csv with ...", "Read
#: wf/w02/scores.txt, work out the average and write report.md", "In the folder swe/t01_chunk, fix chunker.py". Such
#: requests went to web research ("read ... work out"), to messaging ("write the text ... into note.txt" read as texting
#: someone), to a download of "items.csv" as if it were a web address, or to conversation, where the model narrated
#: edits it never made and quoted files it never read.
_WORK = re.compile(
    r"(?i)\b(?:create|write|make|save|store|put|read|open|convert|count|rename|move|copy|append|add|fix|run|execute|"
    r"implement|edit|update|change|modify|delete|remove|find|search|compute|calculate|work\s+out|summari[sz]e|"
    r"generate|build|test|debug|refactor|list|replace|sort|merge|split|parse|check|compare|zip|unzip|extract|compress|"
    r"decompress|archive)\b")
#: A question about what named files hold: "How many lines are in rt/data.txt?", "What port is set in conf/app.json?",
#: "Which files in src/v2 contain TODO?" were answered without reading them, and the brain made the answers up
#: (red-team audit, 2026-11-22). Only for paths with a location in them; a hypothetical ("would renaming it break
#: anything?") asks neither to act nor to read.
_ASKS_ABOUT = re.compile(r"(?i)^\W*(?:(?:and|so|ok(?:ay)?|now|then|also|please)[\s,]+)*"
                         r"(?:(?:in|inside|within|from|for|according\s+to)\b[^,?]{0,60}?[,\s]\s*)?"
                         # "Without changing anything in src/report: what does render() print for ...?" was searched on
                         # the web (field exam, 2026-12-09): any short clause may come before the question.
                         r"(?:[^.?!:]{0,90}[:,]\s*)?(?:(?:just|please)\s+)?(?:tell\s+me\s+)?"
                         # "How does src/v2/parser.py treat empty lines?" was answered without opening it (2026-12-10).
                         r"(?:how\s+(?:many|much|long|big|large|old|do|does|did|is|are|to)|why|what|which|who|whose|where|when|is|are|does|do|did|"
                         r"has|have|according\s+to|(?<=tell\sme\s)(?:the|its|all|each|every|only))\b")
_HYPOTHETICAL = re.compile(r"(?i)\b(?:would|should|could|might|what\s+(?:happens|would\s+happen)\s+if|what\s+if|is\s+it\s+"
                           r"safe|can\s+i|shall\s+i)\b")
#: Lines asked for by number: "Show me lines 40 to 50 of rt/a.txt", "Print lines 3-7 of notes.txt", "Give me the first
#: 10 lines of x.log". With no work verb in them these went to conversation, which asked him to paste the lines (red-team
#: audit T33h, live 2026-11-29); "What is on line 12193 of big.txt?" was already read, as a question.
_LINES_ASKED = re.compile(r"(?i)\b(?:show|print|display|give|get|fetch|quote|output|return|tell)\b(?:\s+(?:me|us))?"
                          r"(?:\s+(?:the|only|just))?\s+(?:(?:first|last|top|bottom)\s+)?(?:\d+\s+)?lines?\b")
#: Words that change something: without one, file work only reads (no write, move or delete tool is offered).
_CHANGES = re.compile(r"(?i)\b(?:create|write|make|save|store|put|rename|move|copy|append|add|fix|edit|update|change|"
                      r"modify|delete|remove|replace|sort|merge|split|convert|generate|build|implement|refactor|zip|"
                      r"unzip|extract|compress|decompress|run|execute|test|debug|draw|plot|draft)\b")
#: What stands before a word of _CHANGES that is no instruction: an article ("about the move", "his draft") or whoever
#: does it ("when I move out", "what they add"). "Make it add one" and "let it run" are instructions.
_NOT_TOLD = re.compile(r"(?i)(?:\b(?:the|an?|this|that|these|those|his|her|its|their|my|our|your|any|each|every|no|last|next|first|"
                       r"latest|final|new|old|who|which|i|we|he|she|they)|(?<!make)(?<!let)(?<!have)(?<!get)\s+it|"
                       r"\b(?:what|how|why|when|where|which(?:\s+\w+)?)\s+(?:would|should|could|can|do|does|did|might|will|may)\s+you|"
                       r"\b(?:what|how|when|where|which|whether)\s+to)"
                       r"\s+(?:(?:always|ever|never|also|just|only|still|first|then|later)\s+)?$")
#: Where an instruction stands: at the start, after a break, after "please", "and", "can you", "I want you to".
_ORDER = (r"(?:^|[.,;:!?\u2013\u2014-]\s*|\b(?:and|then|also|please|pls|kindly|now|just|next|first|finally|you|"
          r"(?<!how\s)(?<!what\s)(?<!when\s)(?<!where\s)(?<!which\s)(?<!whether\s)to)\s+)")
#: Words that change a file only as an instruction: "set the port", but "a set of keys" and "is the format right?".
_CHANGES_TOLD = re.compile(
    r"(?i)" + _ORDER + r"(?:set|reset|increase|decrease|increment|decrement|raise|lower|reduce|bump|double|triple|halve|multiply|divide|"
    r"round|enable|disable|turn|toggle|switch|correct|repair|insert|clear|empty|tidy|clean|shorten|lengthen|expand|rewrite|reword|"
    r"rephrase|simplify|improve|polish|format|reformat|swap|drop|fill(?!\s+(?:in|out)\s+(?:the|this|that|an?|my)\s+(?:\w+\s+)?form\b)|reverse(?!\s+engineer)|shuffle|reorder|rearrange|renumber|"
    r"number\s+(?:the|all|each|every)|mark|tick|cross|untick|highlight|sign|undo|revert|trim|strip|truncate|pad|prefix|"
    r"capitali[sz]e|indent|annotate|comment|adapt|migrate|upgrade|downgrade|pin|encrypt|decrypt|transpose|flatten|normali[sz]e|"
    r"anonymi[sz]e|redact|mask|duplicate|restore\s+(?:(?:the|my|this)\s+)?(?:file\s+)?FILE)\b(?!-|\s+(?:of|is|are|was|were|does|do|has|have)\b)")
#: Instructions that only ask to be told something.
_TELL_TOLD = re.compile(
    r"(?i)" + _ORDER + r"(?:translate|sum|total|add\s+up|average|proof-?read|review|analy[sz]e|explain|describe|go\s+(?:through|over)|"
    r"walk\s+(?:me|us)\s+through|quiz\s+me|outline|interpret|evaluate|assess|rate|critique|verify|validate|inspect|study|skim|"
    r"look\s+(?:at|over|through|into)|rank|group|filter|take\s+(?:a\s+)?(?:good\s+)?look\s+at)\b(?!\s+(?:of|is|are|was|were)\b)")
#: What is said of a bare name is said of a file here when the instruction is about it ("explain notes.md", "sum the amounts
#: in sales.csv"), not of a kind of file ("explain what a config.yaml is").
_OF_THE_FILE = re.compile(r"(?i)(?:(?:the|my|this|our)\s+)?(?:file\s+|document\s+)?FILE\b")
_IN_THE_FILE = re.compile(r"(?i)\b(?:in|of|from|on|through|over)\s+(?:(?:the|my|this|our)\s+)?(?:file\s+|document\s+)?FILE\b")
#: Pictures, sound and film have tools of their own.
MEDIA_KINDS = r"png|jpe?g|gif|webp|bmp|tiff?|heic|svg|mp3|wav|m4a|flac|ogg|mp4|mkv|avi|mov|webm"
_MEDIA = re.compile(rf"(?i)\.(?:{MEDIA_KINDS})\b")


def _marked(text: str) -> str:
    """The message with each path in it written FILE, for rules that look at what stands beside a word: with the path left
    out, "if there is a docs/q9.txt, delete it" read "a delete"."""
    def mark(token: re.Match) -> str:
        end = token.group(0)[-1]
        return f" FILE{end} " if end in ".,;:!?" else " FILE "

    return " ".join(_PATH_TOKEN.sub(mark, " ".join(str(text or "").split())).split())


#: A clause that asks: "what did the update change?", "how do I delete a line?".
_ASKING_CLAUSE = re.compile(
    r"(?i)\s*(?:(?:what|which|who|whose|why(?!\s+(?:don|not))|how(?!\s+about)|does|did|is|are|was|were|has|have)\b|"
    r"(?:when|where)\s+(?:is|are|was|were|do|does|did|has|have|should|would|could|can|will)\b)")


def _instructs(words: str, verbs: re.Pattern) -> bool:
    """Whether one of these verbs stands in the words as an instruction."""
    if _CHANGES_TOLD.search(words):
        return True
    for found in verbs.finditer(words):
        before = words[:found.start()]
        if not _NOT_TOLD.search(" " + before) and not _ASKING_CLAUSE.match(re.split(r"(?i)[.,;:!?]|\b(?:and|then)\b", before)[-1]):
            return True
    return False


#: "I have to replace the filter this week", "my landlord wants to change the lock", "we are going to replace two windows": what somebody will do themselves, up to the end of the clause.
_OWN_DOING = re.compile(
    r"(?i)\b(?:i|we|he|she|they|(?:my|our|his|her|their|the)\s+[\w-]+(?:\s+[\w-]+)?)(?:\s+|['\u2019](?:m|re|s|d|ve|ll)\s+)(?:(?:\w+ly|also|still|just|now|first|soon|next)\s+)?"
    r"(?:(?:needs?|needed|ha(?:ve|s|d)|want(?:s|ed)?|wish(?:es)?|plan(?:s|ned)?|hopes?|intends?|decided|ought|likes?|"
    r"(?:(?:am|are|is|was|were)\s+)?(?:going|planning|trying|about|supposed)|(?:would\s+)?(?:like|love))\s+to|must|should|will|shall|may|might|can|could|gonna|wanna)"
    r"\s+(?:(?:\w+ly|also|still|just|now|first|soon)\s+)?[a-z]\w*\b[^.,;:!?]*")
#: A question about something: not "Can you do that?", which gives the order, and not "ok?".
_ASKS_SOMETHING = re.compile(r"(?i)\b(?:what|which|who|whose|when|where|why|how|is|are|am|was|were|does|do|did|has|have|can|may|must|should|will|would)\b(?!\s+you\b)[^.!?]*\?")


def _without_own_doing(words: str) -> str:
    """The words without what somebody tells about their own plans, when there is a question to answer.

    "I have to replace the filter this week. What does docs/manual.txt say about the part number?" was read as an order to replace something in that file, and the right answer came back under "I couldn't
    finish that: manual.txt was not changed": eleven of eleven such sentences (29 December 2026). A clause about the file itself ("I need to change the port in conf/app.json"), one that names whoever is
    asked ("I want you to fix it") and a request without a question stay what they were."""
    asked = _ASKS_SOMETHING.search(words)
    if not asked:
        return words
    return _OWN_DOING.sub(lambda told: told[0] if re.search(r"(?i)\bFILE\b|\byou\b|\bplease\b", told[0]) or asked.start() <= told.start() < asked.end() else " ", words)


def _orders(text: str) -> str:
    """The words in which an order can stand: paths marked, without what is to be left alone and what somebody does themselves."""
    return _LEAVE_ALONE.sub(" ", _without_own_doing(_marked(text)))


def asks_for_change(text: str) -> bool:
    """Whether a request asks for something to be changed, written or run."""
    return _instructs(_orders(text), _CHANGES)


#: Words that ask for a file to be different afterwards. A run, a copy, a new file or a sorted list leaves it as it was.
_ALTERS = re.compile(r"(?i)\b(?:fix|edit|update(?!\s+(?:me|us)\b)|change|modify|delete|remove|replace|rename|append|implement|refactor|"
                     r"add(?!\s+(?:up|(?:them|it|these|those)\s+up)\b))\b")


def asks_to_alter(text: str) -> bool:
    """Whether a request asks for a file it names to be different afterwards.

    "Remove the duplicates from a.csv and tell me how many rows are left" may mean the count alone: only he can say, so
    it does not count as asked."""
    left = _orders(text)
    if not _instructs(left, _ALTERS):
        return False
    return not (re.search(r"(?i)\.(?:csv|tsv|jsonl?|xlsx?)\b", text) and not re.search(r"(?i)\b(?:save|in\s+place|the\s+file|in\s+FILE)\b", left)
                and re.search(r"(?i)\b(?:tell|show|give)\s+(?:me|us)\b|\bhow\s+(?:many|much)\b|\bcount\b|\?", left))


def _told(text: str) -> bool:
    """An instruction about a file whose verb is none of _WORK's: "set the port in conf/app.json to 81", "explain notes.md".

    Such requests named a file and still went to conversation, or to web research for the word "price" (2026-12-10)."""
    words = _orders(text)
    if _CHANGES_TOLD.search(words):
        return True
    said = _TELL_TOLD.search(words)
    if not said or _MEDIA.search(text):
        return False
    if re.match(r"(?i)(?:(?!\bFILE\b)[^:])*:(?!\s*FILE\b)", words[said.end():]):
        return False                    # "Translate this: The file docs/a.md is ready." gives the text itself
    if _RELATIVE.search(text) or re.search(r"(?i)\b[a-z]:[\\/]", text):
        return True
    about = re.sub(r"(?i)^[\s,:]*(?:(?:to|for)\s+)?(?:me\b|us\b)?[\s,:]*", "", words[said.end():])
    return bool(_OF_THE_FILE.match(about) or _IN_THE_FILE.search(about)
                and not re.search(r"(?i)explain|describe|interpret", said[0]))


#: "Don't change anything", "without editing the files", "no need to fix it": said so that nothing is changed.
_LEAVE_ALONE = re.compile(
    r"(?i)\b(?:(?:do\s*n['’o]?t|do\s+not|never|no\s+need\s+to)\s+(?:actually\s+)?"
    r"(?:change|edit|modify|write|fix|update|delete|remove|touch|alter|move|rename|create|run|save|make\s+(?:any\s+)?changes?)\b[^.,:;?!]*"
    # "Without changing anything in a.csv write the total to b.txt": what is not to be done ends where the next order begins.
    r"|without\s+(?:actually\s+)?(?:chang|edit|modify|writ|fix|updat|delet|remov|touch|alter|mov|renam|creat|runn|sav|making\s+(?:any\s+)?chang)(?:ing|es?)\b"
    r"(?:(?!\b(?:create|write|make|save|store|put|rename|move|copy|append|add|fix|edit|run|execute|sort|convert|merge|split|export)\b)[^.,:;?!])*"
    # "The trains are in trains.txt, and I need 7 minutes to change": whoever changes there changes trains. "I couldn't finish that: trains.txt was not changed", said the reply (exam, 29 December 2026).
    r"|\b(?:minutes?|mins?|hours?|time|long|enough|least)\s+(?:(?:i|we)\s+(?:need|have|get|take)\s+)?(?:to|for)\s+change(?=\s*(?:[.,;:!?)]|$)|\s+(?:at|in|there|between|from|over|trains?|bus(?:es)?|planes?|flights?)\b)"
    r"|\bchange\s+(?:trains?|buses|planes)\b|\b(?:where|when|how\s+often|how\s+many\s+times)\s+(?:do|does|must|should|can|will|would)\s+(?:i|we)\s+(?:have\s+to\s+|need\s+to\s+)?change\b)")
#: A folder may begin with a dot: "What does .notes/papers/manual.txt say about how often that is due this week?" was looked up on the web (on the screen, 30 December 2026).
_RELATIVE = re.compile(r"(?i)(?<![\w@:/\\.-])(?:\.{1,2}[\\/])?(?:\.?[\w-]+[\\/])+[\w.-]*\w")
_CODE_FILE = re.compile(r"(?i)\.(?:py|pyi|ipynb|js|jsx|ts|tsx|java|kt|cpp|hpp|cs|go|rs|rb|php|sh|ps1|bat|sql)\b")
_CODE_TERMS = re.compile(
    r"(?i)\b(?:function|method|class|bug|tests?|script|code|implement|refactor|debug|compile|stack ?trace|traceback|"
    # A call is code: "what does summary(days, needs) return?". "The file(s)" is only a plural.
    r"python)\b|\b[a-z_]\w*\((?!e?s\))(?:\w+(?:\s*,\s*\w+)*)?\)")
#: A token with a path separator in it, or a name with a file extension: what a path is made of.
_PATH_TOKEN = re.compile(r"(?i)[\"']?(?<![^\s\"'])[^\s\"']*[\\/][^\s\"']*[\"']?|[\"']?\b[\w-]+\.[a-z]\w{0,4}\b[\"']?")


def request_words(text: str, *, clauses: bool = False) -> str:
    """The message with its paths and file names blanked out: a word inside a path is not part of what is asked.

    'Inspect local image "D:\\AI\\.test-runs\\...\\photo.png"' read "test" and "runs" out of the folder name: it was
    taken for code work whose tests had to run, then reported unfinished because no test ran (2026-11-22).
    ``clauses`` keeps the comma or colon written right after a path: it ends the clause in "in src/report: what does it
    print?".
    """
    def blank(token: re.Match) -> str:
        end = token.group(0)[-1]
        return f"{end} " if clauses and end in ".,;:!?" else " "

    return " ".join(_PATH_TOKEN.sub(blank, " ".join(str(text or "").split())).split())


#: What ends a typed path, so that a path with spaces in it can be taken whole: the file kinds above, pictures, sound
#: and film, programs and archives.
_PATH_END = rf"(?:{FILE_EXTENSIONS}|{MEDIA_KINDS}|ico|exe|dll|msi|lnk|zip|7z|rar|iso|bin|dat|db|sqlite|bak)(?![\w-])"
#: A path from a drive or a network share to the first file name in it, spaces and all, inside one sentence:
#: "D:\Pictures\Old Camera Photos\IMG 7.png".
_SPACED_PATH = re.compile(rf'(?i)(?<![\w\\/])(?:[a-z]:[\\/]|\\\\(?=\w))(?:(?!\.\s)[^:*?"<>|\r\n;!]){{0,400}}?\.{_PATH_END}')
_QUOTED = re.compile(r'"([^"\r\n]{1,400})"|“([^”\r\n]{1,400})”|(?<!\w)\'([^\'\r\n]{1,400})\'(?!\w)')
#: How a path begins: a drive, a URL's scheme, ./ ../ ~/, or a host ("example.com/live").
_PATH_START = re.compile(r"(?i)^(?:[a-z]:[\\/]|[a-z][\w+.-]*://|\.{1,2}[\\/]|~[\\/]|[\w-]+(?:\.[\w-]+)+/)")
_FILE_NAME_END = re.compile(rf"(?i)\.{_PATH_END}$")


def _is_path(text: str) -> bool:
    """Whether a word, or a quoted text, is a path or a file name: a backslash, a path's start, two slashes or a file
    name at its end make one. "router/modem", "and/or", "24/7" and the command "/camera" are words."""
    return bool("\\" in text or _PATH_START.match(text) or text.count("/") >= 2 or _FILE_NAME_END.search(text))


def outside_paths(text: str) -> str:
    """The message with each path in it written FILE, spaces and all: the words a rule may decide on.

    "Describe the image D:\\Pictures\\Camera Roll\\IMG_0001.png. What is in it?" turned on the live camera: the camera
    rule found "camera" in the folder's name (2026-12-17). request_words() leaves a path out token by token, which still
    leaves "Camera" in "D:\\Old Camera Photos\\x.png", takes "router/modem" for a path, and, leaving a path out
    altogether, turns "watch this D:\\clip.mp4" into "watch this", which asks for the camera. Here a quoted path, a path
    from a drive to its file name, and a word that is a path each become one FILE. Everything from a drive to the first
    file name in the same sentence counts as the path, so a little more than the path can go ("D:\\photos and then
    cat.png"): right for a yes or no on a word, not for reading what the request says.
    """
    def one_word(path: re.Match) -> str:     # against what follows, as the path was: "FILE." still ends a sentence
        return " FILE" if re.match(r"\W|$", path.string[path.end():]) else " FILE "

    def quoted(match: re.Match) -> str:
        return one_word(match) if _is_path(next(part for part in match.groups() if part is not None)) else match.group(0)

    def word(token: str) -> str:
        core = token.rstrip(".,;:!?")
        return "FILE" + token[len(core):] if _is_path(core.strip("\"'()[]<>“”‘’")) else token

    value = _SPACED_PATH.sub(one_word, _QUOTED.sub(quoted, " ".join(str(text or "").split())))
    return " ".join(word(token) for token in value.split())


#: Bare names that are files when they stand alone ("save it to notes.txt"); "Node.js" or "ASP.NET" are not.
_DATA_FILE = re.compile(r"(?i)(?<![\w@/\\.-])[\w-]+\.(?:txt|md|csv|tsv|json|jsonl|ya?ml|toml|ini|cfg|log|xml|html?|"
                        r"pdf|docx?|xlsx?|pptx?|py|ipynb)\b")
_WEB_HOST = re.compile(r"(?i)^[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|io|ai|dev|gov|edu|co|uk|de|fr|in|pk|app|info|biz|me|"
                       r"us|ca|au|ru|cn|jp|nl|es|it|br|tv|xyz|site|online|tech)$")


#: "Make sure X does not exist", "X must not exist": a state the file has to be in, not a step.
_STATE_GONE = re.compile(
    r"(?i)\b(?:make\s+sure|ensure|be\s+sure|see\s+(?:to\s+it\s+)?that|check\s+that|guarantee)\b.*?"
    r"\b(?:does\s*n[o’']?t|does\s+not|is\s*n['’]?t|is\s+not|never|no\s+longer)\s+(?:exists?|there|present|created|on\s+disk)\b"
    r"|\b(?:must|should|may|can)\s*(?:n['’]?t|not|never)\s+(?:exist|be\s+(?:there|present|created|on\s+disk))\b")
_WRITES_FILE = re.compile(r"(?i)\b(?:write|writes|save|put|store|create|append|add|record|fill)\b")
#: A later step, so the file may exist first and be gone at the end: "run it, then make sure tmp.py does not exist".
_LATER = re.compile(r"(?i)\b(?:then|afterwards?|after\s+(?:that|this|it|you|running)|at\s+the\s+end|when\s+(?:you(?:['’]re|"
                    r"\s+are)\s+)?(?:done|finished)|once\s+(?:done|finished|that['’]s\s+done)|finally|later|clean\s*up)\b")
_STEP = re.compile(r"(?i)\b(?:run|execute|use|print|read|upload|send|copy|move|test|open|compile|import|load|zip)\b")


def _named_files(clause: str) -> list[tuple[str, str]]:
    """(comparison key, as written) for each file path in a clause."""
    found = []
    for match in LOCAL_FILE.finditer(clause):
        shown = match.group(0).strip("\"'“”‘’").rstrip(".,;:!?")
        key = shown.replace("\\", "/").lower().removeprefix("./")
        found.append((key, shown))
    return found


def conflicting_file_instructions(text: str) -> str | None:
    """The question to ask when one request writes a file and also wants it not to exist, or None.

    "Write the word yes to answer.txt, and also make sure answer.txt does not exist" was carried out: the file was
    written, and the reply then said it failed the second condition (red-team audit 2026-11-22, A33). Doing both is
    impossible, so HAYAT asks which is meant. A clean-up step is not a contradiction: "write tmp.py, run it, and then
    make sure tmp.py does not exist", or "make sure out.txt doesn't exist, then write the report to out.txt".
    """
    value = " ".join(str(text or "").split())
    clauses = [part for part in re.split(r"(?i)[,;]\s*|\.\s+|\s+(?:and|but|while)\s+", value) if part.strip()]
    written: dict[str, tuple[int, str]] = {}
    for index, clause in enumerate(clauses):
        names = _named_files(clause)
        if not names:
            continue
        if _STATE_GONE.search(clause):
            for key, shown in names:
                if key not in written or _LATER.search(clause):
                    continue
                start, _ = written[key]
                if any(_STEP.search(between) for between in clauses[start + 1:index]):
                    continue
                return (f"Those two ask for opposite things: writing to {shown} creates it, and you also asked that "
                        f"{shown} not exist. Which do you want: {shown} written, or no {shown} at all?")
        elif _WRITES_FILE.search(clause):
            for key, shown in names:
                written.setdefault(key, (index, shown))
    return None


#: "Delete the old file": a destructive request whose target names no file. The folder was listed instead of asking
#: which (red-team audit 2026-11-22, W13), and with old_a.txt and old_b.txt there a guess could take the wrong one.
#: "that file" / "this file" are not here: they mean the file the conversation last worked on (the router's _that_file).
_UNNAMED_TARGET = re.compile(
    r"(?i)^\W*(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+)?"
    r"(?P<verb>delete|remove|erase|trash|get\s+rid\s+of|wipe|overwrite|empty)\s+(?:the|my)\s+"
    r"(?:(?:old|older|oldest|new|newer|newest|other|last|latest|first|previous|big|bigger|biggest|small|smaller|"
    r"duplicate|extra|temp|temporary|backup|unused|broken|wrong|useless)\s+){0,2}"
    r"(?P<thing>files?|folders?|documents?|photos?|pictures?|images?|cop(?:y|ies)|backups?|downloads?|screenshots?|"
    r"videos?|recordings?)\s*(?:please)?\s*[.!?]*$")


def unnamed_target(text: str, last_file: str = "") -> str | None:
    """The question to ask when a deletion names no file ("delete the old file"), or None when it names one."""
    found = _UNNAMED_TARGET.match(" ".join(str(text or "").split()))
    if not found:
        return None
    verb, thing = " ".join(found["verb"].lower().split()), found["thing"].lower()
    plural = thing.endswith("s") or thing == "copies"
    question = (f"Which {thing} should I {verb}? " + ("Name them, or the folder they are in" if plural else
                                                       "Tell me its name or path")
                + f" (for example: \"{verb} old_report.txt\"); I won't guess which you mean.")
    name = Path(str(last_file or "")).name
    if name and not plural:
        question += f" The last file we worked on is {name}: say \"{verb} {name}\" if it's that one."
    return question


#: "Add 41 to the number in counter.txt and save it": exact arithmetic on the one number a file holds. Planned by the
#: brain, it read the file, then planned the same read again (or a calculation with a placeholder in it), and the task
#: was called done with nothing saved (red-team audit W11, live 2026-11-29). Only "the number/value/count ... in FILE"
#: for a plain text file: "add 41 to notes.txt" could as well mean adding text, and "the total in budget.xlsx" is a
#: cell, so both are left to the ordinary way.
_HELD = r"(?:the\s+(?:number|value|count|amount|total)\s+(?:in|of|stored\s+in|inside)\s+)(?P<path>(?:[a-z]:[\\/])?[\w.\\/-]*\w\.(?:txt|text|dat))\b"
_OPERAND = r"(?P<n>-?\d{1,15}(?:\.\d{1,9})?)"
_FILE_ARITHMETIC = (
    (re.compile(rf"(?i)\b(?:add|plus)\s+{_OPERAND}\s+to\s+{_HELD}"), "+"),
    (re.compile(rf"(?i)\bsubtract\s+{_OPERAND}\s+from\s+{_HELD}"), "-"),
    (re.compile(rf"(?i)\b(?:increase|increment|raise)\s+{_HELD}\s+by\s+{_OPERAND}"), "+"),
    (re.compile(rf"(?i)\b(?:decrease|decrement|reduce|lower)\s+{_HELD}\s+by\s+{_OPERAND}"), "-"),
    (re.compile(rf"(?i)\bmultiply\s+{_HELD}\s+by\s+{_OPERAND}"), "*"),
    (re.compile(rf"(?i)\bdivide\s+{_HELD}\s+by\s+{_OPERAND}"), "/"),
)
_FILE_SCALING = re.compile(rf"(?i)\b(?P<word>double|triple|halve)\s+{_HELD}")
_JUST_ASKS = re.compile(r"(?i)^\W*(?:what|how\s+much|tell\s+me|would|if\s+i)\b|\bwithout\s+(?:saving|changing)\b|"
                        r"\bdon['’]?t\s+(?:save|change)\b")


def file_arithmetic(text: str) -> dict[str, str] | None:
    """{"path", "op", "operand"} for exact arithmetic on the number a named file holds, saved back; None otherwise."""
    value = " ".join(str(text or "").split())
    if not value or _JUST_ASKS.search(value):
        return None
    for pattern, op in _FILE_ARITHMETIC:
        if found := pattern.search(value):
            return {"path": found["path"].rstrip(".,;:!?"), "op": op, "operand": found["n"]}
    if found := _FILE_SCALING.search(value):
        op, operand = {"double": ("*", "2"), "triple": ("*", "3"), "halve": ("/", "2")}[found["word"].lower()]
        return {"path": found["path"].rstrip(".,;:!?"), "op": op, "operand": operand}
    return None


def file_arithmetic_program(spec: dict[str, str]) -> str:
    """The Python that does it exactly: read the one number, apply the operation as a fraction, write it back.

    The result is exact whenever it has a decimal that ends (0.1 + 0.2 is 0.3, a 30-digit number plus 1 keeps every
    digit); one that does not end (10 ÷ 3) is rounded to 15 significant digits and says so. The file keeps its own
    layout: the spaces and line ending around the number and a byte-order mark. A file that holds no single number,
    or is not UTF-8 text, is left as it was, with the reason.
    """
    op = spec["op"]
    if op not in {"+", "-", "*", "/"}:
        raise ValueError("Only +, -, * and / are done on a file's number.")
    operand = str(spec["operand"])
    if not re.fullmatch(r"-?\d{1,15}(?:\.\d{1,9})?", operand):
        raise ValueError("The operand must be a plain number.")
    symbol = {"+": "+", "-": "−", "*": "×", "/": "÷"}[op]
    return (
        "from decimal import Decimal, localcontext\n"
        "from fractions import Fraction\n"
        "from pathlib import Path\n\n"
        f"path = Path({spec['path']!r})\n"
        "raw = path.read_bytes()\n"
        "try:\n"
        "    original = raw.decode('utf-8-sig')\n"
        "    before = original.strip()\n"
        "    value = Fraction(before)\n"
        "except (UnicodeDecodeError, ValueError, ZeroDivisionError):\n"
        "    shown = raw[:60].decode('utf-8', 'replace').strip()\n"
        "    raise SystemExit(f'{path.name} does not hold a single number ({shown!r}); it was left as it was.')\n"
        f"operand = Fraction({operand!r})\n"
        + ("if operand == 0:\n    raise SystemExit('Dividing by zero has no answer; the file was left as it was.')\n"
           if op == "/" else "")
        + f"result = value {op} operand\n"
        "rest = result.denominator\n"
        "for factor in (2, 5):\n"
        "    while rest % factor == 0:\n"
        "        rest //= factor\n"
        "with localcontext() as context:\n"
        "    # A decimal that ends is worked out to its last digit; one that does not is rounded.\n"
        "    context.prec = 15 if rest != 1 else len(str(result.numerator)) + 4 * len(str(result.denominator)) + 2\n"
        "    text = format(Decimal(result.numerator) / Decimal(result.denominator), 'f')\n"
        "if '.' in text:\n"
        "    text = text.rstrip('0').rstrip('.')\n"
        "lead, trail = original[:len(original) - len(original.lstrip())], original[len(original.rstrip()):]\n"
        "mark = '\\ufeff' if raw.startswith(b'\\xef\\xbb\\xbf') else ''\n"
        "path.write_bytes((mark + lead + text + trail).encode('utf-8'))\n"
        "note = ' (saved)' if rest == 1 else ' (rounded to 15 significant digits; saved)'\n"
        f"print(f'{{path.name}}: {{before}} {symbol} {operand} = {{text}}' + note)\n"
    )


def _is_here(path: str) -> bool:
    """Whether a path without a telling name ("app/voice", "and/or") is a folder of HAYAT's own project."""
    try:
        return (Path(__file__).resolve().parents[2] / path).is_dir()
    except (OSError, ValueError):
        return False


def local_work_request(text: str) -> dict[str, Any] | None:
    """A multi-step request about local files or folders named by path, or None: {"local_work", "paths", "coding"}.

    A path is a drive path, a relative path with a separator (a folder counts when the message says "folder" or the
    path has a digit or underscore, so "and/or" and "TCP/IP" are not paths), or a bare data or Python file name.
    One-step reads, listings and searches keep local_file_request's exact plans.
    """
    value = " ".join(str(text or "").split())
    # What is asked is read from the words outside the paths: "D:\work\.test-runs\photo.png" asks for no test.
    words = request_words(value)
    asks = (bool(_ASKS_ABOUT.search(request_words(value, clauses=True)) or _LINES_ASKED.search(words))
            and not _HYPOTHETICAL.search(words))
    if not value or re.search(r"(?i)https?://|www\.", value) or not ((told := _told(value)) or _WORK.search(words) or asks):
        return None
    # Sending or publishing is not local work even with a file in it ("email report.pdf to Ana", "... and send it"):
    # those keep their own routes and confirmations. As a command only: "each with a name and an email" is not one.
    if re.search(r"(?i)(?:^|[.;:,!?]\s*|\b(?:and|then|please|also)\s+)(?:send|e-?mail|whats\s?app|dm|post|publish|tweet|"
                 r"forward|reply|upload|share)\b", words):
        return None
    # Asking for the web is research whatever file it names: 'Find image copies on the web for "D:/photos/a.png"'.
    if re.search(r"(?i)\b(?:on|from|across|over|via)\s+the\s+(?:web|internet|net)\b|\bonline\b|"
                 r"\b(?:web|internet|google)\s+search\b|\bsearch\s+(?:the\s+)?(?:web|internet)\b", words):
        return None
    paths = [match.group(0) for match in re.finditer(r"(?i)\b[a-z]:[\\/][^\s\"'<>|]+", value)]
    folder_word = bool(re.search(r"(?i)\b(?:folder|directory|dir)\b", value))
    for match in _RELATIVE.finditer(value):
        candidate = match.group(0)
        segments = [part for part in re.split(r"[\\/]", candidate) if part]
        if not segments or all(part.isdigit() for part in segments) or _WEB_HOST.match(segments[0]):
            continue
        has_extension = bool(re.search(rf"(?i)\.(?:{FILE_EXTENSIONS})$", candidate))
        if has_extension or folder_word or any(re.search(r"\d|_", part) for part in segments) or _is_here(candidate):
            paths.append(candidate)
    located = list(paths)
    paths += [match.group(0) for match in _DATA_FILE.finditer(value)]
    paths = list(dict.fromkeys(path.rstrip(".,;:!?") for path in paths))
    if not paths:
        return None
    if not told and not _WORK.search(words) and not located:
        return None             # "What is config.yaml for?" asks about a kind of file, not one on this computer
    # "Compare a.md and b.md" is read and answered here; "compare a.png and b.png" belongs to the picture tools.
    if (not told and not asks and all(_MEDIA.search(path) for path in paths)
            and not _WORK.search(re.sub(r"(?i)\bcompare\b", " ", words))):
        return None
    # An analyser of its own owns some questions about data files: "What is the effect of discount on sales in
    # D:/data/sales.csv" is causal analysis (app/research_lab.py), not reading the file.
    from app.research_lab import lab_request

    if lab_request(value):
        return None
    coding = bool(_CODE_TERMS.search(words) or _CODE_FILE.search(value))
    work: dict[str, Any] = {"local_work": True, "paths": paths[:8], "coding": coding}
    # Code work keeps the wider reading: "check whether it would pass its test" is offered a way to run the test. Where it is said
    # that nothing may change, "if I put 2 x ink in the cart" is no instruction to put anything anywhere.
    if not (_CHANGES.search(words) if coding and not _LEAVE_ALONE.search(words) else asks_for_change(value)):
        work["read_only"] = True
    return work


#: His own things: a search for them belongs on this computer, never on the web.
_HIS_PLACES = (r"(?:documents?|downloads?|desktop|pictures|photos|videos|files?|folders?|notes?|inbox|mailbox|e-?mails?|messages|"
               r"computer|laptop|pc|machine|(?:hard\s+)?(?:drive|disk)|onedrive|memory|memories)")
_HIS_PAPERS = (r"(?:cv|r[eé]sum[eé]|passport|(?:driving\s+|driver'?s\s+)?licen[cs]e|scans?|invoices?|receipts?|contracts?|lease|"
               r"tax\s+returns?|payslips?|statements?|certificates?|diploma|notes?|files?|folders?|documents?|pdfs?|"
               r"spreadsheets?|photos?|pictures?|screenshots?|recordings?|letters?|essay|thesis|presentation|slides|backups?)")
_LOOKS_FOR_HIS = re.compile(
    rf"(?i)\b(?:look|search)(?:ing)?\s+(?:again\s+)?for\s+(?:my\s+(?:[\w'’-]+\s+){{0,3}}?{_HIS_PAPERS}\b(?!\s+(?:templates?|examples?|tips|ideas|advice|"
    rf"services?|writers?|prices?|options|online)\b)|(?:a|an|the|any)\s+(?:[\w'’-]+\s+){{0,2}}?(?:files?|folders?|documents?|pdfs?|"
    rf"spreadsheets?|photos?|pictures?|screenshots?)\s+(?:called|named|titled)\b|\S.*?\b(?:in|on|from|through|inside)\s+"
    rf"(?:all\s+)?my\s+(?:own\s+)?{_HIS_PLACES}\b)"
    rf"|\blook(?:ing)?\s+(?:again\s+)?(?:in|inside|through|over|around)\s+(?:all\s+)?my\s+(?:own\s+)?{_HIS_PLACES}\b")


def looks_for_his_own(text: str) -> bool:
    """Whether he asks to look for something of his own: "look for my passport scan", "look in my downloads for the ticket".

    "Look for ..." means the web when it names a subject, so his own papers were searched for on the web too (found
    2026-12-09): the wrong place, and the name of a private document in a search.
    """
    value = " ".join(str(text or "").split())
    return bool(_LOOKS_FOR_HIS.search(value)) and not re.search(r"(?i)\b(?:online|web|internet|google)\b", value)


def local_file_request(text: str) -> dict[str, Any] | None:
    """Entities for a list/read/find request about a local path, or None."""
    value = " ".join(str(text or "").split())
    if not value or re.search(r"(?i)https?://|www\.", value):
        return None
    value = _PROJECT.sub("project", value)
    if match := _READ_SPACED.match(value):
        path = _clean(match.group("path"))
        if re.search(rf"(?i)\.(?:{FILE_EXTENSIONS})$", path):
            return {"file_operation": "read", "path": path}
    if match := _LIST_SPACED.match(value):
        path = _clean(match.group("path"))
        if _plausible_folder(path):
            return {"file_operation": "list", "path": path}
    if match := _FIND.match(value):
        kind = match.group("kind").lower()
        path = _clean(match.group("path"))
        if kind in KINDS and _plausible_folder(path):
            return {"file_operation": "find", "path": path, "pattern": KINDS[kind]}
    for pattern in (_LIST, _WHATS_IN):
        if match := pattern.match(value):
            written = match.group("path")
            path = _clean(written)
            if LOCAL_FILE.fullmatch(path):
                return {"file_operation": "read", "path": path}
            # A picture, a song or a film is not a folder to list: "What is in D:\...\IMG_0001.png?" asks what the
            # picture shows, which the vision model answers (2026-12-17).
            if re.search(rf"(?i)\.(?:{MEDIA_KINDS})$", path):
                return None
            # "files in tests" says it is a folder. "what's in lunch" does
            # not, so that form needs a separator, a known folder, or the word.
            named_as_folder = (pattern is _LIST or path != written or "/" in path or "\\" in path
                               or re.search(r"(?i)\b(?:folder|directory)\b", value))
            if _plausible_folder(path) and named_as_folder:
                return {"file_operation": "list", "path": path}
    if match := _READ.match(value):
        path = _clean(match.group("path"))
        if LOCAL_FILE.fullmatch(path):
            return {"file_operation": "read", "path": path}
    if asked := _read_then(value):
        return {"file_operation": "read", "path": asked[0]}
    return None
