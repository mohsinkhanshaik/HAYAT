"""What HAYAT does for the owner's own safety: this computer's protection, leaked and new passwords, and the steps after a scam
(app/computer_safety.py, app/leak_check.py, app/after_a_scam.py). Nothing here reads this computer or goes online."""

from __future__ import annotations

import hashlib
import math
import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest

from app import after_a_scam, computer_safety, leak_check
from app.computer_safety import ComputerSafety
from app.intent.models import IntentKind
from app.intent.router import IntentRouter
from app.session import SessionState


def ago(days: float) -> str:
    """So long ago. Whole days are counted from noon: between 23:00 and midnight in winter, 120 days back was a day later by the
    summer clock of that time, and "4 months ago" was 3 (the public build's run of 24 December 2026, at 23:43)."""
    moment = datetime.now(UTC) if days % 1 or not days else datetime.now().replace(hour=12, minute=0).astimezone()
    return (moment - timedelta(days=days)).isoformat()


def finding(category="x", subject="app.exe", detail="does something", severity="attention", **evidence):
    return SimpleNamespace(category=category, subject=subject, detail=detail, severity=severity, evidence=evidence)


class Watch:
    """app/safety/watch.py with given answers."""

    def __init__(self, **rows):
        self.rows = rows

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        found = self.rows.get(name, [])
        return lambda: (_ for _ in ()).throw(found) if isinstance(found, Exception) else found


GOOD = {"products": [{"name": "Windows Defender", "state": 397568}], "defender": {"on": True, "watching": True, "tamper": True, "updated": ago(0), "age": 0, "quick": ago(1)}, "threats": [], "firewalls": [],
        "patched": ago(9), "drive": 1}
PROFILE = r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy"
SAFE = {(f"{PROFILE}\\{name}", "EnableFirewall"): 1 for name in ("PublicProfile", "StandardProfile", "DomainProfile")} | {
    (r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections"): 1}


def safety(tmp_path, windows=None, settings=None, hosts="127.0.0.1 localhost\n", **rows):
    (tmp_path / "hosts").write_text(hosts, encoding="utf-8")
    values = SAFE | (settings or {})
    return ComputerSafety(lambda parts: GOOD | (windows or {}), lambda root, path, name: values.get((path, name)), Watch(**rows), tmp_path / "hosts")


def levels(found):
    return {(point["key"], point["level"]) for point in found["points"]}


# ---------------------------------------------------------------------- this computer
def test_a_protected_computer_is_called_protected(tmp_path):
    found = safety(tmp_path).check()
    assert {level for _key, level in levels(found)} == {"good"} and {key for key, _level in levels(found)} >= {"antivirus", "threats", "firewall", "updates", "encryption", "remote", "watching"}
    said = "\n".join(computer_safety.report_lines(found))
    assert said.startswith("**This computer is protected.**") and "Defender is on" in said and "An intruder who hides from Windows" in said and "→" not in said


def test_a_computer_windows_says_nothing_about_is_not_called_protected(tmp_path):
    """"This computer is protected" stood above "Windows did not say whether an antivirus is running" (live, 2026-12-24)."""
    silent = computer_safety.report_lines(ComputerSafety(lambda parts: {}, lambda root, path, name: None, Watch(), tmp_path / "hosts").check())
    assert silent[0].startswith("**I can't tell whether this computer is protected: Windows told me nothing about its antivirus and its firewall.**") and "is protected.**" not in silent[0]
    assert not any("whether an antivirus" in line or "whether its firewall" in line for line in silent[1:])          # the first line has said it
    part = computer_safety.verdict([{"key": "antivirus", "level": "unknown"}, {"key": "firewall", "level": "good"}, {"key": "watching", "level": "look"}])
    assert part == "I can't tell whether this computer is protected: Windows told me nothing about its antivirus. One thing is worth a look."
    assert computer_safety.verdict([{"key": "updates", "level": "unknown"}, {"key": "firewall", "level": "good"}]) == "This computer is protected." and computer_safety.verdict([]).startswith("Windows told me nothing")


def test_what_is_wrong_comes_first_with_the_page_that_mends_it(tmp_path):
    off = {(f"{PROFILE}\\{name}", "EnableFirewall"): 0 for name in ("PublicProfile", "StandardProfile", "DomainProfile")}
    found = safety(tmp_path, {"defender": GOOD["defender"] | {"tamper": False}}, off).check()
    assert found["points"][0]["key"] == "firewall" and found["points"][0]["level"] == "act" and "every kind of network" in found["points"][0]["says"]
    said = computer_safety.report_lines(found)
    assert said[0] == "**One thing needs you.**" and "Windows Security → Firewall & network protection" in said[1] and "Tamper protection is off" in said[2]
    assert said[1].startswith("- ⚠ ") and not said[2].startswith("- ⚠ ")


@pytest.mark.parametrize("windows, settings, key, level, words", [
    ({}, {(f"{PROFILE}\\PublicProfile", "EnableFirewall"): 0}, "firewall", "act", "off on public networks"),
    ({}, {(f"{PROFILE}\\DomainProfile", "EnableFirewall"): 0}, "firewall", "good", "on"),                                          # a home computer is in no company network
    ({}, {(r"SOFTWARE\Policies\Microsoft\WindowsFirewall\PublicProfile", "EnableFirewall"): 0}, "firewall", "act", "public"),       # a policy goes before the setting
    ({"firewalls": [{"name": "Norton 360", "state": 0x41000}]}, {(f"{PROFILE}\\PublicProfile", "EnableFirewall"): 0}, "firewall", "good", "Norton 360"),
    ({"products": [{"name": "Windows Defender", "state": 393472}, {"name": "Bitdefender Antivirus", "state": 266240}], "defender": {"on": False}}, {}, "antivirus", "good", "Bitdefender Antivirus is on"),
    ({"products": [{"name": "Avast", "state": 266256}], "defender": {}}, {}, "antivirus", "look", "out of date"),
    ({"defender": {"on": True, "watching": False}}, {}, "antivirus", "act", "real-time protection is off"),
    ({"defender": {}, "products": []}, {}, "antivirus", "act", "No antivirus"),
    ({"defender": GOOD["defender"] | {"age": 30, "updated": ago(30)}}, {}, "antivirus", "look", "30 days ago"),
    ({"threats": [{"name": "Trojan:Win32/X", "active": True, "on": ago(1)}]}, {}, "threats", "act", "still there: Trojan:Win32/X"),
    ({"threats": [{"name": "Trojan:Win32/X", "active": False, "on": ago(3)}, {"name": "Y", "active": False, "on": ago(80)}]}, {}, "threats", "look", "1 suspicious file in the last 30 days"),
    ({"patched": ago(120)}, {}, "updates", "act", "4 months ago"), ({"patched": ago(50)}, {}, "updates", "look", "50 days ago"), ({"patched": None}, {}, "updates", "unknown", "did not say"),
    ({"drive": 2}, {}, "encryption", "look", "not encrypted"), ({"drive": None}, {}, "encryption", "unknown", "did not say"),
    ({}, {(r"SYSTEM\CurrentControlSet\Control\Terminal Server", "fDenyTSConnections"): 0}, "remote", "look", "Remote Desktop is on"),
    ({}, {(r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System", "EnableLUA"): 0}, "prompt", "act", "no longer asks"),
])
def test_each_part(tmp_path, windows, settings, key, level, words):
    point = next(point for point in safety(tmp_path, windows, settings).check()["points"] if point["key"] == key)
    assert point["level"] == level and words in point["says"], point


def test_a_proxy_or_a_changed_name_is_seen_and_a_blocked_one_is_not(tmp_path):
    base = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
    found = safety(tmp_path, settings={(base, "ProxyEnable"): 1, (base, "ProxyServer"): "10.9.8.7:8080"}, hosts="8.8.4.4 www.paypal.com # x\n0.0.0.0 ads.google.com\n").check()
    says = [point["says"] for point in found["points"] if point["key"] == "route"]
    assert len(says) == 2 and any("10.9.8.7:8080" in text for text in says) and any("www.paypal.com" in text and "google" not in text for text in says)
    assert not [point for point in safety(tmp_path, settings={(base, "ProxyEnable"): 1, (base, "ProxyServer"): "127.0.0.1:9050"}).check()["points"] if point["key"] == "route"]


def test_who_watches_and_who_steers(tmp_path):
    found = safety(tmp_path, remote_access_tools=[finding(subject="AnyDesk")], sensor_users=[finding(subject=r"C:\Program Files\Zoom\bin\Zoom.exe", sensor="camera")]).check("watching")
    assert sorted(point["key"] for point in found["points"] if point["level"] == "look") == ["remote", "watching"]
    said = "\n".join(computer_safety.report_lines(found))
    assert "Zoom is using the camera right now" in said and "AnyDesk is running" in said and said.startswith("**Something is worth a look.**")
    assert "I see nothing watching you" in "\n".join(computer_safety.report_lines(safety(tmp_path).check("watching")))
    assert "could not look at everything" in "\n".join(computer_safety.report_lines(safety(tmp_path, sensor_users=OSError("denied")).check("watching")))


def test_one_question_gets_one_answer(tmp_path):
    assert computer_safety.report_lines(safety(tmp_path).check("firewall")) == ["**Yes, your firewall is on.**", "Firewall: on."] or \
        "\n".join(computer_safety.report_lines(safety(tmp_path).check("firewall"))).startswith("**Yes, your firewall is on.**")
    off = safety(tmp_path, settings={(f"{PROFILE}\\PublicProfile", "EnableFirewall"): 0}).check("firewall")
    assert computer_safety.report_lines(off) == ["**No.** The Windows firewall is off on public networks. Turn it on for that network. You find it here: Windows Security → Firewall & network protection."]


def test_a_part_that_cannot_be_read_does_not_hide_the_others(tmp_path):
    def broken(parts):
        raise RuntimeError("Windows is busy")
    checker = safety(tmp_path)
    checker.windows = broken
    assert ("firewall", "good") in levels(checker.check()) and ("antivirus", "unknown") in levels(checker.check())


def test_a_scan_is_started_once_and_its_result_is_told(tmp_path, monkeypatch):
    from app.security import scanner

    monkeypatch.setattr(scanner.DefenderFileScanner, "executable", tmp_path / "MpCmdRun.exe", raising=False)
    monkeypatch.setattr(scanner, "DefenderFileScanner", lambda: SimpleNamespace(executable=tmp_path / "MpCmdRun.exe"))
    checker, started = safety(tmp_path), []
    first = checker.start_scan(lambda command, **options: started.append(command))
    assert first["started"] and started == [[str(tmp_path / "MpCmdRun.exe"), "-Scan", "-ScanType", "1"]]
    assert not checker.start_scan(lambda command, **options: started.append(command))["started"] and len(started) == 1
    assert "still running" in "\n".join(computer_safety.report_lines(checker.check("scan")))
    checker.windows = lambda parts: GOOD | {"defender": GOOD["defender"] | {"quick": ago(-0.01)}, "threats": [{"name": "Trojan:Win32/X", "active": False, "on": ago(-0.005)}]}
    assert "found 1 thing: Trojan:Win32/X" in "\n".join(computer_safety.report_lines(checker.check("scan")))
    other = safety(tmp_path, {"products": [{"name": "Bitdefender Antivirus", "state": 266240}]})
    with pytest.raises(PermissionError, match="open Bitdefender Antivirus"):
        other.start_scan(lambda *args, **options: started.append(args))
    with pytest.raises(PermissionError, match="not running"):
        safety(tmp_path, {"defender": {}, "products": []}).start_scan(lambda *args, **options: started.append(args))
    assert len(started) == 1


@pytest.mark.parametrize("said, about", [
    ("Is my computer safe?", "all"), ("has my laptop been hacked?", "all"), ("do i have a virus?", "all"), ("check my computer's security", "all"), ("is my firewall on?", "firewall"), ("Is Windows Defender on?", "antivirus"),
    ("is my computer up to date?", "updates"), ("when was my pc last updated?", "updates"), ("is my drive encrypted?", "encryption"), ("is bitlocker on?", "encryption"), ("is remote desktop on?", "remote"),
    ("is someone controlling my computer?", "remote"), ("what is using my microphone?", "watching"), ("is someone using my camera?", "watching"), ("did the scan find anything?", "scan"),
])
def test_what_asks_about_this_computer(said, about):
    assert computer_safety.safety_question(said) == {"about": about}
    routed = IntentRouter(None).route(said, SessionState())
    assert routed.intent == IntentKind.ACTION and routed.entities["modality"] == "computer_safety_check" and not routed.requires_research
    assert routed.entities["safety_steps"][0]["arguments"] == {"about": about}


@pytest.mark.parametrize("said", ["what is a firewall?", "how do i turn on the firewall?", "is windows 11 better than windows 10?", "is my computer on?", "scan the qr code", "do i need an antivirus?", "is my drive full?",
                                  "is my pc fast enough for games?", "is my friend's laptop hacked?", "is this app safe?", "is my laptop safe to use on a plane?", "write a script that checks if my firewall is on",
                                  "is someone at the door?", "scan this document", "is windows defender good enough?"])
def test_what_is_another_question(said):
    assert computer_safety.safety_question(said) is None


def test_scan_requests():
    assert all(computer_safety.safety_question(said) == {"scan": "start"} for said in ("scan my computer for viruses", "Scan my computer", "run a virus scan", "please check my pc for malware"))


# ---------------------------------------------------------------------- passwords
class Range:
    """The service of leaked passwords, with given endings."""

    def __init__(self, *known, fail=None):
        self.known, self.fail, self.asked = known, fail, []

    def keyed_text(self, method, url, *, secrets=(), request_headers=None, **_options):
        if self.fail:
            raise self.fail
        self.asked.append((method, url, secrets, request_headers))
        rows = [f"{hashlib.sha1(password.encode()).hexdigest().upper()[5:]}:{times}" for password, times in self.known]
        return "\r\n".join(["0018A45C4D1DEF81644B54AB7F969B88D65:0", *rows, "FFF:3"])


def test_a_password_is_looked_up_without_being_told():
    service = Range(("Summer2024", 4218))
    found = leak_check.LeakCheck(service).password("Summer2024")
    assert found["times"] == 4218
    method, url, secrets, headers = service.asked[0]
    digest = hashlib.sha1(b"Summer2024").hexdigest().upper()
    assert method == "GET" and url == leak_check.RANGE + digest[:5] and secrets == (digest[:5],) and headers == {"Add-Padding": "true"}
    assert digest[5:] not in url and "Summer" not in url and "Summer2024" not in str(found)
    level, said = leak_check.said(found)
    assert level == "act" and "4,218 times" in said and "year" in said and "Summer2024" not in said
    assert leak_check.LeakCheck(Range()).password("kofmut-Bivxar-pyd4em")["times"] == 0


def test_the_five_characters_do_not_reach_the_transfer_log(monkeypatch):
    from app import transfers
    from app.research.fetcher import PublicFetcher

    lines = []
    monkeypatch.setattr(transfers, "transfers", lambda: SimpleNamespace(web=lambda url, **details: lines.append((url, details))))
    fetcher = PublicFetcher("HAYAT-Test/1.0", delay=0, respect_robots=False)
    fetcher.client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, text="ABC:1")))
    monkeypatch.setattr(fetcher, "validate_url", lambda url: url)
    leak_check.LeakCheck(fetcher).password("Summer2024")
    start = hashlib.sha1(b"Summer2024").hexdigest().upper()[:5]
    assert lines and all(start not in str(line) for line in lines) and "pwnedpasswords.com/range/…" in lines[0][0]


def test_without_internet_the_computer_still_judges_the_password():
    found = leak_check.LeakCheck(Range(fail=httpx.ConnectError("offline"))).password("qwerty12")
    assert found["times"] is None and leak_check.said(found)[0] == "look" and "couldn't reach" in leak_check.said(found)[1] and "1234 or qwer" in leak_check.said(found)[1]
    assert leak_check.said({"times": None, "weak": []})[0] == "unknown"


@pytest.mark.parametrize("password, words", [("abc", "short"), ("8301749265018", "only digits"), ("aaaaaabbbbbb", "repeats"), ("P@ssw0rd!2024x", "tried first"), ("xk-qwerty-zzfo-1", "run of keys"), ("Bzfkq-Trmpl-1987", "a year")])
def test_what_makes_a_password_easy_to_guess(password, words):
    assert any(words in point for point in leak_check.weak_points(password))


def test_a_password_that_is_made_is_random_and_strong():
    made = [leak_check.make_password() for _ in range(300)]
    assert len(set(made)) == 300 and all(re.fullmatch(r"[a-zA-Z2-9]{6}-[a-zA-Z2-9]{6}-[a-zA-Z2-9]{6}", one) for one in made)
    assert all(sum(letter.isupper() for letter in one) == 1 and sum(letter.isdigit() for letter in one) == 1 for one in made)
    assert not any(leak_check.weak_points(one) for one in made)
    assert 12 * math.log2(19) + 6 * math.log2(6) + math.log2(5 * 17) - 5 > 60                      # far more than can be tried


@pytest.mark.parametrize("said, kind", [
    ("Has my password been leaked?", "password"), ("is my password safe?", "password"), ("is my password strong?", "password"), ("check my password", "password"), ("make me a strong password", "new"), ("generate a password", "new"),
    ("password generator", "new"), ("is my email on the dark web?", "address"), ("check the dark web for my email", "address"), ("was my data leaked?", "address"), ("has me@example.org been pwned?", "address"),
    ("is hunter2 a good password?", "typed"), ("is my password Sommer2024! strong?", "typed"), ("how strong is the password Tr0ub4dor&3?", "typed"), ("my password is liverpool1, is it safe?", "typed"),
    ("what makes a strong password?", ""), ("i forgot my password", ""), ("how do i change my windows password?", ""), ("write a script that generates a password", ""), ("is my wifi password strong?", ""),
    ("is a passphrase a good password?", ""), ("is this a good password?", ""), ("which password manager is best?", ""), ("has linkedin been breached?", ""),
])
def test_what_asks_about_passwords_and_leaks(said, kind):
    assert leak_check.leak_question(said) == kind
    if kind:
        routed = IntentRouter(None).route(said, SessionState())
        assert routed.intent == IntentKind.CONVERSATION and routed.response == leak_check.reply(kind) and not routed.requires_research
        assert kind == "address" or leak_check.WHERE in routed.response


def test_no_reply_repeats_the_password():
    assert "hunter2" not in IntentRouter(None).route("is hunter2 a good password?", SessionState()).response


@pytest.mark.parametrize("said, what", [
    ("my password is liverpool1", "A password"), ("the password for netflix is abc12", "A password"), ("my bank pin is 4711", "A PIN"), ("my card number is 4539 5787 6362 1486", "A card number"), ("my cvv is 123", "A security code"),
    ("my seed phrase is apple river stone cloud window table", "A recovery phrase"),
    ("my wifi password is in the blue notebook", ""), ("my password is too weak", ""), ("stripe's test card is 4242 4242 4242 4242", ""), ("the pin is on the map", ""), ("my mother's birthday is 4 May", ""), ("i use a password manager", ""),
])
def test_what_must_not_be_remembered(said, what):
    from app.safety.sensitive import redact_text, too_secret_to_keep

    assert too_secret_to_keep(said) == what
    if what and what != "A recovery phrase":
        assert what == "A password" or not any(sign.isdigit() for sign in redact_text(said, include_digest=False)[0])


def test_a_number_alone_is_no_secret():
    from app.safety.sensitive import redact_text

    for said in ("4711 is a perfume", "4539578763621486 * 3", "order 1234567890123456 has shipped", "the pin number of the socket is 7", "call me at 02079460018"):
        assert redact_text(said)[0] == said


# ---------------------------------------------------------------------- after a scam
@pytest.mark.parametrize("said, cases", [
    ("I gave my card details to a fake site", ["card"]), ("my mother gave her card details to a fake site", ["card"]), ("I sent 2000 dollars to a scammer", ["paid"]), ("my dad let a scammer onto his computer", ["remote"]),
    ("i installed anydesk because microsoft called me", ["remote"]), ("I told them the code they texted me, it was a scam", ["code"]), ("i entered my password on a phishing page", ["password"]), ("my facebook was hacked", ["account"]),
    ("someone took over my instagram account", ["account"]), ("i sent a scammer a photo of my passport", ["identity"]), ("he is blackmailing me with videos", ["blackmail"]), ("I clicked a link in a scam email", ["link"]),
    ("i was scammed", ["scammed"]), ("I think I've been scammed, what do I do?", ["scammed"]), ("my password was leaked, what now?", ["leaked"]), ("what should I do after a data breach?", ["leaked"]),
    ("I let the scammer onto my computer and sent him 500 euros", ["remote", "paid"]),
])
def test_what_happened(said, cases):
    assert after_a_scam.what_happened(said) == cases
    routed = IntentRouter(None).route(said, SessionState())
    assert routed.classification_source == "after_a_scam" and routed.response.startswith(("I'm sorry", "If you only", "That happens"))


@pytest.mark.parametrize("said", ["i sent money to my brother", "i paid the invoice yesterday", "i clicked the link you gave me and it does not open", "i gave my password to my wife", "write a story about a man who sent money to a scammer",
                                  "how do scammers get your card details?", "who hacked sony?", "they lost $65 billion in the madoff fraud", "what is a sim swap?", "what should a company do after a data breach?",
                                  "our customers' data was leaked", "i typed my password wrong three times", "is this a scam? You won a prize"])
def test_what_did_not_happen_to_the_owner(said):
    assert after_a_scam.what_happened(said) == []


def test_the_steps_fit_the_country_and_name_the_bank_once():
    british = after_a_scam.reply(["remote", "paid", "card"], "GB")
    assert british.count("159 connects") == 1 and "£85,000" in british and "reportfraud.police.uk" in british and british.index("off the internet") < british.index("159 connects")
    american = after_a_scam.reply(["identity"], "US")
    assert "IdentityTheft.gov" in american and "ReportFraud.ftc.gov" in american and "£" not in american
    assert "1930" in after_a_scam.reply(["paid"], "IN") and "901" in after_a_scam.reply(["card"], "AE") and "your country's police" in after_a_scam.reply(["card"], "FR")
    assert "{" not in "".join(after_a_scam.reply([name], country) for name in after_a_scam.CASES for country in ("GB", "US", "AE", "IN", "FR"))
    assert "**** " not in british and set(after_a_scam.CHOICES) == set(after_a_scam.CASES) - {"scammed"}
    assert after_a_scam.reply(["link"], "GB").startswith("If you only opened it") and "report@phishing.gov.uk" in after_a_scam.reply(["link"], "GB")
    assert len(re.findall(r"^### ", after_a_scam.reply(list(after_a_scam.CHOICES), "GB", most=20), re.M)) == len(after_a_scam.CHOICES)


# ---------------------------------------------------------------------- in chat
def test_the_checks_answer_in_chat(tmp_path, monkeypatch):
    from app.runtime import build_runtime

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        def say(words):
            return runtime.assistant.handle(words).response.display_text

        given = safety(tmp_path, settings={(f"{PROFILE}\\PublicProfile", "EnableFirewall"): 0})
        monkeypatch.setattr(ComputerSafety, "check", lambda self, about="all", real=ComputerSafety.check: real(given, about))
        assert say("Is my firewall on?").startswith("**No.** The Windows firewall is off on public networks.")
        assert say("is my computer safe?").startswith("**One thing needs you.**")
        assert "Studios → Security → Passwords" in say("Has my password been leaked?")
        assert "Call" in say("I gave my card details to a fake site")
        for secret in ("liverpool1", "4711"):
            said = say("remember that my password is liverpool1" if secret == "liverpool1" else "remember my bank pin is 4711")
            assert said.startswith("I didn't save that.") and secret not in said and "blue notebook" in said
        assert say("remember that my wifi password is in the blue notebook") == "Understood. I’ll remember that."
        with runtime.memory.connect() as db:
            kept = " ".join(str(value) for table in ("memories", "conversations") for row in db.execute(f"SELECT content FROM {table}").fetchall() for value in tuple(row))
        assert "liverpool1" not in kept and "4711" not in kept and "blue notebook" in kept
    finally:
        runtime.close()
