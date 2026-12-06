from __future__ import annotations

import re
from collections import defaultdict
from urllib.parse import urlsplit

from app.research.deduplication import canonicalize_url
from app.research.models import SourceDocument
from app.research.text import jaccard, stable_id


def registrable_domain(host: str) -> str:
    labels = host.lower().strip(".").split(".")
    compound = len(labels) > 2 and len(labels[-1]) == 2 and labels[-2] in {
        "ac", "co", "com", "edu", "gov", "net", "org",
    }
    return ".".join(labels[-3:] if compound else labels[-2:])


class SourceIndependenceAnalyzer:
    def annotate(self, sources: list[SourceDocument]) -> list[SourceDocument]:
        roots = [registrable_domain(source.domain) for source in sources]
        origins = [self._referenced_origins(source) for source in sources]
        publishers = [self._publisher(source) for source in sources]
        parents = list(range(len(sources)))

        def representative(index: int) -> int:
            while parents[index] != index:
                index = parents[index]
            return index

        for index, source in enumerate(sources):
            urls = {canonicalize_url(source.final_url), *origins[index]}
            for other in range(index):
                previous = sources[other]
                shared_origin = bool(urls & {canonicalize_url(previous.final_url), *origins[other]})
                same_publisher = (roots[index] == roots[other]
                                  or bool(publishers[index] and publishers[index] == publishers[other]))
                copied = bool(source.text and previous.text
                              and jaccard(source.text[:12_000], previous.text[:12_000]) >= 0.82)
                if same_publisher or shared_origin or copied:
                    parents[representative(index)] = representative(other)
        for index, source in enumerate(sources):
            source.independence_group = stable_id("lineage", roots[representative(index)])
            source.lineage_urls = origins[index]
        return sources

    @staticmethod
    def _publisher(source: SourceDocument) -> str:
        publisher = source.metadata.get("publisher") or source.metadata.get("og:site_name")
        if not publisher:
            for node in source.metadata.get("json_ld") or []:
                if isinstance(node, dict) and node.get("publisher"):
                    publisher = node["publisher"]
                    break
        if not publisher and (source.author or "").casefold() in {"reuters", "associated press", "agence france-presse"}:
            publisher = source.author
        if isinstance(publisher, dict):
            publisher = publisher.get("name")
        return str(publisher or "").strip().casefold()

    @staticmethod
    def _referenced_origins(source: SourceDocument) -> list[str]:
        values: list[str] = []
        candidates = [source.canonical_url, *source.lineage_urls,
                      *(source.metadata.get(key) for key in ("original_url", "source_url", "syndicated_from"))]
        candidates.extend(link.get("url") for link in source.links[:300]
                          if re.search(r"(?i)\b(?:originally published|republished from|syndicated from|original article|source)\b",
                                       str(link.get("text") or "")))
        for value in candidates:
            if not isinstance(value, str):
                continue
            try:
                parts = urlsplit(value)
                if parts.scheme in {"http", "https"} and parts.hostname and not parts.username:
                    values.append(canonicalize_url(value))
            except ValueError:
                continue
        return list(dict.fromkeys(values))[:20]

    @staticmethod
    def independent_count(sources: list[SourceDocument]) -> int:
        return len({source.independence_group or registrable_domain(source.domain) for source in sources})

    @staticmethod
    def group_sizes(sources: list[SourceDocument]) -> dict[str, int]:
        counts: dict[str, int] = defaultdict(int)
        for source in sources:
            counts[source.independence_group or registrable_domain(source.domain)] += 1
        return dict(counts)
