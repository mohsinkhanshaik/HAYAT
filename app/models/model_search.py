"""Which local AI models there are for a purpose, and which of them fit this computer.

"Find a smaller AI model for coding" could only be answered from the brain's memory, which ends long before the newest models; the
model finder needs an exact name (catalog check, 2026-12-22). Hugging Face publishes the list of the models people run locally with
their size, licence and downloads. This reads that list, groups the copies of one model, works out how much memory each needs in the
usual 4-bit form and says which fit the graphics card. Nothing is downloaded: "install …" shows the exact size and asks first.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlencode

TOOL_NAMES = ("find_models_for",)
LIST = "https://huggingface.co/api/models"
#: Bytes per weight of the common 4-bit form (Q4_K_M): Qwen2.5-Coder-7B has 7.62 billion weights and 4.68 GB.
BYTES_PER_WEIGHT = 0.615
#: (words of the request, words of the model's name to search, kind of model)
PURPOSES: tuple[tuple[str, str, str, str], ...] = (
    ("coding", r"cod(?:e|ing|er)|program(?:s|ming|mer)?|developer|software|python|scripts?", "coder", "text-generation"),
    ("looking at pictures", r"vision|pictures?|images?|photos?|screenshots?|see(?:ing)?|visual", "", "image-text-to-text"),
    ("maths", r"math(?:s|ematics)?|calculations?|arithmetic", "math", "text-generation"),
    ("translation", r"translat(?:e|ion|ing)", "translate", "text-generation"),
    ("medicine", r"medic(?:al|ine)|health|doctors?|clinical", "medical", "text-generation"),
    ("writing", r"writ(?:e|ing|er)|stor(?:y|ies)|novels?|poe(?:m|try)s?|fiction", "writer", "text-generation"),
    ("reasoning", r"reason(?:ing)?|thinking|logic", "reasoning", "text-generation"),
    ("search by meaning", r"embed(?:ding)?s?|semantic|meaning", "embedding", "feature-extraction"),
    ("answering without refusals", r"uncensored|abliterated|unfiltered", "abliterated", "text-generation"),
)
_LANGUAGES = r"arabic|hindi|urdu|telugu|tamil|bengali|french|german|spanish|italian|portuguese|russian|chinese|japanese|korean|turkish|persian|indonesian|vietnamese|polish|dutch"
_SMALL = re.compile(r"(?i)\b(?:small(?:er|est)?|light(?:er|weight)?|tiny|little|compact|fast(?:er|est)?|quick(?:er)?|low.memory|(?:that\s+)?fits?\s+(?:on\s+|in(?:to)?\s+)?(?:my|the|this)\s+(?:gpu|graphics\s+card|card|vram))\b")
_LEAD = r"^(?:(?:hey\s+)?hayat[\s,.!:-]*)?(?:(?:ok(?:ay)?|so|and|now|please|hey)[\s,]+)*(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?(?:please\s+)?"
_MODEL = r"(?:(?:local|open|open[-\s]source|free|ai|language|llm|gguf|ollama|offline|vision|coding|uncensored|abliterated|embedding|reasoning|math|" + _LANGUAGES + r")[\s-]+)*(?:models?|llms?)"
_ASKS = (
    re.compile(_LEAD + r"(?:find|search(?:\s+for)?|look\s+for|suggest|recommend|show(?:\s+me)?|list|get)\s+(?:me\s+)?(?:(?:a|an|some|the|any|better|best|good|new(?:er|est)?|small(?:er|est)?|light(?:er|weight)?|fast(?:er|est)?|tiny|compact|other)\s+)*(?P<model>" + _MODEL
               + r")(?:\s+(?:for|to|that\s+(?:is|are)\s+good\s+(?:at|for)|good\s+(?:at|for)|which|that)\s+(?P<purpose>[^?.!]{2,80}?))?\s*[?.!]*$", re.I),
    re.compile(_LEAD + r"(?:what|which)\s+(?:(?:is|are|'s)\s+)?(?:(?:the|a|some)\s+)?(?:(?:better|best|good|new(?:er|est)?|small(?:er|est)?|light(?:er|weight)?|fast(?:er|est)?|top)\s+)*(?P<model>" + _MODEL
               + r")(?:\s+(?:is|are|can|do|does|would|should)\s+(?:best|good|better|i|you|run|fit)[^?.!]{0,40}?)?\s+(?:for|to|at|on)\s+(?P<purpose>[^?.!]{2,80}?)\s*[?.!]*$", re.I),
)


def model_search_request(text: str) -> dict[str, Any] | None:
    """The tool's arguments for "find a smaller AI model for coding", or None. A request that names a model is for the finder of exact names."""
    value = " ".join(str(text or "").split())
    if len(value) > 200:
        return None
    from app.models.pull import looks_like_model

    for pattern in _ASKS:
        match = pattern.match(value)
        if match is None:
            continue
        if not re.search(r"(?i)\b(?:ai|llms?|local|open|offline|gguf|ollama|language\s+model|coding|vision|uncensored|abliterated|embedding)\b", value):
            return None                                                             # "find a model for my bathroom"
        said = f"{match['model']} {match['purpose'] or ''}"
        if any(looks_like_model(word) for word in re.findall(r"[\w./:-]+", said) if not re.fullmatch(r"(?i)(?:" + _LANGUAGES + r"|ai|llms?|gguf|ollama)", word)):
            return None
        purpose = next((name for name, words, _search, _kind in PURPOSES if re.search(rf"(?i)\b(?:{words})\b", said)), "")
        language = re.search(rf"(?i)\b(?:{_LANGUAGES})\b", said)
        if not purpose and language:
            purpose = language[0].casefold()
        arguments: dict[str, Any] = {"purpose": purpose or " ".join((match["purpose"] or "general use").split())}
        if _SMALL.search(value):
            arguments["small"] = True
        return arguments
    return None


def _searched(purpose: str) -> tuple[str, str]:
    """(words to search, kind of model) for a purpose in the owner's words."""
    for name, words, search, kind in PURPOSES:
        if purpose.casefold() == name or re.search(rf"(?i)\b(?:{words})\b", purpose):
            return search, kind
    if language := re.search(rf"(?i)\b(?:{_LANGUAGES})\b", purpose):
        return language[0].casefold(), "text-generation"
    return "instruct", "text-generation"


def _words(name: str) -> set[str]:
    return set(re.findall(r"[a-z]{3,}|\d+(?:\.\d+)?", name.split("/")[-1].casefold()))


#: Words that say how a copy was packed, not that the model was changed.
_PACKED = frozenset("gguf imatrix ggml quantized quant bit bits mtp static weights unsloth bartowski lmstudio original official mix dynamic udq apex".split())


def _base(row: dict[str, Any]) -> str:
    """The model a copy was made from: "Qwen/Qwen2.5-Coder-7B-Instruct" for each of its GGUF copies.

    A copy that was trained further or had its refusals taken out is a model of its own, whatever it was made from.
    """
    own = re.sub(r"(?i)[-_.]?(?:i\d+[-_.])?gguf$", "", str(row.get("id") or ""))
    for tag in row.get("tags") or []:
        if match := re.fullmatch(r"base_model:quantized:([\w.-]+/[\w.-]+)", str(tag)):
            made_from = re.sub(r"(?i)[-_.]?gguf$", "", match[1])
            added = {word for word in _words(own) - _words(made_from) - _PACKED if not re.fullmatch(r"[\d.]+", word)} - _words(made_from.split("/")[0])
            return made_from if not added else own
    return own


def _weights(row: dict[str, Any], name: str) -> float:
    """How many weights the model has. Some repositories list a small helper file first; the name ("35B") is right then."""
    listed = float((row.get("gguf") or {}).get("total") or 0)
    said = re.search(r"(?i)(?<![\w.])(\d{1,4}(?:\.\d+)?)\s?([bm])(?![a-z0-9])", re.sub(r"[-_/]", " ", name))
    named = float(said[1]) * (1e9 if said[2].lower() == "b" else 1e6) if said else 0.0
    return named if named and listed < named / 2 else listed


def _licence(row: dict[str, Any]) -> str:
    return next((str(tag).split(":", 1)[1] for tag in row.get("tags") or [] if str(tag).startswith("license:")), "")


class ModelSearch:
    def __init__(self, get_json: Callable[[str], Any], *, memory: Callable[[], tuple[int | None, int | None]] | None = None, installed: Callable[[], list[str]] | None = None) -> None:
        self.get_json, self.installed = get_json, installed or (lambda: [])
        self.memory = memory or self._memory

    @staticmethod
    def _memory() -> tuple[int | None, int | None]:
        """(graphics memory, main memory) of this computer in bytes."""
        from app import hardware

        found = hardware.profile()
        return found.gpu.total_bytes, getattr(found, "total_ram_bytes", None)

    def find(self, purpose: str = "general use", small: bool = False, limit: int = 6) -> dict[str, Any]:
        """The models for a purpose, the most used first, with the memory each needs and where it fits here."""
        from app.hardware import RUNTIME_OVERHEAD_FACTOR, SYSTEM_RAM_HEADROOM_BYTES, VRAM_HEADROOM_BYTES

        search, kind = _searched(purpose)
        query = [("filter", "gguf"), ("pipeline_tag", kind), ("sort", "downloads"), ("direction", "-1"), ("limit", "100")] + ([("search", search)] if search else [])
        rows = self.get_json(f"{LIST}?{urlencode(query + [('expand[]', field) for field in ('gguf', 'downloads', 'likes', 'lastModified', 'tags', 'gated')])}")
        if not isinstance(rows, list):
            raise ValueError("Hugging Face gave no list of models this time.")
        card, main = self.memory()
        on_card = max(0.0, (card - VRAM_HEADROOM_BYTES) / RUNTIME_OVERHEAD_FACTOR) if card else 0.0
        in_memory = max(0.0, (main - SYSTEM_RAM_HEADROOM_BYTES) / RUNTIME_OVERHEAD_FACTOR) if main else float("inf")
        most = (on_card or 6e9) if small else max(on_card, in_memory)
        groups: dict[str, dict[str, Any]] = {}
        for row in rows:
            if row.get("gated") or not row.get("id"):
                continue
            base = _base(row)
            weights = _weights(row, base) or _weights(row, str(row["id"]))
            if not weights:
                continue
            size, used = weights * BYTES_PER_WEIGHT, int(row.get("downloads") or 0)
            if size > most:
                continue
            entry = groups.setdefault(base.split("/")[-1].casefold(), {"name": base.split("/")[-1], "maker": base.split("/")[0], "copy": str(row["id"]), "size_gb": round(size / 1e9, 1), "weights_billion": round(weights / 1e9, 1), "licence": _licence(row),
                                                        "downloads_30_days": 0, "changed": str(row.get("lastModified") or "")[:10], "context": (row.get("gguf") or {}).get("context_length"), "fits": "graphics card" if size <= on_card else "main memory"})
            entry["downloads_30_days"] += used
        models = sorted(groups.values(), key=lambda entry: entry["downloads_30_days"], reverse=True)[:max(1, min(int(limit), 20))]
        return {"model_search": True, "purpose": purpose, "small": bool(small), "models": models, "looked_at": len(rows), "graphics_gb": round(card / 1e9, 1) if card else None, "source": "https://huggingface.co/models?library=gguf"}


def _count(number: int) -> str:
    return f"{number / 1e6:.1f} million" if number >= 1e6 else f"{round(number, -3):,}" if number >= 10_000 else f"{number:,}"


def report_lines(value: dict[str, Any]) -> str:
    purpose, models = value["purpose"], value["models"]
    if not models:
        return f"I found no{' small' if value['small'] else ''} model for {purpose} on Hugging Face that fits this computer."
    card = f" (it has {value['graphics_gb']:.0f} GB)" if value.get("graphics_gb") else ""
    purpose = purpose.title() if re.fullmatch(_LANGUAGES, purpose) else purpose
    head = f"{'Small models' if value['small'] else 'Models'} for {purpose}" + (f" that fit on your graphics card{card}" if value["small"] and value.get("graphics_gb") else " that fit this computer") + ", the most used first:"
    lines = []
    for position, entry in enumerate(models, 1):
        facts = [f"about {entry['size_gb']:g} GB", f"licence {entry['licence']}" if entry["licence"] else "no licence named", f"{_count(entry['downloads_30_days'])} downloads in 30 days", f"last changed {entry['changed']}" if entry["changed"] else ""]
        if not value["small"]:
            facts.insert(1, f"fits in the {entry['fits']}")
        lines.append(f"{position}. **{entry['name']}** by {entry['maker']}: {', '.join(fact for fact in facts if fact)}\n   `hf.co/{entry['copy']}`")
    return (head + "\n\n" + "\n".join(lines) + f"\n\nThe sizes are worked out for the usual 4-bit form. Many downloads don't prove that a model is good: I haven't tested these here. "
            f"Say “install hf.co/{models[0]['copy']}” and I'll show you its exact size and ask before anything is downloaded. It would be an advisor I can ask; I still write every answer myself.\n\nSource: {value['source']}")


def register_model_search_tools(registry: Any, search: ModelSearch) -> None:
    registry.register("find_models_for", "Find local AI models for a purpose (coding, looking at pictures, maths, translation, a language, …) in Hugging Face's public list: size in memory, licence, downloads, and whether each fits this computer. "
                      "small: only those that fit on the graphics card. Downloads nothing.",
                      {"type": "object", "properties": {"purpose": {"type": "string", "minLength": 2, "maxLength": 80}, "small": {"type": "boolean"}, "limit": {"type": "integer", "minimum": 1, "maximum": 20}}, "additionalProperties": False},
                      "low", "public_api_get", search.find)
