""""Is GitHub down?", "is my-shop.com up?": tried from this computer, and checked against the service's own status page.

"Is bbc.com down?" started a web research that read news about the BBC (2026-12-22). Two facts answer it: whether the site answers
here, and what its operator says. When nothing answers, another site is tried, so that a broken connection is not called an outage.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

TOOL_NAMES = ("site_status",)
#: (names people use, the site, the operator's status page). The pages were read on 2026-12-22; "json" ones have an open summary.
SERVICES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("github",), "https://github.com/", "https://www.githubstatus.com/"), (("chatgpt", "openai", "chat gpt"), "https://chatgpt.com/", "https://status.openai.com/api/v2/summary.json"),
    (("claude", "anthropic"), "https://claude.ai/", "https://status.claude.com/"), (("discord",), "https://discord.com/", "https://discordstatus.com/"), (("reddit",), "https://www.reddit.com/", "https://www.redditstatus.com/"),
    (("zoom",), "https://zoom.us/", "https://www.zoomstatus.com/"), (("twitch",), "https://www.twitch.tv/", "https://status.twitch.com/"), (("dropbox",), "https://www.dropbox.com/", "https://status.dropbox.com/"),
    (("spotify",), "https://open.spotify.com/", "https://spotify.statuspage.io/"), (("pypi", "python.org"), "https://pypi.org/", "https://status.python.org/"), (("npm",), "https://www.npmjs.com/", "https://status.npmjs.org/"),
    (("cloudflare",), "https://www.cloudflare.com/", "https://www.cloudflarestatus.com/api/v2/summary.json"), (("notion",), "https://www.notion.com/", "https://www.notion-status.com/api/v2/summary.json"),
    (("docker", "docker hub"), "https://hub.docker.com/", "https://www.dockerstatus.com/api/v2/summary.json"), (("supabase",), "https://supabase.com/", "https://status.supabase.com/api/v2/summary.json"),
    (("figma",), "https://www.figma.com/", "https://status.figma.com/"), (("vercel",), "https://vercel.com/", "https://www.vercel-status.com/"), (("netlify",), "https://www.netlify.com/", "https://www.netlifystatus.com/"),
    (("epic games", "epic", "fortnite", "rocket league"), "https://www.epicgames.com/", "https://status.epicgames.com/"), (("canva",), "https://www.canva.com/", "https://www.canvastatus.com/"),
    (("trello",), "https://trello.com/", "https://trello.status.atlassian.com/"), (("bitbucket",), "https://bitbucket.org/", "https://bitbucket.status.atlassian.com/"),
    (("coinbase",), "https://www.coinbase.com/", "https://status.coinbase.com/"), (("kraken",), "https://www.kraken.com/", "https://status.kraken.com/"), (("shopify",), "https://www.shopify.com/", "https://www.shopifystatus.com/"),
    (("squarespace",), "https://www.squarespace.com/", "https://status.squarespace.com/"), (("wikipedia", "wikimedia"), "https://www.wikipedia.org/", "https://www.wikimediastatus.net/"),
    (("digitalocean", "digital ocean"), "https://www.digitalocean.com/", "https://status.digitalocean.com/"), (("render",), "https://render.com/", "https://status.render.com/"), (("grammarly",), "https://www.grammarly.com/", "https://status.grammarly.com/"),
    (("duolingo",), "https://www.duolingo.com/", "https://status.duolingo.com/"), (("proton", "proton mail", "protonmail", "proton vpn"), "https://proton.me/", "https://status.proton.me/"),
)
_BY_NAME = {name: (names[0], site, page) for names, site, page in SERVICES for name in names}
#: How these are written, where a capital letter is not enough.
_WRITTEN = {"github": "GitHub", "chatgpt": "ChatGPT", "pypi": "PyPI", "npm": "npm", "digitalocean": "DigitalOcean"}
_ADDRESS = r"(?:https?://)?(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}(?:/\S*)?"
_LEAD = r"^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:(?:ok(?:ay)?|so|and|now|please|hey)[\s,]+)*(?:(?:can|could|would)\s+you\s+(?:please\s+)?(?:check|tell\s+me|see|find\s+out)\s+(?:if|whether)\s+|(?:check|tell\s+me|see|find\s+out)\s+(?:if|whether)\s+)?"
_NAME = r"(?:(?:the|my)\s+)?(?:(?:web\s*site|site|page|server|service)\s+)?(?P<name>" + _ADDRESS + r"|x(?=\s+(?:down|offline)\b)|[\w .&'-]{2,40}?)(?:['’]s)?(?:\s+(?:web\s*site|site|server|servers|service|app))?"
_NOW = r"(?:\s+(?:right\s+)?(?:now|today|again|at\s+the\s+moment|currently))*"
_STATE = r"(?:down|offline|unreachable|broken|not\s+(?:working|loading|responding)|up(?:\s+and\s+running)?|online|working|reachable|having\s+(?:(?:some|any|an?)\s+)?(?:problems?|issues?|trouble|outages?|incidents?))"
_ASKS = (re.compile(_LEAD + r"(?:is|are)\s+" + _NAME + r"\s+(?:still\s+|really\s+|currently\s+)?" + _STATE + r"(?:\s+(?:for\s+(?:everyone|everybody|all)(?:\s+(?:else\s+)?or\s+(?:is\s+it\s+)?(?:just|only)\s+(?:for\s+)?me)?|or\s+is\s+it\s+(?:just|only)\s+me))?" + _NOW + r"\s*[?.!]*$", re.I),
         re.compile(_LEAD + _NAME + r"\s+is\s+(?:still\s+|really\s+|currently\s+)?" + _STATE + _NOW + r"\s*[?.!]*$", re.I),
         re.compile(_LEAD + r"(?:does|do)\s+" + _NAME + r"\s+(?:work|load|respond|answer|have\s+(?:(?:some|any|an?)\s+)?(?:problems?|issues?|trouble|outages?))" + _NOW + r"\s*[?.!]*$", re.I),
         re.compile(_LEAD + r"(?:why\s+(?:is|does|can'?t\s+i\s+(?:open|reach|load|get\s+(?:on|onto|into)))\s+)" + _NAME + r"(?:\s+(?:down|not\s+(?:working|loading|responding|open(?:ing)?|load|work|respond)))?" + _NOW + r"\s*[?.!]*$", re.I),
         re.compile(_LEAD + r"(?:what(?:['’]s|\s+is)\s+)?(?:the\s+)?(?:status\s+of\s+" + _NAME.replace("?P<name>", "?P<name2>") + r"|" + _NAME + r"\s+(?:server\s+)?status(?:\s+page)?)" + _NOW + r"\s*[?.!]*$", re.I))


def known(name: str) -> tuple[str, str, str] | None:
    """(name, site, status page) of a service or an address; the status page is "" when the operator has none that is known here."""
    said = re.sub(r"^the\s+", "", " ".join(str(name or "").casefold().split()))
    said = {"meta": "facebook"}.get(said, said)
    if said in _BY_NAME:
        return _BY_NAME[said]
    if re.fullmatch(_ADDRESS, said):
        host = (urlsplit(said if "://" in said else "https://" + said).hostname or "").removeprefix("www.")
        entry = next((entry for entry in _BY_NAME.values() if (urlsplit(entry[1]).hostname or "").removeprefix("www.").removeprefix("open.") == host), None)
        return (host, said if "://" in said else "https://" + said, entry[2] if entry else "")
    from app.windows.open_by_name import site_address

    return (said, address, "") if (address := site_address(said)) else None


def status_request(text: str) -> dict[str, Any] | None:
    """The tool's arguments for "is GitHub down?", or None. Only a known service or a web address is one: "is the lift working?" is not."""
    value = " ".join(str(text or "").split())
    if len(value) > 160:
        return None
    for pattern in _ASKS:
        if match := pattern.match(value):
            parts = match.groupdict()
            name = (parts.get("name") or parts.get("name2") or "").strip().rstrip("?.!")
            if not known(name):
                continue
            if re.search(r"(?i)\b(?:up|down)\b.*\btoday\b", value):                       # "is Apple down today?" is about its share
                from app.markets import market_request

                if market_request(value):
                    return None
            return {"name": name}
    return None


def _statuspage(content: bytes) -> dict[str, Any]:
    """What a status page says: the headline, open incidents and the parts that have trouble."""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(content, "html.parser")
    text = lambda node: " ".join(node.get_text(" ").split()) if node else ""
    incidents = []
    for node in soup.select(".unresolved-incident")[:4]:
        update = node.select_one(".update")
        incidents.append({"name": text(node.select_one(".actual-title") or node.select_one(".incident-title")), "state": text(update.select_one("strong")) if update else "", "latest": text(update)[:400]})
    parts = [text(node.select_one(".name")) for node in soup.select("[data-component-status]") if node.get("data-component-status") not in ("operational", "under_maintenance", None)]
    return {"says": text(soup.select_one(".page-status .status")), "incidents": [row for row in incidents if row["name"]], "affected": list(dict.fromkeys(part for part in parts if part))[:8]}


def _summary(content: bytes) -> dict[str, Any]:
    value = json.loads(content)
    parts = [str(row.get("name")) for row in value.get("components") or [] if row.get("status") not in ("operational", "under_maintenance", None)]
    return {"says": str((value.get("status") or {}).get("description") or ""), "affected": list(dict.fromkeys(parts))[:8],
            "incidents": [{"name": str(row.get("name")), "state": str(row.get("status") or "").replace("_", " ").capitalize(), "latest": str(((row.get("incident_updates") or [{}])[0] or {}).get("body") or "")[:400]} for row in (value.get("incidents") or [])[:4]]}


class SiteStatus:
    def __init__(self, fetcher: Callable[[], Any]) -> None:
        self.fetcher = fetcher

    def _try(self, url: str) -> dict[str, Any]:
        """One reading of a page: whether it answered, how, and how fast."""
        import time

        import httpx

        from app.research.fetcher import RobotsDisallowed

        started = time.monotonic()
        try:
            got = self.fetcher().fetch(url, 600_000, accept=None, timeout=12)
            return {"answers": True, "code": int(got.status_code), "seconds": round(time.monotonic() - started, 2), "content": got.content}
        except RobotsDisallowed:                                            # its robots.txt was read, so its server answers
            return {"answers": True, "code": 200, "seconds": round(time.monotonic() - started, 2), "asks_programs_not_to_read": True}
        except httpx.HTTPStatusError as error:
            code = int(error.response.status_code)
            return {"answers": True, "code": code, "seconds": round(time.monotonic() - started, 2)}
        except ValueError as error:                                         # an answer of a kind the reader doesn't take, or too long: an answer
            if re.search(r"(?i)content type|too large|exceeds|size", str(error)):
                return {"answers": True, "code": 200, "seconds": round(time.monotonic() - started, 2)}
            return {"answers": False, "why": str(error)[:200]}
        except Exception as error:
            chain, seen = [], error
            while seen is not None and len(chain) < 6:
                chain.append(f"{type(seen).__name__}: {seen}")
                seen = seen.__cause__ or seen.__context__
            return {"answers": False, "why": " | ".join(chain)[:500]}

    def check(self, name: str) -> dict[str, Any]:
        found = known(name)
        if found is None:
            raise ValueError(f"I don't know the web address of “{name}”. Give me the address, for example “is example.com down?”.")
        called, site, page = found
        here = self._try(site)
        here.pop("content", None)
        value: dict[str, Any] = {"site_status": True, "name": _WRITTEN.get(called, called if "." in called else called.title()), "site": site, "here": here, "status_page": page.removesuffix("api/v2/summary.json")}
        if page:
            told = self._try(page)
            if told.get("content"):
                try:
                    value["operator"] = _summary(told["content"]) if page.endswith(".json") else _statuspage(told["content"])
                except (ValueError, KeyError, TypeError, AttributeError):
                    pass
        if not here["answers"] and not (page and value.get("operator")):
            value["others_answer"] = self._try("https://example.com/")["answers"]
        elif not here["answers"]:
            value["others_answer"] = True                                   # its status page was read just now
        return value


def report_lines(value: dict[str, Any]) -> str:
    name, here, operator, host = value["name"], value["here"], value.get("operator") or {}, urlsplit(value["site"]).hostname or value["site"]
    code = here.get("code", 0)
    trouble = bool(operator.get("incidents") or operator.get("affected") or operator.get("says") and not re.search(r"(?i)\ball\s+systems\s+operational|\boperational\b|no\s+(?:known\s+)?(?:issues|incidents)", operator["says"]))
    if not here["answers"] and not value.get("others_answer"):
        return f"Nothing answers from this computer at the moment, not {name} and not another site I tried. That points to your own connection, not to {name}. Check the Wi-Fi or the router first."
    if not here["answers"]:
        why = here.get("why", "")
        unknown = re.search(r"(?i)getaddrinfo|name or service|nodename|resolve|no address|11001", why)
        head = (f"There is no server under the name {host}: it is misspelled, or the address is no longer in use." if unknown and not operator else
                f"{name} doesn't answer from here" + (" (it took longer than 12 seconds)" if re.search(r"(?i)time(?:d\s+)?out", why) else "") + ", while other sites do" + ("." if trouble or not operator else ", so the trouble may lie between you and it."))
    elif code >= 500:
        head = f"{name} is reached but answers with an error of its own (HTTP {code}), so the trouble is on its side, not on yours."
    elif code in (401, 403, 405, 406, 409, 418, 429, 451) or here.get("asks_programs_not_to_read"):
        head = f"{name} is up: its server answers from here in {here['seconds']:.1f} seconds" + ("" if here.get("asks_programs_not_to_read") else f", though it turns programs like me away (HTTP {code})") + ". In your browser it can still ask you to sign in."
    elif code == 404:
        head = f"The server of {host} is up, but that page doesn't exist (HTTP 404)."
    else:
        head = f"{name} is up: it answers from here in {here['seconds']:.1f} seconds."
    lines = [head]
    if operator:
        if trouble:
            lines.append("Its own status page reports trouble" + (f": “{operator['says']}”." if operator.get("says") else "."))
            lines += [f"- {row['name']}" + (f" ({row['state']})" if row["state"] else "") for row in operator["incidents"]]
            if operator.get("affected"):
                lines.append("Affected: " + ", ".join(operator["affected"]) + ".")
        elif operator.get("says"):
            lines.append(f"Its own status page says: “{operator['says']}”.")
        lines.append(f"Status page: {value['status_page']}")
    elif here["answers"] and code < 500 and code != 404:
        lines.append("I can only look from this computer. If it doesn't load for you, reload the page, try another browser, or empty the browser's cache.")
    return "\n\n".join(lines[:1]) + ("\n\n" + "\n".join(lines[1:]) if len(lines) > 1 else "")


def register_site_status_tools(registry: Any, status: SiteStatus) -> None:
    registry.register("site_status", "Whether a website or online service is down: tries it from this computer and reads the operator's own status page where one is known (GitHub, ChatGPT, Claude, Discord, Reddit, Zoom, "
                      "Spotify, Cloudflare and others). name: a service or a web address.",
                      {"type": "object", "properties": {"name": {"type": "string", "minLength": 2, "maxLength": 300}}, "required": ["name"], "additionalProperties": False}, "low", "public_web_read", status.check)
