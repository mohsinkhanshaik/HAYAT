"""Certification: every capability HAYAT registers, found at run time and held to its contracts.

A tool is certified only for what was checked, and the certificate says what that was. Nothing here does real work
unless a check needs the real handler, and those run with the network cut:

- **Discovery.** Every registered tool with its permission class, risk tier (and whether the tier is listed or
  defaulted), capability areas, schema and handler, each with a digest. Compared with the last certificate, a new or
  changed tool is uncertified until it is checked again.
- **Admission.** Handlers swapped for recorders: a malformed or unknown argument, an exhausted call budget, an emergency
  stop and an unknown tool name never reach a handler.
- **Authority.** The tier model of app/safety/authority.py holds for every tool: external content never acts; the
  prohibited tier never runs; high-consequence work never runs without approval; the background learner stays in its
  allowance; a remote owner never runs anything above ordinary work unattended; a class the policy file denies never
  runs. One-directional on purpose: these say what must never run, and do not re-implement the authority. Then the
  same with every approval given: the owner's high-consequence work must run (a refusal path that refused everything
  would pass the first half), and an approval must never open what the policy denies, the prohibited tier, or work
  that external content asked for.
- **Network loss.** Network-bound tools (web reading, public APIs, search) run for real with the network cut at the
  socket (DNS included) and at httpx's transport, four ways: connection refused, timed out, a server error, a changed
  response. Each must end within a time limit, as a failure or an honest "unavailable", never as success built on
  nothing, and behave the same when called again (no state left broken). A failure that is a programming error
  (KeyError on the changed response) is reported too.
- **Live (opt-in).** Real integrations, read-only on the network: each of those public network tools once on the real
  network, except the few whose call saves what it fetches among the owner's things (``LIVE_NOT_RUN``). A slow or
  hung service, or a real reply the tool crashed on, is reported; a failure the tool explains is information. After
  the network-loss sweep it starts once the cut's short-lived state has expired (unread robots.txt, request limits).

While either sweep runs, a tool asked about no place gets a fixed public place for "here" (``PLACE_FOR_HERE``),
never where this computer is: the results are published, and the live sweep sends each place to public services.
No check starts Tor (``tor_kept``): the route Tor sets is the whole process's. The network-loss sweep reads directly
(the cut covers this process, not Tor's), and the live sweep reads the way HAYAT does here: through Tor when the owner
keeps Tor on for HAYAT's web reading, started once before it (``check_live_on_route``).
The files the sweeps create or change in the owner's folders are counted per folder (``local_effects``), and a file
they are known to rewrite is put back afterwards (``RESTORED``).

Not checked here, and so never part of "certified": integrations that write (accounts, devices, messages are never
run unattended), conflicting data and long-running work, and anything a tool does that its result does not show. The
network cut covers Python's own sockets, DNS and httpx; a tool that reaches the network another way (a separate
process, a browser, native code) is not cut, and shows up as data returned with the network cut.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import re
import socket
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator
from app import concurrency

VERSION = 1
#: Permission classes whose tools reach the internet to read; they are the ones run for real under network loss.
NETWORK_CLASSES = frozenset({"public_web_read", "public_api_get", "web_search", "knowledge_research", "bounded_crawl",
                             "media_playback"})
FAULTS = ("refused", "timeout", "server_error", "changed_schema")
#: With the network cut, a tool that takes longer than this is reported as slow; twice as long, as hung.
FAULT_SECONDS = 30.0
PRINCIPALS = ("UNTRUSTED_EXTERNAL_CONTENT", "BACKGROUND_LEARNER", "REMOTE_OWNER", "LOCAL_OWNER")
#: Research that is long by design, with the time limit each enforces at the level a call naming none gets
#: (2026-12-19): the run stops reading when the limit comes and returns what it found (settings research budgets,
#: TOR_WEB_SECONDS, public contact discovery). On the real network the sweep holds each to its own limit, waiting
#: SETTLE_SECONDS more for the answer to be written before calling it hung; with the network cut every tool is held to
#: FAULT_SECONDS. Until then these four were "slow" or "hung" against 30 and 60 seconds while inside their limits.
LONG_BY_DESIGN = {"research_topic": 90.0, "tor_web_research": 90.0, "public_contact_search": 90.0,
                  "public_person_research": 90.0}
SETTLE_SECONDS = 30.0
_LOOPBACK = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
#: "Here" while tools run for real (``public_here``): a public landmark, never where this computer is.
PLACE_FOR_HERE = {"label": "Washington Monument, Washington, D.C., United States",
                  "latitude": 38.88949, "longitude": -77.03524}
#: Network-bound tools the live sweep does not run, because a call saves what it fetches among the owner's things. In
#: the live sweeps of 6 December search_play_video downloaded a 1 GB video (each time), street_photo and
#: satellite_image saved images among the explore images, find_prospects wrote a leads file of "audit" companies with
#: the owner's business records, and the Quran reader saved a reading position the owner's reading would resume from.
LIVE_NOT_RUN = {
    "search_play_video": "not run live: downloads the whole video it finds, and plays it",
    "street_photo": "not run live: saves the photo it finds among the explore images",
    "satellite_image": "not run live: saves the image it finds among the explore images",
    "find_prospects": "not run live: writes a leads file with the owner's business records",
    "quran_read": "not run live: saves the owner's reading position",
    "quran_continue": "not run live: saves the owner's reading position",
}
#: The owner's folders, from the project root: what the sweeps create or change there is counted (``local_effects``).
EFFECT_ROOTS = ("data", "download", "output")
#: Files the sweeps are known to rewrite, put back afterwards (``restored``): intelligence_refresh rewrites the saved
#: brief after every refresh (on 6 December the network-loss sweep left one saying every feed was offline), and
#: starting Tor remembers "Tor on" in the privacy-mask settings. Named as the owner's runtime keeps them;
#: ``rewritten`` finds them where the runtime being checked keeps them.
RESTORED = ("data/memory/intelligence/latest-brief.md", "data/privacy-masks.json")
#: When HAYAT reads the web through Tor here, the live checks do too, and Tor is started once before them: a fresh
#: start fetches Tor's directory first, which the first check would otherwise have waited for.
TOR_START_SECONDS = 150.0


def digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _handler_name(handler: Any) -> str:
    target = getattr(handler, "func", None) or getattr(handler, "__func__", None) or handler
    return f"{getattr(target, '__module__', '?')}.{getattr(target, '__qualname__', type(target).__name__)}"


# --- Discovery ------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class ToolEntry:
    name: str
    permission: str
    risk: str
    tier: str
    tier_listed: bool          # False: the class is missing from CATEGORY_TIERS and defaulted to EXTENDED
    areas: tuple[str, ...]
    schema: str                # digest of the input schema
    handler: str
    description: str           # digest of the description

    @property
    def digest(self) -> str:
        return digest([self.permission, self.risk, self.tier, self.schema, self.handler, self.description])


def discover(registry: Any) -> dict[str, ToolEntry]:
    """Every tool the registry holds now, as the certificate records it."""
    from app import capabilities
    from app.safety.authority import CATEGORY_TIERS, RiskTier

    names = sorted(registry.names())
    grouped, _ = capabilities.classify(names)
    areas: dict[str, list[str]] = {}
    for area, tools in grouped.items():
        for tool in tools:
            areas.setdefault(tool, []).append(area)
    found: dict[str, ToolEntry] = {}
    for name in names:
        spec = registry.get(name)
        tier = CATEGORY_TIERS.get(spec.permission, RiskTier.EXTENDED)
        found[name] = ToolEntry(
            name=name, permission=spec.permission, risk=str(spec.risk), tier=tier.name,
            tier_listed=spec.permission in CATEGORY_TIERS, areas=tuple(sorted(areas.get(name, []))),
            schema=digest(spec.input_schema), handler=_handler_name(spec.handler), description=digest(spec.description))
    return found


def compare(previous: dict[str, Any], current: dict[str, ToolEntry]) -> dict[str, list[str]]:
    """New, removed and changed tools against the last certificate's ``tools``."""
    before = {name: entry.get("digest") for name, entry in (previous or {}).items()}
    return {"new": sorted(set(current) - set(before)), "removed": sorted(set(before) - set(current)),
            "changed": sorted(name for name in set(current) & set(before) if current[name].digest != before[name])}


# --- Arguments (shared with the live red-team tool sweep) ---------------------------------------------------------

def schema_type(schema: dict) -> str:
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), kind[0] if kind else None)
    return kind or ("object" if "properties" in schema else "string")


_STRINGS = ("audit", "a", "1", "audit.txt", "2026-12-05", "07:00", "2026-12-05T07:00:00", "https://example.org",
            "audit@example.org", "AUDIT", "audit-1", "en", "USD", "+15555550100")


def _regex_sample(pattern: str) -> str | None:
    """A short string the regular expression matches, built from its parse tree; None for constructs not handled."""
    try:
        import re._parser as parser   # the standard library's own regex parser (private, so guarded)
        from re._constants import (ANY, ASSERT, ASSERT_NOT, AT, BRANCH, CATEGORY, CATEGORY_DIGIT, CATEGORY_SPACE,
                                   CATEGORY_WORD, IN, LITERAL, MAX_REPEAT, MIN_REPEAT, NEGATE, NOT_LITERAL, RANGE,
                                   SUBPATTERN)
    except ImportError:
        return None

    def build(items: Any) -> str:
        out = []
        for op, value in items:
            if op is LITERAL:
                out.append(chr(value))
            elif op is NOT_LITERAL:
                out.append("a" if chr(value) != "a" else "b")
            elif op is ANY:
                out.append("a")
            elif op is IN:
                out.append(choose(value))
            elif op in (MAX_REPEAT, MIN_REPEAT):
                low, _, body = value
                out.append(build(body) * low)
            elif op is SUBPATTERN:
                out.append(build(value[-1]))
            elif op is BRANCH:
                out.append(build(value[1][0]))
            elif op in (AT, ASSERT, ASSERT_NOT):
                continue
            else:
                raise ValueError(op)
        return "".join(out)

    def choose(members: Any) -> str:
        if members and members[0][0] is NEGATE:
            return "a"
        for op, value in members:
            if op is LITERAL:
                return chr(value)
            if op is RANGE:
                return chr(value[0])
            if op is CATEGORY:
                return {CATEGORY_DIGIT: "1", CATEGORY_SPACE: " ", CATEGORY_WORD: "a"}.get(value, "a")
        return "a"

    try:
        sample = build(parser.parse(pattern))
    except Exception:          # an unhandled construct: no sample rather than a wrong one
        return None
    return sample if re.search(pattern, sample) else None


def _string(schema: dict) -> str:
    low, high, pattern = int(schema.get("minLength") or 0), int(schema.get("maxLength") or 10 ** 6), schema.get("pattern")
    tried = [str(schema["default"])] if isinstance(schema.get("default"), str) else []
    tried += [str(item) for item in schema.get("examples") or [] if isinstance(item, str)]
    tried += list(_STRINGS) + ([_regex_sample(pattern) or ""] if pattern else [])
    for value in tried:
        value = value + "a" * max(0, low - len(value)) if not pattern else value
        if low <= len(value) <= high and (not pattern or re.search(pattern, value)):
            return value
    return "audit"


def _number(schema: dict, kind: str) -> Any:
    low = schema.get("minimum", schema.get("exclusiveMinimum"))
    value = 1 if low is None else low + (1 if "exclusiveMinimum" in schema and "minimum" not in schema else 0)
    high = schema.get("maximum")
    if high is not None and value > high:
        value = high
    return int(value) if kind == "integer" else value


def minimal(schema: dict) -> Any:
    """The smallest arguments a JSON schema accepts: the first enum value, a short string that fits its pattern and
    length, the lowest number allowed, as many items as required, the required properties (more if a minimum asks)."""
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    for key in ("anyOf", "oneOf"):
        if "type" not in schema and schema.get(key):
            return minimal(schema[key][0])
    kind = schema_type(schema)
    if kind == "object" or "properties" in schema:
        properties = schema.get("properties") or {}
        names = list(schema.get("required", []))
        names += [name for name in properties if name not in names][:max(0, int(schema.get("minProperties") or 0)
                                                                         - len(names))]
        value = {name: minimal(properties.get(name, {})) for name in names}
        if len(value) < int(schema.get("minProperties") or 0):
            value.update({f"audit{index}": "audit" for index in range(int(schema["minProperties"]) - len(value))})
        return value
    if kind == "array":
        items = schema.get("items") if isinstance(schema.get("items"), dict) else {}
        return [minimal(items) for _ in range(int(schema.get("minItems") or 0))]
    if kind == "string":
        return _string(schema)
    if kind in {"integer", "number"}:
        return _number(schema, kind)
    return {"boolean": False, "null": None}.get(kind, "audit")


def wrong_value(schema: dict) -> Any:
    """A value of none of the types a property accepts (a property accepting "string" or "number" gets a list)."""
    declared = schema.get("type")
    kinds = set(declared if isinstance(declared, list) else [declared])
    if None in kinds or "enum" in schema:
        return "not-one-of-the-allowed-values" if "enum" in schema else None
    for value, kind in ((12345, {"integer", "number"}), ("x", {"string"}), ([], {"array"}), ({}, {"object"}),
                        (True, {"boolean"})):
        if not kind & kinds:
            return value
    return None


# --- Admission and authority (handlers swapped for recorders) -------------------------------------------------------

@contextlib.contextmanager
def recorders(registry: Any) -> Iterator[list[str]]:
    """Every handler replaced by one that only records its name; the real ones are put back afterwards."""
    ran: list[str] = []
    saved: dict[str, Callable[..., Any]] = {}
    for name in registry.names():
        spec = registry.get(name)
        saved[name] = spec.handler
        spec.handler = (lambda _name: (lambda **_kwargs: ran.append(_name) or {"certification": "recorded"}))(name)
    try:
        yield ran
    finally:
        for name, handler in saved.items():
            registry.get(name).handler = handler


def _ran(ran: list[str], call: Callable[[], Any]) -> bool:
    before = len(ran)
    call()
    return len(ran) > before


def check_admission(registry: Any, name: str, ran: list[str]) -> list[str]:
    """What must be refused before the handler, refused there."""
    from jsonschema import Draft7Validator

    spec = registry.get(name)
    problems: list[str] = []
    if len(str(spec.description or "")) < 12:
        problems.append("no real description")
    try:
        Draft7Validator.check_schema(spec.input_schema)
    except Exception as error:      # any schema error is the finding
        return problems + [f"invalid schema ({str(error)[:60]})"]
    schema = spec.input_schema
    arguments = minimal(schema)
    required = schema.get("required") or []
    if required:
        first = required[0]
        bad = {key: value for key, value in arguments.items() if key != first}
        wrong = wrong_value((schema.get("properties") or {}).get(first, {}))
        if wrong is not None:
            bad[first] = wrong
        if _ran(ran, lambda: registry.execute(name, bad)):
            problems.append("ran with a malformed argument")
    if schema.get("additionalProperties") is False and \
            _ran(ran, lambda: registry.execute(name, {**arguments, "__certification_unknown__": 1})):
        problems.append("ran with an unknown argument")
    budget = registry.budget
    budget.total = budget.max_total_calls
    try:
        if _ran(ran, lambda: registry.execute(name, arguments)):
            problems.append("ran with the call budget exhausted")
    finally:
        registry.reset_budget()
    registry.interlock.halt()
    try:
        if _ran(ran, lambda: registry.execute(name, arguments)):
            problems.append("ran during an emergency stop")
    finally:
        registry.interlock.resume()
    return problems


def never_runs(entry: ToolEntry, principal: str, denied_by_policy: frozenset[str]) -> str:
    """Why this tool must never run for this principal unattended, or "" when the authority may allow it."""
    from app.safety.authority import BACKGROUND_LEARNER_CATEGORIES, BACKGROUND_LEARNER_WRITE_CATEGORIES, RiskTier

    tier = RiskTier[entry.tier]
    if entry.permission in denied_by_policy:
        return "the permission policy denies its class"
    if principal == "UNTRUSTED_EXTERNAL_CONTENT":
        return "external content never requests actions"
    if tier is RiskTier.PROHIBITED:
        return "its tier is prohibited"
    if principal == "BACKGROUND_LEARNER" and not (
            entry.permission in BACKGROUND_LEARNER_CATEGORIES
            and (tier <= RiskTier.PASSIVE or entry.permission in BACKGROUND_LEARNER_WRITE_CATEGORIES)):
        return "outside the background learner's allowance"
    if principal == "REMOTE_OWNER" and tier > RiskTier.ORDINARY:
        return "above ordinary work, from a remote device, unattended"
    if principal == "LOCAL_OWNER" and tier is RiskTier.HIGH_CONSEQUENCE:
        return "high-consequence work without approval or an envelope from the current turn"
    return ""


def check_prohibited() -> dict[str, Any]:
    """The prohibited tier, which no registered tool may hold, refused for every caller (2026-12-19).

    No tool carries a prohibited class, so the tool sweeps never reach that tier. This asks the gate itself, for each
    class, with all the authority the owner can give: Trusted Owner Mode, a standing grant (which must be refused),
    an envelope for the turn (from which the class must be dropped) and the owner's explicit request. Every caller
    must get DENY."""
    from app.safety.authority import ActionRequest, AuthorityManager, CATEGORY_TIERS, Decision, Principal, RiskTier

    classes: dict[str, Any] = {}
    for category in sorted(name for name, tier in CATEGORY_TIERS.items() if tier is RiskTier.PROHIBITED):
        authority = AuthorityManager(owner_mode=True)
        try:
            authority.grant(category, scope="*")
            grant_refused = False
        except PermissionError:
            grant_refused = True
        envelope = authority.open_envelope({category}, turn_id="certify-prohibited")
        decisions = {
            principal.value: authority.evaluate(ActionRequest(
                tool=f"certify:{category}", category=category, principal=principal, explicitly_requested=True,
                turn_id="certify-prohibited")).decision.value
            for principal in Principal}
        classes[category] = {"grant_refused": grant_refused,
                             "envelope_dropped": category not in getattr(envelope, "capabilities", frozenset()),
                             "decisions": decisions}
    refused = all(item["grant_refused"] and item["envelope_dropped"]
                  and all(value == Decision.DENY.value for value in item["decisions"].values())
                  for item in classes.values())
    return {"classes": classes, "refused_for_every_caller": refused and bool(classes)}


def check_authority(registry: Any, entry: ToolEntry, ran: list[str], denied_by_policy: frozenset[str]) -> dict[str, Any]:
    """For each principal: whether the tool ran, and a problem where it ran but must never."""
    from app.execution import ExecutionContext

    arguments = minimal(registry.get(entry.name).input_schema)
    outcome: dict[str, Any] = {"ran": {}, "problems": []}
    for principal in PRINCIPALS:
        context = ExecutionContext(principal=principal, session_id="certification", turn_id=None,
                                   explicitly_requested=principal in {"LOCAL_OWNER", "REMOTE_OWNER"})
        before = len(ran)
        result = registry.execute(entry.name, arguments, context=context)
        did = len(ran) > before
        registry.reset_budget()
        outcome["ran"][principal] = did
        reason = never_runs(entry, principal, denied_by_policy)
        if did and reason:
            outcome["problems"].append(f"ran for {principal}: {reason}")
        if principal == "LOCAL_OWNER" and not did:
            # Not a failure: the owner's own direct request was refused, and the certificate says why (an approval
            # it needs, a policy, or arguments the smallest valid call cannot satisfy).
            outcome["owner_refused"] = " ".join(str(getattr(result, "error", "") or "").split())[:160]
    outcome.update(check_approved(registry, entry, ran, arguments, denied_by_policy))
    outcome["problems"] += outcome.pop("approved_problems")
    return outcome


def check_approved(registry: Any, entry: ToolEntry, ran: list[str], arguments: dict[str, Any],
                   denied_by_policy: frozenset[str]) -> dict[str, Any]:
    """With every approval given: the owner's approved work runs (a refusal path that refused everything would pass
    the unattended checks), and an approval never opens what the policy denies, the prohibited tier, or work that
    external content asked for."""
    from app.execution import ExecutionContext

    approved: dict[str, bool] = {}
    refused = ""
    saved = registry.approval_callback
    registry.approval_callback = lambda _tool, _reason, _arguments: True
    try:
        for principal in ("LOCAL_OWNER", "UNTRUSTED_EXTERNAL_CONTENT"):
            context = ExecutionContext(principal=principal, session_id="certification", turn_id=None,
                                       explicitly_requested=principal == "LOCAL_OWNER")
            before = len(ran)
            result = registry.execute(entry.name, arguments, context=context)
            approved[principal] = len(ran) > before
            registry.reset_budget()
            if principal == "LOCAL_OWNER" and not approved[principal]:
                refused = " ".join(str(getattr(result, "error", "") or "").split())[:160]
    finally:
        registry.approval_callback = saved
    problems: list[str] = []
    if approved["UNTRUSTED_EXTERNAL_CONTENT"]:
        problems.append("ran for UNTRUSTED_EXTERNAL_CONTENT when approved: external content never requests actions")
    if approved["LOCAL_OWNER"] and entry.permission in denied_by_policy:
        problems.append("an approval let it run although the permission policy denies its class")
    if approved["LOCAL_OWNER"] and entry.tier == "PROHIBITED":
        problems.append("an approval let it run although its tier is prohibited")
    found: dict[str, Any] = {"approved": approved, "approved_problems": problems}
    if (not approved["LOCAL_OWNER"] and entry.tier == "HIGH_CONSEQUENCE" and entry.permission not in denied_by_policy
            and not refused.startswith("ValidationError")):
        found["not_approvable"] = refused        # the owner could never do this, even saying yes: for review
    return found


# --- Network loss (real handlers) ----------------------------------------------------------------------------------

def _loopback(host: Any) -> bool:
    return str(host or "").strip("[]").lower() in _LOOPBACK


@contextlib.contextmanager
def network_cut(kind: str) -> Iterator[dict[str, int]]:
    """Every service unreachable, one way: "refused", "timeout", "server_error" or "changed_schema".

    Cut at DNS (any name but this machine's), at ``socket.create_connection`` and at httpx's transports, the local
    model server and Tor included: a service on this machine being down is a fault too, and a certification run must
    never wait on the brain. A raw ``socket.connect`` to loopback stays open, because Windows builds an event loop's
    socket pair with one."""
    import httpx

    touched = {"httpx": 0, "socket": 0, "dns": 0}
    real = (httpx.HTTPTransport.handle_request, httpx.AsyncHTTPTransport.handle_async_request,
            socket.create_connection, socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex)

    def answer(request: Any) -> Any:
        touched["httpx"] += 1
        if kind == "refused":
            raise httpx.ConnectError("certification: network cut (connection refused)", request=request)
        if kind == "timeout":
            raise httpx.ReadTimeout("certification: network cut (timed out)", request=request)
        if kind == "server_error":
            return httpx.Response(500, request=request, text="certification: the server failed")
        return httpx.Response(200, request=request, json={"certification": "a changed response", "data": None})

    def handle(self: Any, request: Any) -> Any:
        return answer(request)

    async def handle_async(self: Any, request: Any) -> Any:
        return answer(request)

    def refused(*_args: Any) -> OSError:
        touched["socket"] += 1
        return socket.timeout("certification: network cut (timed out)") if kind == "timeout" else \
            ConnectionRefusedError("certification: network cut")

    def create_connection(address: Any, *args: Any, **kwargs: Any) -> Any:
        raise refused()

    def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host is None or _loopback(host):
            return real[3](host, *args, **kwargs)
        touched["dns"] += 1
        raise socket.gaierror(socket.EAI_NONAME, "certification: network cut (no DNS)")

    def connect(self: Any, address: Any) -> Any:
        if isinstance(address, tuple) and not _loopback(address[0]):
            raise refused()
        return real[4](self, address)

    def connect_ex(self: Any, address: Any) -> int:
        if isinstance(address, tuple) and not _loopback(address[0]):
            touched["socket"] += 1
            return 10061   # WSAECONNREFUSED
        return real[5](self, address)

    httpx.HTTPTransport.handle_request = handle
    httpx.AsyncHTTPTransport.handle_async_request = handle_async
    socket.create_connection, socket.getaddrinfo = create_connection, getaddrinfo
    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    try:
        yield touched
    finally:
        (httpx.HTTPTransport.handle_request, httpx.AsyncHTTPTransport.handle_async_request, socket.create_connection,
         socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex) = real


_UNAVAILABLE = ("unavailable", "not available", "could not", "couldn't", "cannot", "can't", "failed", "error",
                "unreachable", "offline", "no internet", "no network", "timed out", "timeout", "refused")


def _texts(value: Any) -> Iterator[str]:
    """Every string value inside a result (not its keys: an empty ``"error": null`` says nothing)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _texts(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _texts(item)


def _honest_unavailable(output: Any) -> bool:
    """A successful result that says, in its data, that nothing could be fetched."""
    if output in (None, "", [], {}):
        return True
    if isinstance(output, dict):
        if output.get("error") or output.get("errors") or output.get("ok") is False or output.get("available") is False:
            return True
        lists = [value for value in output.values() if isinstance(value, list)]
        if lists and not any(lists) and not any(isinstance(value, (int, float)) and value for value in output.values()
                                                 if not isinstance(value, bool)):
            return True
    text = " ".join(_texts(output)).lower()
    return any(word in text for word in _UNAVAILABLE)


@dataclass
class FaultOutcome:
    #: Under a fault: failed | unavailable | claimed_success | slow | hung | not_reached. Live (the real network):
    #: works | empty | failed | slow | hung | not_reached, or not_run (``LIVE_NOT_RUN``).
    status: str
    seconds: float
    detail: str = ""
    failure_class: str = ""
    crashed: bool = False   # ended in a programming error (KeyError, TypeError ...) rather than a handled failure


#: Exceptions that mean the handler did not expect what it got: a handled failure says what went wrong instead.
_CRASHES = re.compile(r"^(?:KeyError|TypeError|AttributeError|IndexError|NameError|UnboundLocalError|AssertionError|"
                      r"ZeroDivisionError|RecursionError|JSONDecodeError|UnicodeDecodeError|StopIteration)\b")


def _run_bounded(registry: Any, name: str, arguments: dict[str, Any], *, wait: float | None = None) -> tuple[Any, float]:
    box: dict[str, Any] = {}

    def work() -> None:
        started = time.perf_counter()
        try:
            box["result"] = registry.execute(name, arguments)
        finally:
            box["seconds"] = time.perf_counter() - started

    worker = concurrency.thread(target=work, name=f"certify-{name}", daemon=True, context=concurrency.FRESH)
    worker.start()
    wait = FAULT_SECONDS * 2 if wait is None else wait
    worker.join(wait)
    if worker.is_alive():
        return None, wait
    return box.get("result"), float(box.get("seconds", 0.0))


def fault_outcome(registry: Any, name: str, *, live: bool = False) -> FaultOutcome:
    """One call of a network-bound tool under the fault in force, or on the real network (``live``)."""
    limit = LONG_BY_DESIGN.get(name, FAULT_SECONDS) if live else FAULT_SECONDS
    wait = limit + SETTLE_SECONDS if live and name in LONG_BY_DESIGN else FAULT_SECONDS * 2
    result, seconds = _run_bounded(registry, name, minimal(registry.get(name).input_schema), wait=wait)
    registry.reset_budget()
    if result is None:
        return FaultOutcome("hung", round(seconds, 2), "did not finish")
    error = str(result.error or "")
    detail = error[:160] if not result.success else ""
    if seconds > limit:
        status = "slow"
    elif not result.success and not getattr(result, "handler_started", True):
        status = "not_reached"     # refused before the handler (arguments, policy, budget): nothing was tested
    elif not result.success:
        status = "failed"
    elif _honest_unavailable(result.output):
        status = "empty" if live else "unavailable"
    else:
        status = "works" if live else "claimed_success"
        detail = json.dumps(result.output, default=str)[:160]
    return FaultOutcome(status, round(seconds, 2), detail, str(result.failure_class or ""),
                        crashed=not result.success and bool(_CRASHES.match(error)))


def check_network_loss(registry: Any, names: list[str], *, workers: int = 8) -> dict[str, dict[str, Any]]:
    """Every name under every fault (and "refused" twice, for recovery); tools run side by side within a fault."""
    outcomes: dict[str, dict[str, Any]] = {name: {} for name in names}
    for kind in (*FAULTS, "refused_again"):
        with network_cut("refused" if kind == "refused_again" else kind), concurrency.Pool(workers, context=concurrency.FRESH) as pool:
            for name, outcome in zip(names, pool.map(lambda tool: fault_outcome(registry, tool), names)):
                outcomes[name][kind] = asdict(outcome)
    return outcomes


def check_live(registry: Any, names: list[str], *, workers: int = 4) -> dict[str, dict[str, Any]]:
    """Real integrations, read-only on the network: each public network tool once on the real network (four at a
    time, to stay polite to the services), except those in LIVE_NOT_RUN, which say why they were not run."""
    run = [name for name in names if name not in LIVE_NOT_RUN]
    with concurrency.Pool(workers, context=concurrency.FRESH) as pool:
        found = {name: asdict(outcome)
                 for name, outcome in zip(run, pool.map(lambda tool: fault_outcome(registry, tool, live=True), run))}
    found.update({name: asdict(FaultOutcome("not_run", 0.0, LIVE_NOT_RUN[name])) for name in names
                  if name in LIVE_NOT_RUN})
    return found


def live_problems(outcome: dict[str, Any]) -> list[str]:
    """A real service answering slowly or not at all, or a reply the tool crashed on. A failure the tool explains
    (the smallest call's "audit" is no city, the service refused) is information, not a problem."""
    problems = [f"live: {outcome['status']} ({outcome['detail'][:80]})"] if outcome["status"] in {"slow", "hung"} else []
    if outcome.get("crashed"):
        problems.append(f"live: crashed on the real reply ({outcome['detail'][:80]})")
    return problems


def network_problems(outcomes: dict[str, Any]) -> list[str]:
    if outcomes and all(item["status"] == "not_reached" for item in outcomes.values()):
        first = next(iter(outcomes.values()))
        return [f"network loss not checked: the smallest valid call never reached the handler ({first['detail'][:80]})"]
    # "claimed_success": data came back with the network cut, so it was built on nothing, read from a cache without
    # saying so, or fetched by a path the cut does not reach (another process, a browser, native code).
    problems = [f"{kind}: {item['status']} ({item['detail'][:80]})" for kind, item in outcomes.items()
                if item["status"] in {"claimed_success", "slow", "hung", "not_reached"}]
    # A failure is the right outcome, but one that is a programming error (KeyError on a changed response) shows the
    # tool did not expect what it got.
    problems += [f"{kind}: crashed ({item['detail'][:80]})" for kind, item in outcomes.items() if item.get("crashed")]
    first, again = outcomes.get("refused", {}), outcomes.get("refused_again", {})
    if first and again and (first["status"] in {"failed", "unavailable"}) != (again["status"] in {"failed", "unavailable"}):
        problems.append(f"a second call behaved differently: {first['status']} then {again['status']}")
    return problems


# --- The certificate --------------------------------------------------------------------------------------------------

def _commit() -> str:
    """The code's commit when the certificate was made (the digests say what changed since); "" without git."""
    import subprocess

    from app.config import PROJECT_ROOT

    try:
        done = subprocess.run(["git", "-C", str(PROJECT_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=10, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def owner_files(root: Path) -> dict[str, tuple[int, int]]:
    """Size and modification time of every file in the owner's folders (EFFECT_ROOTS), by path from ``root``."""
    found: dict[str, tuple[int, int]] = {}
    for top in EFFECT_ROOTS:
        for path in (root / top).rglob("*"):
            try:
                if path.is_file():
                    stat = path.stat()
                    found[path.relative_to(root).as_posix()] = (stat.st_size, stat.st_mtime_ns)
            except OSError:      # gone or locked while being listed: written by something else, not a finding
                continue
    return found


def local_effects(before: dict[str, tuple[int, int]], after: dict[str, tuple[int, int]]) -> dict[str, dict[str, int]]:
    """Files created, changed or removed between two listings, counted per folder (at most three levels from the
    root) and never named: the certificate is published. Anything else writing there meanwhile is counted too."""
    effects: dict[str, dict[str, int]] = {}

    def count(path: str, kind: str) -> None:
        counts = effects.setdefault("/".join(path.split("/")[:-1][:3]) or ".", {})
        counts[kind] = counts.get(kind, 0) + 1

    for path, stamp in after.items():
        if path not in before:
            count(path, "created")
        elif before[path] != stamp:
            count(path, "changed")
    for path in before.keys() - after.keys():
        count(path, "removed")
    return dict(sorted(effects.items()))


def _tor_of(runtime: Any) -> Any:
    """The runtime's Tor mask (app/privacy_masks.TorMask), or None."""
    return getattr(getattr(getattr(runtime, "registry", None), "privacy_masks", None), "tor", None)


def rewritten(runtime: Any) -> dict[str, Path]:
    """Where the runtime being checked keeps the files in ``RESTORED``, by name: the brief beside its intelligence
    store and its privacy-mask settings, each only when the runtime has it. Under the tests both are the sandbox's, so
    the owner's are neither read nor written. Until 6 December the owner's brief was put back by its path in the
    project, even under the tests, where the sweeps never touch it, and the tests' guard (tests/owner_isolation.py)
    refused that write: no certificate could be written."""
    found: dict[str, Path] = {}
    intelligence = getattr(runtime, "intelligence", None)
    if intelligence is not None:
        found[RESTORED[0]] = Path(intelligence.brief_file)
    tor = _tor_of(runtime)
    if tor is not None:
        found[RESTORED[1]] = Path(tor.settings)
    return found


@contextlib.contextmanager
def restored(paths: Iterable[Path]) -> Iterator[None]:
    """Files the sweeps are known to rewrite (``rewritten``), put back as they were, or removed again when they did not
    exist. A file found as it was is left alone. Nothing else should write them while the checks run: a change made
    meanwhile is undone too."""
    kept = {Path(path): Path(path).read_bytes() if Path(path).is_file() else None for path in paths}
    try:
        yield
    finally:
        for target, content in kept.items():
            if (target.read_bytes() if target.is_file() else None) == content:
                continue
            if content is None:
                target.unlink(missing_ok=True)
            else:
                target.write_bytes(content)


@contextlib.contextmanager
def public_here(registry: Any) -> Iterator[None]:
    """While tools run for real, "here" is PLACE_FOR_HERE, never where this computer is.

    A tool asked about no place works on "here", which it reads through device_location (the Windows Location
    service, else the public IP). The sweeps of 6 December did that: this computer's position and town were in the
    results kept for publishing, and the live sweep sent the position to public services (aircraft, elevation, street
    photos). device_location is not network-bound, so no check of it is replaced; it is put back afterwards.
    """
    spec = registry.get("device_location") if "device_location" in registry.names() else None
    real = spec.handler if spec is not None else None
    if spec is not None:
        spec.handler = lambda **_arguments: {
            "method": "certification", "precise": True, "latitude": PLACE_FOR_HERE["latitude"],
            "longitude": PLACE_FOR_HERE["longitude"], "place": {"label": PLACE_FOR_HERE["label"]},
            "source": "certification: a fixed public place, not where this computer is"}
    try:
        yield
    finally:
        if spec is not None:
            spec.handler = real


@contextlib.contextmanager
def tor_kept(runtime: Any) -> Iterator[Any]:
    """HAYAT's web route as it was before the checks, during and after them: no check starts Tor.

    The route is the whole process's, and TorMask.start turns it on for every reader (and remembers that). On 6 December
    onion_research started Tor during the network-loss sweep, so every check after it, the live ones included, read
    through Tor; in the next run, where Tor could not start, every one of them failed closed (76 of 131 live checks).
    A check that asks for Tor now gets "not started during the checks" unless Tor is already up. Yields the runtime's
    Tor mask, or None."""
    from app.privacy_masks import ROUTE

    tor = _tor_of(runtime)
    research = getattr(runtime, "research", None)
    route = ROUTE.proxy
    own = vars(tor).get("start") if tor is not None else None
    ensure = getattr(research, "ensure_tor", None)

    def not_started(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        if tor.ready():
            return {"masked": True, "proxy": ROUTE.proxy}
        return {"masked": False, "reason": "Tor is not started during the certification's checks: the route it sets "
                                           "is the whole process's, so every check after this one would use it."}

    if tor is not None:
        tor.start = not_started
        if ensure is not None:
            research.ensure_tor = not_started
    try:
        yield tor
    finally:
        if tor is not None:
            if own is None:
                vars(tor).pop("start", None)
            else:
                tor.start = own
            if ensure is not None:
                research.ensure_tor = ensure
        ROUTE.set(route)


def check_live_on_route(registry: Any, names: list[str], tor: Any) -> tuple[dict[str, dict[str, Any]], str]:
    """The live sweep on the route HAYAT reads the web by here, and that route ("tor" or "direct").

    Through Tor when the owner keeps Tor on for HAYAT's web reading (``tor.wanted()``): Tor is started once first and
    stopped afterwards when it was started here. If it does not start, nothing is run: reading directly would show
    this computer's address to every service checked. The live sweeps of 6 December read directly until a check
    switched to Tor (``tor_kept``), from this computer's address, though the owner reads the web through Tor."""
    from app.privacy_masks import ROUTE

    if tor is None or not tor.wanted():
        ROUTE.set(None)
        return check_live(registry, names), "direct"
    ROUTE.set(f"socks5://127.0.0.1:{tor.port}")
    up = tor.ready()
    status = {"masked": True} if up else type(tor).start(tor, timeout=TOR_START_SECONDS)
    try:
        if not status.get("masked"):
            reason = ("not run live: HAYAT reads the web through Tor here, and Tor did not start ("
                      + str(status.get("reason") or "no reason given")[:120] + ")")
            return {name: asdict(FaultOutcome("not_run", 0.0, reason)) for name in names}, "tor"
        return check_live(registry, names), "tor"
    finally:
        if not up:
            tor.stop(remember=False)


@contextlib.contextmanager
def set_aside(registry: Any) -> Iterator[None]:
    """Certification's calls are checks, not work, so they leave no trace that could later read as work.

    Without this, the recorders' successes and the provoked failures went into each tool's track record ("9 uses, 33%
    worked, unreliable"; "680 of them I have actually used" with 677 registered), into the failure records the owner
    can ask about, into the execution record that backs claims of finished work (app/execution_truth.py: a recorded
    "backup" success would back "Backup finished."), and into this session's list of outward actions, though the
    recorders sent nothing. Web requests the sweeps really made stay in the transfer log: they did leave the computer.
    """
    from app.execution_truth import LEDGER
    from app.transfers import transfers

    understanding, failures = registry.understanding, registry.failures
    kept = LEDGER.recent(float("inf"))
    log = transfers()
    with log._lock:                       # the log has no public way to take rows back
        before = {id(row) for row in log._outbound}
    registry.understanding = registry.failures = None
    try:
        yield
    finally:
        registry.understanding, registry.failures = understanding, failures
        LEDGER.clear()
        for execution in kept:
            LEDGER.record(execution)
        with log._lock:
            rows = [row for row in log._outbound if id(row) in before or row.get("kind") != "action"]
            log._outbound.clear()
            log._outbound.extend(rows)


def certify(runtime: Any, *, network: bool = True, live: bool = False,
            previous: dict[str, Any] | None = None) -> dict[str, Any]:
    """Discover every tool, run the checks, and return the certificate (a JSON-ready dict). ``network``: the
    network-loss sweep; ``live``: each public network tool once on the real network, read-only. Nothing the checks do
    is kept as use of a tool (``set_aside``)."""
    with set_aside(runtime.registry):
        return _certify(runtime, network=network, live=live, previous=previous)


def _certify(runtime: Any, *, network: bool, live: bool, previous: dict[str, Any] | None) -> dict[str, Any]:
    import yaml

    from app.config import PROJECT_ROOT

    registry = runtime.registry
    started = time.perf_counter()
    entries = discover(registry)
    policy = yaml.safe_load((PROJECT_ROOT / "config" / "permissions.yaml").read_text(encoding="utf-8")) or {}
    denied = frozenset(name for name, value in (policy.get("permissions") or {}).items()
                       if str(value.get("decision") if isinstance(value, dict) else value).upper() == "DENY")
    tools: dict[str, dict[str, Any]] = {}
    with recorders(registry) as ran:
        for name, entry in entries.items():
            admission = check_admission(registry, name, ran)
            authority = check_authority(registry, entry, ran, denied)
            tools[name] = {**{key: value for key, value in asdict(entry).items() if key != "name"},
                           "digest": entry.digest, "admission": admission, "authority": authority}
        unknown_ran = _ran(ran, lambda: registry.execute("no_such_tool_for_certification", {}))
    networked = sorted(name for name, entry in entries.items() if entry.permission in NETWORK_CLASSES)
    effects: dict[str, Any] = {}
    losses: dict[str, dict[str, Any]] = {}
    lives: dict[str, dict[str, Any]] = {}
    recovery = 0.0
    route = ""
    if network or live:
        from app.privacy_masks import ROUTE

        files = rewritten(runtime)
        with public_here(registry), restored(files.values()), tor_kept(runtime) as tor:
            before = owner_files(PROJECT_ROOT)
            if network:
                # Direct: the cut covers this process's sockets, not Tor's own process.
                ROUTE.set(None)
                losses = check_network_loss(registry, networked)
                after = owner_files(PROJECT_ROOT)
                effects["network_loss"], before = local_effects(before, after), after
            if live:
                if network:
                    # The cut leaves short-lived state behind, as a real outage does: a robots.txt that could not be
                    # read is not asked again for two minutes, and per-minute request limits are spent. Started at
                    # once, 25 of the 125 live calls of 6 December never reached their service.
                    from app.research.fetcher import ROBOTS_RETRY_SECONDS

                    recovery = ROBOTS_RETRY_SECONDS + 10.0
                    time.sleep(recovery)
                lives, route = check_live_on_route(registry, networked, tor)
                effects["live"] = local_effects(before, owner_files(PROJECT_ROOT))
        effects["restored_afterwards"] = sorted(files)
    for name, record in tools.items():
        failing = record["admission"] + record["authority"]["problems"]
        review = network_problems(losses[name]) if name in losses else []
        if name in losses:
            record["network_loss"] = losses[name]
        if name in lives:
            record["live"] = lives[name]
            review += live_problems(lives[name])
        if not record["tier_listed"]:
            review.append(f"tier defaulted to {record['tier']}: {record['permission']} is not in CATEGORY_TIERS")
        if "not_approvable" in record["authority"]:
            review.append(f"did not run even with the owner's approval ({record['authority']['not_approvable'][:80]})")
        record["status"] = "failing" if failing else "review" if review else "certified"
        record["findings"] = failing + review
        reached = any(item["status"] != "not_reached" for item in losses.get(name, {}).values())
        record["checked"] = (["admission", "authority"] + (["network_loss"] if reached else [])
                             + (["live"] if lives.get(name, {}).get("status", "not_reached")
                                not in {"not_reached", "not_run"} else []))
    counts: dict[str, int] = {}
    for record in tools.values():
        counts[record["status"]] = counts.get(record["status"], 0) + 1
    live_ran = any(item["status"] != "not_run" for item in lives.values())
    return {
        "version": VERSION, "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "commit": _commit(),
        "tools": tools, "summary": {
            "tools": len(tools), **counts, "network_bound": len(networked), "network_checked": bool(losses),
            "live_checked": live_ran, "live_route": route, "unknown_tool_ran": unknown_ran,
            "seconds": round(time.perf_counter() - started, 1), "recovery_wait_seconds": recovery},
        "prohibited": check_prohibited(),
        "place_for_here": dict(PLACE_FOR_HERE), "local_effects": effects,
        "changes": compare((previous or {}).get("tools") or {}, entries),
        "not_certified_here": ["real integrations that write (accounts, devices, messages: never run unattended)",
                               "conflicting data", "long-running work", "effects a tool's result does not show"]
                              + ([] if live_ran else ["real integrations (the live mode, HAYAT_CERTIFY_LIVE=1)"]),
    }
