"""A result nobody wrote a text for is read out as it is (app/plain_words.py) instead of "it returned nothing to show you"."""
from __future__ import annotations

from types import SimpleNamespace

from app.plain_words import in_words, label, report, value


def step(tool, output, passed=True, success=True):
    return {"tool": tool, "result": {"success": success, "output": output}, "verification": {"passed": passed}}


def test_values_are_said_as_a_person_writes_them():
    assert [label(key) for key in ("interval_seconds", "publishing_ready", "gpu_memory_used_mb", "url", "bytes", "expiresAt")] == ["Interval", "Publishing ready", "GPU memory used", "Address", "Size", "Expires"]
    assert (value(True), value(False), value(2048, "size_bytes"), value(180, "interval_seconds"), value(.64, "confidence"), value(93043), value(2026, "year")) == ("yes", "no", "2.0 KB", "3 min", "64 %", "93,043", "2026")
    assert value("2026-12-22", "due") == "22 December 2026" and value("verified_outcomes_only", "selection") == "verified outcomes only" and value("read_file", "tool") == "read_file"
    assert value("word " * 200).endswith("word …") and len(value("word " * 200)) < 330


def test_money_in_cents_and_times_for_programs_are_put_right():
    said = in_words("invoice_get", {"number": "INV-1", "currency": "USD", "subtotal_cents": 25050, "tax_bp": 1900, "total_cents": 29810, "client": "Acme"})
    assert "Subtotal: 250.50 USD" in said and "Tax: 19 %" in said and "Total: 298.10 USD" in said and "Currency" not in said and "cents" not in said
    timer = in_words("countdown_timer_start", {"label": "tea", "goes_off": "5:42 AM", "left": "2 minutes 59 seconds", "seconds_left": 179, "seconds": 180})
    assert "Left: 2 minutes 59 seconds" in timer and "179" not in timer
    assert "Added: 22 December 2026" in in_words("x", {"added": 1_797_946_622.08, "name": "Sam"}) or "Added: 21 December 2026" in in_words("x", {"added": 1_797_946_622.08, "name": "Sam"})
    twice = in_words("install_package", {"name": "requsts", "refused_because": "It is one character away from requests.", "error": "It is one character away from requests."})
    assert twice.count("one character away") == 1


def test_lists_sentences_and_what_does_not_fit():
    many = in_words("client_list", {"count": 14, "clients": [{"name": f"Client {n}", "email": f"c{n}@example.org"} for n in range(14)]})
    assert many.startswith("Clients (14):\n  - Client 0 — email: c0@example.org") and many.endswith("… and 2 more") and "Count" not in many
    assert in_words("client_list", {"clients": []}) == "Clients: none" and in_words("proactive_rules", []) == "Proactive rules: nothing there yet."
    assert in_words("ocr_status", {"available": False, "reason": "No text reader is installed."}) == "Text reading status: not available right now. No text reader is installed."
    assert in_words("invention_convert_units", {"text": "1.5 km = 1500 m", "value": 1500}) == "1.5 km = 1500 m"
    assert in_words("x", {}) is None and in_words("x", None) is None and in_words("x", {"ok": True, "sha256": "ab" * 32}) is None
    cells = in_words("read_spreadsheet_for_edit", {"sheet": "Sheet1", "cells": [{"cell": "A1", "value": "Revenue"}, {"cell": "B1", "value": 10}]})
    assert "  - A1: Revenue\n  - B1: 10" in cells


def test_a_task_tells_its_last_results_and_hides_secrets():
    told = report([step("client_add", {"created": True, "client": {"name": "Acme"}}), step("client_list", {"clients": [{"name": "Acme"}]})])
    assert told == "Created: yes\nClient:\n  - Name: Acme\n\nClients:\n  - Acme"
    assert report([step("x", {"value": 3}, passed=False), step("y", {"value": 3}, success=False), step("z", {})]) is None
    assert "sk-abcdefghijklmnopqrstuvwx" not in report([step("x", {"note_text": "key sk-abcdefghijklmnopqrstuvwxyz0123456789"})])
    long = report([step("x", {"rows": [{"name": f"row {n}", "about": "words " * 40} for n in range(40)]})])
    assert len(long) < 3400


def test_the_reply_reads_the_result_out_and_keeps_not_done_for_looking(tmp_path):
    from app.assistant import AssistantService
    from app.intent.models import IntentKind, RequestIntent

    service = AssistantService.__new__(AssistantService)
    service.runtime = SimpleNamespace(model=None, registry=SimpleNamespace(names=lambda: ["client_list", "my_capabilities"], get=lambda name: SimpleNamespace(permission="system_read")))
    say = lambda goal, tool, output: service._outcome_response(RequestIntent(IntentKind.ACTION, .9, goal, True), SimpleNamespace(history=[step(tool, output)], complete=True, cancelled=False, criteria=[], evidence=[], message="", status="complete"))
    assert "Clients:\n  - Acme" in say("show my clients", "client_list", {"clients": [{"name": "Acme"}]})
    assert "Clients:\n  - Acme" in say("make me a list of my clients", "client_list", {"clients": [{"name": "Acme"}]})
    assert say("Turn on the coffee machine in my kitchen.", "my_capabilities", {"areas": [{"title": "Clients"}]}).startswith("Not done:")
    assert "returned nothing to show you" in say("do the thing", "client_list", None)
