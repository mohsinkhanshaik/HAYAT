"""A file he names that is not where he says it is: said at once, with the closest name beside it.

"Copy q3_summery.txt from docs into backup and tell me how many lines it has" was planned as a task. The brain found
q3_summary.txt, copied that, and in one run named the copy q3_summery.txt, so a file he never had was made up; in
another the reply was the task log (field exam, 2026-12-09). Whether a named file exists is a fact to look up, not to
plan around, so it is looked up before anything is planned:

- asked only to read it, HAYAT reads the file with the closest name there and says so;
- asked to copy, move, change or delete it, HAYAT says it is not there and asks whether the closest one is meant.

Only a file named together with its folder is checked, and only inside the folders HAYAT may look in. A bare name is
left to the file tools, which search for it by name.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Iterable

from app.intent.local_files import FILE_EXTENSIONS

#: What needs the file to be there already, right before its name: "copy", "how many lines are in", "what does".
_NEEDS_IT = re.compile(
    r"(?i)(?:\b(?:copy|move|rename|duplicate|back\s*up|read|open|show(?:\s+me)?|print|display|summari[sz]e|translate|proofread|"
    r"check|fix|correct|edit|update|convert|sort|count|analy[sz]e|explain|review|delete|remove|compress|zip|compare|merge|"
    r"split|run|execute|test|parse|load|use|look\s+(?:at|into|in)|go\s+through|describe|find\s+out\s+from)"
    r"(?:\s+(?:me\s+)?(?:the|my|this|that|our|your))?"
    r"(?:\s+(?:contents?|text|lines|words|numbers|total|data|whole)(?:\s+(?:of|in|from))?(?:\s+the)?)?(?:\s+(?:file|document|script|csv|report))?"
    r"|\b(?:lines?|words?|rows?|characters?|entries|items|names|numbers|errors?)\s+(?:(?:are|is|does|do)\s+)?(?:there\s+)?(?:in|of)"
    r"(?:\s+(?:the|my))?(?:\s+file)?"
    r"|\bwhat(?:['’]s|s|\s+is|\s+does|\s+do)(?:\s+(?:in|inside))?(?:\s+(?:the|my))?(?:\s+file)?)\s+[\"'“‘]?$")
_FILE = re.compile(rf"(?i)(?<![\w@.\\/-])(?:[a-z]:[\\/])?[\w.\\/-]{{0,260}}\w\.(?:{FILE_EXTENSIONS})\b")
_FROM = re.compile(r"(?i)^[\"'”’]?\s+(?:from|in|inside|under|out\s+of)\s+(?:the\s+|my\s+)?(?:folder\s+|directory\s+)?[\"'“‘]?"
                   r"(?P<folder>(?:[a-z]:[\\/])?[\w.-]+(?:[\\/][\w.-]+)*)")
#: Whether it exists is itself the question, or it is one he knows may be absent.
_MAY_BE_ABSENT = re.compile(r"(?i)\bexists?\b|\bis\s+there\s+(?:a|any)\b|\bif\s+(?:there\s+is|it(?:['’]s|\s+is)|you\s+(?:find|can))\b|\bmissing\b|"
                            r"\bnot\s+there\b|\bif\s+any\b")
#: Made earlier in the same request: "create a.txt with ..., then copy a.txt to b".
_MAKES = re.compile(r"(?i)\b(?:create|write|make|save|generate|produce|export|put|store|touch|download|draft|build|rename|call(?:ed)?|"
                    r"name(?:d)?|into|to|as)\b")


@dataclass(frozen=True)
class Missing:
    """A named file that is not in the folder he named, and what is there."""

    name: str
    folder: str
    asked: str                                   # the request, as he wrote it
    near: tuple[str, ...] = ()                   # names in that folder close to the one he wrote, closest first
    there: tuple[str, ...] = ()                  # what the folder holds
    read_only: bool = False                      # nothing is to be changed, only read

    def with_name(self, name: str) -> str:
        """The request as it would be with that file name in place of the one he wrote."""
        return _renamed(self.asked, self.name, name)

    def offer(self) -> dict[str, Any]:
        """What "yes", or the right name, then runs (session.pending_offer)."""
        return {"kind": "request", "asked": self.asked, "name": self.name, "near": list(self.near[:1]),
                "there": list(self.there)}

    def sentence(self) -> str:
        """What he is told, ending with a question he can answer."""
        here = f"There's no {self.name} in {self.folder}."
        if len(self.near) == 1:
            return f"{here} The closest name there is {self.near[0]}. Is that the one you mean?"
        if self.near:
            return f"{here} Close names there: {', '.join(self.near[:4])}. Which one do you mean?"
        if not self.there:
            return f"There's no {self.name} in {self.folder}: that folder has no files in it. Where should I look?"
        listed = ", ".join(self.there[:6]) + (f" and {len(self.there) - 6} more" if len(self.there) > 6 else "")
        return f"{here} It holds {listed}. Which one do you mean?"


    def look_around(self) -> str:
        """What the brain is told so that it looks for the file before anyone is asked; "" when asking is right: a name close by, or something to be changed.

        "There's no costs.csv in that folder. It holds README.txt. Which one do you mean?" was the whole answer, while the README said where the
        figures had moved (discovery exam, 28 December 2026)."""
        if self.near or not self.read_only:
            return ""
        holds = f"it holds {', '.join(self.there[:12])}" if self.there else "it has no files in it"
        return (f"There is no {self.name} in {self.folder}; {holds}. Look for it before you ask: what lies in that folder may say where it went, and it may be in a folder beside it. "
                "Say which file you used instead. Only when that leads nowhere, say what you found and ask")


def _renamed(request: str, old: str, new: str) -> str:
    return re.sub(rf"(?i)(?<![\w.-]){re.escape(old)}(?![\w-])", lambda _: new, request)


def answered(text: str, offer: dict[str, Any]) -> str:
    """The request to run now that he has said which file he meant, or "" when his message says something else."""
    from app.save_reply import said_yes

    value = " ".join(str(text or "").split())
    near = (offer.get("near") or [""])[0]
    asked, name = str(offer.get("asked") or ""), str(offer.get("name") or "")
    if near and (said_yes(value) or re.fullmatch(
            r"(?i)(?:(?:yes|yep|yeah|ok(?:ay)?|oh|ah|right|sorry)[\s,.!]+)*(?:that(?:['’]s|\s+is)?\s+(?:the\s+)?(?:one|it|right|correct)|"
            r"that\s+one|correct|right|exactly|i\s+meant\s+that(?:\s+one)?|(?:copy|read|use|move|open|take|delete|do)\s+that(?:\s+one)?)"
            r"[\s.!]*", value)):
        return _renamed(asked, name, near)
    if len(value.split()) <= 8:
        said = value.lower()
        for other in offer.get("there") or []:
            if re.search(rf"(?<![\w.-]){re.escape(str(other).lower())}(?![\w-])", said):
                return _renamed(asked, name, str(other))
    return ""


def _close(wanted: str, names: Iterable[str]) -> tuple[str, ...]:
    """The names that could be a slip of the one he wrote; only the best when it stands out."""
    def plain(name: str) -> str:
        return re.sub(r"[\s_.-]+", " ", Path(name).stem.lower()).strip()

    want, suffix = plain(wanted), Path(wanted).suffix.lower()
    scored = []
    for name in names:
        have = plain(name)
        score = SequenceMatcher(None, want, have).ratio()
        if want and have and (have.startswith(want) or want.startswith(have)) and min(len(want), len(have)) >= 4:
            score = max(score, 0.85)                 # "march_invoices_final" for "march_invoices"
        if sorted(want.split()) == sorted(have.split()):
            score = 1.0                              # "summary q3" for "q3 summary", or the same name, other ending
        if Path(name).suffix.lower() != suffix:
            score -= 0.1
        if score >= 0.78:
            scored.append((score, name))
    scored.sort(key=lambda item: (-item[0], item[1].lower()))
    if len(scored) > 1 and scored[0][0] - scored[1][0] >= 0.08:
        scored = scored[:1]
    return tuple(name for _, name in scored)


def check(text: str, files: Any) -> Missing | None:
    """The first file the request needs that is not in the folder he named, or None when there is nothing to say.

    ``files`` is the file tools (app/tools/filesystem.py): their project folder, and where they may look."""
    value = " ".join(str(text or "").split())
    if not value or files is None or _MAY_BE_ABSENT.search(value) or re.search(r"(?i)https?://|www\.", value):
        return None
    base = Path(files.permissions.project_root)
    roots = [Path(item).resolve() for item in (*files.permissions.allowed_roots(), base)]
    for found in _FILE.finditer(value):
        if not _NEEDS_IT.search(value[:found.start()]):
            continue
        written = found.group(0).replace("\\", "/")
        folder, _, name = written.rpartition("/")
        if not folder:
            named = _FROM.match(value[found.end():])
            folder = named["folder"].replace("\\", "/").rstrip("/.") if named else ""
        if not folder or not name:
            continue
        if any(_MAKES.search(value[max(0, other.start() - 40):other.start()].rsplit(".", 1)[-1])
               for other in _FILE.finditer(value[:found.start()]) if other.group(0).replace("\\", "/").rsplit("/", 1)[-1].lower() == name.lower()):
            continue                                  # an earlier step of this request makes it
        try:
            place = (Path(folder) if Path(folder).is_absolute() else base / folder).resolve()
            if not any(place == item or item in place.parents for item in roots) or not place.is_dir():
                continue                              # not ours to look in, or the folder itself is elsewhere
            if (place / name).exists():
                continue
            files.permissions.validate_project_path(str(place / name))
            names = sorted((item.name for item in place.iterdir() if item.is_file()), key=str.lower)[:500]
            near = _close(name, names)
            if not near and files.find(name):
                continue                              # one of that very name is elsewhere: the file tools say where
        except (OSError, ValueError):
            continue
        from app.intent.local_files import local_file_request, local_work_request

        one_step = local_file_request(value) or {}
        work = local_work_request(value) or {}
        return Missing(name, folder, str(text), near, tuple(names),
                       read_only=one_step.get("file_operation") == "read" or bool(work.get("read_only")))
    return None
