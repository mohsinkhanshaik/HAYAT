"""Is this computer protected? What Windows says about its own protection, read without administrator rights and never changed.

Windows keeps the answers in different places: the registry (firewall, remote desktop, the administrator prompt, a proxy), its
management interface (antivirus, Defender's state and what it found), the list of installed updates and the drive's properties
(encryption). Who watches this computer (camera, microphone, remote control, start-up programs) comes from app/safety/watch.py.

HAYAT changes nothing here: switching a protection on or off is the owner's click in Windows, and the reply names the page.
A quick scan can be started; it is Windows' own, and what it finds is handled by Windows.

What it can't see is said with every full answer: an intruder who hides from Windows hides from this too.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import time
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from app import concurrency
from app.logging import log_swallowed

_log = logging.getLogger(__name__)
TOOL_NAME, SCAN_TOOL = "computer_safety_check", "virus_scan_start"
#: What can be asked for on its own, and which of the checks below answer it.
PARTS: dict[str, tuple[str, ...]] = {
    "all": ("threats", "antivirus", "firewall", "updates", "encryption", "remote", "prompt", "route", "watching"),
    "antivirus": ("antivirus", "threats"), "firewall": ("firewall",), "updates": ("updates",), "encryption": ("encryption",),
    "remote": ("remote",), "watching": ("watching", "remote"), "scan": ("scan", "threats"),
}
#: The page of Windows where each one is changed (in the chat window these names are links, see app/gui_places.py).
PAGES = {"antivirus": "Windows Security → Virus & threat protection", "threats": "Windows Security → Protection history",
         "firewall": "Windows Security → Firewall & network protection", "updates": "Windows Settings → Windows Update",
         "encryption": "Windows Settings → Device encryption", "remote": "Windows Settings → Remote Desktop", "route": "Windows Settings → Proxy"}

_SCRIPT = r"""
$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; $out=@{}
function When($d){ if ($d) { $d.ToUniversalTime().ToString('o') } else { $null } }
if ($parts -match 'antivirus|threats|scan') {
  try { $out.products=@(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName AntiVirusProduct | ForEach-Object { @{name=$_.displayName; state=[int]$_.productState} }) } catch { $out.products=$null }
  try { $s=Get-MpComputerStatus
        $out.defender=@{on=$s.AntivirusEnabled; watching=$s.RealTimeProtectionEnabled; tamper=$s.IsTamperProtected; updated=(When $s.AntivirusSignatureLastUpdated); age=[int64]$s.AntivirusSignatureAge; quick=(When $s.QuickScanEndTime)} } catch { $out.defender=$null }
  try { $n=@{}; Get-MpThreat | ForEach-Object { $n["$($_.ThreatID)"]=@{name=$_.ThreatName; active=$_.IsActive} }
        $out.threats=@(Get-MpThreatDetection | Sort-Object InitialDetectionTime -Descending | Select-Object -First 12 | ForEach-Object { $k=$n["$($_.ThreatID)"]; @{name=$k.name; active=$k.active; on=(When $_.InitialDetectionTime)} }) } catch { $out.threats=$null }
}
if ($parts -match 'firewall') { try { $out.firewalls=@(Get-CimInstance -Namespace root/SecurityCenter2 -ClassName FirewallProduct | ForEach-Object { @{name=$_.displayName; state=[int]$_.productState} }) } catch { $out.firewalls=$null } }
if ($parts -match 'updates') { try { $out.patched=(When (Get-HotFix | Where-Object { $_.InstalledOn } | Sort-Object InstalledOn -Descending | Select-Object -First 1).InstalledOn) } catch { $out.patched=$null } }
if ($parts -match 'encryption') { try { $out.drive=(New-Object -ComObject Shell.Application).NameSpace($env:SystemDrive).Self.ExtendedProperty('System.Volume.BitLockerProtection') } catch { $out.drive=$null } }
$out | ConvertTo-Json -Depth 5 -Compress
"""


def _windows(parts: tuple[str, ...]) -> dict[str, Any]:
    """What only Windows' management interface tells, for these parts, in one go (about three seconds for all of them)."""
    if os.name != "nt":
        raise OSError("This check reads Windows' own protection, and this is no Windows computer.")
    asked = [part for part in parts if part in ("antivirus", "threats", "scan", "firewall", "updates", "encryption")]
    if not asked:
        return {}
    completed = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", f"$parts='{' '.join(asked)}'\n{_SCRIPT}"], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=45, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    text = completed.stdout.strip()
    return json.loads(text[text.index("{"):]) if "{" in text else {}


def _setting(root: str, path: str, name: str) -> Any:
    """One value of the registry, or None when it is not there."""
    import winreg

    try:
        with winreg.OpenKey({"machine": winreg.HKEY_LOCAL_MACHINE, "user": winreg.HKEY_CURRENT_USER}[root], path) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return None


def _when(iso: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", str(iso)).replace("Z", "+00:00")).astimezone()
    except ValueError:
        return None


def _ago(moment: datetime | None) -> str:
    if moment is None:
        return "at an unknown time"
    days = _days(moment.date())
    return ("today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago" if days < 60 else f"{days // 30} months ago" if days < 720 else f"{days // 365} years ago")


def _days(day: date) -> int:
    return (datetime.now().astimezone().date() - day).days


def _point(key: str, level: str, says: str, do: str = "") -> dict[str, str]:
    """level: "act" (something protective is off, or a threat is there), "look" (worth a look), "good", "unknown"."""
    return {"key": key, "level": level, "says": says, "do": do, "page": PAGES.get(key, "") if level in ("act", "look") else ""}


#: Microsoft's own among the antivirus products ("Bitdefender" ends in the same word).
_MICROSOFT = re.compile(r"(?i)\b(?:windows|microsoft)\s+defender\b")


def _runs(product: dict[str, Any]) -> bool:
    """Windows' Security Center packs a product's state into one number: 0x1000 is "on"."""
    return (int(product.get("state") or 0) >> 12) & 0xF == 1


class ComputerSafety:
    """``windows``, ``setting`` and ``watch`` are the readers; tests give their own."""

    def __init__(self, windows: Callable[[tuple[str, ...]], dict[str, Any]] | None = None, setting: Callable[[str, str, str], Any] | None = None, watch: Any = None, hosts: Path | None = None) -> None:
        self.windows, self.setting, self._watch = windows or _windows, setting or _setting, watch
        self.hosts = hosts or Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32/drivers/etc/hosts"
        self.scan_started = 0.0

    @property
    def watch(self) -> Any:
        if self._watch is None:
            from app.safety import watch

            self._watch = watch
        return self._watch

    def check(self, about: str = "all") -> dict[str, Any]:
        """{"about", "points": [...], "limits"}: the points that need the owner come first."""
        about = about if about in PARTS else "all"
        parts = PARTS[about]
        with concurrency.Pool(2, context=concurrency.CALLER, thread_name_prefix="hayat-safety") as pool:
            asked = pool.submit(self._ask_windows, parts)
            watching = pool.submit(self._watching, parts) if "watching" in parts or "remote" in parts else None
            found, seen = asked.result(), watching.result() if watching else []
        points: list[dict[str, str]] = []
        for part in parts:
            if part == "watching":
                continue
            try:
                points += getattr(self, f"_{part}")(found)
            except Exception:
                log_swallowed(_log, "reading one part of this computer's protection")
                points.append(_point(part, "unknown", f"I could not read this part: {part}."))
        order = {"act": 0, "look": 1, "unknown": 2, "good": 3}
        return {"computer_safety": True, "about": about, "points": sorted(points + seen, key=lambda point: order[point["level"]]), "checked_at": time.time(),
                "limits": "This is what Windows itself reports. An intruder who hides from Windows hides from this check too."}

    def _ask_windows(self, parts: tuple[str, ...]) -> dict[str, Any]:
        try:
            return self.windows(parts) or {}
        except OSError:
            raise
        except Exception:
            log_swallowed(_log, "asking Windows about its protection")
            return {}

    # ------------------------------------------------------------------ the parts
    def _antivirus(self, found: dict[str, Any]) -> list[dict[str, str]]:
        defender, products = found.get("defender") or {}, found.get("products") or []
        running = [row for row in products if not _MICROSOFT.search(str(row.get("name"))) and _runs(row)]
        if running:
            name = running[0]["name"]
            if (int(running[0].get("state") or 0) >> 4) & 0xF:
                return [_point("antivirus", "look", f"{name} is on, but Windows says its virus list is out of date.", f"Open {name} and let it update.") | {"page": ""}]
            return [_point("antivirus", "good", f"Antivirus: {name} is on and up to date.")]
        if not defender:
            return [_point("antivirus", "act", "No antivirus is running.", "Turn Microsoft Defender on.") if "products" in found and found["products"] == [] else
                    _point("antivirus", "unknown", "Windows did not say whether an antivirus is running.")]
        if not defender.get("on") or not defender.get("watching"):
            return [_point("antivirus", "act", "Microsoft Defender's real-time protection is off: files are no longer checked when they are opened." if defender.get("on") else
                           "Microsoft Defender is off, and no other antivirus is running.", "Turn real-time protection on.")]
        updated = _when(defender.get("updated"))
        if int(defender.get("age") or 0) > 7:
            points = [_point("antivirus", "look", f"Microsoft Defender is on, but its virus list was last updated {_ago(updated)}.", "Choose Protection updates, then Check for updates.")]
        else:
            points = [_point("antivirus", "good", f"Antivirus: Microsoft Defender is on, its virus list was updated {_ago(updated)}" +
                             (f", its last quick scan was {_ago(_when(defender['quick']))}." if defender.get("quick") else "."))]
        if defender.get("tamper") is False:
            points.append(_point("antivirus", "look", "Tamper protection is off, so a program with administrator rights can switch Defender off.", "Under Manage settings, turn Tamper protection on."))
        return points

    def _threats(self, found: dict[str, Any]) -> list[dict[str, str]]:
        rows = found.get("threats")
        if rows is None:
            return []
        active = [row for row in rows if row.get("active")]
        if active:
            names = ", ".join(dict.fromkeys(str(row.get("name") or "a threat") for row in active[:3]))
            return [_point("threats", "act", f"Defender found something and it is still there: {names}.", "Open it and choose the action Windows offers.")]
        recent = [row for row in rows if (moment := _when(row.get("on"))) and _days(moment.date()) <= 30]
        if not recent:
            return [_point("threats", "good", "Defender found nothing in the last 30 days.")]
        name = str(recent[0].get("name") or "a suspicious file")
        return [_point("threats", "look", f"Defender dealt with {len(recent)} suspicious file{'s' if len(recent) != 1 else ''} in the last 30 days, the newest {_ago(_when(recent[0].get('on')))} ({name}).",
                       "If that surprises you, look at them there.")]

    def _firewall(self, found: dict[str, Any]) -> list[dict[str, str]]:
        others = [row["name"] for row in found.get("firewalls") or [] if _runs(row)]
        if others:
            return [_point("firewall", "good", f"Firewall: {others[0]} is on.")]
        off, read = [], 0
        for profile, name in (("PublicProfile", "public"), ("StandardProfile", "private"), ("DomainProfile", "work")):
            value = self.setting("machine", rf"SOFTWARE\Policies\Microsoft\WindowsFirewall\{profile}", "EnableFirewall")
            if value is None:
                value = self.setting("machine", rf"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\{profile}", "EnableFirewall")
            read += value is not None
            if value == 0:
                off.append(name)
        if not read:
            return [_point("firewall", "unknown", "Windows did not say whether its firewall is on.")]
        if len(off) == 3:
            return [_point("firewall", "act", "The Windows firewall is off on every kind of network, so other computers in the same network can reach the programs on this one.",
                           "Turn it on for each network shown there.")]
        if which := [name for name in off if name != "work"]:
            return [_point("firewall", "act", f"The Windows firewall is off on {' and '.join(which)} networks.", "Turn it on for that network.")]
        return [_point("firewall", "good", "Firewall: on.")]

    def _updates(self, found: dict[str, Any]) -> list[dict[str, str]]:
        moment = _when(found.get("patched"))
        if moment is None:
            return [_point("updates", "unknown", "Windows did not say when it was last updated.")]
        days = _days(moment.date())
        if days > 45:
            return [_point("updates", "act" if days > 90 else "look", f"The last Windows update was installed {_ago(moment)}; security updates come every month.", "Choose Check for updates.")]
        return [_point("updates", "good", f"Updates: the last one was installed {_ago(moment)}.")]

    def _encryption(self, found: dict[str, Any]) -> list[dict[str, str]]:
        state = found.get("drive")
        if state in (1, 3, 6):
            return [_point("encryption", "good", "The Windows drive is encrypted.")]
        if state == 2:
            return [_point("encryption", "look", "The Windows drive is not encrypted: whoever takes the computer can read it.",
                           "Turn it on if you carry this computer around, and keep the recovery key somewhere else.")]
        if state in (5, 8):
            return [_point("encryption", "look", "The Windows drive's encryption is paused or not finished.")]
        return [_point("encryption", "unknown", "Windows did not say whether its drive is encrypted.")]

    def _remote(self, _found: dict[str, Any]) -> list[dict[str, str]]:
        denied = self.setting("machine", r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections")
        if denied == 0:
            return [_point("remote", "look", "Remote Desktop is on: with your password, this computer can be used from another one.", "Turn it off if you don't use it.")]
        return [_point("remote", "good", "Remote Desktop is off.")] if denied == 1 else []

    def _prompt(self, _found: dict[str, Any]) -> list[dict[str, str]]:
        base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
        if self.setting("machine", base, "EnableLUA") == 0 or self.setting("machine", base, "ConsentPromptBehaviorAdmin") == 0:
            return [_point("prompt", "act", "Windows no longer asks before a program changes the system.", "Search Windows for “Change User Account Control settings” and move the slider up.")]
        return []

    def _route(self, _found: dict[str, Any]) -> list[dict[str, str]]:
        """A proxy or a changed hosts file: what sends a bank's name to somebody else's computer."""
        base, points = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings", []
        server = str(self.setting("user", base, "ProxyServer") or "")
        if self.setting("user", base, "ProxyEnable") == 1 and server and not re.match(r"(?:https?=)?(?:https?://)?(?:127\.|localhost|\[?::1)", server):
            points.append(_point("route", "look", f"This computer's web traffic goes through a proxy ({server[:80]}).", "If neither you nor your company set it, turn it off."))
        if changed := self._changed_names():
            points.append(_point("route", "act", f"The file {self.hosts} sends {', '.join(changed[:3])} to another address than the real one.", "Unless you did that yourself, those lines have to go.") | {"page": ""})
        return points

    def _changed_names(self) -> list[str]:
        """Well-known names (banks, shops, mail) that the hosts file sends elsewhere; switching a name off (0.0.0.0) is no trap."""
        from app.link_check import owner_of

        try:
            lines = self.hosts.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        changed: list[str] = []
        for line in lines[:5000]:
            address, *names = line.split("#", 1)[0].split() or [""]
            if names and not re.match(r"(?i)(?:0\.0\.0\.0|127\.|::1?$|255\.|fe80|ff0)", address):
                changed += [name for name in names if owner_of(name.lower())]
        return changed

    def _scan(self, found: dict[str, Any]) -> list[dict[str, str]]:
        ended = _when((found.get("defender") or {}).get("quick"))
        done = ended.timestamp() if ended else 0.0
        if self.scan_started and done < self.scan_started:
            minutes = int((time.time() - self.scan_started) // 60)
            return [_point("scan", "good", "The quick scan I started " + (f"{minutes} minute{'s' if minutes != 1 else ''} ago" if minutes else "just now") + " is still running.")]
        if not done:
            return [_point("scan", "look", "Defender has made no quick scan yet.", "Say “scan my computer for viruses” and I start one.")]
        if not self.scan_started:
            return [_point("scan", "good", f"The last quick scan ended {_ago(ended)}.")]
        new = [row for row in found.get("threats") or [] if (moment := _when(row.get("on"))) and moment.timestamp() >= self.scan_started]
        return [_point("scan", "act", f"The quick scan is finished and found {len(new)} thing{'s' if len(new) != 1 else ''}: {', '.join(dict.fromkeys(str(row.get('name') or 'unnamed') for row in new[:4]))}.",
                       f"Look at what Windows did with {'them' if len(new) != 1 else 'it'}: {PAGES['threats']}.") if new else _point("scan", "good", "The quick scan is finished and found nothing new.")]

    def _watching(self, parts: tuple[str, ...]) -> list[dict[str, str]]:
        """Programs that see, hear or steer this computer now, and start-up entries that look wrong."""
        readers = {"remote_access_tools": "remote", "sensor_users": "watching", "autostart_entries": "watching", "listening_ports": "firewall"}
        names = [name for name, part in readers.items() if part in parts and ("watching" in parts or part == "remote")]
        with concurrency.Pool(max(1, len(names)), context=concurrency.CALLER, thread_name_prefix="hayat-watch") as pool:
            asked = {name: pool.submit(getattr(self.watch, name)) for name in names}
        points: list[dict[str, str]] = []
        failed = 0
        for name, answer in asked.items():
            try:
                rows = [row for row in answer.result() if row.severity == "attention"]
            except Exception:
                log_swallowed(_log, "looking for programs that watch this computer")
                failed += 1
                continue
            if not rows:
                continue
            if name == "remote_access_tools":
                points.append(_point("remote", "look", f"{' and '.join(row.subject for row in rows[:3])} {'are' if len(rows) > 1 else 'is'} running: whoever is let in can see and steer this computer.",
                                     "If somebody on the phone or online had you install it, end it and remove it now, then change your passwords.") | {"page": ""})
            elif name == "sensor_users":
                points += [_point("watching", "look", f"{_program(row.subject)} is using the {row.evidence.get('sensor', 'camera')} right now.", "Close it if you are not in a call or a recording.") for row in rows[:4]]
            elif name == "autostart_entries":
                points += [_point("watching", "look", f"“{row.subject}” {row.detail}.", "Look it up before you switch it off: Windows Settings → Apps → Startup.") for row in rows[:4]]
            else:
                who = list(dict.fromkeys(row.subject.rsplit(":", 1)[0] for row in rows))
                points.append(_point("watching", "look", f"{len(who)} program{'s' if len(who) != 1 else ''} I don't know take{'s' if len(who) == 1 else ''} connections from the network: {', '.join(who[:5])}.",
                                     "Look up what you don't know."))
        if failed:
            points.append(_point("watching", "unknown", "I could not look at everything that may watch this computer."))
        elif "watching" in parts and not any(point["key"] == "watching" for point in points):
            points.append(_point("watching", "good", "No program is using the camera or the microphone, and nothing odd starts with Windows."))
        return points

    # ------------------------------------------------------------------ the scan
    def start_scan(self, start: Callable[..., Any] = subprocess.Popen) -> dict[str, Any]:
        """Windows' own quick scan, in the background. What it finds is quarantined by Windows and shown in its history."""
        from app.security.scanner import DefenderFileScanner

        found = self._ask_windows(("antivirus",))
        defender = found.get("defender") or {}
        others = [row["name"] for row in found.get("products") or [] if not _MICROSOFT.search(str(row.get("name"))) and _runs(row)]
        if others:
            raise PermissionError(f"{others[0]} is this computer's antivirus, and only its own window can start a scan: open {others[0]} and choose the quick scan.")
        program = DefenderFileScanner().executable
        if not defender.get("on") or program is None or "mpcmdrun" not in program.name.lower():
            raise PermissionError("Microsoft Defender is not running on this computer, so I can't start a scan.")
        if self.scan_started and time.time() - self.scan_started < 3600 and "still running" in self._scan(found)[0]["says"]:
            return {"virus_scan": True, "started": False, "running_since": self.scan_started}
        start([str(program), "-Scan", "-ScanType", "1"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.scan_started = datetime.now(UTC).timestamp()
        return {"virus_scan": True, "started": True, "running_since": self.scan_started}


def _program(subject: str) -> str:
    """"C:\\...\\zoom.exe" and "Microsoft.WindowsCamera_8wekyb3d8bbwe" as a person would call them."""
    name = str(subject).replace("/", "\\").rsplit("\\", 1)[-1]
    name = re.sub(r"(?i)\.exe$", "", re.sub(r"_[0-9a-z]{13}$", "", name))
    return name.rsplit(".", 1)[-1] or str(subject)


# ---------------------------------------------------------------------- what is asked in chat
_COMPUTER = r"(?:(?:my|this|the|our)\s+)?(?:computer|pc|laptop|machine|windows|system|device)"
_ASKING = r"^(?:(?:hey|ok|so|hayat|please|can\s+you|could\s+you|check|tell\s+me|see|whether|if)[\s,]+)*"
_ASKS: tuple[tuple[str, str], ...] = (
    ("scan", r"\b(?:is|did|has|how\s+(?:is|did)|how'?s|what\s+did)\s+(?:the|my|your|that)\s+(?:(?:virus|quick|malware|defender)\s+)*scan\b(?!.*\b(?:document|page|paper|receipt|printer)\b)"),
    ("firewall", _ASKING + r"(?:is|are|check)\s+(?:(?:my|the|this|windows|computer'?s|pc'?s)\s+)*firewall\b(?!.*\b(?:rules?|ports?|router|company|worth|better|enough|needed|necessary|important)\b)"),
    ("antivirus", _ASKING + r"(?:is|are|do|does|have|check)\s+(?:i\s+have\s+)?(?:(?:my|the|this|an?|any|windows|microsoft|computer'?s|pc'?s)\s+)*(?:defender|anti-?virus|virus\s+protection|malware\s+protection)\b"
                            r"(?!.*\b(?:worth|better|enough|free|recommend\w*|best|need(?:ed)?|necessary|than)\b)"),
    ("updates", rf"\b(?:is|are)\s+(?:{_COMPUTER}|(?:my|the)\s+(?:security\s+|windows\s+)?updates?)\s+(?:up\s*to\s*date|updated|installed|current|patched)\b|\bwhen\s+(?:was|did)\s+{_COMPUTER}\s+(?:last\s+)?(?:updated?|patched)\b"),
    ("encryption", r"\bis\s+(?:(?:my|the|this)\s+)?(?:(?:hard\s+)?(?:drive|disk|ssd)|computer|pc|laptop|machine|windows)\s+encrypted\b|\bis\s+(?:bitlocker|device\s+encryption)\s+(?:(?:turned\s+)?on|enabled|active)\b"),
    ("remote", rf"\bis\s+(?:remote\s+(?:desktop|access|control)|rdp)\s+(?:(?:turned\s+)?on|off|enabled|disabled|active|running|allowed)\b|"
               rf"\b(?:is|are|can)\s+(?:someone|somebody|anyone|anybody|people|a\s+hacker|hackers?)\b.*\b(?:controll?(?:ing)?|access(?:ing)?|connected\s+to|inside|remotely\s+in|using)\s+{_COMPUTER}\b"),
    ("watching", r"\b(?:is|are)\s+(?:someone|somebody|anyone|anybody|something|anything|a\s+hacker|hackers?|an?\s+(?:program|app))\s+(?:(?:spying|watching|listening|snooping|recording|looking)\b.*\b(?:me|us|my)\b|using\s+my\s+(?:camera|webcam|microphone|mic)\b)|"
                 r"\b(?:what|who|which\s+(?:app|program)s?)(?:\s+(?:is|are)|'s)\s+(?:using|watching\s+through|listening\s+(?:through|on|with))\s+(?:my|the)\s+(?:camera|webcam|microphone|mic)\b|"
                 r"\bam\s+i\s+being\s+(?:watched|spied\s+on|recorded|monitored)\b|"
                 rf"\bis\s+(?:there\s+)?(?:any\s+|a\s+)?(?:spyware|stalkerware|keyloggers?)\b.*\b(?:{_COMPUTER}|here)\b"),
    ("all", rf"\b(?:is|are)\s+{_COMPUTER}\s+(?:\w+\s+){{0,2}}(?:safe|secure|protected|infected|hacked|compromised|clean|at\s+risk|vulnerable)\b(?!\s+(?:to\s+(?:use|buy|throw|leave|give)|in|under|if)\b)|\bhow\s+(?:safe|secure|well\s+protected|protected)\s+is\s+{_COMPUTER}\b|"
            rf"\b(?:have|has|was|did)\s+(?:i|we|{_COMPUTER})\s+(?:been\s+|get\s+|got\s+)?(?:hacked|infected|compromised)\b(?=\W*$)|\bam\s+i\s+(?:hacked|infected)\b|\bdo(?:es)?\s+(?:i|{_COMPUTER})\s+have\s+(?:an?\s+|any\s+)?(?:virus(?:es)?|malware|spyware|trojan|worm)\b|"
            rf"\b(?:check|test|review|audit|inspect)\s+(?:{_COMPUTER}(?:'?s)?|my)\s+(?:security|safety|protection|defen[cs]es?)\b|\b(?:check|see|test)\s+(?:if|whether)\s+{_COMPUTER}\s+is\s+(?:safe|secure|protected|infected|hacked|clean)\b|"
            rf"\b(?:security|safety)\s+(?:check|check-?up|audit|review)\s+(?:of|on|for)\s+{_COMPUTER}\b"),
)
_SCAN = re.compile(rf"(?i)^\W*(?:(?:hey|ok|hayat|please|can\s+you|could\s+you|i\s+want\s+(?:you\s+)?to)[\s,]+)*(?:scan|check|(?:run|do|start|make)\s+(?:an?\s+|the\s+)?(?:(?:quick|full|virus|malware|antivirus|defender|security)\s+)*scan)"
                   rf"(?:\s+(?:on|of)?\s*{_COMPUTER})?(?:\s+for\s+(?:any\s+)?(?:virus(?:es)?|malware|spyware|trojans?|threats?)(?:\s+(?:and|or)\s+\w+)?)?(?:\s+(?:with\s+(?:(?:windows|microsoft)\s+)?defender|now|please|for\s+me))*\W*$")
_SCAN_FOR = re.compile(r"(?i)\b(?:virus|malware|spyware|trojan|threat|defender)|\bscan\s+(?:my|this|the)\s+(?:computer|pc|laptop|machine)\b")
#: About somebody else's computer, or a text to write.
_OTHER = re.compile(r"(?i)\b(?:write|script|code|explain|essay|story|movie|film|game|friend'?s|neighbou?r'?s|company'?s|wife'?s|husband'?s|partner'?s|mother'?s|father'?s|website|email|phone|iphone|android|tesla|car|solar|immune|operating|prompt)\b")


def safety_question(text: str) -> dict[str, str] | None:
    """{"about": part} for a question about this computer's protection, {"scan": "start"} for "scan my computer for viruses"."""
    raw = " ".join(str(text or "").replace("’", "'").split())
    if not raw or len(raw.split()) > 24:
        return None
    if _SCAN.match(raw) and _SCAN_FOR.search(raw):
        return {"scan": "start"}
    if _OTHER.search(raw):
        return None
    return next(({"about": about} for about, pattern in _ASKS if re.search(pattern, raw, re.I)), None)


def step(found: dict[str, str]) -> dict[str, Any]:
    scan = "scan" in found
    return {"description": "Start Windows' own quick virus scan in the background." if scan else "Read what Windows says about this computer's protection.", "tool": SCAN_TOOL if scan else TOOL_NAME,
            "arguments": {} if scan else {"about": found["about"]}, "expected": {"type": "tool_success"}, "max_retries": 0}


#: How a question about one part is answered: when all is well, and when it isn't.
_HEAD = {"firewall": ("Yes, your firewall is on.", "No."), "antivirus": ("Yes, your antivirus is on.", "No, not as it should be."), "updates": ("Yes, it's up to date.", "Not quite."),
         "encryption": ("Yes, it's encrypted.", "No."), "remote": ("I see nobody steering this computer from outside.", "It could be."), "watching": ("I see nothing watching you.", "Something is worth a look.")}


#: Without these two nobody can say that a computer is protected.
_ESSENTIAL = {"antivirus": "its antivirus", "firewall": "its firewall"}


def verdict(points: list[dict[str, str]]) -> str:
    """The first sentence about the whole computer, in the chat and in the Security window. "Protected" is only said when Windows itself reported an
    antivirus and a firewall that are on: it stood above "Windows did not say whether an antivirus is running" (live, 2026-12-24)."""
    act, look, good = (sum(point["level"] == level for point in points) for level in ("act", "look", "good"))
    if act:
        return "One thing needs you." if act == 1 else f"{act} things need you."
    some = "" if not look else " One thing is worth a look." if look == 1 else f" {look} things are worth a look."
    silent = [name for key, name in _ESSENTIAL.items() if any(point["key"] == key and point["level"] == "unknown" for point in points)]
    if silent:
        return f"I can't tell whether this computer is protected: Windows told me nothing about {' and '.join(silent)}.{some}"
    return f"This computer is protected.{some}" if look or good else "Windows told me nothing about its protection."


def report_lines(value: dict[str, Any]) -> list[str]:
    if value.get("virus_scan"):
        return ["**Windows' quick scan is running.** It usually takes a few minutes, and you can go on working. Windows locks away what it finds and shows a notice." if value.get("started") else
                "**The quick scan I started before is still running.**", f"Ask “did the scan find anything?” later, or look at {PAGES['threats']}."]
    if not value.get("computer_safety"):
        return []
    about = value["about"]
    act, look, good, unknown = ([point for point in value["points"] if point["level"] == level] for level in ("act", "look", "good", "unknown"))
    lines = []
    if about not in ("all", "antivirus", "scan") and len(act + look) == 1:
        point = (act + look)[0]
        where = f" You find it here: {point['page']}." if point["page"] else ""
        return [f"**{_HEAD[about][1]}** {point['says']} {point['do']}{where}".strip(), *([value["limits"]] if about in ("watching", "remote") else [])]
    if about == "all":
        first, _, rest = verdict(value["points"]).partition(". ")
        lines.append(f"**{first.rstrip('.')}.**{f' {rest}' if rest else ''}")
        if not act:                                                      # the verdict has said it
            unknown = [point for point in unknown if point["key"] not in _ESSENTIAL]
    elif about in _HEAD and (act or look or good):
        fine, wrong = _HEAD[about]
        lines.append(f"**{wrong if act or look and about != 'antivirus' else fine}**")
    if good and about in ("antivirus", "scan"):
        lines.append(" ".join(point["says"] for point in good))
    for point in act + look:
        lines.append(f"- {'⚠ ' if point['level'] == 'act' else ''}{point['says']}" + (f" {point['do']}" if point["do"] else "") + (f" ({point['page']})" if point["page"] else ""))
    if good and about not in ("antivirus", "scan") and (about == "all" or not (act or look)):
        lines.append(("Fine: " if about == "all" and (act or look) else "") + " ".join(point["says"] for point in good))
    lines += [point["says"] for point in unknown[:3]]
    if about in ("all", "watching", "remote"):
        lines.append(value["limits"] + (" I only read it; switching a protection on is your click in Windows." if about == "all" and (act or look) else ""))
    return [line for line in lines if line]


def report(history: list[dict[str, Any]]) -> str | None:
    for event in reversed(history or []):
        result = event.get("result") or {}
        if event.get("tool") in (TOOL_NAME, SCAN_TOOL):
            if result.get("success") and isinstance(result.get("output"), dict):
                return "\n".join(report_lines(result["output"]))
            return re.sub(r"^\w*Error:\s*", "", str(result.get("error") or "")) or None
    return None


def register(registry: Any) -> ComputerSafety:
    checker = ComputerSafety()

    def computer_safety_check(about: str = "all") -> dict[str, Any]:
        return checker.check(about)

    def virus_scan_start() -> dict[str, Any]:
        return checker.start_scan()

    registry.register(TOOL_NAME, "Whether this computer is protected, as Windows itself reports it: antivirus and what it found, firewall, updates, drive encryption, remote desktop, remote-control programs, a proxy or changed "
                      "site names, and programs using the camera or microphone. Reads only; nothing is switched on or off. about: one of these, or 'all'; 'scan' for how the last virus scan went.",
                      {"type": "object", "properties": {"about": {"type": "string", "enum": list(PARTS)}}, "additionalProperties": False}, "low", "system_read", computer_safety_check)
    registry.register(SCAN_TOOL, "Start Windows' own quick virus scan (Microsoft Defender) in the background. Windows handles what it finds; computer_safety_check with about='scan' tells how it went.",
                      {"type": "object", "properties": {}, "additionalProperties": False}, "low", "application_launch", virus_scan_start)
    return checker
