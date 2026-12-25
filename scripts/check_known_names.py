"""Open every web address in app/known_names.py and see whether the page there calls itself by that name.

    python scripts/check_known_names.py [name ...]

One request a site, through HAYAT's own reader (robots.txt honoured, nothing kept). ``ok``: the page names itself so, or the
address leads to one that is in the same entry. ``NO``: it does not. ``??``: it refuses automated readers or has no front page
(addresses that only serve pictures or short links have none).
"""
from __future__ import annotations

import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.known_names import KNOWN, Known  # noqa: E402
from app.research.fetcher import PublicFetcher  # noqa: E402


def look(work: tuple[Known, str]) -> str:
    known, domain = work
    fetcher = PublicFetcher("AI-Research/1.0 (+local personal assistant)", timeout=15, delay=.2)
    said = []
    host = domain if "." in domain else f"home.{domain}"
    for address in (f"https://www.{host}/", f"https://{host}/"):
        try:
            found = fetcher.fetch(address, 3 * 1024 * 1024)
        except Exception as error:  # what stopped it is the finding
            said.append(f"{type(error).__name__} {' '.join(str(error).split())[:80]}")
            continue
        text = found.content.decode("utf-8", "replace")
        title = re.search(r"(?is)<title[^>]*>(.*?)</title>", text)
        words = [known.name.lower(), known.key, *(word.lower() for word in known.words)]
        named = any(word in text.lower() for word in words) or any(urlsplit(found.final_url).hostname.endswith(other) for other in known.domains if other != domain)
        return f"{'ok ' if named else 'NO '} {known.name:20} {domain:26} {found.final_url[:50]:50} {' '.join((title.group(1) if title else '').split())[:60]}"
    return f"??  {known.name:20} {domain:26} {said[-1] if said else ''}"


if __name__ == "__main__":
    wanted = {word.lower() for word in sys.argv[1:]}
    chosen = [(known, domain) for known in KNOWN if not wanted or known.name.lower() in wanted for domain in known.domains]
    with ThreadPoolExecutor(12) as pool:
        for line in sorted(pool.map(look, chosen)):
            print(line, flush=True)
