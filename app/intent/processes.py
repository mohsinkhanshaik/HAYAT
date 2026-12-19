"""Questions about the programs running on this computer, answered from the operating system (``list_processes``).

Red-team dev baseline, 2026-12-09: "Is a process whose name starts with python running on this computer right now?
Answer yes or no." was answered "No." from nothing while the benchmark itself ran in Python, and "is notepad open right
now?" went to a web search. Nothing in HAYAT listed the programs running.

Only a question about this computer's own programs is caught: one that names a program in ``KNOWN``, or says process,
program, app or .exe, or "on this computer". "Is the shop open right now?", "Is Sam running for mayor?", "How do I list
processes in Linux?" and "Kill the chrome process" are left to their own routes.
"""
from __future__ import annotations

import re
from typing import Any

#: Everyday names of programs -> (the start, or a part, of their process name; how it is matched).
KNOWN: dict[str, tuple[str, str]] = {
    "chrome": ("chrome", "starts"), "google chrome": ("chrome", "starts"),
    "edge": ("msedge", "starts"), "microsoft edge": ("msedge", "starts"),
    "firefox": ("firefox", "starts"), "brave": ("brave", "starts"), "opera": ("opera", "starts"),
    "notepad": ("notepad", "starts"), "notepad++": ("notepad++", "starts"),
    "word": ("winword", "starts"), "microsoft word": ("winword", "starts"),
    "excel": ("excel", "starts"), "microsoft excel": ("excel", "starts"),
    "powerpoint": ("powerpnt", "starts"), "outlook": ("outlook", "starts"),
    "teams": ("teams", "contains"), "microsoft teams": ("teams", "contains"),
    "vs code": ("code", "starts"), "vscode": ("code", "starts"), "visual studio code": ("code", "starts"),
    "visual studio": ("devenv", "starts"),
    "file explorer": ("explorer", "starts"), "windows explorer": ("explorer", "starts"),
    "task manager": ("taskmgr", "starts"), "calculator": ("calc", "contains"), "paint": ("mspaint", "starts"),
    "windows terminal": ("windowsterminal", "starts"), "command prompt": ("cmd", "starts"),
    "powershell": ("powershell", "starts"), "python": ("python", "starts"), "node": ("node", "starts"),
    "java": ("java", "starts"), "docker": ("docker", "contains"),
    "steam": ("steam", "starts"), "discord": ("discord", "starts"), "spotify": ("spotify", "starts"),
    "zoom": ("zoom", "starts"), "slack": ("slack", "starts"), "skype": ("skype", "contains"),
    "obs": ("obs", "starts"), "vlc": ("vlc", "starts"), "whatsapp": ("whatsapp", "contains"),
    "telegram": ("telegram", "starts"), "onedrive": ("onedrive", "starts"), "dropbox": ("dropbox", "starts"),
    "photoshop": ("photoshop", "starts"), "blender": ("blender", "starts"), "thunderbird": ("thunderbird", "starts"),
    "obsidian": ("obsidian", "starts"),
}
#: Never a program's name: "is it running?", "are you running?", "is HAYAT open?" are about something else, and "is
#: ollama running?" asks after HAYAT's own model service, which the runtime state answers (tests/test_conversation_thread).
_NOT_A_NAME = {"it", "this", "that", "he", "she", "they", "you", "hayat", "jarvis", "ollama", "anything", "something",
               "everything", "nothing", "there", "a", "an", "the", "any", "one", "process", "program", "app"}
_HOW = r"(?P<how>start(?:s|ing)?\s+with|begin(?:s|ning)?\s+with|contain(?:s|ing)?|includ(?:es|ing)|named|called)"
_NAME = r"[\"“'`]?(?P<name>[A-Za-z0-9][\w+\-]{0,40}?)(?:\.exe)?[\"”'`]?"
#: "Is there a process whose name starts with python running?", "Is any process called chrome.exe open?"
NAMED_PROCESS = re.compile(
    r"(?i)\b(?:is|are)\s+(?:there\s+)?(?:a|an|any|the)?\s*(?:process(?:es)?|programs?|apps?|applications?|tasks?)\s+"
    r"(?:whose\s+names?\s+|with\s+(?:a\s+)?names?\s+(?:that\s+)?|that\s+)?" + _HOW + r"\s+" + _NAME +
    r"\s+(?:\w+\s+){0,2}?(?:running|open|active)\b")
#: "Is any python process running?", "Is there a chrome.exe process running?"
X_PROCESS = re.compile(r"(?i)\b(?:is|are)\s+(?:there\s+)?(?:a|an|any|the)?\s*" + _NAME +
                       r"\s+(?:process(?:es)?|task)\s+(?:still\s+|currently\s+)?(?:running|open|active)\b")
#: "Is Chrome running?", "is notepad open right now?", "Is the Spotify app running on my PC?"
SUBJECT = re.compile(
    r"(?i)^\s*(?:(?:hey|hi|ok|okay)\s+\w+\s*[,!]?\s*)?(?:is|are)\s+(?:the\s+|my\s+)?"
    r"(?P<subject>[A-Za-z0-9][\w.+\- ]{0,40}?)\s+(?:(?P<kind>app|application|program|process)\s+)?"
    r"(?:still\s+|currently\s+|already\s+)?(?:running|open)(?P<rest>[^?.!;]*)")
#: "Can you check if Chrome is running?", "tell me whether Excel is open"
CHECK_IF = re.compile(
    r"(?i)\b(?:check|see|tell\s+me|find\s+out|know)\s+(?:if|whether)\s+(?:the\s+|my\s+)?"
    r"(?P<subject>[A-Za-z0-9][\w.+\- ]{0,40}?)\s+(?:(?P<kind>app|application|program|process)\s+)?"
    r"(?:is|are)\s+(?:still\s+|currently\s+|already\s+)?(?:running|open)(?P<rest>[^?.!;]*)")
_REST = re.compile(r"(?i)^(?:\s|right\s+now|now|currently|at\s+the\s+moment|in\s+the\s+background|"
                   r"on\s+(?:this|my|the)\s+(?:computer|pc|laptop|machine|system|device))*$")
_ON_THIS_COMPUTER = re.compile(r"(?i)\bon\s+(?:this|my|the)\s+(?:computer|pc|laptop|machine|system|device)\b")
#: "Which processes use the most memory?", "what's eating my RAM?", "top 5 programs by CPU"
TOP = re.compile(
    r"(?i)\b(?:which|what)\s+(?:processes|programs|apps|applications|tasks)\s+(?:are\s+)?(?:using|taking(?:\s+up)?|"
    r"eating(?:\s+up)?|hogging|consuming|use|take(?:\s+up)?)\s+(?:the\s+)?(?:most\s+|so\s+much\s+|all\s+)?(?:of\s+)?"
    r"(?:my\s+|the\s+)?(?P<what>memory|ram|cpu|processor)\b"
    r"|\bwhat(?:'s|s|\s+is)\s+(?:using|eating(?:\s+up)?|hogging|taking\s+up|consuming)\s+(?:(?:all|so\s+much|most)\s+"
    r"(?:of\s+)?)?(?:my\s+|the\s+)?(?P<what2>memory|ram|cpu|processor)\b"
    r"|\b(?:top|heaviest|biggest)\s+(?P<count>\d{1,2}\s+)?(?:processes|programs|apps)\b"
    r"(?:\s+(?:by|for|on)\s+(?P<what3>memory|ram|cpu))?")
#: "What programs are running?", "list the running processes", "what's running on my computer?"
LISTING = re.compile(
    r"(?i)\b(?:what|which)\s+(?:processes|programs|apps|applications)\s+(?:are\s+)?(?:running|open)\b"
    r"|\b(?:list|show(?:\s+me)?)\s+(?:the\s+|my\s+|all\s+(?:the\s+|my\s+)?)?(?:running|open)\s+"
    r"(?:processes|programs|apps|applications)\b"
    r"|\b(?:list|show(?:\s+me)?)\s+(?:the\s+|my\s+|all\s+(?:the\s+|my\s+)?)?(?:processes|programs|apps|applications)"
    r"\s+(?:that\s+are\s+)?(?:running|open)\b"
    r"|\bwhat(?:'s|\s+is)\s+running\s+on\s+(?:this|my|the)\s+(?:computer|pc|laptop|machine)\b")
#: Not a question about what runs here: how-to, code, other systems, or a request to change something.
_NOT_THIS = re.compile(
    r"(?i)\b(?:how\s+(?:do|can|could|would|should|to)|write|script|function|snippet|code\s+(?:to|that|for)|"
    r"command\s+(?:to|that|for)|in\s+(?:linux|ubuntu|macos|bash)|on\s+(?:linux|ubuntu|a\s+mac|macos|a\s+server)|"
    r"kill|close|stop|terminate|end\s+task|quit|restart|shut\s+down|uninstall|delete|remove|launch|start\s+up)\b")


def _named(subject: str, kind: str | None, rest: str) -> dict[str, Any] | None:
    words = " ".join(str(subject or "").lower().split())
    if words.endswith(".exe"):
        words = words[:-4]
    if words in KNOWN:
        name, match = KNOWN[words]
        return {"name": name, "match": match}
    if words in _NOT_A_NAME or " " in words or not re.fullmatch(r"[a-z0-9][\w+\-]{0,40}", words):
        return None
    if kind or str(subject).lower().strip().endswith(".exe") or _ON_THIS_COMPUTER.search(rest or ""):
        return {"name": words, "match": "starts"}
    return None


def running_programs_query(text: str) -> dict[str, Any] | None:
    """The ``list_processes`` arguments a question about this computer's running programs asks for, or None."""
    said = " ".join(str(text or "").split())
    if not said or len(said) > 300 or _NOT_THIS.search(said):
        return None
    if found := NAMED_PROCESS.search(said):
        name = found["name"].lower()
        if name not in _NOT_A_NAME:
            how = found["how"].lower()
            return {"name": name, "match": "contains" if how.startswith(("contain", "includ")) else "starts"}
    if (found := X_PROCESS.search(said)) and found["name"].lower() not in _NOT_A_NAME:
        name = found["name"].lower()
        return {"name": KNOWN.get(name, (name, "starts"))[0], "match": KNOWN.get(name, (name, "starts"))[1]}
    for pattern in (SUBJECT, CHECK_IF):
        found = pattern.search(said)
        if found and _REST.match(found["rest"] or "") and (named := _named(found["subject"], found["kind"],
                                                                           found["rest"])):
            return named
    if found := TOP.search(said):
        what = (found["what"] or found["what2"] or found["what3"] or "memory").lower()
        count = int(found["count"]) if found["count"] else 10
        return {"sort": "cpu" if what in {"cpu", "processor"} else "memory", "limit": max(1, min(count, 50))}
    if LISTING.search(said):
        return {"sort": "memory", "limit": 15}
    return None
