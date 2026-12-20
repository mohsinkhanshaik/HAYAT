"""The tools studio's certificate lines (app/evaluation/certificate_view.py, 2026-12-20): what the release
certificate found for a tool, in plain words, read from the certificate every build ships."""
from __future__ import annotations

import json

from app.evaluation import certificate_view
from app.evaluation.certificate_view import describe, load


def test_the_shipped_certificate_reads_and_names_every_check():
    data = load()
    assert data is not None and len(data["tools"]) >= 690
    lines = describe("market_brief", data)
    text = "\n".join(lines)
    assert lines[0].startswith("Certificate of 20") and "certified: every check it was given passed" in lines[0]
    assert "Permission tier: passive" in text
    assert "Inputs: wrong or missing arguments are refused before it runs." in text
    assert "Runs for you at this computer, you from a phone or another device, the background learner; refused when" in text
    assert "With the network cut, 5 ways: connection refused: said it was unavailable" in text
    assert "refused again after recovering: said it was unavailable" in text
    assert "Live, through Tor:" in text and "Finding:" not in text


def test_a_tool_for_review_says_why():
    data = load()
    reviewed = sorted(name for name, entry in data["tools"].items() if entry.get("status") == "review")
    assert reviewed  # five at v1.5.0: the tools that answer from this computer
    text = "\n".join(describe(reviewed[0], data))
    assert "for review: a check found something a person should look at" in text
    assert "Finding:" in text
    if "reported success" in text:
        assert "the check cannot tell that from made-up data" in text


def test_missing_newer_and_unreadable_certificates_are_said_plainly(tmp_path, monkeypatch):
    data = {"made_at": "2026-12-20T06:30:25Z", "commit": "61b0bb08725350886e9a", "tools": {
        "toy": {"status": "failing", "checked": ["authority", "live"], "tier": "HIGH_CONSEQUENCE",
                "authority": {"ran": {"LOCAL_OWNER": True, "UNTRUSTED_EXTERNAL_CONTENT": True},
                              "problems": ["ran for untrusted content"]},
                "live": {"status": "failed", "seconds": 3.4, "crashed": True},
                "findings": [f"finding {number}" for number in range(6)]}}}
    text = "\n".join(describe("toy", data))
    assert "Certificate of 2026-12-20 (code 61b0bb0): failing: a check found a fault" in text
    assert "asks you each time" in text and "NOT refused when instructions" in text
    assert "Authority problem: ran for untrusted content" in text
    assert "Live, through Tor: failed in 3 s (crashed)." in text
    assert "finding 3" in text and "… and 2 more findings" in text
    assert describe("brand_new_tool", data) == [
        "Certificate of 2026-12-20: this tool is newer than the certificate, so it has not been certified yet."]

    monkeypatch.setattr(certificate_view, "CERTIFICATE", tmp_path / "absent.json")
    assert load() is None and describe("toy")[0].startswith("Certificate: none in this installation")
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert load(broken) is None
    good = tmp_path / "good.json"
    good.write_text(json.dumps(data), encoding="utf-8")
    assert load(good)["commit"].startswith("61b0bb0") and load(good) is load(good)  # read once per change
