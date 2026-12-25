from __future__ import annotations

from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


TRACKING = {"fbclid", "gclid", "mc_cid", "mc_eid", "traffic_source", "at_medium", "at_campaign"}


def canonicalize_url(url: str) -> str:
    parts = urlsplit(url)
    query = [(key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True) if not key.lower().startswith("utm_") and key.lower() not in TRACKING]
    scheme = parts.scheme.lower()
    authority = parts.netloc.lower()
    default_port = ":443" if scheme == "https" else ":80" if scheme == "http" else ""
    if default_port:
        authority = authority.removesuffix(default_port)
    # Preserve the ordering of repeated, potentially order-sensitive values.
    return urlunsplit((scheme, authority, parts.path or "/", urlencode(sorted(query, key=lambda item: item[0])), ""))


def document_urls(document) -> set[str]:
    """Use canonical declarations from the same host for document identity."""
    urls = {canonicalize_url(value) for value in (document.url, document.final_url) if value}
    declared = document.canonical_url
    if declared:
        try:
            canonical = urlsplit(declared)
            actual = urlsplit(document.final_url)
            if (canonical.scheme in {"http", "https"} and not canonical.username
                    and canonical.hostname and actual.hostname
                    and canonical.hostname.removeprefix("www.") == actual.hostname.removeprefix("www.")):
                urls.add(canonicalize_url(declared))
        except ValueError:
            pass
    return urls
