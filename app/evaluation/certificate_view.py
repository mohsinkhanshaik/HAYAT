"""A tool's certificate entry in plain words, for the tools studio (2026-12-20).

The certificate (data/benchmarks/certification/certificate.json, written at release by app/evaluation/certification.py
and shipped with every build) records, for each tool, which checks ran and what they found: its inputs, who may run
it, what it did with the network refused, timing out, failing, changed or refused again, and how it fared live
through Tor. The tools studio showed a tool's configuration and recorded use, but not this, so "is this tool
verified?" had no answer where the tool is looked up. Nothing here runs a tool or changes the certificate.
"""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from app.config import PROJECT_ROOT

CERTIFICATE = PROJECT_ROOT / "data" / "benchmarks" / "certification" / "certificate.json"

VERDICTS = {
    "certified": "certified: every check it was given passed",
    "review": "for review: a check found something a person should look at",
    "failing": "failing: a check found a fault",
}
TIERS = {
    "PASSIVE": "passive (reads only; the background learner may run it on its own)",
    "ORDINARY": "ordinary (everyday, reversible; runs when you ask)",
    "EXTENDED": "extended (broader local reach, still recoverable; runs when you ask)",
    "HIGH_CONSEQUENCE": "high consequence (security, credentials, money, posting and sending; asks you each time)",
    "PROHIBITED": "prohibited (never runs)",
}
FAULT_WORDS = {"refused": "connection refused", "timeout": "timing out", "server_error": "server error",
               "changed_schema": "changed answer format", "refused_again": "refused again after recovering"}
OUTCOME_WORDS = {"unavailable": "said it was unavailable", "failed": "reported a failure",
                 "claimed_success": "reported success", "empty": "returned nothing", "works": "worked"}
LIVE_WORDS = {"works": "worked", "failed": "failed", "empty": "answered with nothing to report",
              "not_run": "not run", "crashed": "crashed"}

_lock = threading.Lock()
_cached: tuple[Path, int, int, dict[str, Any]] | None = None


def load(path: Path | None = None) -> dict[str, Any] | None:
    """The certificate, read once per change of the file; None when there is none or it cannot be read."""
    global _cached
    path = path or CERTIFICATE
    try:
        state = path.stat()
    except OSError:
        return None
    with _lock:
        if _cached and _cached[0] == path and _cached[1] == state.st_mtime_ns and _cached[2] == state.st_size:
            return _cached[3]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("tools"), dict):
        return None
    with _lock:
        _cached = (path, state.st_mtime_ns, state.st_size, data)
    return data


#: The callers the certificate tries (app/safety/authority.Principal), in the owner's words.
CALLERS = (("LOCAL_OWNER", "you at this computer"), ("REMOTE_OWNER", "you from a phone or another device"),
           ("BACKGROUND_LEARNER", "the background learner"))


def _who(authority: dict[str, Any]) -> str:
    ran = authority.get("ran") or {}
    words = ", ".join(label for name, label in CALLERS if ran.get(name)) or "nobody"
    refused = "refused" if ran.get("UNTRUSTED_EXTERNAL_CONTENT") is False else "NOT refused"
    return f"Runs for {words}; {refused} when instructions in a web page, message or file ask for it."


def describe(name: str, certificate: dict[str, Any] | None = None) -> list[str]:
    """The certificate's entry for one tool, as lines for the tools studio's Evidence tab."""
    data = certificate if certificate is not None else load()
    if data is None:
        return ["Certificate: none in this installation (it is written when a release is checked)."]
    entry = (data.get("tools") or {}).get(name)
    made = str(data.get("made_at") or "an unknown date")[:10]
    commit = str(data.get("commit") or "")[:7]
    if not isinstance(entry, dict):
        return [f"Certificate of {made}: this tool is newer than the certificate, so it has not been certified yet."]
    status = str(entry.get("status") or "unknown")
    lines = [f"Certificate of {made}" + (f" (code {commit})" if commit else "") + ": "
             + VERDICTS.get(status, status)]
    checked = list(entry.get("checked") or [])
    tier = entry.get("tier")
    if tier:
        lines.append("Permission tier: " + TIERS.get(str(tier), str(tier).lower()))
    if "admission" in checked:
        problems = entry.get("admission") or []
        lines.append("Inputs: wrong or missing arguments are refused before it runs." if not problems
                     else "Inputs: " + "; ".join(str(item)[:160] for item in problems[:3]))
    if "authority" in checked:
        lines.append(_who(entry.get("authority") or {}))
        problems = (entry.get("authority") or {}).get("problems") or []
        lines += ["Authority problem: " + str(item)[:200] for item in problems[:3]]
    loss = entry.get("network_loss") or {}
    if "network_loss" in checked and loss:
        outcomes = []
        for fault in ("refused", "timeout", "server_error", "changed_schema", "refused_again"):
            outcome = loss.get(fault) or {}
            if outcome:
                said = OUTCOME_WORDS.get(str(outcome.get("status")), str(outcome.get("status")))
                outcomes.append(f"{FAULT_WORDS[fault]}: {said}" + (" (crashed)" if outcome.get("crashed") else ""))
        lines.append("With the network cut, " + str(len(outcomes)) + " ways: " + "; ".join(outcomes) + ".")
        if any((loss.get(fault) or {}).get("status") == "claimed_success" for fault in loss):
            lines.append("  It reported success with no network. A tool that answers from this computer does that "
                         "rightly; the check cannot tell that from made-up data, so it stays for review.")
    live = entry.get("live") or {}
    if "live" in checked and live:
        seconds = live.get("seconds")
        lines.append("Live, through Tor: " + LIVE_WORDS.get(str(live.get("status")), str(live.get("status")))
                     + (f" in {seconds:.0f} s" if isinstance(seconds, (int, float)) and seconds >= 1 else "")
                     + (" (crashed)" if live.get("crashed") else "") + ".")
    if status != "certified":
        findings = [str(item) for item in entry.get("findings") or []]
        lines += ["Finding: " + item[:220] for item in findings[:4]]
        if len(findings) > 4:
            lines.append(f"… and {len(findings) - 4} more findings in the certificate.")
    if not checked:
        lines.append("No checks were recorded for it.")
    return lines
