"""Official starting pages for US tax and immigration research.

Entries are retrieval leads. The normal fetcher, claim checks and provenance
pipeline decide what each page supports at the time of the request.
"""
import re
from urllib.parse import urlsplit

from app.research.models import SearchResult
from app.research.tax_sources import is_tax_question, names_united_states

#: OPT, the F-1 students' work authorisation, and not "opt out" / "opt in": until 2026-11-20 a bare "opt" gave a
#: question about opting out of tax withholding twelve immigration pages.
_OPT = re.compile(r"\bOPT\b(?![\s-]+(?i:out|in)\b)"
                  r"|(?i:\boptional\s+practical\s+training\b|\bstem\s+opt\b|\bf-1\s+opt\b|\bon\s+opt\b"
                  r"|\bopt\s+(?:extension|ead|status|unemployment|application|program|students?|eligibility)\b)")


def mentions_opt(question: str) -> bool:
    return bool(_OPT.search(str(question or "")))


def leads(question: str) -> list[SearchResult]:
    value = question.casefold()
    entries = []
    us = names_united_states(question) or bool(re.search(r"\bcalifornia\b", value))
    if us and is_tax_question(value):
        entries.extend([
            ("IRS filing requirements", "www.irs.gov/individuals/check-if-you-need-to-file-a-tax-return"),
            ("IRS inflation-adjusted tax items by tax year", "www.irs.gov/newsroom/inflation-adjusted-tax-items-by-tax-year"),
        ])
        if "california" in value:
            entries.insert(1, ("California FTB filing requirements", "www.ftb.ca.gov/file/personal/do-you-need-to-file.html"))

    if re.search(r"\b(?:f-1|h-1b|o-1)\b|employment-based permanent residence", value) or mentions_opt(question) or (
        us and re.search(r"\bimmigration\b", value)
    ):
        work = "www.uscis.gov/working-in-the-united-states/"
        entries.extend([
            ("Department of Labor H-1B requirements", "www.dol.gov/agencies/whd/immigration/h1b"),
            ("Department of Labor permanent labor certification", "www.dol.gov/agencies/eta/foreign-labor/programs/permanent"),
            ("DHS final rule on H-1B and F-1 changes", "www.govinfo.gov/content/pkg/FR-2024-12-18/pdf/2024-29354.pdf"),
            ("F-1 and O-1 regulations in the 2025 annual CFR", "www.govinfo.gov/content/pkg/CFR-2025-title8-vol1/pdf/CFR-2025-title8-vol1-sec214-2.pdf"),
            ("Employment-based immigrant petitions in the 2025 annual CFR", "www.govinfo.gov/content/pkg/CFR-2025-title8-vol1/pdf/CFR-2025-title8-vol1-sec204-5.pdf"),
            ("DHS final rule for STEM OPT", "www.govinfo.gov/content/pkg/FR-2016-03-11/pdf/2016-04828.pdf"),
            ("USCIS F-1 optional practical training", work + "students-and-exchange-visitors/optional-practical-training-opt-for-f-1-students"),
            ("USCIS STEM OPT extension", work + "students-and-exchange-visitors/optional-practical-training-extension-for-stem-students-stem-opt"),
            ("USCIS H-1B specialty occupations", work + "h-1b-specialty-occupations"),
            ("USCIS O-1 extraordinary ability or achievement", work + "temporary-workers/o-1-visa-individuals-with-extraordinary-ability-or-achievement"),
            ("USCIS employment-based permanent residence", work + "permanent-workers"),
            ("Department of State student visas", "travel.state.gov/content/travel/en/us-visas/study/student-visa.html"),
        ])
    return [SearchResult(title, f"https://{host_path}", domain=host_path.split("/", 1)[0],
                         rank=index, provider="official_directory", query_intent="primary")
            for index, (title, host_path) in enumerate(entries)]


def government_source(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return host.endswith((".gov", ".ca.gov"))


def source_passages(document):
    """Keep published PDF sentences and filing conditions intact for citation checks."""
    sentence_break = re.compile(r"(?<!\b[A-Z]\.)(?<=[.!?])(?:\d{1,3})?\s+(?=[A-Z0-9(])")
    if document.content_type == "application/pdf":
        for page in document.metadata.get("pdf_pages", []):
            # Joining wrapped lines uses the same whitespace normalization as
            # the citation validator. Preserve each page's original words.
            yield from sentence_break.split(" ".join(page["text"].split()))
        return
    lines = document.text.splitlines()
    for index, line in enumerate(lines):
        if ("do-you-need-to-file" in document.final_url or "check-if-you-need-to-file" in document.final_url):
            if re.search(r"(?i)^generally, you (?:must|need to) file.+:\s*$", line):
                yield " ".join(lines[index:index + 4])
                continue
        yield from sentence_break.split(line)


def sections(question: str) -> list[tuple[str, str]]:
    """Explicitly named pathways have separate evidence requirements."""
    value = question.casefold()
    if is_tax_question(value) and "immigration" in value and names_united_states(question):
        return [
            ("Federal filing requirements", r"\b(?:must|have to|need to|required to) file\b"),
            ("US immigration pathways", r"\b(?:nonimmigrant|employment-based immigrant|permanent labor certification)\b"),
        ]
    if is_tax_question(value) and "california" in value and ("federal" in value or "irs" in value):
        return [
            ("Federal filing requirements", r"\b(?:must|have to|need to|required to) file\b"),
            ("California filing requirements", r"\b(?:must|have to|need to|required to) file\b"),
            ("Tax years and changes", r"\b(?:20\d{2})\b.*\b(?:adjust|deduction|conform|increas|chang)"),
        ]
    choices = [
        ("F-1 status", r"\b(?:full course of study|maintain(?:s|ing)? (?:valid |lawful )?F[-– ]?1 status)\b"),
        ("Optional practical training", r"(?<!STEM )\b(?:OPT|optional practical training)\b"),
        ("STEM OPT extension", r"\bSTEM\b.{0,70}\b(?:OPT|extension|degree)\b|\b24[- ]month extension\b"),
        ("H-1B specialty occupations", r"\bH[-– ]?1B\b|\bspecialty occupation\b"),
        ("O-1 extraordinary ability", r"\bextraordinary\b.{0,55}\b(?:ability|achievement)\b"),
        ("Employment-based permanent residence", r"\bemployment-based immigrants?\b|\bI[-–]140\b|\bpermanent (?:employment |labor )?certification\b"),
    ]
    named = (r"\bf-1\b", None, r"\bstem opt\b", r"\bh-1b\b", r"\bo-1\b", r"\bemployment-based permanent\b")
    selected = [present for pattern, present in zip(named, choices)
                if (mentions_opt(question) if pattern is None else re.search(pattern, value))]
    return selected if len(selected) >= 2 else []
