from __future__ import annotations

import json
import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class Message:
    role: str
    content: str
    # Set only by prompt builders for reference snapshots/recaps. Providers
    # receive role/content only; this never grants source text authority.
    optional_context: bool = False
    #: Optional, but part of the conversation prompt's unchanging start (app/models/prompt_cache.py): kept before
    #: anything per-turn when it fits, so the start is the same on every turn and the model server can reuse it.
    stable_start: bool = False


@dataclass(slots=True)
class ModelResponse:
    content: str
    model: str
    provider: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)
    #: Why generation stopped, as the provider reported it: "stop" when the
    #: model chose to end, "length" when it ran out of budget. Both providers
    #: have always sent this and nothing read it, so an answer cut off at the
    #: token limit was indistinguishable from one that had finished.
    finish_reason: str = ""

    @property
    def truncated(self) -> bool:
        """Whether the provider says this stopped early."""
        return str(self.finish_reason).lower() in {"length", "max_tokens", "max_length"}


class ModelError(RuntimeError):
    """A provider failure that carries what the provider knew when it failed.

    The caller sees the exception long after the socket did; by then the only
    evidence left is a string. Attaching the endpoint, the dependency name and
    the classification here means "connection refused to localhost:11434" stays
    a downed local dependency all the way to the failure record, instead of
    being re-guessed as a possible network problem.
    """

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        endpoint: str | None = None,
        dependency: str | None = None,
        failure_class: Any = None,
        http_status: int | None = None,
        model: str | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.endpoint = endpoint
        self.dependency = dependency
        self.failure_class = failure_class
        self.http_status = http_status
        self.model = model

    def failure_fields(self) -> dict[str, Any]:
        """The structured evidence, ready to hand to FailureLog.record()."""
        fields = {
            "provider": self.provider, "endpoint": self.endpoint,
            "dependency": self.dependency, "http_status": self.http_status,
        }
        if self.failure_class is not None:
            fields["failure_class"] = self.failure_class
        return {key: value for key, value in fields.items() if value is not None}


#: The first line of a short question HAYAT puts to its own brain. Without one the server puts the model's built-in instructions for a whole
#: conversation in front, about 1,460 tokens: 2.7 to 3.0 seconds for a word or two instead of about one (measured 22 December 2026).
HELPER = Message("system", "You are HAYAT, helping yourself with one small step. Do exactly what is asked and write nothing else.")


class ModelProvider(ABC):
    name: str

    @abstractmethod
    def generate(
        self,
        messages: list[Message] | list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        response_schema: dict[str, Any] | None = None,
        max_tokens: int | None = None,
    ) -> ModelResponse:
        raise NotImplementedError

    @abstractmethod
    def list_models(self) -> list[str]:
        raise NotImplementedError

    def is_available(self) -> bool:
        try:
            return bool(self.list_models())
        except Exception:
            return False

    def sure_of(self, messages: list[Message] | list[dict[str, Any]], keys: list[str]) -> dict[str, float]:
        """How sure the model is that each of ``keys`` is true, 0 to 1: the messages ask for one JSON object of booleans.

        A provider that does not tell how likely each word was gives 1.0 or 0.0, as it answered."""
        return sure_from(self.generate(messages, temperature=0.0, response_schema=truths(keys), max_tokens=12 * len(keys) + 12), keys)

    def generate_vision(
        self,
        prompt: str,
        image_path: str | Path,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ModelResponse:
        raise ModelError(f"{self.name} does not implement vision input.")


def truths(keys: list[str]) -> dict[str, Any]:
    """The JSON schema of an object that says true or false for each key."""
    return {"type": "object", "properties": {key: {"type": "boolean"} for key in keys}, "required": list(keys)}


def sure_from(result: ModelResponse, keys: list[str]) -> dict[str, float]:
    """What an answer of booleans says about each key: the probability of "true" where the server gave probabilities.

    A word comes back in several spellings (" true", "true", "True"), each with a probability of its own; they are added up.
    """
    found: list[float] = []
    for token in (result.raw or {}).get("logprobs") or []:
        said = str(token.get("token") or "").strip(" ,}\n").lower()
        if said not in ("true", "false"):
            continue
        share = {"true": 0.0, "false": 0.0}
        for other in token.get("top_logprobs") or [token]:
            word = str(other.get("token") or "").strip(" ,}\n").lower()
            if word in share:
                share[word] += math.exp(float(other.get("logprob") or 0.0))
        whole = share["true"] + share["false"]
        found.append(share["true"] / whole if whole else float(said == "true"))
    if len(found) == len(keys):
        return dict(zip(keys, found))
    try:
        said = json.loads(result.content)
    except ValueError:
        return {}
    return {key: float(said[key]) for key in keys if isinstance(said.get(key), bool)} if isinstance(said, dict) else {}


def normalize_messages(messages: list[Message] | list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {"role": item.role, "content": item.content} if isinstance(item, Message) else item
        for item in messages
    ]


def model_context_limit(model: Any) -> int | None:
    """Smallest declared limit, including a provider's configured window."""
    limits = [getattr(model, key, None) for key in ("context", "n_ctx", "context_length", "num_ctx")]
    valid = [value for value in limits if type(value) is int and value > 0]
    return min(valid) if valid else None
