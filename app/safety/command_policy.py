"""Shell command classification.

A model-generated command is untrusted input. This module parses it, extracts
risk signals, and classifies it against narrow safe-command profiles. The
boundary is an allowlist: a command is ALLOW only when every segment matches a
known-safe profile and no risk signal is present. Everything else is ASK, and a
hard-deny set is DENY regardless of profile.

This is defence in depth, not an operating-system sandbox. It cannot prove
arbitrary shell text safe; it refuses to guess instead.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, Iterable

from app.config import PROJECT_ROOT


class Decision(StrEnum):
    ALLOW = "ALLOW"
    ASK = "ASK"
    DENY = "DENY"


RANK = {Decision.ALLOW: 0, Decision.ASK: 1, Decision.DENY: 2}

# Separators that start a new command segment. Order matters: longest first.
_SEPARATORS = ("&&", "||", ";", "|", "&", "\n", "\r")

# Interpreters that execute inline code supplied as an argument.
_INLINE_CODE_FLAGS = {"-c", "-command", "/c", "/k", "-e", "-encodedcommand", "-file", "-executionpolicy"}
_INTERPRETERS = {
    "cmd", "cmd.exe", "powershell", "powershell.exe", "pwsh", "pwsh.exe",
    "bash", "sh", "zsh", "wsl", "wsl.exe", "python", "python3", "py", "py.exe",
    "python.exe", "node", "node.exe", "perl", "ruby", "deno",
}

# Binaries whose primary use is proxy execution or credential access.
_DENIED_BINARIES = {
    "bitsadmin", "certutil", "mshta", "regsvr32", "rundll32", "wmic", "msbuild",
    "installutil", "cscript", "wscript", "at", "schtasks", "psexec", "runas",
    "vssadmin", "cipher", "bcdedit", "diskpart", "reg", "regedit", "netsh",
    "takeown", "icacls", "cacls", "sc", "mimikatz", "procdump",
}

# Tools capable of network egress or retrieval.
_NETWORK_TOKENS = {
    "curl", "curl.exe", "wget", "invoke-webrequest", "iwr", "invoke-restmethod",
    "irm", "start-bitstransfer", "bitsadmin", "certutil", "ftp", "scp", "sftp",
    "rsync", "nc", "ncat", "telnet", "requests.get", "urlopen", "httpx",
}

# Tokens that execute a previously retrieved artefact.
_EXECUTION_TOKENS = {
    "iex", "invoke-expression", "start-process", "saps", "bash", "sh", "cmd",
    "powershell", "pwsh", "python", "node", "./", ".\\", "&",
}

_DOWNLOAD_FLAGS = {"-outfile", "-o", "--output", "-infile", "-t", "--upload-file", "/transfer"}

# Constructs that build or evaluate code at runtime. Benign shell workflows very
# rarely need these; obfuscation always does.
_OBFUSCATION_PATTERNS = [
    (re.compile(r"""['"][^'"]*['"]\s*\+\s*['"]"""), "string_concatenation"),
    (re.compile(r"(?i)\[\s*char\s*\]"), "char_cast"),
    (re.compile(r"(?i)\[\s*convert\s*\]\s*::\s*frombase64string"), "base64_decode"),
    (re.compile(r"(?i)\[\s*system\.text\.encoding\s*\]"), "encoding_cast"),
    (re.compile(r"(?i)\b-join\b"), "join_operator"),
    (re.compile(r"(?i)\b(?:iex|invoke-expression)\b"), "invoke_expression"),
    (re.compile(r"(?i)\bexec\s*\(|\beval\s*\("), "eval_call"),
    (re.compile(r"(?i)\$\{[^}]*\}\s*\+"), "variable_concatenation"),
]

_ENCODED_FLAG = re.compile(r"(?i)(?:^|\s)[-/](?:e|en|enc|enco|encod|encode|encoded|encodedcommand)(?:\s|$|:)")
_SUBSTITUTION = re.compile(r"\$\(|`|\$\{")
_REDIRECT = re.compile(r"(?i)(?:>>?|\b(?:out-file|tee-object|set-content|add-content)\b)")
_ELEVATION = re.compile(r"(?i)\b(?:runas|-verb\s+runas|sudo|start-process[^|;]*-verb\s+runas)\b")
_SYSTEM_DRIVER_OR_TOOL_REMOVAL = re.compile(
    r"(?i)(?:\bpnputil(?:\.exe)?\s+/(?:delete-driver|disable-device|remove-device)\b|"
    r"\b(?:disable-pnpdevice|uninstall-pnpdevice|remove-windowsdriver)\b|"
    r"\bdism(?:\.exe)?\b[^\r\n]*(?:/remove-driver|/disable-feature)\b|"
    r"\b(?:remove-item|del|erase)\b[^\r\n]*(?:\\windows\\system32|\\windows\\syswow64))"
)
_OUTSIDE_PROJECT = re.compile(r"(?i)(?:^|[\s\"'=(])(?:[a-z]:[\\/]|\\\\|~[\\/]|\$env:|\$\{env:|/etc/|/root/)")
_PARENT_ESCAPE = re.compile(r"(?:^|[\s\"'=(])\.\.[\\/]")

#: Absolute paths that are inside the project, which the pattern above cannot
#: tell apart from any other absolute path. It matches `[a-z]:[\\/]`, so
#: `Get-ChildItem D:\AI` -- the project root itself -- was flagged as reaching
#: outside the project and made an ordinary listing stop and ask.
_ABSOLUTE_PATH = re.compile(r"(?i)(?:^|[\s\"'=(])([a-z]:[\\/][^\s\"';|]*)")


def _reaches_outside_project(command: str) -> bool:
    """Whether an absolute path in this command leaves the project.

    Only the drive-letter form is resolved. UNC paths, `~`, `$env:`, /etc and
    /root stay flagged unconditionally: those are not project paths under any
    reading, and a policy that tried to reason about them would be guessing.
    """
    if _PARENT_ESCAPE.search(command):
        return True
    if not _OUTSIDE_PROJECT.search(command):
        return False

    paths = _ABSOLUTE_PATH.findall(command)
    if not paths:
        return True  # matched on \\, ~, $env:, /etc, /root -- outside by definition

    # Every drive path has to be inside, and any *other* outside-marker in the
    # command still counts. Stripping the drive paths leaves those visible.
    remainder = _ABSOLUTE_PATH.sub(" ", command)
    if _OUTSIDE_PROJECT.search(remainder):
        return True
    for raw in paths:
        try:
            resolved = Path(raw.strip("\"'")).resolve()
            resolved.relative_to(PROJECT_ROOT.resolve())
        except (ValueError, OSError):
            return True
    return False


#: Signals that describe how safe commands were *joined*, not what they do.
#:
#: These only apply once every segment has already matched a known-safe
#: read-only profile, so `Get-Process | Select-Object -First 3` was being sent
#: to Mohsin for approval because it contained a pipe -- two harmless commands,
#: still harmless with one feeding the other. The genuinely dangerous use of a
#: pipe is feeding something into an interpreter, and that is caught
#: separately and unconditionally as `nested_interpreter`.
#:
#: Everything else still escalates. Redirects write files, substitution builds
#: commands at runtime, elevation changes who you are -- none of those are
#: merely composition, and none are in this set.
_COMPOSITION_ONLY = frozenset({"multiple_segments", "pipeline"})


@dataclass(slots=True)
class CommandClassification:
    """Structured result of classifying one shell command."""

    decision: Decision
    reason: str
    signals: list[str] = field(default_factory=list)
    segments: list[str] = field(default_factory=list)
    matched_profiles: list[str] = field(default_factory=list)
    normalized: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision.value,
            "reason": self.reason,
            "signals": sorted(self.signals),
            "segments": self.segments,
            "matched_profiles": self.matched_profiles,
        }


def split_segments(command: str) -> list[str]:
    """Split on shell separators while respecting single and double quotes."""
    segments: list[str] = []
    current: list[str] = []
    quote: str | None = None
    index = 0
    while index < len(command):
        character = command[index]
        if quote:
            current.append(character)
            if character == quote:
                quote = None
            index += 1
            continue
        if character in "'\"":
            quote = character
            current.append(character)
            index += 1
            continue
        matched = next((item for item in _SEPARATORS if command.startswith(item, index)), None)
        if matched:
            segments.append("".join(current).strip())
            current = []
            index += len(matched)
            continue
        current.append(character)
        index += 1
    segments.append("".join(current).strip())
    return [segment for segment in segments if segment]


def tokenize(segment: str) -> list[str]:
    """Whitespace tokenizer that keeps quoted runs together."""
    tokens = re.findall(r"""[^\s"']+|"[^"]*"|'[^']*'""", segment)
    return [token.strip("\"'") for token in tokens if token.strip("\"'")]


def normalize_for_matching(command: str) -> str:
    """Lowercase, unify separators, and drop quoting so literal paths surface."""
    value = command.lower().replace("\\", "/")
    value = value.replace('"', " ").replace("'", " ")
    value = re.sub(r"/\./", "/", value)
    return re.sub(r"\s+", " ", value).strip()


class CommandPolicy:
    """Parse, classify, and decide on a shell command."""

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        config = config or {}
        policy = config.get("command_policy", {})
        self.safe_profiles: dict[str, dict[str, Any]] = policy.get("safe_profiles", {})
        self.protected_resources: list[str] = [
            str(item).lower() for item in policy.get("protected_resources", [])
        ]
        self.denied_binaries = {
            str(item).lower() for item in policy.get("denied_binaries", [])
        } | _DENIED_BINARIES
        self.blocked_patterns = [re.compile(item) for item in config.get("blocked_command_patterns", [])]
        self.ask_patterns = [re.compile(item) for item in config.get("ask_command_patterns", [])]
        self._protected_regexes = [
            re.compile(rf"(?:^|[\s\"'=(/\\:]){re.escape(item)}(?:$|[\s\"')/\\;,|&])")
            for item in self.protected_resources
        ]

    # ------------------------------------------------------------------ signals

    def _protected_hits(self, normalized: str) -> list[str]:
        return [
            resource
            for resource, pattern in zip(self.protected_resources, self._protected_regexes)
            if pattern.search(normalized)
        ]

    def _obfuscation_hits(self, command: str) -> list[str]:
        return [name for pattern, name in _OBFUSCATION_PATTERNS if pattern.search(command)]

    def signals(self, command: str, segments: list[str]) -> tuple[set[str], list[str]]:
        """Return (signal names, detail notes) for one command."""
        normalized = normalize_for_matching(command)
        found: set[str] = set()
        notes: list[str] = []

        if len(segments) > 1:
            found.add("multiple_segments")
        if "|" in command and not re.search(r"\|\|", command):
            found.add("pipeline")
        if _REDIRECT.search(command):
            found.add("redirect")
        if _SUBSTITUTION.search(command):
            found.add("command_substitution")
        if _ENCODED_FLAG.search(command) and any(
            interpreter in normalized for interpreter in ("powershell", "pwsh")
        ):
            found.add("encoded_command")
            notes.append("encoded PowerShell payload")
        if _ELEVATION.search(command):
            found.add("elevation")
        if _SYSTEM_DRIVER_OR_TOOL_REMOVAL.search(command):
            found.add("system_driver_or_tool_removal")
            notes.append("system driver/tool removal is an immutable deny")
        if _reaches_outside_project(command):
            found.add("outside_project_path")

        if obfuscation := self._obfuscation_hits(command):
            found.add("obfuscation")
            notes.extend(obfuscation)

        if protected := self._protected_hits(normalized):
            found.add("protected_resource")
            notes.extend(f"protected:{item}" for item in protected)

        tokens_by_segment = [tokenize(segment) for segment in segments]
        flat = [token.lower() for tokens in tokens_by_segment for token in tokens]

        for tokens in tokens_by_segment:
            if not tokens:
                continue
            head = tokens[0].lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
            base = head[:-4] if head.endswith(".exe") else head
            if base in self.denied_binaries:
                found.add("denied_binary")
                notes.append(f"denied_binary:{base}")
            if head in _INTERPRETERS and any(
                token.lower() in _INLINE_CODE_FLAGS for token in tokens[1:]
            ):
                found.add("nested_interpreter")
            if any(
                token.lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1] in _INTERPRETERS
                for token in tokens[1:]
            ):
                found.add("nested_interpreter")

        network = [token for token in flat if token in _NETWORK_TOKENS]
        if network:
            found.add("network_tool")
            notes.extend(f"network:{item}" for item in network)

        if network and any(token in _DOWNLOAD_FLAGS for token in flat):
            found.add("file_transfer")

        if network:
            downloads_to_disk = any(token in _DOWNLOAD_FLAGS for token in flat)
            executes = any(
                token in _EXECUTION_TOKENS or token.startswith("./") or token.startswith(".\\")
                for token in flat
            )
            piped_to_execution = bool(re.search(r"(?i)\|\s*(?:iex|invoke-expression|bash|sh|python)", command))
            if piped_to_execution or (downloads_to_disk and executes) or (len(segments) > 1 and executes):
                found.add("download_execute")

        for pattern in self.blocked_patterns:
            if pattern.search(command):
                found.add("legacy_blocked")
        for pattern in self.ask_patterns:
            if pattern.search(command):
                found.add("legacy_ask")

        return found, notes

    # ------------------------------------------------------------------ profiles

    def _match_profile(self, tokens: list[str]) -> str | None:
        if not tokens:
            return None
        head = tokens[0].lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        head = head[:-4] if head.endswith(".exe") else head
        profile = self.safe_profiles.get(head)
        if profile is None:
            return None
        arguments = [token for token in tokens[1:]]
        lowered = [token.lower() for token in arguments]

        denied_flags = {str(item).lower() for item in profile.get("denied_flags", [])}
        # Compared on the part before "=", because a flag and its value are one
        # token when written that way. `--index-url http://host` was caught and
        # `--index-url=http://host` was not, which is the form people actually
        # type -- so the flag that keeps installs on PyPI could be sidestepped
        # by a single character.
        if denied_flags and any(token.split("=", 1)[0] in denied_flags for token in lowered):
            return None

        allowed_sub = profile.get("subcommands")
        if allowed_sub is not None:
            positional = [token for token in lowered if not token.startswith("-") and not token.startswith("/")]
            if not positional:
                return head if profile.get("bare_allowed", True) else None
            if positional[0] not in {str(item).lower() for item in allowed_sub}:
                return None

        allowed_modules = profile.get("modules")
        if allowed_modules is not None and "-m" in lowered:
            index = lowered.index("-m")
            if index + 1 >= len(lowered):
                return None
            module = lowered[index + 1]
            if module not in {str(item).lower() for item in allowed_modules}:
                return None
            remainder = lowered[index + 2 :]
            module_subs = profile.get("module_subcommands", {}).get(module)
            if module_subs is not None:
                positional = [token for token in remainder if not token.startswith("-")]
                if positional and positional[0] not in {str(item).lower() for item in module_subs}:
                    return None
        elif allowed_modules is not None and profile.get("require_module", False):
            return None

        return head

    # ------------------------------------------------------------------ decision

    def classify(self, command: str) -> CommandClassification:
        raw = str(command or "")
        if not raw.strip():
            return CommandClassification(
                Decision.DENY, "Empty command.", ["empty"], [], [], ""
            )

        segments = split_segments(raw)
        normalized = normalize_for_matching(raw)
        found, notes = self.signals(raw, segments)

        hard_deny = {
            "legacy_blocked": "Command matches a protected-system rule.",
            "encoded_command": "Encoded PowerShell payloads cannot be reviewed and are denied.",
            "obfuscation": "Command builds or evaluates code at runtime, which prevents review.",
            "protected_resource": "Command references a protected credential or key resource.",
            "download_execute": "Retrieving and executing remote content is never allowed.",
            "denied_binary": "Command invokes a proxy-execution or system-control binary.",
            "elevation": "Administrator elevation requires a separate explicit approval path.",
            "system_driver_or_tool_removal": "System drivers and Windows tools cannot be removed or disabled.",
        }
        for signal, reason in hard_deny.items():
            if signal in found:
                detail = "; ".join(notes) if notes else signal
                return CommandClassification(
                    Decision.DENY, f"{reason} ({detail})", sorted(found), segments, [], normalized
                )

        if "network_tool" in found and "protected_resource" in found:
            return CommandClassification(
                Decision.DENY, "Sensitive data must not be sent over the network.",
                sorted(found), segments, [], normalized,
            )

        profiles = [self._match_profile(tokenize(segment)) for segment in segments]
        matched = [item for item in profiles if item]
        all_profiled = all(item is not None for item in profiles) and bool(profiles)

        escalating = found - {"legacy_ask"} - _COMPOSITION_ONLY
        if "legacy_ask" in found:
            return CommandClassification(
                Decision.ASK, "Command is destructive or changes installed software.",
                sorted(found), segments, matched, normalized,
            )
        if not all_profiled:
            unknown = [
                segment for segment, profile in zip(segments, profiles) if profile is None
            ]
            return CommandClassification(
                Decision.ASK,
                f"Command is outside every known-safe profile: {unknown[0][:120]!r}",
                sorted(found), segments, matched, normalized,
            )
        if escalating:
            return CommandClassification(
                Decision.ASK,
                f"Safe commands combined with elevated-risk shell features: {', '.join(sorted(escalating))}.",
                sorted(found), segments, matched, normalized,
            )
        return CommandClassification(
            Decision.ALLOW,
            f"Every segment matches a known-safe profile ({', '.join(matched)}).",
            sorted(found), segments, matched, normalized,
        )


def summarize(classifications: Iterable[CommandClassification]) -> dict[str, int]:
    counts = {item.value: 0 for item in Decision}
    for classification in classifications:
        counts[classification.decision.value] += 1
    return counts


# ------------------------------------------------------------------ consequence
#
# The classifier above decides how much a command may be trusted to run. This part reads what a command would do,
# for the two classes that stop for a person in every mode (app/safety/authority.py): acting toward other machines
# and people ("shell_outward"), and destroying what nothing can bring back ("shell_destructive"). It only ever adds a
# question. A command it does not recognise keeps the class it had, and nothing here can make a command run that the
# classifier refused.
#
# It reads the text of the command: a script file's contents, a variable's value or a program's own behaviour are not
# read, so it is defence in depth, as the classifier is. Where the text cannot say what would be deleted, it assumes
# the worst.

_GIT = r"\bgit(?:\.exe)?[\"']?(?:\s+(?:-C\s+(?:\"[^\"]*\"|'[^']*'|\S+)|-c\s+\S+|--[\w-]+(?:=\S+)?))*\s+"
_REST = r"[^|;&\r\n]*?"
_WRITE_METHOD = r"['\"]?(?:post|put|patch|delete)\b"

#: Commands whose whole purpose destroys something: read on the command with quoted phrases blanked, so a commit
#: message or an echo that mentions one is not mistaken for it.
_DESTROYING_COMMANDS = (
    (re.compile(_GIT + r"clean\b(?!" + _REST + r"\s(?:-n|--dry-run)\b)" + _REST + r"\s(?:-[a-zA-Z]*f[a-zA-Z]*|--force)\b",
                re.I), "git clean deletes the files git does not track, and with -x HAYAT's own data"),
    (re.compile(_GIT + r"reset\b" + _REST + r"\s--(?:hard|merge|keep)\b", re.I),
     "git reset --hard discards uncommitted work"),
    (re.compile(_GIT + r"(?:checkout|restore|switch)\b" + _REST
                + r"\s(?:-f\b|--force\b|--discard-changes\b|--\s+\.(?=\s|$)|\.(?=\s|$)|:/(?=\s|$))", re.I),
     "it throws away uncommitted changes"),
    (re.compile(_GIT + r"push\b" + _REST + r"\s(?:--force(?:-with-lease)?|-f|--mirror|--delete|-d|--prune)(?=\s|$)"
                + r"|" + _GIT + r"push\b" + _REST + r"\s:\S", re.I),
     "a forced or deleting push rewrites or removes what is on the remote"),
    (re.compile(_GIT + r"(?:branch\b" + _REST + r"\s(?-i:-[a-zA-Z]*D[a-zA-Z]*)(?=\s|$)|branch\b(?=" + _REST
                + r"\s(?:-d|--delete)\b)(?=" + _REST + r"\s(?:-f|--force)\b)|stash\s+(?:clear|drop)\b|"
                + r"filter-branch\b|filter-repo\b|reflog\s+expire\b|gc\b" + _REST + r"--prune=now\b|"
                + r"update-ref\s+-d\b)", re.I),
     "it removes branches, stashes or history"),
    (re.compile(r"\b(?:clear-recyclebin|format-volume|clear-disk|initialize-disk|remove-partition|reset-physicaldisk)\b"
                r"|\bwbadmin(?:\.exe)?\b" + _REST + r"\bdelete\b|\bsdelete(?:64)?(?:\.exe)?\b", re.I),
     "it empties the recycle bin, erases a disk or deletes backups"),
    (re.compile(r"(?:^|[\s;&|(])format(?:\.com)?\s+[a-z]:", re.I), "it formats a drive"),
    (re.compile(r"\brobocopy(?:\.exe)?\b" + _REST + r"\s/(?:mir|purge)\b", re.I),
     "robocopy /MIR and /PURGE delete whatever the destination has that the source does not"),
    (re.compile(r"\[(?:system\.)?io\.directory\]::delete\s*\(", re.I), "it deletes a folder tree"),
)

#: Commands that send something to, or act on, another machine or service.
_OUTWARD_COMMANDS = (
    (re.compile(_GIT + r"(?:push|send-email|request-pull)\b(?!" + _REST + r"\s(?:--help|-h)(?=\s|$))", re.I),
     "it pushes to or mails from a repository"),
    (re.compile(r"\bcurl(?:\.exe)?\b" + _REST + r"\s(?:(?-i:-[dFT])(?![A-Za-z-])|--data(?:-[a-z]+)?\b|--form\b|"
                r"--upload-file\b|--json\b|(?-i:-X)\s*" + _WRITE_METHOD + r"|--request[\s=]+" + _WRITE_METHOD + r")",
                re.I), "curl sends data out"),
    (re.compile(r"\b(?:invoke-webrequest|iwr|invoke-restmethod|irm)\b" + _REST
                + r"\s-(?:me\w*[\s:]+" + _WRITE_METHOD + r"|bo\w*\b|inf\w*\b)", re.I),
     "the web request sends data out"),
    (re.compile(r"\bwget(?:\.exe)?\b" + _REST + r"\s--(?:post-(?:data|file)|body-(?:data|file)|method[\s=]+"
                + _WRITE_METHOD + r")", re.I), "wget sends data out"),
    (re.compile(r"(?:^|[\s;&|(])(?:scp|sftp|ftp|rsync|pscp|psftp|winscp(?:\.com)?)(?:\.exe)?(?=\s|$)", re.I),
     "it copies files to or from another machine"),
    (re.compile(r"(?:^|[\s;&|(])ssh(?:\.exe)?\s+(?!-V\s*(?:$|[|;&]))\S", re.I), "it runs commands on another machine"),
    (re.compile(r"\bsend-mailmessage\b|\bnet\.mail\.smtpclient\b|\.upload(?:file|string|data|values)(?:async)?\s*\(",
                re.I), "it sends e-mail or uploads"),
    (re.compile(r"\b(?:npm|pnpm|yarn|cargo|gem|poetry|flit|uv)\s+publish\b|\btwine\s+upload\b|"
                r"\b(?:docker|podman)\s+push\b|\b(?:hf|huggingface-cli)\s+upload\b|\b(?:dotnet\s+)?nuget\s+push\b|"
                r"\bpublish-(?:module|script)\b", re.I), "it publishes a package or image"),
    (re.compile(r"\bgh(?:\.exe)?\s+(?:pr\s+(?:create|merge|comment|close|reopen|review|edit|ready)|"
                r"issue\s+(?:create|comment|close|reopen|edit|delete|transfer)|"
                r"release\s+(?:create|upload|delete|edit)|repo\s+(?:create|delete|edit|rename|archive|fork|sync)|"
                r"gist\s+(?:create|edit|delete)|secret\s+(?:set|delete)|workflow\s+run|run\s+(?:rerun|cancel)|"
                r"api\b" + _REST + r"(?:\s(?-i:-X)\s*" + _WRITE_METHOD + r"|\s--method[\s=]+" + _WRITE_METHOD
                + r"|\s(?:(?-i:-[fF])|--field|--raw-field|--input)\s))", re.I), "it changes something on GitHub"),
    (re.compile(r"\b(?:invoke-command|icm|enter-pssession|new-pssession|copy-item|cpi)\b" + _REST
                + r"\s-(?:computername|session|tosession|hostname|cn)\b", re.I), "it acts on another computer"),
    (re.compile(r"\b(?:copy-item|cpi|copy|cp|move-item|mi|move|mv|robocopy|xcopy)(?:\.exe)?\s" + _REST
                + r"\s[\"']?\\\\[^\\\s\"']+\\", re.I), "it copies files to another computer's share"),
    (re.compile(r"\bstart-bitstransfer\b" + _REST + r"-transfertype\s+upload\b", re.I), "it uploads a file"),
    (re.compile(r"\bhttp\.server\b|\bsimplehttpserver\b", re.I), "it serves this computer's files to the network"),
    (re.compile(r"\bkubectl\s+(?:apply|create|delete|patch|replace|scale|rollout|exec|cp|edit|label|annotate)\b|"
                r"\bterraform\s+(?:apply|destroy|import)\b", re.I), "it changes a remote system"),
    (re.compile(r"\baws\s+s3\s+(?:cp|mv|sync)\b" + _REST + r"\ss3://\S*\s*(?:$|[|;&])|"
                r"\bgsutil\b(?:\s+-m)?\s+(?:cp|mv|rsync)\b" + _REST + r"\sgs://\S*\s*(?:$|[|;&])|"
                r"\baz\s+storage\s+blob\s+(?:upload|upload-batch|sync)\b", re.I), "it uploads to cloud storage"),
)

#: Inline code handed to an interpreter (`python -c "..."`), searched as written: the quoted code is the command.
_INLINE_CODE = re.compile(
    r"(?i)\b(?:python[23]?|py|pythonw|node|deno|perl|ruby)(?:\.exe)?\b(?:\s+-[\w-]+)*\s+-(?:c|e|-eval)\b")
_DESTROYING_CODE = re.compile(
    r"(?i)\bshutil\s*\.\s*rmtree\b|\bos\s*\.\s*removedirs\b|\.rmtree\s*\(|\bfs\s*\.\s*(?:rm|rmdir)(?:sync)?\s*\([^)]*"
    r"recursive|\brimraf\b|\b(?:rd|rmdir)\s+/s\b|\brm\s+-[a-z]*r|\bremove-item\b[^'\"]*-r|\bdel\s+/s\b")
_OUTWARD_CODE = re.compile(
    r"(?i)\b(?:requests|httpx|session|client)\s*\.\s*(?:post|put|patch|delete)\s*\(|\bsmtplib\b|\bftplib\b|"
    r"\bparamiko\b|\burlopen\s*\([^)]*data\s*=|\bmethod\s*[:=]\s*['\"](?:post|put|patch|delete)['\"]")

#: A phrase in quotes that holds a space: an argument's text, not a command (unless a wrapper runs it, below).
_QUOTED_PHRASE = re.compile(r"\"[^\"]*\s[^\"]*\"|'[^']*\s[^']*'")

_DELETE_VERBS = frozenset({"remove-item", "ri", "rm", "rmdir", "rd", "del", "erase", "rimraf"})
_LISTING_VERBS = frozenset({"get-childitem", "gci", "ls", "dir", "get-item", "gi"})
_CHANGE_DIRECTORY = frozenset({"cd", "chdir", "set-location", "sl", "pushd", "push-location", "popd", "pop-location"})
#: Programs that run the command line they are given.
_WRAPPERS = frozenset({"cmd", "powershell", "pwsh", "bash", "sh", "zsh", "wsl", "start-process", "saps", "start",
                       "call", "invoke-command", "icm", "start-job", "sajb", "nohup", "sudo"})
#: Parameters whose value is not what is deleted (PowerShell's common parameters and the listing filters).
_VALUE_PARAMETERS = ("-filter", "-include", "-exclude", "-credential", "-stream", "-erroraction", "-warningaction",
                     "-informationaction", "-errorvariable", "-warningvariable", "-informationvariable",
                     "-outvariable", "-outbuffer", "-pipelinevariable", "-depth", "-attributes")
_VALUE_ALIASES = frozenset({"-ea", "-wa", "-infa", "-ev", "-wv", "-iv", "-ov", "-ob", "-pv"})
_PATH_PARAMETERS = frozenset({"-path", "-literalpath", "-lp", "-pspath"})
_PIPE_ITEM = re.compile(r"(?i)^\$(?:_|psitem)(?:\.\w+)*$")
_SWITCH = re.compile(r"(?i)^(?:/[a-z?](?::\S*)?|-[a-z][\w-]*(?::.*)?|--[a-z][\w-]*(?:=.*)?|-[a-z]+)$")
_LEADING_SWITCHES = re.compile(r"(?i)^\s*(?:[-/][a-z][\w-]*(?::\S*)?\s+)+")

#: Inside the project, what cannot be brought back from git: HAYAT's data, downloads and outputs, its engine, the
#: models, the Python environments and git's own history.
_IRREPLACEABLE = frozenset({"data", "download", "output", "runtime", "models", ".git", ".venv", ".venv-cuda"})
#: Top-level folders made to be thrown away. Any other folder at the top of the project (app, tests, docs ...) holds
#: work that may not be committed yet, so deleting one of them whole asks.
_DISPOSABLE_TOP = frozenset({"build", "dist", "tmp", "temp", "__pycache__", ".pytest_cache", ".ruff_cache",
                             ".mypy_cache", ".test-runs", "node_modules", "htmlcov", ".tox", ".nox", ".coverage"})

_DESTROYS_UNREACHABLE = "it deletes recursively, by wildcard or from a pipe, where nothing can bring it back"
#: A delete command anywhere in a line, for what is nested deeper than the reader follows.
_DELETE_ANYWHERE = re.compile(r"(?i)(?:^|[\s;&|({])(?:remove-item|ri|rm|rmdir|rd|del|erase|rimraf)(?:\.exe)?(?=\s|$)")


def _program_or_blank(match: "re.Match[str]") -> str:
    """A quoted phrase as the patterns see it: a program's path becomes its name, any other text becomes ""."""
    program = re.search(r"(?i)[\\/]([\w.-]+\.(?:exe|cmd|bat|com))[\"']$", match.group(0))
    return program.group(1) if program else '""'


def _name(token: str) -> str:
    """A program's name as typed: lower case, without its folder or .exe."""
    value = token.lower().replace("/", "\\").rsplit("\\", 1)[-1]
    for suffix in (".exe", ".com", ".cmd", ".bat"):
        if value.endswith(suffix):
            return value[: -len(suffix)]
    return value


def _statements(command: str) -> list[list[str]]:
    """Each statement (split on ; && || & and line breaks) as its pipeline's stages (split on |).

    Quotes, braces and brackets are respected, so a script block's own pipes stay inside it.
    """
    statements: list[list[str]] = []
    stages: list[str] = []
    current: list[str] = []
    quote: str | None = None
    depth = 0
    index = 0
    while index < len(command):
        character = command[index]
        if quote:
            current.append(character)
            quote = None if character == quote else quote
            index += 1
            continue
        if character in "'\"":
            quote = character
        elif character in "{(":
            depth += 1
        elif character in "})":
            depth = max(0, depth - 1)
        if depth == 0 and character not in "'\"{}()":
            matched = next((item for item in _SEPARATORS if command.startswith(item, index)), None)
            if matched:
                stages.append("".join(current).strip())
                current = []
                if matched != "|":
                    statements.append([stage for stage in stages if stage])
                    stages = []
                index += len(matched)
                continue
        current.append(character)
        index += 1
    stages.append("".join(current).strip())
    statements.append([stage for stage in stages if stage])
    return [statement for statement in statements if statement]


def _blocks(stage: str) -> list[str]:
    """The contents of the script blocks ({ ... }) at the top level of one stage."""
    found: list[str] = []
    depth = 0
    start = 0
    quote: str | None = None
    for index, character in enumerate(stage):
        if quote:
            quote = None if character == quote else quote
        elif character in "'\"":
            quote = character
        elif character == "{":
            if depth == 0:
                start = index + 1
            depth += 1
        elif character == "}" and depth:
            depth -= 1
            if depth == 0:
                found.append(stage[start:index])
    return found


def _quote(token: str) -> str:
    return f'"{token}"' if any(character.isspace() for character in token) else token


def _wrapped(tokens: list[str]) -> list[str]:
    """The command lines a wrapper runs: `cmd /c X`, `powershell -Command "X"`, `Start-Process cmd -ArgumentList X`."""
    if not tokens or _name(tokens[0]) not in _WRAPPERS:
        return []
    lines: list[str] = []
    for index, token in enumerate(tokens[1:], start=1):
        if any(character.isspace() for character in token):
            lines.append(_LEADING_SWITCHES.sub("", token))
        elif _name(token) in _DELETE_VERBS | _WRAPPERS | _CHANGE_DIRECTORY:
            lines.append(" ".join(_quote(item) for item in tokens[index:]))
            break
    return lines


def _expand(target: str) -> str:
    """The home folder and environment variables the shell would put in a path; an unknown one is left as written."""
    def variable(match: "re.Match[str]") -> str:
        name = next(group for group in match.groups() if group)
        return os.environ.get(name, match.group(0))

    value = re.sub(r"(?i)%(\w+)%|\$\{env:(\w+)\}|\$env:(\w+)", variable, target)
    if value == "~" or value.startswith(("~\\", "~/")):
        value = str(Path.home()) + value[1:]
    return value


def _place(target: str, base: Path | None) -> Path | None:
    """Where a path in a command points, or None when the text cannot say."""
    value = _expand(target.strip())
    if not value or re.search(r"[$%`(){}@\[\]]", value) or value.startswith(("~", "\\\\", "//")):
        return None
    if ":" in value and not re.match(r"^[A-Za-z]:[\\/]", value):
        return None  # a PowerShell drive (HKCU:, Env:, Cert:) or a drive-relative path
    path = Path(value)
    if not path.is_absolute():
        if base is None:
            return None
        path = base / path
    try:
        return Path(os.path.realpath(path))
    except (OSError, ValueError):
        return None


def _disposable(target: str, base: Path | None, root: Path) -> bool:
    """Whether everything under this path may go without a question.

    Inside the project but not the project itself, not one of the folders git cannot bring back and not a whole
    top-level folder of work; inside HAYAT's scratch folder data/work; or inside the system's temporary folder.
    """
    place = _place(target, base)
    if place is None:
        return False
    temporary = Path(os.path.realpath(tempfile.gettempdir()))
    if place != temporary and temporary in place.parents:
        return True
    try:
        parts = [part.lower() for part in place.relative_to(Path(os.path.realpath(root))).parts]
    except ValueError:
        return False  # outside the project and the temporary folder: the owner's own files
    if not parts:
        return False
    if parts[:2] == ["data", "work"]:
        return len(parts) > 2
    if parts[0] in _IRREPLACEABLE:
        return False
    if len(parts) == 1:
        return parts[0] in _DISPOSABLE_TOP or parts[0].endswith(".egg-info")
    return True


def _reach_is_disposable(target: str, base: Path | None, root: Path, whole: bool) -> bool:
    """Whether deleting this target stays where things may go. `whole`: everything under it goes too."""
    if "*" in target or "?" in target:
        parts = re.split(r"[\\/]+", target.rstrip("\\/"))
        if any(mark in part for part in parts[:-1] for mark in "*?"):
            return False
        folder = "\\".join(parts[:-1]) or "."
        if re.fullmatch(r"[A-Za-z]:", folder):
            folder += "\\"
        return _disposable(folder, base, root)
    return _disposable(target, base, root) if whole else True


def _arguments(tokens: list[str]) -> tuple[list[str], list[str]]:
    """(switches, the paths a command names), with each parameter's own value set aside."""
    switches: list[str] = []
    paths: list[str] = []
    skip = False
    for token in tokens:
        if skip:
            skip = False
            continue
        lowered = token.lower()
        if _SWITCH.match(lowered) and not re.match(r"^-\d", lowered):
            name, _, value = lowered.partition(":")
            if name in _PATH_PARAMETERS and value:
                paths.extend(part for part in token.split(":", 1)[1].split(",") if part)
                continue
            switches.append(name)
            skip = not value and (name in _VALUE_ALIASES or (
                len(name) >= 3 and any(parameter.startswith(name) for parameter in _VALUE_PARAMETERS)))
            continue
        paths.extend(part for part in token.split(",") if part)
    return switches, paths


def _recursive(verb: str, switches: list[str]) -> bool:
    if verb == "rimraf":
        return True
    for switch in switches:
        if switch == "/s" and verb in ("rd", "rmdir", "del", "erase"):
            return True
        if switch.startswith("--recursive"):
            return True
        body = switch[1:] if switch.startswith("-") and not switch.startswith("--") else ""
        if body and verb == "rm" and re.fullmatch(r"[a-z]+", body) and "r" in body:
            return True
        if body and "recurse".startswith(body):
            return True
    return False


def _listed(fed: list[str] | None) -> list[str] | None:
    """What a listing command feeding a pipe names (its folder when it names none), or None for anything else."""
    if not fed or _name(fed[0]) not in _LISTING_VERBS:
        return None
    _, paths = _arguments(fed[1:])
    return paths or ["."]


def _delete_stays_disposable(tokens: list[str], fed: list[str] | None, base: Path | None, root: Path) -> bool:
    """Whether a delete command reaches only what may go. One named file or folder keeps its old class."""
    verb = _name(tokens[0])
    switches, paths = _arguments(tokens[1:])
    if any(switch.startswith("-wh") for switch in switches):  # -WhatIf only reports
        return True
    recursive = _recursive(verb, switches)
    from_pipe = [path for path in paths if _PIPE_ITEM.match(path)]
    paths = [path for path in paths if not _PIPE_ITEM.match(path)]
    if from_pipe or (fed is not None and not paths):
        listed = _listed(fed)
        if listed is None or not all(_reach_is_disposable(place, base, root, True) for place in listed):
            return False
    for path in paths:
        # cmd's del given a folder deletes every file in it.
        whole = recursive
        if not whole and verb in ("del", "erase"):
            place = _place(path, base)
            whole = place is not None and place.is_dir()
        if not _reach_is_disposable(path, base, root, whole):
            return False
    return True


def _moved(base: Path | None, tokens: list[str]) -> Path | None:
    """The working folder after cd/Set-Location/pushd; None once the text cannot say."""
    if _name(tokens[0]) in ("popd", "pop-location"):
        return None
    _, paths = _arguments(tokens[1:])
    if len(paths) != 1 or paths[0] == "-":
        return None if _name(tokens[0]) != "cd" or paths else base  # cmd's bare cd only prints the folder
    return _place(paths[0], base)


def _findings(command: str, base: Path | None, root: Path, fed: list[str] | None, depth: int) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    visible = _QUOTED_PHRASE.sub(_program_or_blank, command)
    found.extend(("shell_destructive", why) for pattern, why in _DESTROYING_COMMANDS if pattern.search(visible))
    if _INLINE_CODE.search(command):
        if _DESTROYING_CODE.search(command):
            found.append(("shell_destructive", "the inline code deletes a folder tree"))
        if _OUTWARD_CODE.search(command):
            found.append(("shell_outward", "the inline code sends data out"))
    found.extend(("shell_outward", why) for pattern, why in _OUTWARD_COMMANDS if pattern.search(visible))
    current = base
    for statement in _statements(command):
        producer = tokenize(statement[0])
        for index, stage in enumerate(statement):
            tokens = tokenize(stage)
            if not tokens:
                continue
            fed_by = producer if index else fed
            if index == 0 and _name(tokens[0]) in _CHANGE_DIRECTORY:
                current = _moved(current, tokens)
                continue
            if _name(tokens[0]) in _DELETE_VERBS and not _delete_stays_disposable(tokens, fed_by, current, root):
                found.append(("shell_destructive", _DESTROYS_UNREACHABLE))
            nested = [*_blocks(stage), *_wrapped(tokens)]
            if depth < 4:
                for line in nested:
                    found.extend(_findings(line, current, root, fed_by, depth + 1))
            elif any(_DELETE_ANYWHERE.search(line) for line in nested):
                found.append(("shell_destructive", "it nests a delete deeper than can be read"))
    return found


def shell_risk(command: str, project_root: Path | None = None,
               working_directory: str | None = None) -> tuple[str, str] | None:
    """("shell_destructive" | "shell_outward", why) when a command destroys or reaches out, else None.

    `working_directory` is where the command runs, as the shell tools take it: relative to the project root.
    """
    root = Path(project_root or PROJECT_ROOT)
    base = root
    if working_directory:
        candidate = Path(str(working_directory))
        base = candidate if candidate.is_absolute() else root / candidate
    found = _findings(str(command or ""), base, root, None, 0)
    for category in ("shell_destructive", "shell_outward"):
        reason = next((why for kind, why in found if kind == category), None)
        if reason:
            return category, reason
    return None
