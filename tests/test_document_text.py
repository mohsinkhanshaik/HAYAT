"""read_file reads what files really are: PDF, Word, Excel, PowerPoint, and text as Windows writes it (9 December 2026).

A PDF came back as "%PDF-1.4 ...", a file PowerShell wrote as letters with holes between them, "Müller" as "M�ller".
"""
from __future__ import annotations

import zipfile
from pathlib import Path

import pytest

from app.document_text import document_text, encoding_of
from app.tools.filesystem import FilesystemTools


class Files(FilesystemTools):
    def __init__(self):
        self.storage = None

    def _path(self, path, write=False):
        return Path(path)

    def _stored_path(self, path, suffix):
        return path

    def _existing(self, path):
        return Path(path), ""

    def _display_path(self, path):
        return Path(path).name


PLAN = "# Garden plan\n\nThe shed goes in the north corner.\n\nThe pond is 2.4 metres wide and costs 310."


@pytest.mark.parametrize("name, data", [
    ("powershell.txt", "Grüße aus Köln\nzweite Zeile".encode("utf-16")),
    ("no-mark.txt", "Grüße aus Köln\nzweite Zeile".encode("utf-16-le")),
    ("older.txt", "Grüße aus Köln\nzweite Zeile".encode("cp1252")),
    ("new.txt", "Grüße aus Köln\nzweite Zeile".encode()),
])
def test_text_is_read_in_the_encoding_it_was_written_in(tmp_path, name, data):
    (tmp_path / name).write_bytes(data)
    files = Files()
    assert files.read_file(str(tmp_path / name))["content"] == "Grüße aus Köln\nzweite Zeile"
    assert files.read_file(str(tmp_path / name), start_line=2)["content"] == "zweite Zeile"


def test_a_damaged_character_does_not_change_the_encoding_of_the_rest(tmp_path):
    (tmp_path / "a.log").write_bytes("Grüße ☕ und Öl ".encode() + b"\xff end")
    assert encoding_of(tmp_path / "a.log") == "utf-8"
    assert Files().read_file(str(tmp_path / "a.log"))["content"] == "Grüße ☕ und Öl � end"
    # A character cut by the end of the sample is not a damaged one.
    (tmp_path / "b.txt").write_bytes(b"a" * 999_999 + "é".encode() + b"tail")
    assert encoding_of(tmp_path / "b.txt") == "utf-8"
    (tmp_path / "empty.txt").write_bytes(b"")
    assert Files().read_file(str(tmp_path / "empty.txt"))["content"] == ""


@pytest.mark.parametrize("name, write", [("plan.pdf", "write_pdf"), ("plan.docx", "write_docx")])
def test_a_pdf_and_a_word_file_give_their_text(tmp_path, name, write):
    files = Files()
    getattr(files, write)(str(tmp_path / name), PLAN)
    read = files.read_file(str(tmp_path / name))
    assert "The pond is 2.4 metres wide and costs 310." in read["content"] and "PK" not in read["content"]
    assert read["format"] == name.split(".")[1] and read["truncated"] is False
    part = files.read_file(str(tmp_path / name), start_line=2, end_line=2)
    assert part["first_line"] == part["last_line"] == 2 and part["content"].strip() == read["content"].splitlines()[1]
    with pytest.raises(ValueError, match="has only"):
        files.read_file(str(tmp_path / name), start_line=999)


def test_a_workbook_gives_its_rows(tmp_path):
    from openpyxl import Workbook

    book = Workbook()
    book.active.title = "Sales"
    for row in (["Month", "Units"], ["March", 120], ["April", 80]):
        book.active.append(row)
    book.save(tmp_path / "sales.xlsx")
    assert Files().read_file(str(tmp_path / "sales.xlsx"))["content"] == "[Sheet: Sales]\nMonth | Units\nMarch | 120\nApril | 80"


def test_what_holds_no_text_is_said_plainly(tmp_path):
    from pypdf import PdfWriter

    files = Files()
    (tmp_path / "x.bin").write_bytes(bytes(range(256)) * 20)
    (tmp_path / "old.doc").write_bytes(b"\xd0\xcf\x11\xe0" + bytes(4000))
    (tmp_path / "fake.docx").write_text("not a Word file")
    scan = PdfWriter()
    for _ in range(3):
        scan.add_blank_page(200, 200)
    scan.write(tmp_path / "scan.pdf")
    locked = PdfWriter()
    locked.add_blank_page(200, 200)
    locked.encrypt("secret")
    locked.write(tmp_path / "locked.pdf")
    for name, said in (("x.bin", "not a text file"), ("old.doc", r"old Word format.*save it as \.docx"), ("fake.docx", "damaged or is not really"),
                       ("scan.pdf", r"its 3 pages are pictures \(a scan\)"), ("locked.pdf", "protected with a password")):
        with pytest.raises((ValueError, PermissionError), match=said):
            files.read_file(str(tmp_path / name))


def test_a_document_made_to_fill_the_memory_is_not_unpacked(tmp_path, monkeypatch):
    import app.document_text as module

    with zipfile.ZipFile(tmp_path / "bomb.docx", "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("word/document.xml", "a" * 3_000_000)
    monkeypatch.setattr(module, "MAX_UNPACKED", 2_000_000)
    with pytest.raises(ValueError, match="not what a document does"):
        document_text(tmp_path / "bomb.docx")
