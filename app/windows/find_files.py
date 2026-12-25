"""The owner's own files: found by name, kind, date or the words inside them, and opened.

"Find files with 'invoice' in the name", "where is my CV?" and "open D:/docs/report.pdf" had no tool of their own: the first reached
only the brain, the second was taken for a question about the world, the third opened nothing (catalog check, 2026-12-22).

Windows keeps an index of the account's folders. Asking it takes some hundredths of a second where walking the same 90,000 files
took six. Places the index does not know (another drive) are walked, for a few seconds at most, and the reply says so when the time
ran out. Only names, places, sizes and dates are read; the words inside a file only when the request is about them.
"""
from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Callable, Iterable
from contextlib import suppress
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from app.logging import log_swallowed

_log = logging.getLogger(__name__)
TOOL_NAMES = ("find_my_files", "open_my_file")

KINDS: dict[str, tuple[str, ...]] = {
    "pdf": (".pdf",), "word": (".docx", ".doc", ".odt", ".rtf"), "spreadsheet": (".xlsx", ".xls", ".xlsm", ".ods", ".csv"), "presentation": (".pptx", ".ppt", ".odp"),
    "text": (".txt", ".md", ".log"), "picture": (".jpg", ".jpeg", ".png", ".webp", ".heic", ".gif", ".bmp", ".tif", ".tiff"), "video": (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv"),
    "audio": (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".wma"), "archive": (".zip", ".7z", ".rar", ".tar", ".gz"), "ebook": (".epub", ".mobi", ".azw3"),
    "document": (".pdf", ".docx", ".doc", ".odt", ".rtf", ".txt", ".md", ".xlsx", ".xls", ".pptx", ".ppt"),
}
#: How people call these kinds, longest first where one word is part of another.
_KIND_WORDS = {"pdf": "pdf", "word": "word", "word document": "word", "docx": "word", "excel": "spreadsheet", "excel file": "spreadsheet", "spreadsheet": "spreadsheet", "xlsx": "spreadsheet", "csv": "spreadsheet",
               "powerpoint": "presentation", "presentation": "presentation", "slide deck": "presentation", "text": "text", "txt": "text", "picture": "picture", "photo": "picture", "image": "picture",
               "photograph": "picture", "screenshot": "picture", "video": "video", "movie": "video", "clip": "video", "song": "audio", "recording": "audio", "audio": "audio", "mp3": "audio", "zip": "archive",
               "archive": "archive", "ebook": "ebook", "e-book": "ebook", "document": "document", "doc": "document", "folder": "folder", "directory": "folder"}
#: Files that start something when they are opened. They are shown in their folder instead.
STARTS_SOMETHING = frozenset({".exe", ".msi", ".msix", ".appx", ".bat", ".cmd", ".com", ".scr", ".pif", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".reg", ".jar", ".lnk", ".url",
                              ".cpl", ".msc", ".inf", ".scf", ".chm", ".application", ".gadget", ".iso", ".img", ".vhd", ".vhdx", ".py", ".pyw", ".sh", ".appref-ms", ".settingcontent-ms", ".library-ms"})
#: Folders with nothing of the owner's own in them.
_PASSED_OVER = frozenset({"node_modules", ".git", "__pycache__", ".venv", "venv", "site-packages", "$recycle.bin", "system volume information", "appdata", "windows", "program files", "program files (x86)", ".test-runs",
                          "steamapps", "steamlibrary", "windowsapps"})
#: One word for the same paper.
_ALSO = {"cv": ("cv", "resume", "résumé", "curriculum"), "resume": ("resume", "résumé", "cv", "curriculum"), "résumé": ("résumé", "resume", "cv"), "licence": ("licence", "license"), "license": ("license", "licence"),
         "photo": ("photo", "img", "dsc"), "payslip": ("payslip", "pay slip", "salary"), "lease": ("lease", "tenancy", "rental"), "invoices": ("invoice",), "receipts": ("receipt",)}
_FILLERS = frozenset("a an the my our all any every some file files document documents doc docs scan scans scanned copy copies of for from to and or in on with called named titled that is are was it me i".split())
WALK_SECONDS = 6.0
_FIELDS = ("System.ItemPathDisplay", "System.Size", "System.DateModified")


class FileChoice(LookupError):
    """Several files fit the name: the reply offers them."""


# ---------------------------------------------------------------------- looking
def _plain(word: str) -> str:
    return re.sub(r"[^\w]", "", str(word)).casefold()


def wanted_words(text: str) -> list[str]:
    """The words that must stand in the name; the small ones only when there is nothing else."""
    words = [word for word in re.findall(r"[^\W_]+(?:['’][^\W_]+)?", str(text or "")) if word]
    return [word for word in words if word.casefold() not in _FILLERS] or words


def _spellings(word: str) -> tuple[str, ...]:
    return _ALSO.get(word.casefold(), (word.casefold(),))


def fits(name: str, words: Iterable[str]) -> int:
    """How well a file's name holds the words: 3 = as words of their own, 2 = at the beginning of a word, 1 = somewhere, 0 = not all."""
    parts = [part.casefold() for part in re.findall(r"[^\W\d_]+|\d+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", Path(name).stem))]
    whole, best = Path(name).stem.casefold(), 3
    for word in words:
        mark = 0
        for spelling in _spellings(word):
            pieces = re.findall(r"[^\W\d_]+|\d+", spelling)
            if pieces and all(piece in parts for piece in pieces):
                mark = 3
            elif any(part.startswith(spelling) for part in parts):
                mark = max(mark, 2)
            elif len(spelling) >= 4 and spelling in whole:
                mark = max(mark, 1)
        best = min(best, mark)
        if not best:
            return 0
    return best


def of_kind(name: str, kind: str) -> bool:
    """Whether a file's ending is one of this kind. A folder has no ending to judge by."""
    ending = Path(name).suffix.lower()
    return ending in KINDS[kind] if kind in KINDS else ending == kind if kind.startswith(".") else True


def _quoted(text: str) -> str:
    return str(text).replace("'", "''").replace('"', " ")


def index_query(folders: list[str], words: list[str], kind: str, inside: str, since: str, before: str, limit: int, exact: bool = True) -> str:
    """The question to Windows' index. ``exact`` asks for words of the name by their beginning (fast), else for the letters anywhere."""
    asked = ["(" + " OR ".join(f"SCOPE='file:{_quoted(folder.replace(chr(92), '/'))}'" for folder in folders) + ")"]
    for word in words:
        spellings = [_quoted(spelling) for spelling in _spellings(word)]
        asked.append("(" + " OR ".join(f"CONTAINS(System.FileName, '\"{spelling}*\"')" if exact else f"System.FileName LIKE '%{spelling.replace('%', '').replace('_', '[_]')}%'" for spelling in spellings) + ")")
    if kind == "folder":
        asked.append("System.ItemType = 'Directory'")
    elif kind in KINDS:
        asked.append("(" + " OR ".join(f"System.FileExtension = '{ending}'" for ending in KINDS[kind]) + ")")
    elif kind.startswith("."):
        asked.append(f"System.FileExtension = '{_quoted(kind)}'")
    else:
        asked.append("System.ItemType <> 'Directory'")
    if inside:
        asked.append("CONTAINS('" + " AND ".join(f'"{_quoted(word)}"' for word in wanted_words(inside)) + "')")
    for sign, day in ((">=", since), ("<", before)):
        if day:                                                             # the index keeps UTC; the owner's day begins at the owner's midnight
            asked.append(f"System.DateModified {sign} '{datetime.fromisoformat(day).astimezone(UTC):%Y-%m-%d %H:%M:%S}'")
    return f"SELECT TOP {int(limit)} {', '.join(_FIELDS)} FROM SYSTEMINDEX WHERE " + " AND ".join(asked) + " ORDER BY System.DateModified DESC"


def ask_windows(query: str) -> list[tuple[str, int, datetime | None]]:
    """(path, size, modified) of what the index holds. Raises when Windows Search is off or away."""
    import pythoncom
    import win32com.client

    pythoncom.CoInitialize()
    try:
        connection = win32com.client.Dispatch("ADODB.Connection")
        connection.Open("Provider=Search.CollatorDSO;Extended Properties='Application=Windows';")
        try:
            records, rows = win32com.client.Dispatch("ADODB.Recordset"), []
            records.Open(query, connection)
            while not records.EOF:
                path, size, when = (records.Fields.Item(position).Value for position in range(len(_FIELDS)))
                moment = None
                if when is not None:
                    with suppress(ValueError, OSError):                 # the index keeps UTC
                        moment = datetime(when.year, when.month, when.day, when.hour, when.minute, when.second, tzinfo=UTC).astimezone().replace(tzinfo=None)
                rows.append((str(path), int(size or 0), moment))
                records.MoveNext()
            records.Close()
            return rows
        finally:
            connection.Close()
    finally:
        pythoncom.CoUninitialize()


def _holds(path: Path, words: list[str]) -> bool:
    """Whether a text file holds all the words; other kinds are read by Windows' index only."""
    if path.suffix.lower() not in {".txt", ".md", ".log", ".csv", ".json", ".html", ".rtf", ".yaml", ".yml", ".xml", ".ini"}:
        return False
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as handle:
            text = handle.read(2_000_000).casefold()
    except OSError:
        return False
    return all(word.casefold() in text for word in words)


def walk(folders: Iterable[Path], words: list[str], kind: str, inside: str, since: str, before: str, *, seconds: float, leave_out: Iterable[Path] = ()) -> tuple[list[tuple[str, int, datetime | None]], bool]:
    """The same question asked of the folders themselves, and whether there was time to see them all."""
    ends, left = time.monotonic() + seconds, {str(path).casefold().rstrip("\\/") for path in leave_out}
    contents = wanted_words(inside) if inside else []
    found: list[tuple[str, int, datetime | None]] = []
    for root in folders:
        for folder, directories, files in os.walk(root):
            directories[:] = [name for name in directories if name.casefold() not in _PASSED_OVER and not name.startswith((".", "$")) and str(Path(folder) / name).casefold() not in left]
            for name in directories if kind == "folder" else files:
                if not of_kind(name, kind) or name.startswith(("~$", ".")):
                    continue
                if words and not fits(name, words):
                    continue
                path = Path(folder) / name
                try:
                    details = path.stat()
                except OSError:
                    continue
                moment = datetime.fromtimestamp(details.st_mtime)
                if since and moment < datetime.fromisoformat(since) or before and moment >= datetime.fromisoformat(before):
                    continue
                if contents and not _holds(path, contents):
                    continue
                found.append((str(path), details.st_size, moment))
            if time.monotonic() > ends:
                return found, False
    return found, True


def _open_document(target: str) -> None:
    os.startfile(target)                                             # noqa: S606 - the owner's own document, never a program (see FileFinder.open)


def _show_in_explorer(target: str) -> None:
    import subprocess

    subprocess.Popen(["explorer.exe", "/select,", target], close_fds=True)   # noqa: S603, S607 - a checked path, no shell


class FileFinder:
    """Finds the owner's files within the folders HAYAT may read."""

    def __init__(self, permissions: Any, *, index: Callable[[str], list[tuple[str, int, datetime | None]]] = ask_windows, opener: Callable[[str], Any] | None = None, seconds: float = WALK_SECONDS) -> None:
        self.permissions, self.index, self.seconds = permissions, index, seconds
        self.opener = opener or (lambda target: _open_document(target))

    @staticmethod
    def home_folder(name: str) -> Path | None:
        """"downloads" as the account's folder of that name, where OneDrive has moved it too."""
        from app.intent.local_files import HOME_FOLDERS

        known = HOME_FOLDERS.get(name.strip().casefold().removesuffix(" folder").rstrip("/\\"))
        if not known:
            return None
        return next((place for place in (Path.home() / known, Path.home() / "OneDrive" / known) if place.is_dir()), Path.home() / known)

    def places(self, folder: str = "") -> list[Path]:
        """The folder that was named, or all the owner's own ones and the place where HAYAT saves files for them: not the rest of HAYAT's
        folder, not the folder for temporary files."""
        if folder:
            return [self.permissions.validate_project_path(self.home_folder(folder) or folder, write=False)]
        own = Path(self.permissions.project_root).resolve()
        roots = [root for root in self.permissions.allowed_roots() if root.is_dir() and root != own and not (root.name.casefold() == "temp" and "appdata" in str(root).casefold())]
        saved = own / "data" / "artifacts"                                      # HAYAT's own folder is left out of the walk, so this is a place of its own
        return [root for root in roots if not any(root != other and other in root.parents for other in roots)] + ([saved] if saved.is_dir() else [])

    def _allowed(self, path: str) -> bool:
        try:
            self.permissions.validate_project_path(path, write=False)
            return True
        except (PermissionError, OSError, ValueError):
            return False

    def find(self, words: str = "", kind: str = "", folder: str = "", inside: str = "", since: str = "", before: str = "", limit: int = 20) -> dict[str, Any]:
        """The files that fit, the best names first and the newest first among equals."""
        started = time.monotonic()
        wanted, kind = wanted_words(words) if words else [], kind.strip().casefold()
        if not (wanted or kind or inside or since or before or folder):
            raise ValueError("Say what to look for: a word of the file's name, a kind of file, a folder, a date or words inside it.")
        if kind and kind not in KINDS and kind != "folder" and not re.fullmatch(r"\.[\w-]{1,12}", kind):
            kind = _KIND_WORDS.get(kind, "")
        places, own = self.places(folder), Path(self.permissions.project_root).resolve()
        rows, how, complete, walked = [], [], True, []
        indexed = []
        for place in places:
            try:                                                            # a drive the index doesn't know answers with nothing at all
                if self.index(f"SELECT TOP 1 System.ItemPathDisplay, System.Size, System.DateModified FROM SYSTEMINDEX WHERE SCOPE='file:{_quoted(str(place).replace(chr(92), '/'))}'"):
                    indexed.append(place)
                    continue
            except Exception:                                               # Windows Search is off: the folders are walked
                log_swallowed(_log, "asking Windows Search")
            walked.append(place)
        if indexed:
            try:
                rows = self.index(index_query([str(place) for place in indexed], wanted, kind, inside, since, before, 200))
                if wanted and len(rows) < limit:                            # the letters inside a word too: "my_invoice2024"
                    rows += self.index(index_query([str(place) for place in indexed], wanted, kind, inside, since, before, 200, exact=False))
                how.append("index")
            except Exception:
                log_swallowed(_log, "asking Windows Search for files")
                walked += indexed
        if walked:
            left_out = [own] if own not in walked else []
            more, complete = walk(walked, wanted, kind, inside, since, before, seconds=self.seconds, leave_out=left_out)
            rows += more
            how.append("folders")
        files, seen = [], set()
        for path, size, moment in rows:
            place = Path(path)
            root = next((root for root in places if root in place.parents), None)       # what stands above the searched folder says nothing
            below = place.relative_to(root).parts[:-1] if root is not None else place.parts[:-1]
            if path.casefold() in seen or not of_kind(place.name, kind) or any(part.casefold() in _PASSED_OVER for part in below) or not self._allowed(path):
                continue
            mark = fits(place.name, wanted) if wanted else 3
            if not mark:
                continue
            seen.add(path.casefold())
            files.append((mark, moment or datetime.min, {"name": place.name, "path": path, "folder": str(place.parent), "size": size, "modified": moment.isoformat(timespec="minutes") if moment else ""}))
        files.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return {"found_files": True, "words": words, "kind": kind, "inside": inside, "since": since, "before": before, "folder": folder, "count": len(files), "files": [entry for *_rank, entry in files[:max(1, min(int(limit), 100))]],
                "searched": [str(place) for place in places], "how": how, "complete": complete, "seconds": round(time.monotonic() - started, 2)}

    def open(self, path: str, show_in_folder: bool = False, newest: bool = False) -> dict[str, Any]:
        """Opens a document with its own program, or shows it in its folder. A program is never started this way."""
        target = self.home_folder(path) or Path(path)
        if newest or not target.is_absolute() or not target.exists():
            name = target.name
            if newest and target.is_dir():
                found = self.find(folder=str(target))["files"]
            elif target.suffix:
                found = self.find(words=target.stem, kind=target.suffix.lower())["files"]
            else:
                asked = _paper(name, {})
                found = self.find(**asked)["files"] if asked else []
            exact = [entry for entry in found if entry["name"].casefold() == name.casefold()] or found
            if newest:
                exact = sorted(exact, key=lambda entry: entry["modified"], reverse=True)[:1]
            if not exact:
                raise FileNotFoundError(f"No file called {name!r} is in the owner's folders.")
            if len(exact) > 1:
                raise FileChoice(f"{len(exact)} files fit {name!r}: " + "; ".join(f"{position}. {entry['path']}" for position, entry in enumerate(exact[:8], 1)))
            target = Path(exact[0]["path"])
        target = self.permissions.validate_project_path(target, write=False)
        if target.is_dir():
            self.opener(str(target))
            return {"opened_file": True, "path": str(target), "name": target.name, "folder": str(target.parent), "shown": "folder"}
        if show_in_folder:
            _show_in_explorer(str(target))
            return {"opened_file": True, "path": str(target), "name": target.name, "folder": str(target.parent), "shown": "in its folder"}
        if target.suffix.lower() in STARTS_SOMETHING:
            raise PermissionError(f"{target.name!r} starts a program when it is opened, so I leave that to you. I can show it in its folder.")
        self.opener(str(target))
        return {"opened_file": True, "path": str(target), "name": target.name, "folder": str(target.parent), "shown": "open"}


# ---------------------------------------------------------------------- what is asked
_POLITE = (r"^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:(?:ok(?:ay)?|so|and|now|then|please|hey|hi)[\s,]+)*(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?|i\s+(?:need|want)\s+(?:you\s+)?to\s+|help\s+me\s+(?:to\s+)?)?(?:please\s+)?")
_FIND = r"(?:find|locate|search(?:\s+for)?|look\s+for|get|show(?:\s+me)?|list|give\s+me|where\s+(?:is|are|did\s+i\s+(?:put|save|leave|store)))\s+(?:me\s+)?"
_KIND = "(?P<kind>" + "|".join(sorted((re.escape(word) for word in _KIND_WORDS), key=len, reverse=True)) + r")s?"
_FILES = r"(?:(?P<some>files?|documents?|docs?|folders?|notes?)|" + _KIND + r"(?:\s+(?:files?|documents?))?)"
_NAME = r"['\"“‘]?(?P<words>[^'\"“”‘’?!]{1,80}?)['\"”’]?"
_PLACES = r"(?P<folder>downloads?|documents?|desktop|pictures|music|videos)"
_WHERE = (r"(?:\s+(?:in|on|from|inside|under)\s+(?:the\s+|my\s+)?(?:(?:" + _PLACES + r")(?:\s+folder)?|(?P<path>[a-z]:[\\/][^?\"']*?)|(?:computer|pc|laptop|machine|disk|drive|hard\s+drive|files|folders)))?")
_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
_WHEN = (r"(?:\s+(?:from|of|in|since|made|saved|created|changed|modified|i\s+(?:took|made|saved|downloaded|wrote|changed|edited|got|created))*\s*(?:(?:in|on|from|during|since)\s+)?"
         r"(?P<when>today|yesterday|this\s+(?:week|month|year)|last\s+(?:week|month|year)|(?:the\s+)?(?:last|past)\s+\d{1,3}\s+(?:days?|weeks?|months?)|(?:" + "|".join(_MONTHS) + r")(?:\s+20\d\d)?|20\d\d))?")
_ELSEWHERE = re.compile(r"(?i)\b(?:online|web|internet|google|github|youtube|spotify|netflix|e-?mails?|inbox|gmail|outlook|drive\s+account|google\s+drive|onedrive\s+account|repo(?:sitory)?|codebase|source\s+code|for\s+sale|near\s+me|to\s+(?:buy|rent|download))\b")
#: "Find files with 'invoice' in the name", "find the file called budget".
_BY_NAME = (
    re.compile(_POLITE + r"(?:find|locate|search\s+for|look\s+for|show(?:\s+me)?|list|get|where\s+(?:is|are))\s+(?:me\s+)?(?:(?:all|any|every|the|my|a|an)\s+)*(?:of\s+)?" + _FILES + r"\s+(?:with\s+(?:the\s+(?:word|name)\s+)?|that\s+(?:have|has|contain|include)\s+|containing\s+|having\s+|whose\s+names?\s+(?:have|has|contains?|includes?|is|are)\s+)"
               + _NAME + r"\s+(?:in|within)\s+(?:the|their|its)\s+(?:file\s*)?(?:names?|titles?)" + _WHERE + r"\s*[?.!]*$", re.I),
    re.compile(_POLITE + r"(?:find|locate|search\s+for|look\s+for|show(?:\s+me)?|get|where\s+(?:is|are))\s+(?:me\s+)?(?:(?:all|any|every|the|my|a|an|that)\s+)*" + _FILES + r"\s+(?:(?:that(?:'s|\s+is|\s+are)\s+)?(?:called|named|titled)|with\s+the\s+(?:name|title)|whose\s+name\s+(?:is|has|contains))\s+"
               + _NAME + _WHERE + r"\s*[?.!]*$", re.I),
    re.compile(_POLITE + r"search\s+(?:(?:my|this|the|all\s+my)\s+)?(?:computer|pc|laptop|machine|files|folders|documents|" + _PLACES + r"|(?:hard\s+)?(?:disk|drive))(?:\s+folder)?\s+for\s+(?:(?:a|an|the|my|any|all)\s+)*(?:files?\s+(?:called|named|with)\s+)?" + _NAME + r"\s*[?.!]*$", re.I),
    re.compile(_POLITE + _FIND + r"(?:(?:the|my|a|this|that)\s+)?(?:file\s+)?['\"“]?(?P<file>[\w()&+,.' -]{1,80}?\.(?:pdf|docx?|xlsx?|pptx?|txt|md|csv|jpe?g|png|gif|heic|mp4|mov|mkv|mp3|wav|m4a|zip|epub|odt|rtf|json))['\"”]?" + _WHERE + r"\s*[?.!]*$", re.I),
)
_PAPERS = (r"(?:cv|r[eé]sum[eé]|passport|visa|(?:driving\s+|driver'?s\s+)?licen[cs]e|birth\s+certificate|certificates?|diploma|degree|transcript|invoices?|receipts?|bills?|contracts?|lease|agreement|insurance|"
           r"tax\s+returns?|payslips?|bank\s+statements?|statements?|cover\s+letters?|letters?|essay|thesis|dissertation|assignment|homework|report|presentation|slides|budget|spreadsheets?|notes|recipes?|ticket|boarding\s+pass|"
           r"screenshots?|photos?|pictures?|videos?|recordings?|pdfs?|documents?|files?)")
#: What "show my …" and "list my …" can only mean as a file. Invoices, bills and the budget are in HAYAT's own books, notes in its memory.
_SHOWN = (r"(?:cv|r[eé]sum[eé]|passport|visa|(?:driving\s+|driver'?s\s+)?licen[cs]e|birth\s+certificate|certificates?|diploma|transcript|tax\s+returns?|payslips?|cover\s+letters?|essay|thesis|dissertation|"
          r"presentations?|spreadsheets?|boarding\s+pass|screenshots?|photos?|pictures?|videos?|recordings?|pdfs?)")
_LATEST = r"(?P<newest>(?:latest|newest|most\s+recent|last|recent)\s+)?"
_AS_FILE = r"(?:\s+(?:scans?|copy|copies|photos?|pictures?|pdfs?|files?|documents?))?)"
#: "Where is my CV?", "find my passport scan", "find my tax return from 2024", "show me my latest screenshots".
_PAPER = (
    re.compile(_POLITE + r"(?:find|locate|search\s+for|look\s+for|where(?:'s|\s+is|\s+are|\s+did\s+i\s+(?:put|save|leave|store)))\s+(?:me\s+)?(?:all\s+)?(?:of\s+)?(?:my|(?<=put\s)the|(?<=save\s)the|(?<=leave\s)the|(?<=store\s)the)\s+" + _LATEST
               + r"(?P<paper>(?:[\w'&-]+\s+){0,3}?" + _PAPERS + _AS_FILE + _WHEN + _WHERE + r"\s*[?.!]*$", re.I),
    re.compile(_POLITE + r"(?:show(?:\s+me)?|get(?:\s+me)?|list|bring\s+up)\s+(?:all\s+)?(?:of\s+)?my\s+" + _LATEST + r"(?P<paper>(?:[\w'&-]+\s+){0,2}?" + _SHOWN + _AS_FILE + _WHEN + _WHERE + r"\s*[?.!]*$", re.I),
)
_OPEN_FOLDER = re.compile(_POLITE + r"open\s+(?:up\s+)?(?:(?:my|the)\s+" + _PLACES + r"(?:\s+folder)?|" + _PLACES.replace("folder>", "folder2>") + r"\s+folder)\s*[?.!]*$", re.I)
#: "Find all pdfs from last week", "show me the photos I took yesterday", "list the latest screenshots".
_BY_KIND = re.compile(_POLITE + r"(?:find|locate|search\s+for|look\s+for|show(?:\s+me)?|list|get)\s+(?:me\s+)?(?:(?:all|any|every|the|my|of)\s+)*(?P<newest>(?:latest|newest|most\s+recent|last|recent)\s+)?(?:(?:the|my)\s+)?"
                      + _FILES + r"(?:\s+i\s+(?:took|made|saved|downloaded|wrote|changed|edited|got|created))?" + _WHEN + _WHERE + r"\s*[?.!]*$", re.I)
_DOWNLOADED = re.compile(_POLITE + r"(?:what|which\s+files?)\s+(?:did\s+i|have\s+i|was)\s+(?:last\s+|just\s+)?download(?:ed)?(?:\s+(?P<when>today|yesterday|this\s+week|last\s+week|this\s+month|last\s+month|recently|lately|last))?\s*[?.!]*$"
                         r"|" + _POLITE + r"(?:find|open|show(?:\s+me)?|where\s+is)\s+(?:the\s+)?(?:last|latest|newest)\s+(?:file|thing|download)(?:\s+(?:that\s+)?i\s+downloaded)?\s*[?.!]*$", re.I)
#: "Which of my files mention Acme?", "find my notes about the trip", "which documents talk about solar panels?".
_INSIDE = (
    re.compile(_POLITE + r"(?:which|what)\s+(?:of\s+)?(?:my\s+|the\s+)?" + _FILES + r"\s+(?:mentions?|contains?|say|says|talks?\s+about|(?:is|are)\s+about|includes?|refers?\s+to)\s+(?:the\s+(?:words?|name)\s+)?" + _NAME.replace("words", "inside") + _WHERE + r"\s*[?.!]*$", re.I),
    re.compile(_POLITE + r"(?:find|locate|search\s+for|look\s+for|show(?:\s+me)?|list|get)\s+(?:me\s+)?(?:all\s+)?(?:of\s+)?my\s+" + _FILES + r"\s+(?:about|on|mentioning|containing|(?:that|which)\s+(?:mentions?|contains?|says?|talks?\s+about|(?:is|are)\s+about)|with)\s+(?:the\s+(?:words?|name)\s+)?"
               + _NAME.replace("words", "inside") + _WHERE + r"\s*[?.!]*$", re.I),
    re.compile(_POLITE + r"(?:find|show(?:\s+me)?|locate)\s+(?:me\s+)?(?:(?:all|any|the)\s+)*" + _FILES + r"\s+(?:(?:that|which)\s+(?:mentions?|contains?|says?|talks?\s+about)|mentioning|containing)\s+(?:the\s+(?:words?|name)\s+)?" + _NAME.replace("words", "inside")
               + _WHERE + r"\s*[?.!]*$", re.I),
    re.compile(_POLITE + r"(?:find\s+)?where\s+(?:did\s+i\s+write|i\s+wrote|have\s+i\s+written)\s+(?:about\s+|down\s+)?(?:the\s+)?" + _NAME.replace("words", "inside") + r"\s*[?.!]*$", re.I),
)
_ONE = r"(?:it|(?:the\s+)?(?P<nth>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|newest|latest|top)(?:\s+(?:one|file|document|pdf|photo|picture|result|video|spreadsheet))?|(?:number|no\.?|#)\s*(?P<number>\d{1,2})|that\s+(?:one|file|document)|this\s+(?:one|file|document))"
_OPEN_ONE = re.compile(_POLITE + r"open\s+" + _ONE + r"(?:\s+(?:up|please|for\s+me|now))*\s*[?.!]*$", re.I)
_SHOW_ONE = re.compile(_POLITE + r"(?:(?:show|open|reveal)\s+(?:me\s+)?(?:" + _ONE + r"\s+in\s+(?:its|the|explorer|file\s+explorer|my)(?:\s+(?:folder|directory|file\s+explorer|explorer|files))?|(?:its|the)\s+(?:folder|location)(?:\s+(?:of\s+)?" + _ONE.replace("nth", "nth2").replace("number>", "number2>") + r")?|where\s+"
                       + _ONE.replace("nth", "nth3").replace("number>", "number3>") + r"\s+is))\s*[?.!]*$", re.I)
_WITH_ONE = re.compile(r"(?i)\b(?:(?:the\s+)?(?P<nth>first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|last|newest|latest|top)\s+(?:one|file|document|pdf|photo|picture|result|spreadsheet)|(?:file|document|number|no\.?)\s*#?\s*(?P<number>\d{1,2}))\b")
_DO_WITH = re.compile(r"(?i)^\W*(?:(?:please|now|and|ok(?:ay)?|then|can\s+you|could\s+you|hayat)[\s,]+)*(?:read|summari[sz]e|explain|translate|describe|analy[sz]e|review|check|proofread|go\s+through|tell\s+me|what(?:'s|\s+is|\s+does)|who|when|how\s+(?:much|many)|does|is|print|convert|copy|rename|move|email|send)\b")
_NTH = {"first": 0, "top": 0, "newest": 0, "latest": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "sixth": 5, "seventh": 6, "eighth": 7, "ninth": 8, "tenth": 9, "last": -1}
_OPEN_PATH = re.compile(_POLITE + r"open\s+(?:up\s+)?(?:(?:the|my|this)\s+)?(?:file\s+|document\s+|folder\s+)?(?:\"(?P<quoted>[^\"]{3,300})\"|“(?P<curly>[^”]{3,300})”|(?P<path>[a-z]:[\\/][^\"*?<>|]{1,300}?)|(?P<name>[\w()&+,.' -]{1,80}?\.(?:pdf|docx?|xlsx?|pptx?|txt|csv|jpe?g|png|gif|heic|mp4|mov|mkv|mp3|wav|m4a|zip|epub|odt|rtf)))\s*[?.!]*$", re.I)
_OPEN_PAPER = re.compile(_POLITE + r"open\s+(?:up\s+)?my\s+(?P<newest>(?:latest|newest|most\s+recent|last)\s+)?(?P<paper>(?:[\w'&-]+\s+){0,3}?(?:cv|r[eé]sum[eé]|passport|(?:driving\s+|driver'?s\s+)?licen[cs]e|birth\s+certificate|diploma|contract|lease|agreement|tax\s+return|payslip|bank\s+statement|"
                         r"cover\s+letter|essay|thesis|dissertation|assignment|homework|presentation|screenshot|spreadsheet|boarding\s+pass)(?:\s+(?:scan|copy|pdf|file|document))?)\s*[?.!]*$", re.I)


def period(words: str, now: datetime | None = None) -> tuple[str, str]:
    """("since", "before") as ISO days for "yesterday", "last week", "in March", "2024"; ("", "") when it is none of them."""
    now, value = now or datetime.now(), " ".join(str(words or "").casefold().split())
    today = now.date()

    def days(start: date, end: date | None = None) -> tuple[str, str]:
        return start.isoformat(), end.isoformat() if end else ""

    if not value:
        return "", ""
    monday, month = today - timedelta(days=today.weekday()), today.replace(day=1)
    simple = {"today": (today, None), "yesterday": (today - timedelta(days=1), today), "this week": (monday, None), "last week": (monday - timedelta(days=7), monday), "this month": (month, None),
              "last month": ((month - timedelta(days=1)).replace(day=1), month), "this year": (today.replace(month=1, day=1), None), "last year": (date(today.year - 1, 1, 1), date(today.year, 1, 1)),
              "recently": (today - timedelta(days=7), None), "lately": (today - timedelta(days=7), None)}
    if value in simple:
        return days(*simple[value])
    if match := re.fullmatch(r"(?:the )?(?:last|past) (\d{1,3}) (day|week|month)s?", value):
        return days(today - timedelta(days=int(match[1]) * {"day": 1, "week": 7, "month": 30}[match[2]]))
    if match := re.fullmatch(rf"({'|'.join(_MONTHS)})(?: (20\d\d))?", value):
        number = _MONTHS.index(match[1]) + 1
        year = int(match[2]) if match[2] else today.year if number <= today.month else today.year - 1
        return days(date(year, number, 1), date(year + number // 12, number % 12 + 1, 1))
    if re.fullmatch(r"20\d\d", value):
        return days(date(int(value), 1, 1), date(int(value) + 1, 1, 1))
    return "", ""


def _asked(match: re.Match[str], now: datetime | None) -> dict[str, Any]:
    """The arguments the parts of a sentence make."""
    parts = {key: value for key, value in match.groupdict().items() if value}
    arguments: dict[str, Any] = {}
    kind = _KIND_WORDS.get(" ".join((parts.get("kind") or "").casefold().split()), "") or {"folder": "folder", "folders": "folder"}.get((parts.get("some") or "").casefold(), "")
    if kind:
        arguments["kind"] = kind
    if (parts.get("kind") or "").casefold() == "screenshot":
        arguments["words"] = "screenshot"
    for key in ("words", "inside"):
        if parts.get(key):
            arguments[key] = parts[key].strip()
    if parts.get("file"):
        name = Path(parts["file"].strip())
        arguments.update({"words": name.stem, "kind": name.suffix.lower()})
    if place := parts.get("folder"):
        arguments["folder"] = {"download": "downloads", "document": "documents"}.get(place.casefold(), place.casefold())
    elif parts.get("path"):
        arguments["folder"] = parts["path"].strip()
    since, before = period(parts.get("when", ""), now)
    arguments.update({key: value for key, value in (("since", since), ("before", before)) if value})
    if parts.get("newest"):
        arguments["limit"] = 5
    return arguments


def _paper(text: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """The kind of file and the words of its name in "tax return", "passport scan", "holiday photos"."""
    words = text.casefold().split()
    kind = next((_KIND_WORDS[word.rstrip("s")] for word in reversed(words) if word.rstrip("s") in _KIND_WORDS and _KIND_WORDS[word.rstrip("s")] != "document"), "")
    names = [word for word in words if word.rstrip("s") not in _KIND_WORDS and word not in {"scan", "scans", "copy", "copies", "file", "files", "slides", "notes"}]
    if not names and not kind:
        names = [word for word in words if word not in {"file", "files", "document", "documents"}]
    if "screenshot" in text.casefold():
        names.append("screenshot")
    found = {**arguments, **({"words": " ".join(name[:-1] if name.endswith("s") and len(name) > 4 and not name.endswith("ss") else name for name in names)} if names else {}), **({"kind": kind} if kind else {})}
    return found


def file_request(text: str, session: Any = None, now: datetime | None = None) -> dict[str, Any] | None:
    """{"tool", "arguments"} for a request about the owner's own files, or None."""
    value = " ".join(str(text or "").split())
    if not value or len(value) > 400:
        return None
    if chosen := _chosen(value, session):
        return chosen
    if match := _OPEN_FOLDER.match(value):
        return {"tool": "open_my_file", "arguments": {"path": {"download": "downloads", "document": "documents"}.get((match["folder"] or match["folder2"]).casefold(), (match["folder"] or match["folder2"]).casefold())}}
    if match := _OPEN_PATH.match(value):
        path = next(part for part in (match["quoted"], match["curly"], match["path"], match["name"]) if part).strip()
        if match["name"] or re.match(r"(?i)[a-z]:[\\/]", path) or re.search(r"\.\w{1,5}$", path):
            return None if re.search(r"(?i)\s(?:in|with|using)\s+\w+$", path) and not Path(path).exists() else {"tool": "open_my_file", "arguments": {"path": path}}
    if _ELSEWHERE.search(value):
        return None
    if match := _OPEN_PAPER.match(value):
        return {"tool": "open_my_file", "arguments": {"path": match["paper"].strip(), **({"newest": True} if match["newest"] else {})}}
    if match := _DOWNLOADED.match(value):
        if re.search(r"(?i)^\W*(?:(?:please|can\s+you|could\s+you|hayat)[\s,]+)*open\b", value):
            return {"tool": "open_my_file", "arguments": {"path": "downloads", "newest": True}}
        since, before = period(match["when"] or "", now)
        return {"tool": "find_my_files", "arguments": {"folder": "downloads", **({"since": since} if since else {}), **({"before": before} if before else {}), **({} if since else {"limit": 5})}}
    for pattern in (*_BY_NAME, *_INSIDE):
        if match := pattern.match(value):
            arguments = _asked(match, now)
            said = arguments.get("words") or arguments.get("inside") or ""
            if said and not re.fullmatch(r"(?i)(?:it|that|this|them|these|those|something|anything|everything|me|you|us)", said):
                return {"tool": "find_my_files", "arguments": arguments}
    for pattern in _PAPER:
        if match := pattern.match(value):
            arguments = _paper(match["paper"], _asked(match, now))
            if arguments.get("words") or arguments.get("kind"):
                return {"tool": "find_my_files", "arguments": arguments}
    if match := _BY_KIND.match(value):
        arguments = _asked(match, now)
        # "Show me photos" may want any photos; the owner's own files are meant with a time, a folder, "my" or "latest".
        own = re.search(r"(?i)\bmy\b|\bi\s+(?:took|made|saved|downloaded|wrote|changed|edited|got|created)\b", value)
        if arguments.get("since") and own or arguments.get("folder") and (arguments.get("since") or arguments.get("words") or match["newest"]) or own and match["newest"] or arguments.get("since") and arguments.get("kind") not in (None, "picture", "video", "audio"):
            if match["some"] and not (arguments.get("since") or match["newest"]):
                return None                                                     # "list the files in downloads" lists that folder
            return {"tool": "find_my_files", "arguments": arguments}
    return None


def _one_of(files: list[str], nth: str | None, number: str | None) -> str:
    position = int(number) - 1 if number else _NTH.get((nth or "").casefold(), 0)
    return files[position] if -len(files) <= position < len(files) else ""


def _chosen(text: str, session: Any) -> dict[str, Any] | None:
    """"Open the second one", "show it in its folder" right after files were found."""
    files = list(getattr(session, "last_files", None) or [])
    if not files:
        return None
    if match := _SHOW_ONE.match(text):
        parts = match.groupdict()
        nth, number = next((parts[key] for key in ("nth", "nth2", "nth3") if parts.get(key)), None), next((parts[key] for key in ("number", "number2", "number3") if parts.get(key)), None)
        path = _one_of(files, nth, number)
        return {"tool": "open_my_file", "arguments": {"path": path, "show_in_folder": True}} if path else None
    if match := _OPEN_ONE.match(text):
        path = _one_of(files, match["nth"], match["number"])
        return {"tool": "open_my_file", "arguments": {"path": path}} if path else None
    return None


def named_again(text: str, session: Any) -> str:
    """"Summarise the second one" with that file's path in its place, or "" when it is not about the files just found."""
    files = list(getattr(session, "last_files", None) or [])
    if not files or not _DO_WITH.match(str(text)):
        return ""
    match = _WITH_ONE.search(text) or (re.search(r"(?i)\b(?:it|that|this)(?:\s+(?:file|document|one))?(?=\s*[?.!]*$|\s+(?:to|in|for|into|and)\b)", text) if len(files) == 1 else None)
    if not match:
        return ""
    parts = match.groupdict()
    path = _one_of(files, parts.get("nth"), parts.get("number"))
    return f'{text[:match.start()]}"{path}"{text[match.end():]}' if path else ""


def direct_plan(goal: str, names: Any, session: Any = None) -> dict[str, Any] | None:
    found = file_request(goal, session)
    if not found or found["tool"] not in names:
        return None
    return {"description": "Open the owner's file." if found["tool"] == "open_my_file" else "Find the owner's files by name, kind, date or the words inside.", "tool": found["tool"], "arguments": found["arguments"], "expected": {"type": "tool_success"}, "max_retries": 0}


# ---------------------------------------------------------------------- the reply
def size_words(count: int) -> str:
    """"3.2 MB"."""
    size = float(count)
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit in ("bytes", "KB") or size >= 100 else f"{size:.1f} {unit}"
        size /= 1024
    return ""


def _day(iso: str, now: datetime | None = None) -> str:
    moment, today = datetime.fromisoformat(iso), (now or datetime.now()).date()
    if moment.date() == today:
        return f"today at {moment:%H:%M}"
    if moment.date() == today - timedelta(days=1):
        return f"yesterday at {moment:%H:%M}"
    return f"{moment.day} {moment:%B %Y}"


def _what(value: dict[str, Any]) -> str:
    """"PDF files with “invoice” in the name, from 1 March 2026 on, in Downloads"."""
    kind = {"pdf": "PDF files", "word": "Word documents", "spreadsheet": "spreadsheets", "presentation": "presentations", "text": "text files", "picture": "pictures", "video": "videos", "audio": "sound files", "archive": "archives",
            "ebook": "e-books", "document": "documents", "folder": "folders"}.get(value["kind"], f"{value['kind']} files" if value["kind"].startswith(".") else "files")
    text = kind + (f" with “{value['words']}” in the name" if value["words"] else "") + (f" that hold “{value['inside']}”" if value["inside"] else "")
    since, before = value["since"], value["before"]
    if since:
        first = date.fromisoformat(since)
        last = date.fromisoformat(before) - timedelta(days=1) if before else None
        text += f" from {first.day} {first:%B %Y}" + ("" if last == first else f" to {last.day} {last:%B %Y}" if last else " on")
    return text + (f" in {Path(value['folder']).name.capitalize() if not re.search(r'[/:]', value['folder'].replace(chr(92), '/')) else value['folder']}" if value["folder"] else "")


def report(history: list[dict[str, Any]], now: datetime | None = None) -> str:
    """What was found or opened, in sentences; "" for anything else."""
    last = next((event for event in reversed(history or []) if event.get("tool") in TOOL_NAMES), None)
    if last is None:
        return ""
    result, value = last.get("result") or {}, (last.get("result") or {}).get("output") or {}
    if not result.get("success"):
        return not_opened(str(result.get("error") or ""))
    if last["tool"] == "open_my_file":
        return {"open": f"I opened **{value['name']}** for you.", "in its folder": f"Here is **{value['name']}** in its folder, {value['folder']}.", "folder": f"I opened the folder **{value['name']}**."}.get(value.get("shown"), "")
    what, files = _what(value), value["files"]
    places = ", ".join(Path(place).name or place for place in value["searched"])
    if not files:
        return (f"I found no {what}. I looked in {places}" + ("" if value["complete"] else ", though I ran out of time before I had seen everything there") + "."
                + ("" if value["inside"] else " I looked at the names only: ask “which of my files mention …?” to search what is written in them." if value["words"] else ""))
    count = value["count"]
    head = f"I found one: {what}." if count == 1 and not value["words"] else f"I found {count} {what}" + (", the best match and the newest first:" if count > 1 and value["words"] else ", the newest first:" if count > 1 else ":")
    lines = [f"{position}. {entry['path']} ({', '.join(part for part in (_day(entry['modified'], now) if entry['modified'] else '', size_words(entry['size']) if entry['size'] else '') if part)})" for position, entry in enumerate(files[:10], 1)]
    more = f"\n\n{count - len(lines)} more fit as well; a word more, a kind of file or a month narrows it down." if count > len(lines) else ""
    missed = "" if value["complete"] else "\n\nI stopped looking after a few seconds, so there may be more."
    return head + "\n\n" + "\n".join(lines) + more + missed + ("\n\nSay “open the first one” or “show it in its folder”." if count > 1 else "\n\nSay “open it” or “show it in its folder”.")


def not_opened(error: str) -> str:
    """Why a file could not be opened, and what to do."""
    if match := re.search(r"(?s)(\d+) files fit '(.+?)': (.+)$", error):
        return f"{match[1]} files fit “{match[2]}”:\n\n" + "\n".join(re.split(r"; (?=\d+\. )", match[3])) + "\n\nWhich one do you mean? Say for example “open the second one”."
    if match := re.search(r"No file called '(.+?)'", error):
        return f"I found no file called “{match[1]}” in your folders. If you know a word of its name, say “find files with … in the name”."
    if match := re.search(r"'(.+?)' starts a program", error):
        return f"**{match[1]}** starts a program when it is opened, so I leave that to you. Say “show it in its folder” and I'll point you to it."
    if "outside every allowed root" in error or "is protected" in error:
        return "That file is in a place I may not open files from. The folders I may use are listed in config/permissions.yaml."
    return ""


def choice_offered(event: dict[str, Any]) -> list[str]:
    """The paths a failed opening offered, for "open the second one"."""
    error = str((event.get("result") or {}).get("error") or "")
    match = re.search(r"(?s)\d+ files fit '.+?': (.+)$", error)
    if match:
        return [re.sub(r"^\d+\. ", "", part) for part in re.split(r"; (?=\d+\. )", match[1])]
    return []


def register_find_files_tools(registry: Any, permissions: Any, finder: FileFinder | None = None) -> FileFinder:
    finder = finder or FileFinder(permissions)
    text = {"type": "string", "maxLength": 200}
    day = {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}$"}
    registry.register("find_my_files", "Find the owner's own files on this computer by words of the name, kind (" + ", ".join([*KINDS, "folder"]) + " or an ending such as .psd), folder (downloads, documents, desktop, pictures, music, videos or a path), "
                      "the days they were changed (since, before: YYYY-MM-DD) and words written inside them (inside). Uses Windows' own index, so it answers at once; other drives are looked through for a few seconds. "
                      "Returns names, places, sizes and dates; opens nothing.",
                      {"type": "object", "properties": {"words": text, "kind": {"type": "string", "maxLength": 20}, "folder": {"type": "string", "maxLength": 400}, "inside": text, "since": day, "before": day,
                                                        "limit": {"type": "integer", "minimum": 1, "maximum": 100}}, "additionalProperties": False}, "low", "filesystem_read", finder.find)
    registry.register("open_my_file", "Open one of the owner's documents, pictures, videos or folders on the screen with its usual program, by its full path or its name (newest: the newest of several, or the newest file of a folder), or show it in its folder (show_in_folder). Never starts programs or scripts.",
                      {"type": "object", "properties": {"path": {"type": "string", "minLength": 1, "maxLength": 400}, "show_in_folder": {"type": "boolean"}, "newest": {"type": "boolean"}}, "required": ["path"], "additionalProperties": False},
                      "low", "application_launch", finder.open)
    return finder
