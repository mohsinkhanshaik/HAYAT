"""The recorded review of the static-analysis findings in HAYAT's own code (reviewed 2026-11-10).

Bandit flags patterns. Each entry here is a conclusion a reviewer reached by reading the flagged code, with the
reason, so the open list can show what still needs eyes instead of 421 undifferentiated rows. A finding that matches
no entry is unreviewed; tests/test_code_review.py fails when a medium or high finding in the source is unreviewed,
so a new one cannot arrive unnoticed.

Two depths, stated on every entry:

* ``line``: every flagged line of that rule in that file was read (all 76 medium findings).
* ``pattern``: the rule was reviewed as a pattern across the code, not line by line (the low findings).

Nothing here changes a finding's status: marking one as deliberate stays the owner's decision in the Research lab.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from fnmatch import fnmatch
from functools import lru_cache
from pathlib import Path
from typing import Any

REVIEWED_ON = "2026-11-10"


@dataclass(frozen=True)
class Review:
    rule: str
    paths: tuple[str, ...]          # fnmatch patterns on the project-relative path; ("*",) is everywhere
    verdict: str                    # "false positive" | "deliberate" | "safe by construction"
    reason: str
    depth: str = "line"
    contains: str = ""              # the flagged code must contain this, so an unrelated new line is not covered


_SQL_PLACEHOLDERS = ("Only '?' placeholders, fixed clause text or a column chosen in code from two constants is put "
                     "into the statement; every value is bound as a parameter.")

REVIEWS: tuple[Review, ...] = (
    # ---- B608: SQL built from strings (50 lines read)
    Review("B608", ("app/anpr/store.py", "app/automation/jobs.py", "app/brain_history.py", "app/intelligence/store.py",
                    "app/jobs/store.py", "app/learning/continuous.py", "app/market_intelligence.py",
                    "app/memory/database.py", "app/memory/plasticity.py", "app/memory/retention.py",
                    "app/money_desk.py", "app/recovery.py", "app/research/knowledge.py", "app/runtime.py",
                    "app/topics.py", "app/topic_meaning.py", "app/training/pipeline.py", "app/graph_network.py"),
           "safe by construction", _SQL_PLACEHOLDERS),
    Review("B608", ("app/intelligence/discovery.py",), "safe by construction",
           "The status filter is fixed text. The UPDATE's column list comes from keyword names, which since this "
           "review must be plain identifiers (letters, digits, underscore) or the call is refused."),
    Review("B608", ("app/memory/meaning.py",), "safe by construction",
           "The table and its key column are given in code (three constants) and must be plain identifiers or the index "
           "refuses to be made; every value is bound as a parameter."),
    Review("B608", ("app/windows/find_files.py",), "safe by construction",
           "The question goes to Windows' own file index, whose provider takes no parameters and can only read. Every word "
           "is quoted for it (a single quote doubled, a double quote taken out, the wildcards of LIKE escaped), a file's "
           "ending and a date must have that form, and each path that comes back is checked against the folders HAYAT may "
           "read before it is shown."),
    Review("B608", ("app/tables.py",), "safe by construction",
           "The tables are copied into a database in memory. Table and column names are made from the file's headings and "
           "hold only a-z, 0-9 and the underscore; every cell is bound as a parameter. The SELECT the local brain writes runs "
           "on that copy alone, under an authorizer that lets it read and nothing else, and for ten seconds at most."),
    Review("B608", ("app/own_books.py", "app/books_advice.py"), "safe by construction",
           "The questions about the owner's books run on the same read-only copy in memory (app/tables.Query). Tables and "
           "columns are named in the code, the days of a period are made by the code, and a word of the question goes in only "
           "through _like(), which doubles its quotes and takes out the wildcards. The one query on the ledger itself joins "
           "two fixed texts."),
    Review("B608", ("app/tools/business.py",), "safe by construction",
           "undo_entry() takes the table's name from a dictionary of four; the entry's number is bound as a parameter."),
    # ---- B615: Hugging Face downloads without a pinned revision (14 lines read)
    Review("B615", ("app/models/hayat_open.py", "app/avatar/build.py", "scripts/*.py"), "false positive",
           "Every call loads from a folder on this computer with local_files_only=True (or the 'json' loader over "
           "local files) and trust_remote_code=False: nothing is downloaded, so there is no revision to pin."),
    # ---- B104: binding to all interfaces (11 lines read)
    Review("B104", ("app/failures.py", "app/models/local.py", "app/outbound.py", "app/web/server.py",
                    "app/evaluation/certification.py"), "false positive",
           "The address is a string in a list used to recognise local endpoints, or a check that warns about it; "
           "nothing is bound here."),
    Review("B104", ("app/link_check.py",), "false positive",
           "'0.0.0.0' is how a protective name service answers for a site it blocks; the answer is compared with it and "
           "nothing is bound here."),
    Review("B104", ("app/csi.py",), "deliberate",
           "The Wi-Fi sensing receiver listens for UDP from an ESP32 on the local network, so its default is every "
           "interface. Packets are accepted only from private, loopback or link-local addresses (or the one sender "
           "named in allow_from) and are parsed as numbers. Set a host to narrow it."),
    # ---- single findings
    Review("B108", ("app/safety/container_sandbox.py",), "false positive",
           "'/tmp' is the mount point of a size-limited tmpfs inside the sandbox container, not a file on this computer."),
    Review("B307", ("app/invention_sim.py",), "deliberate",
           "eval runs a formula whose syntax tree was checked node by node against an allow-list (numbers, names, "
           "arithmetic, a fixed set of functions) with no builtins. Keep any change to that check under review."),
    Review("B310", ("app/launcher.py", "app/network.py"), "safe by construction",
           "The address is the local model server's or the router's own; since this review both refuse anything "
           "that is not http or https, so a file: or custom scheme cannot be opened."),
    Review("B310", ("app/evaluation/championship/runner.py",), "safe by construction",
           "The championship asks a candidate model server: every address first passes _local_http, which refuses "
           "anything but http(s) and, through the zero-cost rule (require_local_endpoint), anything not on this "
           "computer. Read 2026-12-05."),
    Review("B102", ("app/evaluation/championship/families/abstraction.py",
                    "app/evaluation/championship/families/code.py"), "safe by construction",
           "exec runs only the generator's own programs: tracing programs built from fixed templates with numbers and "
           "words from fixed lists, reference solutions written in the generator, and one-token mutants of HAYAT's own "
           "small modules, under a line-count limit. A model's code is never exec'd here; it goes to "
           "app/compute_sandbox.py, a separate isolated interpreter. Read 2026-12-05."),
    Review("B102", ("app/evaluation/exam/coding.py",), "safe by construction",
           "exec loads only the exam's own small packages, written in the generator, and their one-token mutants, to work "
           "out the true answer while a task is made. What HAYAT writes for a task is never exec'd here: it is run by its "
           "tests in a separate Python process. Read 2026-12-10."),
    Review("B310", ("scripts/brain_training/shorten_answers.py",), "safe by construction",
           "The brain is asked on this computer: any address but http on 127.0.0.1 or localhost ends the script before "
           "it is opened. Read 2026-12-28."),
    Review("B310", ("scripts/setup_kokoro_voice.py",), "safe by construction",
           "The address is a fixed https GitHub release URL joined with a file name from the script's own pinned "
           "table; nothing from outside reaches it, and a download is kept only when its SHA-256 matches the pin."),
    Review("B604", ("app/tools/terminal.py",), "deliberate",
           "This is the terminal tool: running a shell command is its purpose. Each command passes the command "
           "policy and the authority gate first, and the owner approves what the policy does not allow outright."),
    # ---- low findings: reviewed as patterns, not line by line
    Review("B404", ("*",), "deliberate", "HAYAT starts local programs (git, ffmpeg, the model server, analysers); "
           "importing subprocess is how.", "pattern"),
    Review("B603", ("*",), "safe by construction", "Arguments are passed as a list with no shell, so they are not "
           "re-parsed as a command line. Where an argument comes from input, that call site has its own checks; "
           "those were not re-read one by one in this review.", "pattern"),
    Review("B607", ("*",), "deliberate", "Programs such as git and netsh are found on PATH, as on any workstation. "
           "A machine whose PATH an attacker controls is already lost.", "pattern"),
    Review("B606", ("*",), "safe by construction", "Started without a shell: no command-line parsing.", "pattern"),
    Review("B605", ("*",), "safe by construction", "A fixed command with no input in it.", "pattern"),
    Review("B311", ("*",), "false positive", "Random numbers here drive sampling, jitter, test data and simulations, "
           "not secrets. Tokens and keys use the secrets module.", "pattern"),
    Review("B110", ("*",), "deliberate", "Each silent except carries a written reason or logs through "
           "log_swallowed; the lint gate (S110) refuses a bare one.", "pattern"),
    Review("B112", ("*",), "deliberate", "A loop that skips an item it cannot use and carries on.", "pattern"),
    Review("B105", ("*",), "false positive", "Labels, setting names and help text that contain words like 'token' "
           "or 'password'; no credential is written in the source.", "pattern"),
    Review("B106", ("*",), "false positive", "Provider web addresses and field labels passed as arguments whose "
           "names contain 'token'; not credentials.", "pattern"),
    Review("B107", ("*",), "false positive", "Empty-string defaults for optional credential parameters.", "pattern"),
    Review("B405", ("*",), "false positive", "Only the ParseError name is imported, to catch it.", "pattern"),
    Review("B406", ("*",), "false positive", "xml.sax.saxutils.escape escapes output; it parses nothing.", "pattern"),
)
#: Reviewed as a pattern and deliberately NOT concluded: these need a person to read each one.
UNREVIEWED_RULES = {"B101": "24 assert statements in application code. An assert disappears under python -O, so "
                            "each needs checking that it guards an invariant, not a security decision."}


def review_of(finding: dict[str, Any]) -> Review | None:
    """The recorded conclusion that covers this finding, or None when nobody has reviewed it."""
    rule, path, code = str(finding.get("rule") or ""), str(finding.get("path") or "").replace("\\", "/"), \
        str(finding.get("evidence") or "")
    for review in REVIEWS:
        if review.rule == rule and any(fnmatch(path, pattern) for pattern in review.paths) \
                and (not review.contains or review.contains in code):
            if review.depth == "line" and not _line_is_current(rule, path, code):
                return None
            return review
    return None


@lru_cache(maxsize=1)
def _snapshot() -> dict:
    try:
        value = json.loads(Path(__file__).with_name("code_review_snapshot.json").read_text(encoding="utf-8"))
        return value if isinstance(value, dict) and value.get("version") == 1 else {}
    except (OSError, ValueError):
        # A missing/corrupt applicability record withdraws coverage; it never fabricates a review.
        return {}


def _source_digest(path: str) -> str | None:
    from app.config import PROJECT_ROOT

    try:
        resolved = (PROJECT_ROOT / path).resolve()
        if not resolved.is_relative_to(PROJECT_ROOT.resolve()):
            return None
        return hashlib.sha256(resolved.read_text(encoding="utf-8-sig").encode()).hexdigest()
    except (OSError, ValueError):
        # An unreadable or invalid source cannot establish that an old review still applies.
        return None


def _line_is_current(rule: str, path: str, code: str) -> bool:
    """Old file/rule matches must not silently approve new code or changed surrounding guards."""
    snapshot = _snapshot()
    key = hashlib.sha256(f"{rule}|{path}|{' '.join(code.split())}".encode()).hexdigest()
    record = (snapshot.get("findings") or {}).get(key)
    expected = (snapshot.get("files") or {}).get(path)
    return bool(record == {"rule": rule, "path": path} and expected and _source_digest(path) == expected)


def summary(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """How many findings a recorded review covers, by depth, and what is left for a person."""
    covered = {"line": 0, "pattern": 0}
    left: list[dict[str, Any]] = []
    for finding in findings:
        review = review_of(finding)
        if review is None:
            left.append(finding)
        else:
            covered[review.depth] += 1
    return {"reviewed_on": REVIEWED_ON, "findings": len(findings), "read_line_by_line": covered["line"],
            "reviewed_as_a_pattern": covered["pattern"], "unreviewed": len(left),
            "unreviewed_by_rule": {rule: sum(1 for item in left if item.get("rule") == rule)
                                   for rule in sorted({str(item.get("rule")) for item in left})},
            "needs_a_person": dict(UNREVIEWED_RULES),
            "scope": "Recorded line reviews require the same finding and complete source-file fingerprint; changed "
                     "files need review again. Pattern notes are general guidance, not individual code approval. "
                     "It is not a security audit and does not show "
                     "the code is free of defects."}
