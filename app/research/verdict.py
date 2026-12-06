"""Describe the evidence behind an answer without converting scores to odds."""
from __future__ import annotations

import re
from typing import Any

from app.research.models import ClaimStatus, SupportType


def verdict(result: Any) -> str:
    from app.research.citation_validator import CitationValidator

    sources = getattr(result, "sources", ()) or ()
    body = re.split(r"\nSources:?\s*\n", str(getattr(result, "answer", "")), maxsplit=1)[0]
    groups = {source.final_url: (index, source.independence_group) for index, source in enumerate(sources, 1)
              if source.independence_group}
    counts: list[int] = []
    for claim in getattr(result, "claims", ()) or ():
        if claim.status != ClaimStatus.SUPPORTED:
            continue
        key = CitationValidator._normalize(claim.text).rstrip(".")
        cited = {int(number) for line in body.splitlines() if key in CitationValidator._normalize(line)
                 for number in re.findall(r"\[(\d+)\]", line)}
        supporting = {groups[item.source_url][1] for item in claim.evidence
                      if item.support_type == SupportType.DIRECT and item.source_url in groups
                      and groups[item.source_url][0] in cited}
        if supporting:
            counts.append(len(supporting))
    if counts and all(count == 1 for count in counts):
        return "Each cited finding has direct support from one identified source group."
    if counts and max(counts) > 1:
        return f"The most corroborated finding has direct support from {max(counts)} distinct source groups."
    return ""


def evidence_status(result: Any) -> str:
    if any(item.status == ClaimStatus.DISPUTED for item in getattr(result, "claims", ()) or ()):
        return "Disputed"
    if getattr(result, "complete", False):
        return "Cited" if getattr(result, "citations", ()) else "Available"
    return "Limited" if getattr(result, "claims", ()) else "Unavailable"
