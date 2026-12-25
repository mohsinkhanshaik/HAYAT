from __future__ import annotations

import io
import codecs
import json
import re
import time
from typing import Any
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup
from pypdf import PdfReader

from app.research.fetcher import FetchedResource
from app.research.injection import detect_prompt_injection
from app.research.models import SourceDocument
from app.research.page_text import (author_of, is_whole_page_form, main_part, moved_to, published_of, reading_text, shown_after_a_click,
                                    text_in_data, updated_of, without_side_parts)
from app.research.ranking import classify_source
from app.research.sources import score_source


class ContentExtractor:
    HTML_VERSION = 6

    def extract(self, resource: FetchedResource, query: str = "") -> tuple[SourceDocument, int]:
        started = time.perf_counter()
        content_type = resource.headers.get("content-type", "application/octet-stream").split(";", 1)[0].lower()
        domain = (urlsplit(resource.final_url).hostname or "").lower()
        title = domain
        text = ""
        description = ""
        canonical: str | None = None
        published: str | None = None
        updated: str | None = None
        headings: list[str] = []
        links: list[dict[str, str]] = []
        tables: list[list[list[str]]] = []
        metadata: dict[str, Any] = {}
        author: str | None = None

        if content_type in {"text/html", "application/xhtml+xml"}:
            decoded = self._decode(resource)
            soup = BeautifulSoup(decoded, "html.parser")
            # Hidden UI, dialogs and navigation must not outrank the actual
            # article or leak their repeated links into the crawl frontier.
            folded = shown_after_a_click(soup)
            for node in soup.select('[hidden], [aria-hidden="true"], [style]'):
                if node.parent is not None and id(node) not in folded and (node.has_attr("hidden") or node.get("aria-hidden") == "true"
                        or re.search(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\b", str(node.get("style", "")), re.I)):
                    node.decompose()
            base_node = soup.find("base", href=True)
            base_url = urljoin(resource.final_url, str(base_node["href"])) if base_node else resource.final_url
            if urlsplit(base_url).scheme not in {"http", "https"}:
                base_url = resource.final_url
            title = self._clean(soup.title.get_text(" ", strip=True)) if soup.title else domain
            canonical_node = soup.find("link", rel=lambda value: value and "canonical" in value)
            if canonical_node and canonical_node.get("href"):
                canonical = urljoin(resource.final_url, str(canonical_node["href"]))
            description = self._meta(soup, "description") or self._property(soup, "og:description") or ""
            data = self._json_ld(soup)
            published = published_of(soup, data)
            updated = updated_of(soup, data)
            if not updated and resource.headers.get("last-modified"):
                # The file's date on the server; for a page made on request, the moment it was asked for.
                updated, metadata["updated_from"] = resource.headers["last-modified"], "server"
            author = author_of(soup, data)
            structured_tables: list[dict[str, Any]] = []
            for table_index, table in enumerate(soup.select("table")[:25], 1):
                rows: list[list[str]] = []
                for row in table.select("tr")[:200]:
                    cells = [self._clean(cell.get_text(" ", strip=True))[:1000] for cell in row.select("th,td")]
                    if cells:
                        rows.append(cells)
                if rows:
                    tables.append(rows)
                    caption_node = table.find("caption")
                    caption = self._clean(caption_node.get_text(" ", strip=True)) if caption_node else ""
                    header_cells = [self._clean(cell.get_text(" ", strip=True)) for cell in table.select("thead th")]
                    if not header_cells and table.select_one("tr"):
                        header_cells = [self._clean(cell.get_text(" ", strip=True)) for cell in table.select_one("tr").select("th")]
                    unit_matches = re.findall(r"\(([^)]*(?:%|USD|EUR|GBP|million|billion|thousand|ms|seconds?|bytes?|GB|MB)[^)]*)\)", " ".join(header_cells), re.I)
                    footnotes = [self._clean(node.get_text(" ", strip=True)) for node in table.select("tfoot, .footnote, [role=note]")[:20]]
                    structured_tables.append({"table": table_index, "caption": caption, "headers": header_cells, "rows": rows[1:] if header_cells and rows else rows, "units": unit_matches, "footnotes": footnotes})
            metadata["json_ld"] = data
            metadata["embedded_json"] = self._embedded_json(soup)
            metadata["structured_tables"] = structured_tables
            forwards = moved_to(soup)
            for node in soup.select("script,style,noscript,template,svg,nav,footer"):
                node.decompose()
            forms = soup.find_all("form")
            words = len((soup.body or soup).get_text(" ").split()) if forms else 0
            for node in forms:
                if node.parent is not None:
                    node.unwrap() if is_whole_page_form(node, words) else node.decompose()
            main = main_part(soup)
            published = published or published_of(soup, data, main)
            headings = [self._clean(node.get_text(" ", strip=True)) for node in main.select("h1,h2,h3")[:100]]
            seen_links = set()
            for anchor in main.select("a[href]")[:1000]:
                href = urldefrag(urljoin(base_url, str(anchor.get("href", ""))))[0]
                parts = urlsplit(href)
                if parts.scheme in {"http", "https"} and not parts.username and not parts.password and href not in seen_links:
                    links.append({"text": self._clean(anchor.get_text(" ", strip=True))[:300], "url": href})
                    seen_links.add(href)
            metadata["code_blocks"] = [node.get_text()[:10_000] for node in main.select("pre")[:20]]
            without_side_parts(main)
            text = reading_text(main)
            if len(text.split()) < 40:
                # A page that builds itself with scripts often carries its article in the data it gives search engines.
                carried = self._clean(text_in_data(data))
                if len(carried.split()) > len(text.split()):
                    text = carried
                if forwards:
                    metadata["forwards_to"] = urljoin(base_url, forwards)
            text = text[:500_000]
            metadata['html_extraction_version'] = self.HTML_VERSION
        elif content_type == "application/pdf" or resource.content.startswith(b"%PDF"):
            reader = PdfReader(io.BytesIO(resource.content))
            pdf_metadata = {str(key): str(value) for key, value in (reader.metadata or {}).items()}
            metadata = {"pdf": pdf_metadata, "pages": len(reader.pages), "pdf_pages": []}
            title = str((reader.metadata or {}).get("/Title") or domain)
            author = str((reader.metadata or {}).get("/Author") or "") or None
            page_texts: list[str] = []
            for page_number, page in enumerate(reader.pages[:100], 1):
                page_text = self._clean(page.extract_text() or "")
                heading = next((line for line in page_text.splitlines()[:8] if 4 <= len(line) <= 160), "")
                metadata["pdf_pages"].append({"page": page_number, "heading": heading, "text": page_text[:20_000]})
                page_texts.append(f"[Page {page_number}]\n{page_text}")
            text = "\n\n".join(page_texts)[:500_000]
        elif "json" in content_type:
            payload = json.loads(resource.content)
            text = json.dumps(payload, ensure_ascii=False, indent=2)[:500_000]
            metadata["json_type"] = type(payload).__name__
        elif content_type.startswith("text/"):
            text = self._decode(resource)[:500_000]
        else:
            raise ValueError(f"Content type cannot be safely extracted: {content_type}")

        quality, reasons = score_source(resource.final_url, title, query)
        source_type, primary = classify_source(resource.final_url, title, query)
        metadata["prompt_injection_indicators"] = detect_prompt_injection(text)
        document = SourceDocument(
            resource.requested_url, resource.final_url, title, domain, text, resource.retrieved_at,
            resource.status_code, content_type, resource.sha256, len(resource.content), published,
            updated, canonical, description, headings, links, tables, metadata, quality, reasons,
            "untrusted_external_data", source_type, author, primary,
        )
        return document, int((time.perf_counter() - started) * 1000)

    @staticmethod
    def _clean(value: str) -> str:
        lines = [re.sub(r"[ \t\f\v]+", " ", line).strip() for line in value.splitlines()]
        return "\n".join(line for line in lines if line)

    @staticmethod
    def _charset(resource: FetchedResource) -> str | None:
        match = re.search(r"charset\s*=\s*[\"']?([\w-]+)", resource.headers.get("content-type", ""), re.I)
        return match.group(1) if match else None

    @classmethod
    def _decode(cls, resource: FetchedResource) -> str:
        declared = cls._charset(resource)
        if not declared:
            match = re.search(br'<meta\b[^>]*charset\s*=\s*["\x27]?([\w-]+)', resource.content[:4096], re.I)
            declared = match.group(1).decode("ascii") if match else "utf-8-sig"
        try:
            codecs.lookup(declared)
        except LookupError:
            declared = "utf-8-sig"
        try:
            return resource.content.decode(declared, errors="replace")
        except (LookupError, UnicodeError):
            return resource.content.decode("utf-8-sig", errors="replace")

    @staticmethod
    def _meta(soup: BeautifulSoup, name: str) -> str | None:
        node = soup.find("meta", attrs={"name": re.compile(f"^{re.escape(name)}$", re.I)})
        return str(node.get("content")) if node and node.get("content") else None

    @staticmethod
    def _property(soup: BeautifulSoup, name: str) -> str | None:
        node = soup.find("meta", attrs={"property": re.compile(f"^{re.escape(name)}$", re.I)})
        return str(node.get("content")) if node and node.get("content") else None

    @staticmethod
    def _json_ld(soup: BeautifulSoup) -> list[Any]:
        values: list[Any] = []
        for node in soup.select('script[type="application/ld+json"]')[:20]:
            try:
                value = json.loads(node.string or node.get_text())
                values.append(value)
            except (json.JSONDecodeError, TypeError):
                continue
        return values

    @staticmethod
    def _embedded_json(soup: BeautifulSoup) -> list[dict[str, Any]]:
        values: list[dict[str, Any]] = []
        for node in soup.select('script[type="application/json"], script#__NEXT_DATA__')[:20]:
            try:
                payload = json.loads(node.string or node.get_text())
            except (json.JSONDecodeError, TypeError):
                continue
            serialized = json.dumps(payload, ensure_ascii=False)
            values.append({"id": node.get("id"), "bytes": len(serialized.encode("utf-8")), "data": payload if len(serialized) <= 100_000 else None})
        return values
