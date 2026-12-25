"""What a tool returned, read out in plain words, when no text of its own exists for it (those are in app/observed_reply.py).

Dozens of tools ran, came back with real results and were reported with "it passed its check, but it returned nothing to show
you": the client list, the expenses, the knowledge search, a copied picture's description (found on 22 December 2026 by asking
for the reply to every tool the test suite runs). Now the result itself is read out: a ready sentence first, then each value under
its name, then its lists, at most a screenful.

Nothing is guessed, and nothing is dropped in silence: what does not fit is counted.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

#: A reply, not a data dump: values, rows in one list, lists, details in a row, characters of one value and of everything.
VALUES, ROWS, LISTS, DETAILS, VALUE_LENGTH, LENGTH = 14, 12, 5, 4, 320, 3200

#: Written for programs: fingerprints, pictures as text, internal references, notes on how the result may be used by code.
_INTERNAL = re.compile(r"(?i)^_|(?:^|_)(?:sha\d*|hash|digest|checksum|signature|nonce|etag|png|jpe?g|webp|base64|b64|embedding|vectors?|thumbnail|pixels|traceback|html)(?:_|$)|"
                       r"^(?:run|task|turn|session|request|event|trace|op|knowledge|lesson|provider|server|chunk|record|row|claim|memory|node|source)_?ids?$|^(?:claim_type|external_content_trust|content_persisted|memory_policy|"
                       r"schema(?:_version)?|contract|raw|ok|success|status_code|model_can_authorize|agreement_proves_truth|content_type|mime(?:_type)?|encoding|database|entities|arguments|metadata|debug|cached?|has_more|offset|limit)$")
#: A result that carries its own report says it itself; the shorter ones open the reply and the values follow.
_REPORT = ("text", "answer", "report", "reply", "interpretation", "markdown", "message", "summary", "explanation", "headline", "description", "note")
_TITLE = ("title", "name", "label", "display_name", "subject", "question", "claim", "summary", "text", "message", "description", "goal", "task", "query", "content", "url", "path", "key", "id", "kind", "type")
_WHEN = re.compile(r"(?i)(?:_at|_on|_time|timestamp|^at|^when|^date|^added|^created|^updated|^modified|^expires|^due|^time|_date|_since|^since|^last_(?:seen|used|run|check))$")
_AS_OF = ("measured_at", "generated_at", "observed_at", "fetched_at", "checked_at", "as_of")
_NOT_COUNTED = re.compile(r"(?i)(?:^|_)(?:id|year|port|pid|code|number|phone|version|rowid)$")
_SHARE = re.compile(r"(?i)(?:^|_)(?:confidence|accuracy|probability|share|ratio|rate|precision|recall|coverage|retention|progress)$")
_WORDS = {"id": "ID", "url": "address", "gb": "GB", "mb": "MB", "gpu": "GPU", "cpu": "CPU", "vram": "graphics memory", "ram": "memory", "api": "API", "apis": "APIs", "ocr": "text reading", "pct": "percent", "ip": "IP", "dns": "DNS",
          "usd": "USD", "eur": "EUR", "gbp": "GBP", "pdf": "PDF", "csv": "CSV", "json": "JSON", "tor": "Tor", "vpn": "VPN", "wifi": "Wi-Fi", "db": "database", "llm": "language model", "mcp": "MCP", "tts": "speech", "stt": "speech recognition", "ui": "screen"}


def label(key: str) -> str:
    """"interval_seconds" -> "Interval"; "publishing_ready" -> "Publishing ready"."""
    if str(key).lower() in {"bytes", "at"}:
        return {"bytes": "Size", "at": "When"}[str(key).lower()]
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(key)).replace("_", " ").replace("-", " ").split()
    if len(words) > 1 and words[-1].lower() in {"seconds", "bytes", "ms", "pct", "percent", "gb", "mb", "s", "at"}:
        words = words[:-1]
    text = " ".join(_WORDS.get(word.lower(), word.lower() if not word.isupper() or len(word) > 5 else word) for word in words)
    return text[:1].upper() + text[1:]


def _duration(seconds: float) -> str:
    if abs(seconds) < 1:
        return f"{seconds * 1000:.0f} ms"
    if abs(seconds) < 90:
        return f"{seconds:.3g} s"
    minutes = seconds / 60
    if abs(minutes) < 90:
        return f"{minutes:.0f} min"
    hours = minutes / 60
    return f"{hours:.1f} hours" if abs(hours) < 48 else f"{hours / 24:.0f} days"


def _size(size: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if abs(size) < 1024:
            return f"{size:.0f} {unit}" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TB"


def moment(item: Any) -> str | None:
    """A date or a time as the owner's clock shows it, or None when it is neither."""
    try:
        if isinstance(item, (int, float)) and not isinstance(item, bool) and 1e9 < item < 4.2e9:
            when = datetime.fromtimestamp(float(item), UTC).astimezone()
        elif isinstance(item, str) and re.match(r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d|$)", item):
            when = datetime.fromisoformat(item.replace("Z", "+00:00"))
            if len(item) <= 10:
                return f"{when.day} {when:%B %Y}"
            when = when.astimezone() if when.tzinfo else when
        else:
            return None
    except (ValueError, OverflowError, OSError):
        return None
    return f"{when.day} {when:%B %Y}, {when:%H:%M}"


def value(item: Any, key: str = "") -> str:
    """One value in words: yes or no, a size, a length of time, a share, a date, or the text itself, cut when it is long."""
    low = str(key).lower()
    if isinstance(item, bool):
        return "yes" if item else "no"
    if isinstance(item, (int, float)):
        if item != item or item in (float("inf"), float("-inf")):
            return "not a number"
        if _WHEN.search(low) and (when := moment(item)):
            return when
        if re.search(r"(?:^|_)(?:bytes|size)$", low):
            return _size(item)
        if low.endswith("_ms") or low == "ms":
            return _duration(item / 1000)
        if re.search(r"(?:^|_)(?:seconds|secs?|s)$", low):
            return _duration(item)
        if re.search(r"(?:^|_)(?:pct|percent)$", low):
            return f"{item:g} %"
        if low.endswith(("_gb", "_mb")):
            return f"{item:g} {low[-2:].upper()}"
        if isinstance(item, float) and 0 <= item <= 1 and _SHARE.search(low):
            return f"{item * 100:.3g} %"
        if isinstance(item, int) or float(item).is_integer():
            return str(int(item)) if _NOT_COUNTED.search(low) else f"{int(item):,}"
        return f"{item:,.2f}" if abs(item) >= 1 else f"{item:.3g}"
    text = " ".join(str(item).split())
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+", text) and not re.search(r"(?i)name|path|file|command|package|module|id$|tool|key", low):
        text = text.replace("_", " ")                                         # a code written for programs: "verified_outcomes_only"
    if (when := moment(text)) and not re.search(r"(?i)version|name", low):
        return when
    return text if len(text) <= VALUE_LENGTH else text[:VALUE_LENGTH].rsplit(" ", 1)[0].rstrip(" ,;:") + " …"


def _scalar(item: Any) -> bool:
    return isinstance(item, (str, int, float, bool))


def _empty(item: Any) -> bool:
    return item is None or item == "" or item == [] or item == {}


def _money(record: dict[str, Any]) -> dict[str, Any]:
    """Amounts kept in cents, and rates in hundredths of a percent, as they are written: "total_cents: 25050" -> "total: 250.50 USD"."""
    if not any(str(key).endswith(("_cents", "_bp")) for key in record):
        return record
    currency, told = str(record.get("currency") or "").strip(), {}
    for key, item in record.items():
        plain = re.sub(r"_(?:cents|bp)$", "", str(key))
        if plain == key or not isinstance(item, (int, float)) or isinstance(item, bool):
            if not (key == "currency" and any(str(other).endswith("_cents") for other in record)):
                told.setdefault(key, item)
        elif not any(other != key and str(other).endswith(plain) and isinstance(record[other], str) for other in record):
            told[plain] = f"{item / 100:g} %" if str(key).endswith("_bp") else f"{item / 100:,.2f} {currency}".strip()
    return told


def _kept(record: dict[str, Any]) -> dict[str, Any]:
    kept = {key: item for key, item in _money(record).items() if not _INTERNAL.search(str(key)) and item is not None and item != ""}
    if isinstance(kept.get("left"), str):                                      # "left: 3 minutes" says it; the seconds are for programs
        kept = {key: item for key, item in kept.items() if key not in {"seconds_left", "seconds"}}
    return {key: item for key, item in kept.items() if not (isinstance(item, str) and len(item) > 400 and " " not in item[:400])}


def row(record: Any) -> str:
    """One entry of a list on one line: what it is called, then its first details."""
    if not isinstance(record, dict):
        if isinstance(record, (list, tuple)):
            return ", ".join(value(item) for item in record[:6] if _scalar(item)) + (" …" if len(record) > 6 else "")
        return value(record)
    kept = _kept(record)
    if set(kept) >= {"cell", "value"}:
        return f"{kept['cell']}: {value(kept['value'])}"                       # one cell of a spreadsheet
    named = next((key for key in _TITLE if isinstance(kept.get(key), (str, int)) and not isinstance(kept.get(key), bool) and str(kept[key]).strip()), "")
    title = value(kept[named], named) if named else ""
    details = []
    for key, item in kept.items():
        if key == named or (_scalar(item) and value(item, key) == title):
            continue
        if _scalar(item):
            details.append(f"{label(key).lower() if label(key)[1:2].islower() else label(key)}: {value(item, key)}")
        elif isinstance(item, (list, tuple)) and item and all(_scalar(part) for part in item):
            details.append(f"{label(key).lower()}: " + ", ".join(value(part) for part in item[:4]) + (f" and {len(item) - 4} more" if len(item) > 4 else ""))
    more = len(details) - DETAILS
    shown = " · ".join(details[:DETAILS]) + (f" · {more} more details" if more > 2 else "" if more <= 0 else " · " + " · ".join(details[DETAILS:]))
    return f"{title}{' — ' if title and shown else ''}{shown}" or "(empty)"


def _listed(name: str, items: Any) -> str:
    """A list under its name; "none" when it is empty."""
    if isinstance(items, dict):
        rows = [f"{label(key)}: {row(item) if isinstance(item, dict) else value(item, key) if _scalar(item) else row(item)}" for key, item in _kept(items).items() if not _empty(item)]
    elif all(_scalar(item) for item in items) and all(len(str(item)) <= 60 for item in items):
        shown = ", ".join(value(item) for item in items[:20])
        return f"{name}: {shown}{f' and {len(items) - 20} more' if len(items) > 20 else ''}" if items else f"{name}: none"
    else:
        rows = [row(item) for item in items]
    if not rows:
        return f"{name}: none"
    count = f" ({len(rows)})" if len(rows) > 1 and not isinstance(items, dict) else ""
    return f"{name}{count}:\n" + "\n".join(f"  - {text}" for text in rows[:ROWS]) + (f"\n  … and {len(rows) - ROWS} more" if len(rows) > ROWS else "")


def _older(record: dict[str, Any]) -> str:
    """"As of ..." when the result is not from the last hour."""
    for key in _AS_OF:
        try:
            when = datetime.fromisoformat(str(record.get(key)).replace("Z", "+00:00"))
        except ValueError:
            continue
        when = when if when.tzinfo else when.replace(tzinfo=UTC)
        if (datetime.now(UTC) - when).total_seconds() > 3600:
            return f"As of {moment(when.isoformat())}."
        return ""
    return ""


def in_words(tool: str, output: Any) -> str | None:
    """The result of one tool as the owner can read it, or None when it holds nothing to say."""
    name = label(re.sub(r"^(?:get|list|show|read|fetch)_(?=\w)", "", str(tool or "result")))
    if output is None or output == "" or isinstance(output, (bytes, bytearray)):
        return None
    if isinstance(output, str):
        lines = output.strip().splitlines()
        return "\n".join(lines[:40]) + (f"\n… ({len(lines)} lines in total)" if len(lines) > 40 else "") or None
    if _scalar(output):
        return f"{name}: {value(output, tool)}"
    if isinstance(output, (list, tuple)):
        return _listed(name, list(output)) if output else f"{name}: nothing there yet."
    if not isinstance(output, dict):
        return None
    kept = _kept(output)
    if output.get("available") is False and len([item for item in kept.values() if not _empty(item)]) <= 2:
        why = next((str(kept[key]).strip() for key in ("reason", "message", "error", "note", "detail") if isinstance(kept.get(key), str)), "")
        return f"{name}: not available right now{'. ' + why if why else '.'}"
    lead = next((key for key in _REPORT if isinstance(kept.get(key), str) and kept[key].strip()), "")
    if lead in {"text", "answer", "report", "reply", "interpretation", "markdown"} or lead and len(kept[lead]) > 160:
        lines = str(kept[lead]).strip().splitlines()
        return "\n".join(lines[:60]) + (f"\n… ({len(lines)} lines in total)" if len(lines) > 60 else "")
    parts: list[str] = [str(kept.pop(lead)).strip()] if lead else []
    values = [(key, item) for key, item in kept.items() if _scalar(item) and key not in _AS_OF]
    # "count: 3" beside a list of three says nothing new.
    lengths = {len(item) for item in kept.values() if isinstance(item, (list, tuple))}
    values = [(key, item) for key, item in values if not (re.fullmatch(r"(?i)count|total|number", str(key)) and item in lengths)]
    said = " ".join(parts)                                                     # the same sentence under two names is said once
    for key, item in list(values):
        if isinstance(item, str) and len(item) > 20:
            if item in said:
                values.remove((key, item))
            said += f" {item}"
    parts += [f"{label(key)}: {value(item, key)}" for key, item in values[:VALUES]]
    if len(values) > VALUES:
        parts.append(f"… and {len(values) - VALUES} more values")
    groups = [(key, item) for key, item in kept.items() if isinstance(item, (list, tuple, dict))]
    parts += [_listed(label(key), item) for key, item in groups[:LISTS]]
    if len(groups) > LISTS:
        parts.append("Also there: " + ", ".join(label(key).lower() for key, _item in groups[LISTS:]) + ".")
    if as_of := _older(output):
        parts.append(as_of)
    text = "\n".join(part for part in parts if part)
    return text or None


def report(history: list[dict[str, Any]]) -> str | None:
    """What the last steps of a task returned (at most three of them), or None when none returned anything."""
    told: list[str] = []
    for event in reversed(history or []):
        result = event.get("result") or {}
        if not result.get("success") or not (event.get("verification") or {}).get("passed"):
            continue
        text = in_words(str(event.get("tool") or ""), result.get("output"))
        if text and text not in told:
            told.append(text)
        if len(told) == 3:
            break
    if not told:
        return None
    from app.observed_reply import _redacted

    text = _redacted("\n\n".join(reversed(told)))
    if len(text) <= LENGTH:
        return text
    cut = text[:LENGTH].rsplit("\n", 1)[0]
    return f"{cut}\n… ({len(text.splitlines()) - len(cut.splitlines())} more lines; ask for the part you need)"
