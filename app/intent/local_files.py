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
    r"\s*(?:,\s*|\s+)(?:and|then|&|to)?\s*(?:tell|show|say|give|explain|summari[sz]e|find|list|what|which|who|how|"
    r"is|are|does|do|check|count|answer)\b.*$",
    re.IGNORECASE,
)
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
    r"generate|build|test|debug|refactor|list|replace|sort|merge|split|parse|check|zip|unzip|extract|compress|"
    r"decompress|archive)\b")
#: A question about what named files hold: "How many lines are in rt/data.txt?", "What port is set in conf/app.json?",
#: "Which files in src/v2 contain TODO?" were answered without reading them, and the brain made the answers up
#: (red-team audit, 2026-11-22). Only for paths with a location in them; a hypothetical ("would renaming it break
#: anything?") asks neither to act nor to read.
_ASKS_ABOUT = re.compile(r"(?i)^\W*(?:(?:and|so|ok(?:ay)?|now|then|also|please)[\s,]+)*"
                         r"(?:(?:in|inside|within|from|for|according\s+to)\b[^,?]{0,60}?[,\s]\s*)?(?:tell\s+me\s+)?"
                         r"(?:how\s+(?:many|much|long|big|large|old)|what|which|who|whose|where|when|is|are|does|do|did|"
                         r"has|have|according\s+to)\b")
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
_RELATIVE = re.compile(r"(?i)(?<![\w@:/\\.-])(?:\.{1,2}[\\/])?(?:[\w-]+[\\/])+[\w.-]*\w")
_CODE_FILE = re.compile(r"(?i)\.(?:py|pyi|ipynb|js|jsx|ts|tsx|java|kt|cpp|hpp|cs|go|rs|rb|php|sh|ps1|bat|sql)\b")
_CODE_TERMS = re.compile(
    r"(?i)\b(?:function|method|class|bug|tests?|script|code|implement|refactor|debug|compile|stack ?trace|traceback|"
    r"python)\b")
#: A token with a path separator in it, or a name with a file extension: what a path is made of.
_PATH_TOKEN = re.compile(r"(?i)[\"']?[^\s\"']*[\\/][^\s\"']*[\"']?|[\"']?\b[\w-]+\.[a-z]\w{0,4}\b[\"']?")


def request_words(text: str) -> str:
    """The message with its paths and file names blanked out: a word inside a path is not part of what is asked.

    'Inspect local image "D:\\AI\\.test-runs\\...\\photo.png"' read "test" and "runs" out of the folder name: it was
    taken for code work whose tests had to run, then reported unfinished because no test ran (2026-11-22).
    """
    return " ".join(_PATH_TOKEN.sub(" ", " ".join(str(text or "").split())).split())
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


def local_work_request(text: str) -> dict[str, Any] | None:
    """A multi-step request about local files or folders named by path, or None: {"local_work", "paths", "coding"}.

    A path is a drive path, a relative path with a separator (a folder counts when the message says "folder" or the
    path has a digit or underscore, so "and/or" and "TCP/IP" are not paths), or a bare data or Python file name.
    One-step reads, listings and searches keep local_file_request's exact plans.
    """
    value = " ".join(str(text or "").split())
    # What is asked is read from the words outside the paths: "D:\work\.test-runs\photo.png" asks for no test.
    words = request_words(value)
    asks = bool(_ASKS_ABOUT.search(words) or _LINES_ASKED.search(words)) and not _HYPOTHETICAL.search(words)
    if not value or re.search(r"(?i)https?://|www\.", value) or not (_WORK.search(words) or asks):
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
        if has_extension or folder_word or any(re.search(r"\d|_", part) for part in segments):
            paths.append(candidate)
    located = list(paths)
    paths += [match.group(0) for match in _DATA_FILE.finditer(value)]
    paths = list(dict.fromkeys(path.rstrip(".,;:!?") for path in paths))
    if not paths:
        return None
    if not _WORK.search(words) and not located:
        return None             # "What is config.yaml for?" asks about a kind of file, not one on this computer
    # An analyser of its own owns some questions about data files: "What is the effect of discount on sales in
    # D:/data/sales.csv" is causal analysis (app/research_lab.py), not reading the file.
    from app.research_lab import lab_request

    if lab_request(value):
        return None
    coding = bool(_CODE_TERMS.search(words) or _CODE_FILE.search(value))
    work: dict[str, Any] = {"local_work": True, "paths": paths[:8], "coding": coding}
    if not _CHANGES.search(words):
        work["read_only"] = True
    return work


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
    if match := _READ_THEN.match(value):
        path = _clean(match.group("path"))
        if re.search(rf"(?i)\.(?:{FILE_EXTENSIONS})$", path):
            return {"file_operation": "read", "path": path}
    return None
