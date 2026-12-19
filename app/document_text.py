"""The text of a file, whatever it is kept in: PDF, Word, Excel and PowerPoint, and plain text as Windows writes it.

read_file opened every file as UTF-8. A PDF or Word file came back as "%PDF-1.4 ..." for the brain to make sense of, a
file PowerShell had written (UTF-16) as letters with holes between them, and "Müller" from an older program as "M�ller"
(found 2026-12-09).
"""
from __future__ import annotations

import codecs
import re
from pathlib import Path
from typing import Any

DOCUMENTS = frozenset({".pdf", ".docx", ".xlsx", ".xlsm", ".pptx"})
OLDER = {".doc": "Word", ".xls": "Excel", ".ppt": "PowerPoint"}
MAX_BYTES = 128 * 1024 * 1024
#: What an Office file may unpack to: one written to fill the memory is refused before it is parsed.
MAX_UNPACKED = 400 * 1024 * 1024
SAMPLE = 1_000_000


def document_text(path: Path) -> tuple[str, dict[str, Any]]:
    """(the text of a PDF or Office file, what is worth saying about it)."""
    from app.attachments import AttachmentReader

    kind = path.suffix.lower()
    if path.stat().st_size > MAX_BYTES:
        raise ValueError(f"{path.name} is larger than {MAX_BYTES // 2 ** 20} MB; I read documents up to that size.")
    about: dict[str, Any] = {"format": kind[1:]}
    if kind == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        if reader.is_encrypted and not reader.decrypt(""):
            raise PermissionError(f"{path.name} is protected with a password, so I can't read it.")
        about["pages"] = len(reader.pages)
        text = AttachmentReader._read_pdf(path, max_pages=500)
    else:
        import zipfile

        try:
            with zipfile.ZipFile(path) as package:
                unpacked = sum(item.file_size for item in package.infolist())
        except zipfile.BadZipFile as error:
            raise ValueError(f"{path.name} is damaged or is not really a {kind} file.") from error
        if unpacked > MAX_UNPACKED:
            raise ValueError(f"{path.name} unpacks to {unpacked / 2 ** 30:.1f} GB, which is not what a document does; "
                             "I did not open it.")
        text = (AttachmentReader._read_docx(path) if kind == ".docx" else
                AttachmentReader._read_presentation(path) if kind == ".pptx" else AttachmentReader._read_workbook(path))
    if not text.strip():
        raise ValueError(f"{path.name} holds no text I can read" + (
            f": its {about['pages']} page{'s are pictures' if about['pages'] != 1 else ' is a picture'} (a scan)."
            if kind == ".pdf" else "."))
    return text, about


def encoding_of(path: Path) -> str:
    """The encoding a text file is written in; "" for a file that holds no text."""
    with path.open("rb") as handle:
        sample = handle.read(SAMPLE)
    for mark, name in ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
                       (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16")):
        if sample.startswith(mark) and not (name == "utf-32" and len(sample) % 4):
            return name
    # Every second byte empty is UTF-16 without its mark.
    odd, even = sample[1::2].count(0), sample[::2].count(0)
    if odd > .4 * len(sample) / 2 and even < .05 * len(sample) / 2:
        return "utf-16-le"
    if even > .4 * len(sample) / 2 and odd < .05 * len(sample) / 2:
        return "utf-16-be"
    if re.match(rb"MZ|\x7fELF|\x89PNG|PK\x03\x04|GIF8|\xff\xd8\xff", sample) or (
            len(re.findall(rb"[\x00-\x08\x0e-\x1a\x1c-\x1f]", sample)) > .01 * len(sample)):
        return ""
    try:
        codecs.getincrementaldecoder("utf-8")().decode(sample, False)
        return "utf-8"
    except UnicodeDecodeError:
        broken = sample.decode("utf-8", "replace").count("�")
        if len(re.findall(rb"[\xc2-\xf4][\x80-\xbf]+", sample)) >= broken:
            return "utf-8"                              # UTF-8 with a damaged character or two
    import locale

    local = locale.getencoding().lower()
    return local if local.startswith("cp") and local != "cp65001" else "cp1252"
