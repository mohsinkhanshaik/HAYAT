"""Terminal and PowerShell commands are judged by what they do, and the change of 6 December only tightened.

A shell tool's class ("terminal", "powershell") is not a risk of its own: app/safety/permissions.py reads the command
and hands the authority the class of what it does. Commands that act outward or destroy what cannot be brought back
now stop for a human answer in every mode; nothing that asked before runs without asking now.
"""
from __future__ import annotations

import pytest

from app.config import PROJECT_ROOT, load_yaml
from app.safety.authority import (
    CATEGORY_TIERS, COMMAND_RESOLVED_CATEGORIES, NEVER_AUTO_CATEGORIES, OWNER_AUTO_CATEGORIES, ActionRequest,
    AuthorityManager, Decision, RiskTier,
)
from app.safety.permissions import PermissionDecision, PermissionManager

ROOT = str(PROJECT_ROOT)


@pytest.fixture(scope="module")
def permissions() -> PermissionManager:
    return PermissionManager(load_yaml("config/permissions.yaml"))


def category(permissions, command: str, tool_class: str = "terminal") -> str:
    return permissions.check(tool_class, {"command": command}).category


OUTWARD = [
    "git push origin main",
    "git -C D:/elsewhere/repo push",
    "git -c user.name=x push --tags",
    "curl -d 'a=1' https://api.example.com/items",
    "curl.exe --data-binary @report.json https://api.example.com",
    "curl -X POST https://api.example.com/items",
    "curl --request PUT https://api.example.com/items/1",
    "curl -F file=@notes.txt https://upload.example.com",
    "curl --upload-file notes.txt https://upload.example.com",
    "Invoke-RestMethod -Uri https://api.example.com -Method Post -Body $body",
    "Invoke-WebRequest https://api.example.com -Method PUT",
    "iwr https://api.example.com -InFile notes.txt",
    "wget --post-data 'a=1' https://api.example.com",
    "scp notes.txt someone@host.example:/tmp",
    "sftp someone@host.example",
    "ssh someone@host.example uptime",
    "Send-MailMessage -To a@b.example -Subject hi -SmtpServer mail.example",
    "npm publish",
    "twine upload dist/*",
    "docker push example/image:1",
    "hf upload someone/repo .",
    "gh pr create --title x --body y",
    "gh release upload v1 dist/app.zip",
    "Invoke-Command -ComputerName server01 -ScriptBlock { Get-Process }",
]
DESTRUCTIVE = [
    "Remove-Item -Recurse -Force data",
    "Remove-Item -Recurse -Force .\\download\\videos",
    "Remove-Item -Recurse -Force C:\\Users\\Jane Doe\\Documents",
    "Remove-Item -r $env:USERPROFILE\\Pictures",
    "ri -Recurse -Force ..\\other-project",
    "rm -rf .",
    "rm -rf /",
    "rm -rf ~/projects",
    "rd /s /q ..\\other",
    "rmdir /s /q C:\\Users\\Jane Doe\\Desktop",
    "del /s /q %USERPROFILE%\\Documents\\*",
    "Get-ChildItem -Filter *.tmp | Remove-Item -Recurse",
    "Remove-Item -Recurse -Force *",
    "del /q *",
    "Remove-Item * -Force",
    "git clean -fdx",
    "git clean -f",
    "git reset --hard HEAD~1",
    "git push --force origin main",
    "git push -f",
    "Clear-RecycleBin -Force",
    "format E: /q",
    "Remove-Partition -DiskNumber 1 -PartitionNumber 2",
    "cmd /c \"rd /s /q data\"",
    "powershell -NoProfile -Command \"Remove-Item -Recurse -Force data\"",
    "Start-Process cmd -ArgumentList '/c rd /s /q data'",
    "gci -r | % { Remove-Item $_ -Force }",
    "cd C:\\Users\\Jane Doe\\Documents; Remove-Item -Recurse build",
    "Remove-Item -Recurse -Force app",
    "Remove-Item -Recurse -Force (Get-Location)",
    "& { & { & { & { & { & { Remove-Item -Recurse -Force data } } } } } }",
    "python -c \"import shutil; shutil.rmtree('data')\"",
    "git checkout -- .",
    "robocopy src dst /MIR",
]
#: Refused outright before any class is chosen, which is stronger than asking (the protected-system rules).
ALREADY_REFUSED = [
    "Format-Volume -DriveLetter E",
    "Clear-Disk -Number 1 -RemoveData",
    "Initialize-Disk -Number 2",
    "Start-Process powershell -Verb RunAs",
]
UNCHANGED = [  # local work whose class did not change
    ("git status", "powershell_safe"),
    ("git log --grep push", None),
    ("git clean -n", None),
    ("curl https://example.com/data.json", "powershell_unknown"),
    ("curl -f -o data.json https://example.com/data.json", "powershell_unknown"),
    ("Invoke-WebRequest https://example.com/data.json -OutFile data.json", "powershell_unknown"),
    ("Remove-Item -Recurse -Force build", "powershell_unknown"),
    ("Remove-Item -Recurse -Force .\\dist\\old", "powershell_unknown"),
    ("Remove-Item old.log", "powershell_unknown"),
    ("del notes-old.txt", "powershell_unknown"),
    ("ssh-keygen -t ed25519 -f key", "powershell_unknown"),
    ("git commit -m \"git push --force is never used here\"", None),
    ("Remove-Item -Recurse -Force build -ErrorAction SilentlyContinue", None),
    ("gci build -r | % { Remove-Item $_.FullName -Force }", None),
    ("cd data\\work\\proj && rm -rf build", None),
    ("Remove-Item -Recurse -Force $env:TEMP\\hayat-test", None),
    ("rm -rf node_modules", None),
    ("Remove-Item -Recurse data -WhatIf", None),
    ("git push --help", None),
]


@pytest.mark.parametrize("command", OUTWARD)
def test_commands_that_act_outward_are_their_own_class(permissions, command):
    assert category(permissions, command) == "shell_outward", command
    assert category(permissions, command, "powershell_unknown") == "shell_outward"


@pytest.mark.parametrize("command", DESTRUCTIVE)
def test_commands_that_destroy_what_cannot_come_back_are_their_own_class(permissions, command):
    assert category(permissions, command) == "shell_destructive", command


@pytest.mark.parametrize("command, expected", UNCHANGED)
def test_ordinary_local_commands_keep_their_class(permissions, command, expected):
    found = category(permissions, command)
    assert found not in {"shell_outward", "shell_destructive"}, command
    if expected:
        assert found == expected, command


@pytest.mark.parametrize("command", ALREADY_REFUSED)
def test_what_was_refused_outright_stays_refused(permissions, command):
    assert permissions.check("terminal", {"command": command}).decision is PermissionDecision.DENY, command


def test_the_new_classes_never_lose_a_refusal_or_elevation(permissions):
    assert permissions.check("terminal", {"command": "certutil -urlcache -f http://x.example/a.exe a.exe"}).decision \
        is PermissionDecision.DENY
    assert category(permissions, "shutdown /r /t 0") == "restart_computer"
    assert category(permissions, "Stop-Computer -Force") == "shutdown_computer"
    assert category(permissions, "New-Service demo -BinaryPathName x") == "powershell_admin"


def test_the_working_folder_decides_what_a_relative_delete_reaches(permissions):
    """The shell tools run in any allowed root; a relative path is read from there, not from the project."""
    import tempfile
    from pathlib import Path

    def where(folder: str) -> str:
        return permissions.check("terminal", {"command": "rm -rf build", "working_directory": folder}).category

    assert where(str(Path.home() / "Documents")) == "shell_destructive"   # the owner's own files
    assert where("data") == "shell_destructive"                           # HAYAT's data
    assert where("data/work/project") == "powershell_unknown"             # HAYAT's scratch folder
    assert where(tempfile.gettempdir()) == "powershell_unknown"           # the system's temporary folder
    assert where(".") == "powershell_unknown"                             # the project's own build folder


def test_the_reason_says_what_the_command_would_do(permissions):
    result = permissions.check("terminal", {"command": "git push origin main"})
    assert result.decision is PermissionDecision.ASK
    assert "pushes" in result.reason and result.classification["consequence"] == "shell_outward"


@pytest.mark.parametrize("name", ["shell_outward", "shell_destructive", "restart_computer", "shutdown_computer",
                                  "powershell_admin"])
def test_outward_destructive_and_power_commands_ask_in_every_mode(name):
    assert CATEGORY_TIERS[name] is RiskTier.HIGH_CONSEQUENCE and name in NEVER_AUTO_CATEGORIES
    authority = AuthorityManager(owner_mode=True)
    authority.open_envelope({name}, turn_id="t1", session_id="s1")  # the owner's own message cannot carry it
    request = ActionRequest(tool="terminal", category=name, arguments={"command": "x"}, explicitly_requested=True,
                            turn_id="t1", session_id="s1")
    assert authority.evaluate(request).decision is Decision.REQUIRE_APPROVAL
    with pytest.raises(PermissionError):
        authority.grant(name)  # and it can never be granted ahead of time


@pytest.mark.parametrize("name", sorted(COMMAND_RESOLVED_CATEGORIES))
def test_a_shell_class_that_reaches_authority_unread_needs_approval(name):
    assert name in CATEGORY_TIERS and name not in OWNER_AUTO_CATEGORIES
    for owner_mode in (False, True):
        decision = AuthorityManager(owner_mode=owner_mode).evaluate(
            ActionRequest(tool="terminal", category=name, arguments={"command": "dir"}, explicitly_requested=True))
        assert decision.decision is Decision.REQUIRE_APPROVAL, (name, owner_mode)


#: The tiers before 6 December 2026: what each command's class used to be worth. Restart and shutdown were missing from
#: the table and fell to the default, EXTENDED.
OLD_TIERS = {"powershell_safe": RiskTier.ORDINARY, "powershell_unknown": RiskTier.EXTENDED,
             "powershell_admin": RiskTier.HIGH_CONSEQUENCE, "restart_computer": RiskTier.EXTENDED,
             "shutdown_computer": RiskTier.EXTENDED, "terminal": RiskTier.EXTENDED}


def test_the_change_only_tightened(permissions, monkeypatch):
    """Every command is worth at least what it was before, and nothing refused before is allowed now."""
    from test_command_policy import MUST_DENY  # tests/ is on the path: the module pytest already loaded

    from app.safety import command_policy

    corpus = [*OUTWARD, *DESTRUCTIVE, *ALREADY_REFUSED, *(command for command, _ in UNCHANGED),
              *(command for _, command in MUST_DENY),
              "Get-ChildItem", "python -m pytest -q", "shutdown /s /t 0", f"Get-ChildItem {ROOT}"]
    new = {command: permissions.check("terminal", {"command": command}) for command in corpus}
    monkeypatch.setattr(command_policy, "shell_risk", lambda *args, **kwargs: None)
    old = {command: permissions.check("terminal", {"command": command}) for command in corpus}
    for command in corpus:
        if old[command].decision is PermissionDecision.DENY:
            assert new[command].decision is PermissionDecision.DENY, command
            continue
        assert CATEGORY_TIERS[new[command].category] >= OLD_TIERS[old[command].category], command


def test_every_class_a_tool_or_a_command_can_have_is_listed():
    """No registered tool and no resolved command falls to the unlisted default tier."""
    from app.runtime import build_runtime

    resolved = {"powershell_safe", "powershell_unknown", "powershell_admin", "restart_computer", "shutdown_computer",
                "shell_outward", "shell_destructive"}
    assert resolved <= set(CATEGORY_TIERS)
    runtime = build_runtime(use_model=False, start_background_services=False)
    try:
        classes = {runtime.registry.get(name).permission for name in runtime.registry.names()}
    finally:
        runtime.close()
    assert not classes - set(CATEGORY_TIERS), sorted(classes - set(CATEGORY_TIERS))
