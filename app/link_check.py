"""Is this link safe to open? What an address says about itself and what public records say about it, before anyone opens it.

Three things are looked at, and none of them opens the page:

* the address: whose name it really is (``paypal.com.verify.top`` belongs to verify.top), letters that only look like others,
  a well-known name that is one letter off, a program behind the link, a second address hidden inside it;
* the registries (RDAP, https://data.iana.org/rdap/dns.json): when the name was registered. False shops and bank pages are days
  old. Where a registry does not say, the Internet Archive's first saved copy of the site stands in for it;
* three name services that refuse known malware and phishing sites (Cloudflare 1.1.1.2, CleanBrowsing, Control D). They get the
  site's name only, never the rest of the link, which can carry a personal code.

The page itself is read only when the owner asks for it, as text, without scripts and without what stands after the "?".
"No warning signs" is never "safe": a new trap has no record yet, and the reply says so.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import logging
import re
import struct
import time
import unicodedata
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import parse_qsl, unquote, urlsplit

from app import concurrency
from app.known_names import KNOWN, OPEN_HOSTS, RESERVED, SHORTENERS, Known
from app.logging import log_swallowed

_log = logging.getLogger(__name__)
TOOL_NAME = "link_check"

#: Letters of other alphabets that look like Latin ones.
_TWINS = str.maketrans("аеорсхуіѕјкмнтвԁɡӏοανρκιτεβηωбгпѵɑһԛԝʏ", "aeopcxyisjkmhtbdgloavpkitebnwbrnvahqwy")
_DIGITS = str.maketrans("013457$!", "oleastsi")
#: Endings of programs people write about more often than of sites ("main.py", "node.js"), when nothing stands before or behind the name.
_CODE = {"js", "ts", "py", "md", "sh", "rs", "cs", "kt", "vb"}
_RISKY = {"exe": "a program", "scr": "a program", "msi": "an installer", "bat": "a script", "cmd": "a script", "ps1": "a script", "vbs": "a script", "jse": "a script",
          "hta": "a program", "lnk": "a shortcut that starts programs", "jar": "a program", "apk": "an Android app from outside the app store", "iso": "a disk image", "img": "a disk image",
          "dmg": "a Mac installer", "pkg": "a Mac installer", "reg": "a change to Windows settings", "xlsm": "a workbook with macros", "docm": "a document with macros"}
_LINK = re.compile(r"(?i)\b(?:h(?:tt|xx)ps?://|www\.)[^\s<>\"“”]+|(?<![@\w.-])(?:[a-z0-9¡-￿](?:[a-z0-9¡-￿-]{0,61}[a-z0-9¡-￿])?\.)+[a-z¡-￿]{2,24}\b(?:/[^\s<>\"“”]*)?")

#: Names that are ordinary words or places too: with another ending they are more often somebody else than a trap.
_EVERYDAY = {"wise", "chase", "ledger", "apple", "steam", "kraken", "stripe", "discord", "starlingbank", "halifax", "nationwide", "uber", "booking", "visa", "zoom", "medicare", "nationalinsurance",
             "socialsecurity", "postoffice", "monzo", "argos", "crypto"}
#: English words one letter from a well-known name (from a 128,000-word list, 2026-12-22), and words that hold one.
_ORDINARY = set("""papal revolt revolute strike strip strive stripes strips striped strife stride tripe stripy striper stripey barclay phoneme finance ledge ledgers lodger ledges edger hedger leger pledger
trevor tremor crypt crypts amazons cloud googly goggle telegrams telegraf twister titter atwitter twitted twitters twittery witter geddit reedit discard discords discoed discoid hinted tinted minted
vented gumtrees looking cooking hooking booming booing boozing booting bookings bonking broking brooking medicate medicares paypay krakend shopify cosco twitted vintage
amazonas amazonia amazonian amazonite overbooking twittering discordant pinstripe cryptography cryptology cryptogram revolution""".split())
#: Endings that say nothing when they stand in the middle of a name.
_ENDINGS = {"com", "co", "org", "net", "gov", "govuk", "uk"}
#: What false addresses add to a borrowed name.
_BAIT = re.compile(r"(?:secur(?:e|ity)|log-?in|sign-?in|verif(?:y|ication|ied)|support|help(?:desk)?|account|online|update|alert|refund|rebate|billing|bill|service|team|official|store|shop|outlet|sale|deals?|gift(?:card)?s?|"
                   r"cards?|rewards?|prize|bonus|claim|track(?:ing)?|parcels?|packages?|(?:re)?delivery|courier|shipping|customs|fees?|invoice|payments?|pay|bank(?:ing)?|wallet|unlock|recover(?:y)?|suspended|"
                   r"confirm(?:ation)?|auth|id|info|center|centre|care|desk|portal|access|web|mail|app|express|post|uk|us|usa|ae|uae|india|find|support|live|nitro|trade|tax|toll|ticket|fine|"
                   r"my|get|the|new|for|your|go|e|i|24|247|365)+")


def links_in(text: str) -> list[str]:
    """The web addresses in a text, as written ("hxxps://bad[.]site" too), each once."""
    from app.research.safety import FILE_ENDINGS

    plain = str(text or "").replace("[.]", ".").replace("(.)", ".").replace("[:]", ":")
    found = []
    for match in _LINK.finditer(plain):
        if plain[match.end():match.end() + 1] == "@":
            continue                                                         # "apple.help@gmail.com" is a mailbox, not the site apple.help
        link = match.group().rstrip(".,;:!?)]}'’*_")
        host = re.sub(r"(?i)^h(?:tt|xx)ps?://", "", link).split("/")[0]
        ending = host.rsplit(".", 1)[-1].lower().split(":")[0]
        if "://" not in link and not link.lower().startswith("www.") and "/" not in link and (ending in FILE_ENDINGS or ending in _RISKY or ending in _CODE and host.count(".") == 1
                                                                                                         or not _known_ending(ending)):
            continue                                                         # "invoice.pdf", "e.g", "node.js"
        if link not in found:
            found.append(link)
    return found


def _known_ending(ending: str) -> bool:
    return len(ending) == 2 or ending in {
        "com", "net", "org", "info", "biz", "top", "xyz", "shop", "online", "site", "store", "club", "live", "vip", "icu", "cfd", "sbs", "click", "link", "app", "dev", "page", "web", "cloud", "tech", "gov",
        "edu", "mil", "int", "name", "pro", "mobi", "life", "world", "today", "news", "blog", "website", "space", "fun", "support", "help", "email", "bank", "finance", "energy", "money", "cash", "loan",
        "work", "jobs", "group", "ltd", "company", "digital", "agency", "services", "solutions", "center", "zone", "host", "press", "win", "bid", "trade", "zip", "mov", "onion", "uno", "one", "rest",
        "bar", "bond", "buzz", "cyou", "lol", "monster", "quest", "rent", "sale", "deals", "delivery", "express", "global", "health", "care", "pay", "security", "domains", "games", "social", "chat"}


def _suffix(host: str) -> str:
    """The registrable name: what somebody had to register ("news.bbc.co.uk" -> "bbc.co.uk")."""
    from app.research.independence import registrable_domain

    labels = host.lower().strip(".").split(".")
    for ending, _who in RESERVED:
        size = ending.count(".") + 1
        if size == 2 and len(labels) > 2 and ".".join(labels[-2:]) == ending:
            return ".".join(labels[-3:])
    if len(labels) > 2 and ".".join(labels[-2:]) in {"me.uk", "ltd.uk", "plc.uk", "co.in", "net.in", "org.in", "firm.in", "com.pk", "com.br", "com.au", "net.au", "co.za", "com.tr", "com.mx", "com.sg", "co.nz", "co.jp"}:
        return ".".join(labels[-3:])
    return registrable_domain(host)


def _skeleton(label: str) -> str:
    """How a label reads at a glance: twins of other alphabets, digits for letters and "rn" for "m" undone."""
    plain = "".join(char for char in unicodedata.normalize("NFKD", label.lower().translate(_TWINS)) if not unicodedata.combining(char))
    return re.sub(r"vv", "w", re.sub(r"rn", "m", plain.translate(_DIGITS)))


def _shown(host: str) -> str:
    """The host as a browser may show it: "xn--pypal-4ve.com" as "pаypal.com"."""
    out = []
    for label in host.split("."):
        try:
            out.append(label.encode("ascii").decode("idna") if label.startswith("xn--") else label)
        except (UnicodeError, ValueError):
            out.append(label)
    return ".".join(out)


def belongs(host: str, known: Known) -> bool:
    """Whether an address is one of this well-known name's own."""
    name = _suffix(host)
    return (name in known.domains or any(host == domain or host.endswith("." + domain) for domain in known.domains)
            or known.everywhere and bool(re.fullmatch(rf"{re.escape(known.key)}\.(?:com?\.)?[a-z]{{2}}", name)))


def owner_of(host: str) -> Known | None:
    """The well-known name this address really belongs to. Several can share one (HMRC and DVLA are on gov.uk): then the one the
    address is named after is meant."""
    theirs = [known for known in KNOWN if belongs(host, known)]
    named = re.sub(r"[^a-z0-9]", "", _suffix(host))
    return next((known for known in theirs if re.sub(r"[^a-z0-9]", "", known.name.lower()) in named), theirs[0] if theirs else None)


def _sign(weight: int, text: str) -> dict[str, Any]:
    return {"weight": weight, "text": text}


def _open_host(host: str) -> str:
    """The place where anyone can put things up that this address is on ("docs.google.com", "github.io"), or ""."""
    return max((place for place in OPEN_HOSTS if host == place or host.endswith("." + place)), key=len, default="")


def read_address(link: str) -> dict[str, Any]:
    """What the address itself gives away. No request is made."""
    raw = str(link or "").strip().strip("<>\"'“”").replace("[.]", ".").replace("(.)", ".").replace("[:]", ":")
    raw = re.sub(r"(?i)^hxxp", "http", raw)
    scheme = re.match(r"(?i)\s*([a-z][a-z0-9+.-]*):", raw)
    if scheme and scheme.group(1).lower() in {"javascript", "data", "vbscript", "file"}:
        return {"link": raw[:300], "address": "", "host": "", "site": "", "facts": [], "owner": "", "short": False, "place": "", "public": False,
                "signs": [_sign(3, f"It is no web address: “{scheme.group(1).lower()}:” makes the browser run or open something itself.")]}
    address = raw if re.match(r"(?i)https?://", raw) else "http://" + raw
    stated = bool(re.match(r"(?i)https?://", raw))
    try:
        parts = urlsplit(address)
        host, port = (parts.hostname or "").rstrip(".").lower(), parts.port
    except ValueError as error:
        raise ValueError(f"I can't read that as a web address: {raw[:120]}") from error
    number = _as_number(host)
    if not host or number is None and ("." not in host or " " in host):
        raise ValueError(f"I can't read that as a web address: {raw[:120]}")
    signs: list[dict[str, Any]] = []
    facts: list[str] = []
    site, known, place, public = host, None, "", True
    if parts.username is not None:
        front = unquote(parts.netloc.rsplit("@", 1)[0])
        signs.append(_sign(3, f"“{front[:80]}” before the @ is decoration: the link goes to {host}."))
    if number is not None:
        site = str(number)
        public = not (number.is_private or number.is_loopback)
        if public:
            signs.append(_sign(2, f"It goes to a bare number ({number}) instead of a name. Companies don't send people to numbers."))
        else:
            facts.append(f"{host} is an address inside a home or office network (a router or another device), not a site on the internet.")
    else:
        shown, site, place = _shown(host), _suffix(host), _open_host(host)
        known = owner_of(host)
        if known is None:
            signs += _likeness(shown, site, place)
        if place:
            known = None                                                      # Google's address, but not Google's form
            signs.append(_sign(1, f"It is something a user put up on {place}, where anyone can. {place} doesn't vouch for it."))
        reserved = next(((ending, who) for ending, who in RESERVED if host.endswith("." + ending) or host == ending), None)
        if reserved:
            facts.append(f"Only {reserved[1]} get a name ending in .{reserved[0]}.")
        if host.endswith(".onion"):
            signs.append(_sign(1, "It is an onion address: it opens only through Tor, and nothing shows who runs it."))
        if known is None and not reserved:
            pieces, labels = re.split(r"[-_]", _shown(site).split(".")[0]), shown.split(".")[: -len(site.split("."))]
            if len(pieces) >= 3 and sum(len(piece) >= 4 and bool(_BAIT.fullmatch(piece)) for piece in pieces) >= 2:
                signs.append(_sign(1, f"Its name is a chain of words that false pages use ({_shown(site)})."))
            if len(labels) >= 2 and any(label in _ENDINGS or len(label) >= 5 and _BAIT.fullmatch(label) for label in labels):
                signs.append(_sign(1, f"Everything before {_shown(site)} is a label its owner chose; only {_shown(site)} says whose it is."))
        if site.rsplit(".", 1)[-1] in {"zip", "mov"}:
            signs.append(_sign(2, f"“{site}” looks like a file but is a web address."))
    if port and port not in (80, 443) and public:
        signs.append(_sign(1, f"It uses the unusual port {port}."))
    path = unquote(parts.path or "")
    ending = re.search(r"\.([A-Za-z0-9]{2,5})$", path)
    if ending and ending.group(1).lower() in _RISKY:
        doubled = re.search(r"(?i)\.(?:pdf|docx?|xlsx?|jpe?g|png|txt)\.[a-z0-9]{2,5}$", path)
        signs.append(_sign(3 if doubled else 2, f"It downloads {_RISKY[ending.group(1).lower()]} (.{ending.group(1).lower()})" + (", dressed up as a document." if doubled else ".")))
    if known is None and public:
        for other in KNOWN:
            if len(other.key) >= 5 and other.key not in _EVERYDAY and re.search(rf"(?i)(?:^|[/_.=-]){re.escape(other.key)}(?:[/_.=-]|$)", path):
                signs.append(_sign(1, f"“{other.name}” stands in the link behind {_shown(site)}, where any site can write what it likes."))
                break
    inner = next((value for _name, value in parse_qsl(parts.query) if re.match(r"(?i)https?://", value)), "")
    onward = inner if inner and _suffix(urlsplit(inner).hostname or "") != site and (known is None or owner_of(urlsplit(inner).hostname or "") is not known) else ""
    if onward:
        signs.append(_sign(1, f"It carries a second address and may forward to {urlsplit(onward).hostname}."))
    if stated and parts.scheme == "http" and public and not host.endswith(".onion"):
        signs.append(_sign(0, "It starts with http://, so what is typed there can be read on the way."))
    short = site in SHORTENERS or host in SHORTENERS
    if short:
        signs.append(_sign(1, f"{host} is a shortener: the link hides where it goes."))
    return {"link": raw[:500], "address": address, "host": host, "site": _shown(site), "signs": signs, "facts": facts, "owner": known.name if known else "",
            "short": short, "place": place, "public": public, "onward": onward}


def _as_number(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """An IP address, in the disguises browsers accept too: 3232235777, 0xC0A80101."""
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        pass
    if re.fullmatch(r"\d{8,10}|0x[0-9a-f]{6,8}", host):
        value = int(host, 0)
        return ipaddress.IPv4Address(value) if value < 2 ** 32 else None
    return None


def _likeness(shown: str, site: str, place: str) -> list[dict[str, Any]]:
    """Where an address borrows a well-known name that is not its owner's."""
    from app.packages import _distance

    site = _shown(site)
    label = site.split(".")[0]
    front = shown[: -len(site)].rstrip(".") if shown.endswith(site) else ""
    front = "" if front == "www" else front.removeprefix("www.")
    for known in KNOWN:                                                      # the real address as a label: paypal.com.verify.top
        for domain in known.domains:
            if front and "." in domain and f".{domain}." in f".{front}.":
                return [_sign(3, f"“{domain}” stands only in front: this address belongs to {site}, not to {known.name}.")]
    for known in KNOWN:
        key = known.key.split(".")[0]
        if len(key) >= 4 and label != key and label not in _ORDINARY and _skeleton(label) == _skeleton(key):
            other = sorted({unicodedata.name(char, "?").split()[0].title() for char in label if char.isalpha() and ord(char) > 0x24F})
            return [_sign(3, f"It is written to look like {known.own}" + (f", with {other[0]} letters in it." if other else f": “{label}” is not “{key}”."))]
    for known in KNOWN:
        key, own = known.key.split(".")[0], known.own
        plain = key in _EVERYDAY
        if len(key) < 3:
            continue
        if label == key and len(key) >= 4:
            return [_sign(1 if plain else 2, f"It has {known.name}'s name with another ending; {known.name}'s own address is {own}.")]
        if label != key and len(key) >= 6 and label not in _ORDINARY and abs(len(label) - len(key)) <= 1 and _distance(label, key) == 1:
            return [_sign(2, f"It is one letter away from {own}.")]
        pieces = re.split(r"[-_]", label)
        if len(pieces) > 1 and any(piece == key or len(key) >= 4 and _skeleton(piece) == _skeleton(key) for piece in pieces):
            rest = "".join(piece for piece in pieces if _skeleton(piece) != _skeleton(key))
            baited = bool(_BAIT.fullmatch(rest)) or any(_BAIT.fullmatch(piece) and len(piece) > 3 for piece in pieces)
            if baited or len(key) >= 5:
                return [_sign(2 if baited and not plain else 1, f"It has the name {known.name} in it; {known.name}'s own address is {own}.")]
        if label != key and label not in _ORDINARY and len(key) >= 3 and (label.startswith(key) or label.endswith(key)):
            rest = label.removeprefix(key) if label.startswith(key) else label.removesuffix(key)
            baited = len(rest) >= 3 and bool(_BAIT.fullmatch(rest))
            if baited and (len(key) >= 4 or len(rest) >= 5) or len(key) >= 6 and not plain:
                return [_sign(2 if baited and not plain else 1, f"It has “{key}” in its name; {known.name}'s own address is {own}.")]
        if front and len(key) >= 4 and re.search(rf"(?:^|[.-]){re.escape(key)}(?:[.-]|$)", front):
            return [_sign(1 if plain or place else 2, f"“{known.name}” stands only in front: this address belongs to {site}" + (", where anyone can choose such a label." if place else "."))]
    scripts = {unicodedata.name(char, "?").split()[0] for char in label if char.isalpha()}
    if len(scripts) > 1 and "LATIN" in scripts:
        return [_sign(2, f"Its name mixes letters of different alphabets: {site}.")]
    return []


# ---------------------------------------------------------------------- public records
class LinkCheck:
    """Asks the registry, the Internet Archive and three protective name services about a site's name; opens the page only when told to."""

    TABLE = "https://data.iana.org/rdap/dns.json"
    ARCHIVE = "https://web.archive.org/cdx/search/cdx"

    def __init__(self, fetcher: Any, clock: Any = time.time) -> None:
        self.fetcher, self.clock = fetcher, clock
        self._table: dict[str, str] = {}
        self._table_at = 0.0

    def _get(self, url: str, kinds: set[str], headers: dict[str, str] | None = None, most: int = 512 * 1024) -> Any:
        return self.fetcher.fetch(url, most, kinds, headers, 8)

    def registered(self, site: str) -> dict[str, Any]:
        """{"on": day, "by": registrar, "abuse": address} from the name's registry, {"free": True} when nobody has the name, or {"why": …}."""
        import httpx

        from app.research.fetcher import RobotsDisallowed

        ending = site.rsplit(".", 1)[-1]
        try:
            if not self._table or self.clock() - self._table_at > 86_400:
                found = json.loads(self._get(self.TABLE, {"application/json", "application/*+json"}).content)
                self._table = {name.lower(): service[1][0] for service in found["services"] for name in service[0] if service[1]}
                self._table_at = self.clock()
            base = self._table.get(ending)
            if not base:
                return {"why": f"the registry for .{ending} doesn't publish registration dates"}
            found = json.loads(self._get(f"{base.rstrip('/')}/domain/{site}", {"application/rdap+json", "application/json", "application/*+json"},
                                         {"Accept": "application/rdap+json"}).content)
        except httpx.HTTPStatusError as error:
            return {"free": True} if error.response.status_code == 404 else {"why": f"its registry answered HTTP {error.response.status_code}"}
        except RobotsDisallowed:
            return {"why": f"the registry for .{ending} doesn't let automated readers ask"}
        except Exception as error:  # the other records still count
            log_swallowed(_log, "asking a registry when a name was registered")
            return {"why": f"its registry did not answer ({type(error).__name__})"}
        day = next((str(event.get("eventDate", ""))[:10] for event in found.get("events", []) if event.get("eventAction") == "registration"), "")
        by, abuse = _registrar(found.get("entities", []))
        named = {name: value for name, value in (("by", by), ("abuse", abuse)) if value}
        return ({"on": day} if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else {"why": "its registry gives no registration date"}) | named

    def first_saved(self, site: str) -> str:
        """The day the Internet Archive first saved the site's front page, "never" when it never did, "" when it did not answer."""
        try:
            rows = json.loads(self._get(f"{self.ARCHIVE}?url={site}&output=json&limit=1&fl=timestamp", {"application/json", "text/*"}).content or b"[]")
        except Exception:
            log_swallowed(_log, "asking the Internet Archive when it first saved a site")
            return ""
        stamp = str(rows[1][0]) if len(rows) > 1 and rows[1] else ""
        return f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}" if re.fullmatch(r"\d{14}", stamp) else "never"

    def _plain(self, server: str, host: str) -> dict[str, Any] | None:
        try:
            return json.loads(self._get(f"https://{server}/dns-query?name={host}&type=A", {"application/dns-json", "application/json"}, {"Accept": "application/dns-json"}).content)
        except Exception:  # one service that does not answer leaves the others
            log_swallowed(_log, f"asking {server} about a name")
            return None

    def _wire(self, address: str, host: str) -> dict[str, Any] | None:
        """The same question in the DNS wire format (RFC 8484), for services without a JSON one."""
        name = b"".join(bytes([len(label)]) + label for label in host.encode("idna").split(b"."))
        asked = base64.urlsafe_b64encode(struct.pack(">HHHHHH", 0, 0x0100, 1, 0, 0, 0) + name + b"\0" + struct.pack(">HH", 1, 1)).rstrip(b"=").decode()
        try:
            answer = self._get(f"{address}?dns={asked}", {"application/dns-message"}, {"Accept": "application/dns-message"}).content
            return {"code": answer[3] & 0x0F, "addresses": _addresses(answer)}
        except Exception:
            log_swallowed(_log, "asking a protective name service about a name")
            return None

    def listed(self, host: str) -> dict[str, Any]:
        """Whether the name exists, and which protective name services refuse it: {"exists": bool | None, "refused_by": […], "asked": […]}."""
        with concurrency.Pool(4, context=concurrency.CALLER, thread_name_prefix="hayat-link") as pool:
            plain, guarded = pool.submit(self._plain, "cloudflare-dns.com", host), pool.submit(self._plain, "security.cloudflare-dns.com", host)
            clean = pool.submit(self._wire, "https://doh.cleanbrowsing.org/doh/security-filter/", host)
            control = pool.submit(self._wire, "https://freedns.controld.com/p1", host)
            plain, guarded, clean, control = plain.result(), guarded.result(), clean.result(), control.result()

        def numbers(value: dict[str, Any] | None) -> list[str]:
            return [item["data"] for item in (value or {}).get("Answer", []) if item.get("type") == 1]

        exists = None if plain is None else plain.get("Status") == 0
        there = bool(exists and numbers(plain)) and "0.0.0.0" not in numbers(plain)
        asked = [name for name, value in (("Cloudflare", guarded), ("CleanBrowsing", clean), ("Control D", control)) if value is not None]
        refused = []
        if guarded is not None and ("Censored" in str(guarded.get("Comment", "")) or there and "0.0.0.0" in numbers(guarded)):
            refused.append("Cloudflare")
        if there and clean is not None and clean["code"] == 3:                # "no such name", for one that exists
            refused.append("CleanBrowsing")
        if there and control is not None and "0.0.0.0" in control["addresses"]:
            refused.append("Control D")
        return {"exists": exists, "refused_by": refused, "asked": asked}

    def _target(self, link: str) -> tuple[str, str]:
        """Where a shortened link leads (its redirect headers only, three shorteners deep) and what stopped the search."""
        current = link
        for _step in range(3):
            try:
                onward = self.fetcher.forwards_to(current)
            except Exception as error:
                log_swallowed(_log, "reading where a shortened link leads")
                return (current if current != link else ""), str(error)[:140] or type(error).__name__
            if not onward:
                return (current if current != link else ""), "" if current != link else "it doesn't lead anywhere any more"
            current = onward
            if not read_address(current)["short"]:
                return current, ""
        return current, ""

    def look(self, address: str) -> dict[str, Any]:
        """The page's text and forms, read without scripts and without the part after the "?" (it can name who was sent the link)."""
        from bs4 import BeautifulSoup

        parts = urlsplit(address)
        found = self.fetcher.fetch(f"{parts.scheme}://{parts.netloc}{parts.path or '/'}", 3 * 1024 * 1024, {"text/html", "application/xhtml+xml"})
        soup = BeautifulSoup(found.content, "lxml")
        host = urlsplit(found.final_url).hostname or ""
        site, known = _suffix(host), None if _open_host(host) else owner_of(host)
        signs: list[dict[str, Any]] = []
        title = " ".join((soup.title.get_text(" ") if soup.title else "").split())[:160]
        heads = " ".join(node.get_text(" ") for node in soup.find_all(["h1", "h2"], limit=6))
        text = " ".join(soup.get_text(" ").split())
        fields = [field for field in soup.find_all("input") if str(field.get("type") or "").lower() not in {"hidden", "submit", "button"}]

        def said(field: Any) -> str:
            return " ".join(str(field.get(name) or "") for name in ("name", "id", "placeholder", "aria-label", "autocomplete")).lower()

        asks = [part for part, there in (
            ("a password", any(str(field.get("type") or "").lower() == "password" for field in fields)),
            ("card details", any(re.search(r"card.?num|cc-?num|cvv|cvc|expir|sort.?code|iban", said(field)) for field in fields)),
            ("a wallet's recovery phrase", bool(fields) and bool(re.search(r"(?i)\b(?:seed|recovery|secret)\s+phrase\b", text)))) if there]
        wanted = " and ".join(asks)
        called = next((one for one in KNOWN if len(one.key) >= 3 and re.search(rf"(?i)\b{re.escape(one.name)}\b", f"{title} {heads}")), None)
        if known is None and "a wallet's recovery phrase" in asks:
            signs.append(_sign(3, "The page asks for a wallet's recovery phrase. Nobody honest does."))
        elif known is None and asks and called:
            signs.append(_sign(3, f"The page calls itself {called.name} and asks for {wanted}, but {site} is not {called.name}'s address ({called.own})."))
        elif known is None and asks:
            signs.append(_sign(1, f"The page asks for {wanted}."))
        for form in soup.find_all("form") if asks else []:
            target = urlsplit(str(form.get("action") or "")).hostname
            if target and _suffix(target) != site and owner_of(target) is None:
                signs.append(_sign(2, f"What is typed there goes to another site, {_suffix(target)}."))
                break
        if site != _suffix(parts.hostname or ""):
            signs.append(_sign(1, f"It leads on to {site}."))
        return {"title": title, "asks": wanted, "signs": signs, "words": len(text.split()), "final": found.final_url.split("?")[0]}

    def calls_itself(self, site: str) -> dict[str, str]:
        """What a site's front page says about whose it is: {"name", "rights"}. Asked only for "who owns …?"."""
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(self.fetcher.fetch(f"https://{site}/", 3 * 1024 * 1024, {"text/html", "application/xhtml+xml"}).content, "lxml")

        def meta(**wanted: str) -> str:
            node = soup.find("meta", attrs=wanted)
            return " ".join(str((node or {}).get("content") or "").split())[:80]

        names = [meta(property="og:site_name"), meta(name="application-name")]
        for script in soup.find_all("script", type="application/ld+json"):
            for found in re.finditer(r'"@type"\s*:\s*"(?:Organization|NewsMediaOrganization|Corporation|WebSite)"[^{}]{0,400}?"(?:legalName|name)"\s*:\s*"([^"]{2,80})"', script.string or ""):
                names.append(found.group(1))
        title = " ".join((soup.title.get_text(" ") if soup.title else "").split())[:80]
        for script in soup.find_all(["script", "style"]):
            script.decompose()
        rights = re.search(r"(?i)(?:©|&copy;|\bcopyright\b)\s*(?:\(c\)\s*|©\s*)?(?:\d{4}(?:\s*[-–]\s*\d{4})?[\s,.]*)?(?:by\s+)?([^\n.|©]{2,60}?)(?=\s*(?:[.|\n©]|\ball\s+rights\b|\d{4}|$))", soup.get_text("\n"))
        return {"name": next((name for name in names if name), "") or title, "rights": " ".join(rights.group(1).split()).strip(" ,;-") if rights else ""}

    def _records(self, host: str, site: str, skip_age: bool) -> tuple[dict[str, Any], dict[str, Any]]:
        with concurrency.Pool(2, context=concurrency.CALLER, thread_name_prefix="hayat-link") as pool:
            listed = pool.submit(self.listed, host)
            record = {} if skip_age else self.registered(site)
            if record.get("why") and record.get("why") != "its registry gives no registration date":
                record["saved"] = self.first_saved(site)
            return listed.result(), record

    def check(self, link: str, open_page: bool = False, question: str = "safe") -> dict[str, Any]:
        value = read_address(link)
        notes: list[str] = []
        asked: list[str] = []
        first = value["host"]
        if value["short"]:
            target, why = self._target(value["address"])
            if target:
                inner = read_address(target)
                value = inner | {"link": value["link"], "leads_to": target.split("?")[0][:300]}
                value["signs"].insert(0, _sign(0, f"{first} hides where it goes: this link leads to {inner['host']}."))
            else:
                notes.append(f"I could not read where it leads: {why}.")
        elif value["onward"] and value["owner"]:
            # Google, Facebook and mail scanners pass a visitor on: the second address is the one that counts.
            inner = read_address(value["onward"])
            value = inner | {"link": value["link"], "leads_to": value["onward"].split("?")[0][:300]}
            value["signs"].insert(0, _sign(0, f"{first} only passes you on: this link leads to {inner['host']}."))
        signs, host = value["signs"], value["host"]
        site = _suffix(host) if host else ""
        if host and value["public"] and _as_number(host) is None and not host.endswith(".onion") and not value["short"]:
            reserved = any(host.endswith("." + ending) or host == ending for ending, _who in RESERVED if ending not in ("int", "edu"))
            listed, record = self._records(host, site, bool(value["place"]) or reserved)
            value["listed"], value["registered"] = listed, record
            asked += [f"{', '.join(listed['asked'][:-1])} and {listed['asked'][-1]}" if len(listed["asked"]) > 1 else listed["asked"][0]] if listed["asked"] else []
            if listed["refused_by"]:
                names = " and ".join(listed["refused_by"])
                signs.insert(0, _sign(3, f"{host} is on the list of malware and phishing sites that {names} block{'s' if len(listed['refused_by']) == 1 else ''}."))
            self._age(value, record, listed, notes)
        if question == "owner" and site and value["public"] and not value["owner"] and not value["place"] and not value.get("gone") and not host.endswith(".onion"):
            try:
                value["says"] = self.calls_itself(site)
            except Exception as error:
                log_swallowed(_log, "reading whose site it says it is")
                notes.append(f"I could not read its front page: {str(error)[:160]}")
        if open_page and host and value["public"] and not value.get("gone"):
            try:
                value["page"] = page = self.look(value["address"])
                signs += page["signs"]
                notes.append(f"I read the page itself without scripts: “{page['title'] or 'no title'}”"
                             + (f", which asks for {page['asks']}." if page["asks"] else ", with nothing on it that asks for a password or a card."))
            except Exception as error:
                log_swallowed(_log, "reading a page for the link check")
                notes.append(f"I could not read the page itself: {str(error)[:160]}")
        score = sum(sign["weight"] for sign in signs)
        level = "danger" if score >= 3 else "doubt" if score >= 1 else "none"
        # A name like a well-known one that has stood for years is more often another firm than a trap.
        if level != "none" and max(sign["weight"] for sign in signs) <= 2 and value.get("days_old", 0) > 5 * 365 and score == sum(sign["weight"] for sign in signs if "own address is" in sign["text"] or "one letter away" in sign["text"]):
            level = "mind"
        value.pop("address", None)
        return value | {"link_check": True, "question": question, "notes": notes, "asked": asked, "score": score, "level": level, "opened": bool(value.get("page"))}

    def _age(self, value: dict[str, Any], record: dict[str, Any], listed: dict[str, Any], notes: list[str]) -> None:
        """What the registration date, or the Internet Archive's first copy, says about the site."""
        site = value["site"]
        today = datetime.fromtimestamp(self.clock(), UTC).date()
        if record.get("free") or listed["exists"] is False:
            value["gone"] = f"Nobody has registered {site}." if record.get("free") else f"{value['host']} doesn't answer."
        elif record.get("on"):
            days = (today - date.fromisoformat(record["on"])).days
            value["days_old"] = days
            if days < 45:
                value["signs"].append(_sign(2, f"{site} was registered only {_ago(days)} ({_day(record['on'])}). False shops and bank pages are often days old."))
            elif days < 365:
                value["signs"].append(_sign(1 if days < 180 or value["signs"] else 0, f"{site} is young: registered {_ago(days)} ({_day(record['on'])})."))
            else:
                value["facts"].append(f"{site} was registered on {_day(record['on'])}, {_ago(days)}.")
        elif record.get("saved") == "never":
            value["signs"].append(_sign(0 if value["owner"] else 1, f"The Internet Archive has never saved {site}, so it is new or hardly visited ({record['why']})."))
        elif record.get("saved"):
            days = (today - date.fromisoformat(record["saved"])).days
            value["days_old"] = days
            said = f"The Internet Archive first saved {site} on {_day(record['saved'])}, {_ago(days)}"
            if days < 180:
                value["signs"].append(_sign(1, said + ": it is probably young."))
            else:
                value["facts"].append(said + ".")
        elif record.get("why"):
            notes.append(f"I can't tell how old it is: {record['why']}.")


def _registrar(entities: list[dict[str, Any]]) -> tuple[str, str]:
    """The registrar's name and its address for complaints, from an RDAP answer (RFC 9083; the cards are jCards, RFC 7095)."""
    def card(entity: dict[str, Any], field: str) -> str:
        rows = (entity.get("vcardArray") or [None, []])[1]
        return next((str(row[3]) for row in rows if len(row) > 3 and row[0] == field and isinstance(row[3], str)), "")

    for entity in entities or []:
        if "registrar" in (entity.get("roles") or []):
            abuse = next((card(inner, "email") for inner in entity.get("entities") or [] if "abuse" in (inner.get("roles") or [])), "")
            return card(entity, "fn")[:80], abuse if re.fullmatch(r"[^\s@]+@[^\s@]+\.[a-z]{2,}", abuse, re.I) else ""
    return "", ""


def _addresses(answer: bytes) -> list[str]:
    """The IPv4 addresses in a DNS answer (RFC 1035 4.1)."""
    def skip(at: int) -> int:
        while answer[at]:
            if answer[at] >= 0xC0:
                return at + 2
            at += answer[at] + 1
        return at + 1

    questions, answers = struct.unpack(">HH", answer[4:8])
    at = 12
    for _question in range(questions):
        at = skip(at) + 4
    found = []
    for _record in range(answers):
        at = skip(at)
        kind, _kind, _lasts, size = struct.unpack(">HHIH", answer[at:at + 10])
        at += 10
        if kind == 1 and size == 4:
            found.append(".".join(str(part) for part in answer[at:at + 4]))
        at += size
    return found


def _day(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d %B %Y").lstrip("0")


def _ago(days: int) -> str:
    if days < 1:
        return "today"
    if days < 60:
        return f"{days} day{'s' if days != 1 else ''} ago"
    if days < 730:
        return f"about {round(days / 30.4)} months ago"
    return f"{days // 365} years ago"


# ---------------------------------------------------------------------- in chat
_SAFE = (r"(?:safe|legit(?:imate)?|genuine|real|fake|trust\s?worthy|trusted|secure|dangerous|malicious|suspicious|dodgy|sketchy|fishy|ok(?:ay)?\s+to\s+(?:open|click|visit|use)|"
         r"(?:a\s+|some\s+kind\s+of\s+)?(?:scam|fraud|virus|phishing(?:\s+(?:site|link|page|attempt))?|trick|trap|con|malware|spam)|fraudulent|harmful|infected)")
_ASKS = re.compile(
    rf"(?i)\b(?:is|are|was|would|could|looks?|seems?|be)\s+(?:\S+\s+){{0,6}}?{_SAFE}\b|\b(?:can|should|could|may|do|dare)\s+(?:i|we|you|he|she|they|my\s+\w+)\s+(?:safely\s+|really\s+|just\s+)?(?:trust|open|click|tap|visit|go\s+(?:to|on)|log\s+in|sign\s+in)\b|"
    rf"\bsafe\s+to\s+(?:open|click|visit|use|go|log|sign|tap)\b|\b(?:check|scan|inspect|verify|test|analy[sz]e|look\s+at|vet)\s+(?:if\s+|whether\s+)?(?:this|that|the|these|those)\s+(?:(?:\w+\s+)?(?:links?|urls?|address(?:es)?|web\s?sites?|sites?|domains?))\b|"
    rf"\b(?:link|url|site|domain)\s+(?:check|scan|safety)\b|\b(?:check|scan)\s+(?:the\s+)?(?:safety|security)\s+of\b|^\W*(?:please\s+)?(?:check|scan|vet)\s+LINK\W*(?:for\s+(?:me|viruses|malware|phishing|scams?))?\W*$|\b(?:legit|safe|scam|real|fake|phishing)\s*\?")
_OWNER = re.compile(r"(?i)\bwho\s+(?:is\s+behind|owns|runs|registered|made|has)\b|\bwhen\s+was\s+(?:\S+\s+){1,4}(?:registered|created|made|set\s+up)\b|\bhow\s+old\s+is\b|\bwhois\b|\b(?:age|registrar|registration(?:\s+date)?)\s+of\b")
_LOOK = re.compile(r"(?i)\b(?:open|read|look\s+(?:at|inside|into)|see|check)\s+(?:the\s+|what'?s\s+on\s+the\s+)?(?:page|inside|contents?|what'?s\s+(?:on|in)\s+it)\b|\bwhat(?:'s|\s+is)\s+on\s+the\s+page\b|\bopen\s+it\s+safely\b|\b(?:page|contents?)\s+(?:too|as\s+well|itself)\b")
_LOOK_NOW = re.compile(r"(?i)^\W*(?:(?:ok(?:ay)?|yes|yeah|sure|please|now|and|then|hayat|can\s+you|could\s+you)[\s,]+)*(?:open|read|look\s+(?:at|inside|into)|check)\s+(?:the\s+)?(?:page|site|it|inside(?:\s+it)?|what'?s\s+on\s+it)"
                       r"(?:\s+(?:itself|too|safely|for\s+me|as\s+well|without\s+scripts|then|now|please))*\W*$")
#: Said about an address, it is another question: whether it answers, what it sells, how good it is.
_ELSE = re.compile(r"(?i)\b(?:my|our)\s+(?:own\s+|new\s+)?(?:site|website|app|server|page|code|repo\w*)\b|\b(?:up|down|online|offline|working|reachable|loading)\b|\b(?:buy|order|purchase|shop|book)\s+(?:\w+\s+){0,3}(?:from|on|at|through|with)\b|"
                   r"\b(?:summar\w+|translate|what\s+does\s+(?:it|this|the\s+\w+)\s+say|reviews?|opinions?|accurate|reliable\s+source|true)\b")


def link_check_request(text: str, last: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """{"link": …, "more": […]} when a message asks whether an address can be trusted, or whose it is; None for everything else."""
    raw = " ".join(str(text or "").split())
    if not raw or len(raw) > 700:
        return None
    if last and last.get("link") and _LOOK_NOW.match(raw):
        return {"link": last["link"], "open_page": True}
    found = links_in(raw)
    if not found or len(found) > 5:
        return None
    bare = raw
    for link in sorted(found, key=len, reverse=True):
        bare = bare.replace(link, " LINK ")
    if len(re.sub(r"\bLINK\b", " ", bare).split()) > 40 or _ELSE.search(bare):
        return None
    whose = bool(_OWNER.search(bare)) and not _ASKS.search(bare)
    if not whose and not _ASKS.search(bare):
        return None
    return {"link": found[0]} | ({"more": found[1:]} if len(found) > 1 else {}) | ({"question": "owner"} if whose else {}) | ({"open_page": True} if _LOOK.search(bare) else {})


def steps(found: dict[str, Any]) -> list[dict[str, Any]]:
    """The plan for what link_check_request found: every link of the message is looked at."""
    found = dict(found)
    more = found.pop("more", [])
    says = "Check the address and read the page without scripts." if found.get("open_page") else "Check the address and what public records say about it, without opening it."
    return [{"description": says, "tool": TOOL_NAME, "arguments": {**found, "link": link}, "expected": {"type": "tool_success"}, "max_retries": 0} for link in [found["link"], *more]]


def _headline(value: dict[str, Any]) -> str:
    site, level = value.get("site") or "", value["level"]
    whose = value.get("host") if value.get("place") or (value.get("listed") or {}).get("refused_by") else site
    if level == "danger":
        return "**Don't open it.**" + (f" The site is {whose}." if site else "")
    if value.get("gone"):
        return f"**There is nothing there now.** {value['gone']}"
    if level == "doubt":
        return "**Be careful with it.**" + (f" The site is {whose}." if site else "")
    if level == "mind":
        return f"**Make sure it is the one you mean.** {site} is a long-standing site of its own."
    if value.get("owner"):
        return f"**It is {value['owner']}'s own address.** {site} belongs to them."
    return "**I found no warning signs.**" + (f" The site is {whose}." if site else "")


def report_lines(value: dict[str, Any]) -> list[str]:
    if not value.get("link_check"):
        return []
    level, record = value["level"], value.get("registered") or {}
    if value.get("question") == "owner":
        return _owner_lines(value)
    lines = [_headline(value)]
    lines += [f"- {sign['text']}" for sign in sorted(value["signs"], key=lambda sign: -sign["weight"])[:6]]
    lines += [f"- {text}" for text in value["facts"][:3]]
    lines += [f"- {text}" for text in value["notes"][:3]]
    if level == "danger":
        lines.append("If it came in a message, don't answer it: reach the company through its app or the address you already know. If you typed a password there, change it now, and call your bank if you gave card details.")
        if record.get("abuse") and not value.get("place"):
            lines.append(f"To have it taken down, tell the registrar that sold the name{' (' + record['by'] + ')' if record.get('by') else ''}: {record['abuse']}")
    elif level == "doubt" and not value.get("gone"):
        lines.append("If you know the sender, ask them another way whether they sent it. Otherwise reach the company by typing its address yourself.")
    elif level == "none" and not value.get("owner") and not value.get("gone") and value.get("public"):
        lines.append("That is no proof that it's safe: a new trap is on no list yet. Type passwords and card details only on a site you went to yourself.")
    asked = value.get("asked") or []
    how = "I looked at the address" + (f" and asked {asked[0]} whether they block it" if asked else "")
    if value.get("opened"):
        how += ", and read the page without scripts."
    elif value.get("public") and value.get("site") and not value.get("gone"):
        how += ". I didn't open it; say “look at the page” and I'll read it without scripts."
    else:
        how += "."
    return [*lines, how]


def _owner_lines(value: dict[str, Any]) -> list[str]:
    """"Who owns …?" and "how old is …?" from the registry."""
    record, site = value.get("registered") or {}, value.get("site") or value.get("host") or ""
    says = value.get("says") or {}
    lines = []
    if value.get("owner"):
        lines.append(f"**{site} is {value['owner']}'s own address.**")
    elif says.get("name"):
        rights = says.get("rights", "")
        lines.append(f"**{site} calls itself “{says['name']}”**" + (f"; its copyright line names {rights}." if rights and rights.lower() not in says["name"].lower() else "."))
    if record.get("on"):
        lines.append(f"**{site} was registered on {_day(record['on'])}**, {_ago(value.get('days_old', 0))}" + (f", through {record['by'].rstrip('.')}." if record.get("by") else "."))
    elif value.get("gone"):
        lines.append(f"**There is nothing there now.** {value['gone']}")
    lines += [text for text in value["facts"] if "registered on" not in text and "own address" not in text]
    lines += [text for text in value["notes"] if not value.get("gone")]
    if not value.get("owner") and not value.get("gone"):
        lines.append(("That is what its front page says; registries keep owners' names hidden, so I can't confirm it." if says.get("name") else
                      "Registries keep owners' names hidden, so I can't say who is behind it.") + (f" Its registrar takes complaints at {record['abuse']}." if record.get("abuse") else ""))
    warnings = [sign["text"] for sign in value["signs"] if sign["weight"]]
    return lines + (["Worth knowing: " + " ".join(warnings[:3])] if warnings else [])


def report(history: list[dict[str, Any]]) -> str | None:
    """The reply for every link that was checked, the most worrying first."""
    found = []
    for event in history or []:
        result = event.get("result") or {}
        if event.get("tool") == TOOL_NAME and result.get("success") and isinstance(result.get("output"), dict):
            found.append(result["output"])
    found.sort(key=lambda value: -value.get("score", 0))
    if len(found) < 2:
        return "\n".join(report_lines(found[0])) if found else None
    return "\n\n".join(f"### {value.get('host') or value['link']}\n" + "\n".join(report_lines(value)) for value in found)


def register(registry: Any, fetcher: Any) -> LinkCheck:
    """The ``link_check`` tool on HAYAT's public reader (so it goes through Tor when the owner's route does)."""
    checker = LinkCheck(fetcher)

    def link_check(link: str, open_page: bool = False, question: str = "safe") -> dict[str, Any]:
        return checker.check(link, open_page, question)

    registry.register(TOOL_NAME, "Whether a web link can be trusted, and whose it is: the real owner of the address, look-alike names and letters, hidden forwarding, risky downloads, when the name was "
                      "registered, and whether three protective name services (Cloudflare, CleanBrowsing, Control D) block it. Only the site's name is sent to them. The page is not opened unless "
                      "open_page is true; then its text and forms are read without scripts. question 'owner' answers whose site it says it is (its front page is read) and when it was registered.",
                      {"type": "object", "properties": {"link": {"type": "string", "minLength": 3, "maxLength": 2000}, "open_page": {"type": "boolean"},
                                                        "question": {"type": "string", "enum": ["safe", "owner"]}},
                       "required": ["link"], "additionalProperties": False}, "low", "public_api_get", link_check)
    return checker
