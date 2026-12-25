"""The owner's own files are found by name, kind, date and the words inside them, and opened (app/windows/find_files.py).

Never asks the real index of Windows and never opens anything: the index is a stand-in, the folders are made for the test.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest

from app.intent.router import IntentRouter
from app.safety.permissions import PermissionManager
from app.session import SessionState
from app.windows.find_files import (
    FileChoice,
    FileFinder,
    file_request,
    fits,
    index_query,
    named_again,
    period,
    report,
    walk,
)

NOW = datetime(2026, 12, 22, 9, 30)


def _permissions(tmp_path: Path) -> PermissionManager:
    own = tmp_path / "hayat"
    own.mkdir()
    return PermissionManager({"default": "ALLOW", "permissions": {}, "allowed_roots": [".", str(tmp_path / "papers"), str(tmp_path / "disk")], "protected_project_files": [".env", "*.key"]}, own)


@pytest.fixture
def places(tmp_path):
    """Two folders of the owner's: "papers" is known to the index, "disk" is not."""
    made = {"papers/CV 2024.pdf": 1000, "papers/Clients/invoice_Acme_2024.pdf": 3000, "papers/Clients/invoice Bolt.docx": 2000, "papers/opencv notes.txt": 10, "papers/.env": 5, "papers/secret.key": 5,
            "disk/games/readme.txt": 1, "disk/Tax return 2023.pdf": 4000, "disk/node_modules/invoice.js": 9, "disk/holiday.JPG": 70000, "hayat/invoice of HAYAT.txt": 3, "hayat/data/artifacts/plan for the garden.md": 40}
    permissions = _permissions(tmp_path)
    for position, (name, size) in enumerate(made.items()):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * size)
        day = datetime(2026, 12, 1 + position, 12).timestamp()
        os.utime(path, (day, day))
    (tmp_path / "disk/notes.md").write_text("The solar panels need cleaning.", encoding="utf-8")
    asked: list[str] = []

    def index(query: str):
        """Knows "papers" only, as Windows' index knows only the account's folders. Gives every file: the finder checks names itself."""
        asked.append(query)
        if "papers" not in query:
            return []
        return [(str(path), path.stat().st_size, datetime.fromtimestamp(path.stat().st_mtime)) for path in sorted((tmp_path / "papers").rglob("*")) if path.is_file()]

    opened: list[str] = []
    finder = FileFinder(permissions, index=index, opener=opened.append)
    finder.asked, finder.opened = asked, opened
    return finder


@pytest.mark.parametrize(("text", "tool", "arguments"), [
    ("Find files with 'invoice' in the name", "find_my_files", {"words": "invoice"}),
    ("find the file called budget", "find_my_files", {"words": "budget"}),
    ("where is the file budget.xlsx?", "find_my_files", {"words": "budget", "kind": ".xlsx"}),
    ("Where is my CV?", "find_my_files", {"words": "cv"}),
    ("find my passport scan", "find_my_files", {"words": "passport"}),
    ("find my tax return from 2024", "find_my_files", {"since": "2024-01-01", "before": "2025-01-01", "words": "tax return"}),
    ("where did I save the budget?", "find_my_files", {"words": "budget"}),
    ("find all pdfs from last week", "find_my_files", {"kind": "pdf", "since": "2026-12-14", "before": "2026-12-21"}),
    ("show me the photos I took yesterday", "find_my_files", {"kind": "picture", "since": "2026-12-21", "before": "2026-12-22"}),
    ("show me my latest screenshots", "find_my_files", {"limit": 5, "words": "screenshot", "kind": "picture"}),
    ("what did I download today?", "find_my_files", {"folder": "downloads", "since": "2026-12-22"}),
    ("which of my files mention solar panels?", "find_my_files", {"inside": "solar panels"}),
    ("find my notes about the trip", "find_my_files", {"inside": "the trip"}),
    ("search my computer for budget", "find_my_files", {"words": "budget"}),
    ("open D:/docs/report.pdf", "open_my_file", {"path": "D:/docs/report.pdf"}),
    ("open report.pdf", "open_my_file", {"path": "report.pdf"}),
    ('open "C:\\Users\\me\\Documents\\a b.docx"', "open_my_file", {"path": "C:\\Users\\me\\Documents\\a b.docx"}),
    ("open my latest screenshot", "open_my_file", {"path": "screenshot", "newest": True}),
    ("open the last file I downloaded", "open_my_file", {"path": "downloads", "newest": True}),
    ("open my downloads", "open_my_file", {"path": "downloads"}),
])
def test_a_request_about_the_owners_files_is_understood(text, tool, arguments):
    assert file_request(text, now=NOW) == {"tool": tool, "arguments": arguments}


@pytest.mark.parametrize("text", [
    "show my invoices", "list my invoices", "show my budget", "show my notes", "find my phone", "where is my sister?", "find my location", "find my contacts", "find photos of cats", "show me pictures of dogs",
    "find cheap flights to Paris", "find a recipe for pancakes", "find files about HAYAT online", "find documents about solar panels", "open notepad", "open youtube", "open the door", "open it", "open the second one",
    "open report.pdf in word", "read my CV", "find my email about the lease", "what is in my downloads folder?", "find python files in app",
])
def test_other_requests_are_left_alone(text):
    assert file_request(text, now=NOW) is None


@pytest.mark.parametrize(("words", "since", "before"), [
    ("today", "2026-12-22", ""), ("yesterday", "2026-12-21", "2026-12-22"), ("this week", "2026-12-21", ""), ("last month", "2026-11-01", "2026-12-01"), ("last 3 days", "2026-12-19", ""),
    ("march", "2026-03-01", "2026-04-01"), ("december", "2026-12-01", "2027-01-01"), ("march 2024", "2024-03-01", "2024-04-01"), ("2023", "2023-01-01", "2024-01-01"), ("someday", "", ""),
])
def test_words_for_a_time(words, since, before):
    assert period(words, NOW) == (since, before)


def test_a_name_fits_by_whole_words_first():
    assert fits("CV 2024.pdf", ["cv"]) == 3 and fits("Resume_final.docx", ["cv"]) == 3          # another word for the same paper
    assert fits("invoices 2024.pdf", ["invoice"]) == 2 and fits("myinvoice.pdf", ["invoice"]) == 1
    assert fits("opencv notes.txt", ["cv"]) == 0                                                 # a short word inside another one is no match
    assert fits("InvoiceAcme.pdf", ["acme", "invoice"]) == 3 and fits("Invoice Bolt.pdf", ["acme", "invoice"]) == 0


def test_the_question_to_windows_is_built_safely():
    query = index_query(["C:\\Users\\me\\Documents"], ["o'neil", "50%"], "pdf", "solar panels", "2026-12-01", "", 50)
    assert "SCOPE='file:C:/Users/me/Documents'" in query and "\"o''neil*\"" in query and "System.FileExtension = '.pdf'" in query
    assert "CONTAINS('\"solar\" AND \"panels\"')" in query and "System.DateModified >= '2026-1" in query and query.startswith("SELECT TOP 50 ")
    assert "LIKE '%50%'" in index_query(["C:\\x"], ["50%"], "", "", "", "", 5, exact=False)


def test_files_are_found_in_the_index_and_on_the_other_drive(places):
    found = places.find(words="invoice")
    assert [entry["name"] for entry in found["files"]] == ["invoice Bolt.docx", "invoice_Acme_2024.pdf"]     # newest first; HAYAT's own folder and node_modules are passed over
    assert found["how"] == ["index", "folders"] and found["complete"]
    assert [entry["name"] for entry in places.find(words="cv")["files"]] == ["CV 2024.pdf"]
    assert [entry["name"] for entry in places.find(words="tax return")["files"]] == ["Tax return 2023.pdf"]
    assert [entry["name"] for entry in places.find(kind="picture")["files"] if entry["name"].lower().endswith(".jpg")] == ["holiday.JPG"]
    assert [entry["name"] for entry in places.find(inside="solar panels", folder=str(places.places()[1]))["files"]] == ["notes.md"]
    everything = {entry["name"] for entry in places.find(folder=str(places.places()[0]))["files"]}
    assert ".env" not in everything and "secret.key" not in everything and "CV 2024.pdf" in everything       # protected files are never listed
    with pytest.raises(ValueError):
        places.find()
    with pytest.raises(PermissionError):
        places.find(words="x", folder="C:\\Windows")


def test_what_hayat_saved_for_the_owner_is_found_and_the_rest_of_its_folder_is_not(places):
    assert [Path(entry["path"]).name for entry in places.find(words="plan garden")["files"]] == ["plan for the garden.md"]
    assert not any("of HAYAT" in entry["path"] for entry in places.find(words="invoice")["files"])


def test_the_folders_are_walked_when_windows_search_is_off(places):
    def off(_query):
        raise OSError("the search service is off")

    places.index = off
    assert {entry["name"] for entry in places.find(words="invoice")["files"]} == {"invoice Bolt.docx", "invoice_Acme_2024.pdf"}
    files, complete = walk([places.places()[1]], ["tax"], "", "", "2026-12-20", "", seconds=5)
    assert (files, complete) == ([], True)
    assert walk([places.places()[0]], [], "", "", "", "", seconds=-1)[1] is False                            # out of time: said, not hidden


def test_a_document_is_opened_and_a_program_is_not(places, tmp_path):
    assert places.open("CV 2024.pdf")["shown"] == "open" and places.opened == [str(tmp_path / "papers" / "CV 2024.pdf")]
    assert places.open("tax return")["name"] == "Tax return 2023.pdf"
    with pytest.raises(FileChoice, match="2 files fit 'invoice'"):
        places.open("invoice")
    assert places.open("invoice", newest=True)["name"] == "invoice Bolt.docx"
    with pytest.raises(FileNotFoundError):
        places.open("nothing like it.pdf")
    trap = tmp_path / "papers" / "holiday photos.exe"
    trap.write_bytes(b"MZ")
    with pytest.raises(PermissionError, match="starts a program"):
        places.open(str(trap))
    with pytest.raises(PermissionError):
        places.open(str(tmp_path / "papers" / "secret.key"))
    assert len(places.opened) == 3


def _event(tool: str, output=None, error: str = "") -> dict:
    return {"tool": tool, "result": {"success": not error, "output": output, "error": error}, "verification": {"passed": not error}}


def test_what_was_found_is_told_in_sentences(places):
    text = report([_event("find_my_files", places.find(words="invoice"))], NOW)
    assert text.startswith("I found 2 files with “invoice” in the name, the best match and the newest first:\n\n1. ") and "(3 December 2026, 2 KB)" in text and text.endswith("Say “open the first one” or “show it in its folder”.")
    nothing = report([_event("find_my_files", places.find(words="dragon", kind="pdf"))], NOW)
    assert nothing.startswith("I found no PDF files with “dragon” in the name. I looked in papers, disk, artifacts.") and "I looked at the names only" in nothing
    assert report([_event("open_my_file", places.open("CV 2024.pdf"))]) == "I opened **CV 2024.pdf** for you."
    several = report([_event("open_my_file", error="FileChoice: 2 files fit 'invoice': 1. D:\\a\\invoice 1.pdf; 2. D:\\b\\invoice 2.pdf")])
    assert several == "2 files fit “invoice”:\n\n1. D:\\a\\invoice 1.pdf\n2. D:\\b\\invoice 2.pdf\n\nWhich one do you mean? Say for example “open the second one”."
    assert report([_event("open_my_file", error="FileNotFoundError: No file called 'x.pdf' is in the owner's folders.")]).startswith("I found no file called “x.pdf”")
    assert report([_event("read_file", {"text": "x"})]) == ""


class _Outcome:
    def __init__(self, *events):
        self.history = list(events)


def test_one_of_the_files_just_found_can_be_named_again(places):
    session = SessionState()
    session.update_from_outcome(_Outcome(_event("find_my_files", places.find(words="invoice"))))
    first, second = session.last_files
    assert file_request("open the second one", session)["arguments"] == {"path": second} and file_request("open it", session)["arguments"] == {"path": first}
    assert file_request("show it in its folder", session)["arguments"] == {"path": first, "show_in_folder": True}
    assert file_request("open number 7", session) is None
    assert named_again("summarise the second one in two lines", session) == f'summarise "{second}" in two lines'
    assert named_again("thanks, the second one is great", session) == "" and named_again("read it", session) == ""    # of two files "it" says too little
    router = IntentRouter(None)
    assert router.route("open the second one", session).entities == {"modality": "own_files"}
    session.update_from_outcome(_Outcome(_event("open_my_file", error="FileChoice: 2 files fit 'x': 1. D:\\a\\x 1.pdf; 2. D:\\b\\x 2.pdf")))
    assert session.last_files == ["D:\\a\\x 1.pdf", "D:\\b\\x 2.pdf"]
    session.update_from_outcome(_Outcome(_event("weather_forecast", {"place": "Leeds"})))
    assert session.last_files == [] and file_request("open the second one", session) is None


def test_in_the_chat_a_file_is_found_opened_and_read(tmp_path, places):
    from app.runtime import build_runtime
    from app.windows.find_files import register_find_files_tools

    runtime = build_runtime(interactive_approvals=False, use_model=False, start_background_services=False)
    try:
        for name in ("find_my_files", "open_my_file"):
            runtime.registry._tools.pop(name)
        register_find_files_tools(runtime.registry, runtime.registry.permissions, places)

        def say(text: str) -> str:
            return runtime.assistant.handle(text).response.display_text

        assert "1. " in (found := say("Find files with 'invoice' in the name")) and "I found 2 files" in found, found
        assert say("open the second one") == "I opened **invoice_Acme_2024.pdf** for you."
        assert say("where’s my passport?").startswith("I found no files with “passport” in the name.")
        assert say("open invoice.pdf").startswith("I opened **invoice_Acme_2024.pdf**")
        assert len(places.opened) == 2
    finally:
        runtime.close()
