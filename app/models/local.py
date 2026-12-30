from __future__ import annotations

import base64
import mimetypes
import re
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from app.http_trust import verify_for
from app.models.base import ModelError, ModelProvider, ModelResponse, normalize_messages
from app.portable import CONTEXT_LENGTH
from app.policy.cost import require_local_endpoint


#: Hosts where "is anything listening?" is answered by the kernel immediately.
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]", "0.0.0.0")


def discovery_timeout(base_url: str) -> httpx.Timeout:
    """Probe budget for asking a provider what models it has.

    A local port either has something listening or it does not, and the OS
    knows which without waiting. Measured here: a refused probe to a stopped
    LM Studio cost 4.17 seconds against 135ms for a running Ollama, and that
    single number was most of `doctor`'s runtime. The connect phase is what
    needs bounding -- a provider that answers is still given room to send a
    large model list.
    """
    if any(host in base_url.lower() for host in _LOCAL_HOSTS):
        return httpx.Timeout(5.0, connect=0.4)
    return httpx.Timeout(10.0, connect=3.0)


#: Set by the runtime: brings HAYAT's local model service back (RuntimeSupervisor.recover, one caller at a time) and
#: returns (ok, detail). Called when a request finds the service not listening at all, e.g. still starting after
#: HAYAT opened, or crashed: 2026-11-07, the first questions after a start were "connection refused" and every
#: later one "HAYAT's main model is currently unavailable", because nothing tried to bring the service back.
SERVICE_RECOVERY: Callable[[], tuple[bool, str]] | None = None


#: Reasoning levels Ollama's "think" field accepts besides on/off, for models that list them in /api/show.
THINK_LEVELS = ("low", "medium", "high", "xhigh", "max")


def think_value(value: Any) -> bool | str:
    """What Ollama's "think" field is sent: a named reasoning level, or plain on/off.

    A level is passed only when it was configured by name (escalation_model.think: high); everything else stays a
    boolean, which is all a model such as Qwen3.6 understands."""
    if isinstance(value, str):
        level = value.strip().lower()
        return level if level in THINK_LEVELS else level in ("true", "on", "yes", "1")
    return bool(value)


def _refused(exc: BaseException | None) -> bool:
    """The service is not listening (connection refused / WinError 10061), as opposed to slow or erroring.
    Follows the causes, since the streaming path wraps the connection error in a ModelError."""
    seen = 0
    while exc is not None and seen < 6:
        if isinstance(exc, (httpx.ConnectError, ConnectionRefusedError)):
            return True
        exc, seen = exc.__cause__ or exc.__context__, seen + 1
    return False


class OllamaProvider(ModelProvider):
    name = "ollama"
    #: Functions may be offered with any request, streamed ones included (app/agent/hands.py).
    takes_tools = True
    #: Seconds before the single retry of a server error (5xx).
    SERVER_ERROR_PAUSE = 1.5

    #: How long Ollama keeps the model resident in VRAM after a call. Ollama's
    #: default is 5 minutes, after which the next call cold-loads the whole
    #: model again -- which on this machine is ~90 seconds of dead wait before
    #: a single token. Keeping it loaded is the single biggest latency win
    #: there is: the first call of a session pays the load once, and every call
    #: after it starts generating immediately. "30m" survives normal gaps
    #: between turns without pinning VRAM forever when HAYAT is idle overnight.
    KEEP_ALIVE = "30m"
    #: A call of the background learner keeps the brain until the learner's next round. Its rounds came about 11.5 minutes apart and the
    #: brain was kept for 10, so it was loaded anew 30 times in one night (engine record of 27 December 2026).
    LEARNER_MINUTES = 20

    def _kept_for(self) -> Any:
        """How long the server keeps the model after this call."""
        from app.execution import current_context

        minutes = re.fullmatch(r"(\d+)m", str(self.keep_alive))
        if current_context().principal == "BACKGROUND_LEARNER" and minutes and 5 <= int(minutes[1]) < self.LEARNER_MINUTES:
            return f"{self.LEARNER_MINUTES}m"
        return self.keep_alive

    def __init__(self, base_url: str, model: str = "", timeout: float = 120.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        # Mutable per-provider hints let the desktop resource control change
        # residency without editing model selection or restarting HAYAT.
        self.keep_alive = self.KEEP_ALIVE
        # The brain's measured window (app/portable.py), also HAYAT's own server's default.
        self.num_ctx = CONTEXT_LENGTH
        # ContextBudget reads this public model ceiling. Keeping it aligned
        # with num_ctx prevents the prompt planner from budgeting a larger window into an
        # explicitly selected smaller (Eco) provider window.
        self.context_length = self.num_ctx
        # Whether the model reasons privately before answering. Off for
        # HAYAT's replies, which must start quickly; the DEEP-mode advisor
        # turns it on (escalation_model.think), where measured accuracy on
        # hard questions rose from 20 to 22 of 22 at about three times the
        # time. Only the answer text is returned; the reasoning is not.
        # A model with graded reasoning (Qwen4: low/medium/high/xhigh/max, as
        # its /api/show "thinking" values list them) can be given a level
        # name instead of True; see think_value().
        self.think: bool | str = False

    def _error(self, message: str, exc: BaseException | None = None, *, endpoint: str, status: int | None = None) -> ModelError:
        """Build a ModelError that already knows what kind of failure this was."""
        from app.failures import FailureClass, classify_exception, classify_http_status

        if status is not None:
            failure_class = classify_http_status(status)
        elif exc is not None:
            failure_class = classify_exception(exc)
        else:
            failure_class = FailureClass.UNKNOWN
        return ModelError(
            message, provider=self.name, endpoint=endpoint, dependency="Ollama",
            failure_class=failure_class, http_status=status, model=self.model,
        )

    def _post_recovering(self, endpoint: str, payload: dict[str, Any]) -> Any:
        """POST once; if the service is not listening, have it brought back (SERVICE_RECOVERY) and POST once more.

        Both go through post_cancellable, so a Stop or a replaced turn ends the wait at once (app/models/streaming.py).
        """
        from app.models.streaming import post_cancellable

        timeout = self.timeout if self._loaded() else max(self.timeout, self.COLD_LOAD_TIMEOUT)
        try:
            return post_cancellable(endpoint, payload=payload, timeout=timeout)
        except httpx.HTTPError as exc:
            recover = SERVICE_RECOVERY
            if recover is None or not _refused(exc):
                raise
            ok, detail = recover()
            if not ok:
                raise httpx.ConnectError(f"HAYAT's local model service is not running and could not be brought back: {detail}",
                                         request=getattr(exc, "request", None)) from exc
            return post_cancellable(endpoint, payload=payload, timeout=max(self.timeout, self.COLD_LOAD_TIMEOUT))

    #: How long a request may wait while its model is still being loaded. The time limit is for a generation that
    #: stopped answering, not for a load: the first question after a start waited for the brain to be read from disk
    #: with memory almost full, was cut off at exactly 2 minutes, and was asked again (live, 2026-12-15: 3 minutes for
    #: a greeting, of which the second request took 22 s).
    COLD_LOAD_TIMEOUT = 600.0

    def _loaded(self) -> bool:
        """Whether the service holds this model in memory now; True when that cannot be told (the usual limit)."""
        if not self.model:
            return True
        try:
            # One second: the service answers /api/ps at once even while it loads a model, and a Stop pressed now is
            # honoured only once this returns (tests/test_prompt_stop.py: Stop within 2.5 s).
            response = httpx.get(f"{self.base_url}/api/ps", timeout=httpx.Timeout(1.0), trust_env=False, verify=verify_for(self.base_url))
            response.raise_for_status()
            names = {str(row.get("name") or row.get("model") or "") for row in response.json().get("models") or []}
        except (httpx.HTTPError, ValueError, AttributeError):
            return True
        wanted = self.model if ":" in self.model else f"{self.model}:latest"
        return wanted in names or self.model in names

    def list_models(self) -> list[str]:
        require_local_endpoint(self.base_url)
        endpoint = f"{self.base_url}/api/tags"
        try:
            response = httpx.get(endpoint, timeout=discovery_timeout(self.base_url), trust_env=False, verify=verify_for(endpoint))
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise self._error(
                f"Ollama answered {exc.response.status_code} when asked for its models.",
                exc, endpoint=endpoint, status=exc.response.status_code,
            ) from exc
        except httpx.HTTPError as exc:
            raise self._error(
                f"Could not reach Ollama at {self.base_url}: {exc}",
                exc.__cause__ or exc, endpoint=endpoint,
            ) from exc
        return [item["name"] for item in response.json().get("models", [])
                if not item.get("remote_host") and not item.get("remote_model")
                and not item["name"].lower().endswith("cloud")]

    def sure_of(self, messages, keys: list[str]) -> dict[str, float]:
        """ModelProvider.sure_of with the probabilities Ollama gives for each word (an older server leaves them out)."""
        from app.models.base import sure_from, truths

        return sure_from(self.generate(messages, temperature=0.0, response_schema=truths(keys), max_tokens=12 * len(keys) + 12, likely=8), keys)

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None, *, likely: int = 0) -> ModelResponse:
        """``likely``: ask for the probabilities of that many candidates for each word too (in ``raw["logprobs"]``)."""
        require_local_endpoint(self.base_url)
        if self.model.lower().endswith("cloud"):
            raise PermissionError("ZERO-COST: Ollama cloud models are blocked.")
        model = self.model or next(iter(self.list_models()), "")
        if not model:
            from app.failures import FailureClass

            raise ModelError(
                "Ollama is reachable but has no installed models.",
                provider=self.name, endpoint=self.base_url, dependency="Ollama",
                failure_class=FailureClass.NOT_FOUND,
            )
        payload: dict[str, Any] = {
            "model": model,
            "messages": normalize_messages(messages),
            "stream": False,
            "think": think_value(getattr(self, "think", False)),
            # Keep the model in VRAM between calls so only the first turn of a
            # session pays the load cost, not every turn after a short pause.
            "keep_alive": self._kept_for(),
            "options": {
                "temperature": 0.2 if temperature is None else temperature,
                # 16384, held constant across every call so Ollama never has to
                # reload the model to resize its cache (a resize costs a ~90s
                # reload on this hardware). This is the same ceiling the context
                # budget hands out under low free VRAM, so the window the budget
                # plans against and the window Ollama actually allocates are the
                # same number -- which is what stops a long follow-up from
                # filling the window and truncating the reply mid-word. The
                # overflow past what fits in VRAM spills to the machine's 48 GiB
                # of RAM: slower per token, but the answer finishes.
                "num_ctx": self.num_ctx,
                # A fixed 256 previously applied to every call, including
                # schema-constrained multi-step JSON plans: Ollama's grammar-
                # constrained decoding still hard-stops at num_predict mid
                # structure, returning syntactically incomplete JSON (observed
                # as JSONDecodeError from the planner) or a truncated
                # mid-sentence conversational reply. 512 is a safer default;
                # callers that know they need more (the planner) pass it.
                # 512 was roughly 380 words, which silently truncated any
                # answer that needed a real explanation -- and the truncation
                # landed mid-sentence, so it read as the model losing its
                # thread rather than running out of room. A ceiling still
                # exists because an unbounded generation can run for minutes
                # on this hardware, but it now sits above the length of a
                # complete answer rather than in the middle of one.
                "num_predict": max_tokens if max_tokens is not None else 4096,
            },
        }
        if tools:
            payload["tools"] = tools
        if response_schema:
            payload["format"] = response_schema
        if likely:
            payload.update(logprobs=True, top_logprobs=likely)
        endpoint = f"{self.base_url}/api/chat"
        from app.activity import ACTIVITY
        from app.models.prompt_cache import PRIMER

        PRIMER.before(self.base_url, payload)
        try:
            PRIMER.ready(self.base_url, payload)
            # A server-side failure (5xx) is retried once after a short pause: a live evaluation
            # lost a whole conversation to one "Ollama answered 500" a second after a normal
            # reply. A client error, or a second failure, is reported as before.
            for attempt in (1, 2):
                with ACTIVITY.track("model", "thinking", f"{self.name}/{model}"):
                    response = self._post_recovering(endpoint, payload)
                if int(getattr(response, "status_code", 200) or 200) < 500 or attempt == 2:
                    break
                time.sleep(self.SERVER_ERROR_PAUSE)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            # Ollama says why in the body ({"error": "..."}); keep it, it is the diagnosis.
            try:
                reason = str((exc.response.json() or {}).get("error") or "")[:300]
            except ValueError:
                reason = exc.response.text[:300]
            raise self._error(
                f"Ollama answered {exc.response.status_code} for a generation request"
                + (f": {reason}" if reason else "."),
                exc, endpoint=endpoint, status=exc.response.status_code,
            ) from exc
        except httpx.HTTPError as exc:
            # httpx wraps the OS error; the cause carries the actual evidence
            # (ConnectionRefusedError / WinError 10061) the classifier needs.
            raise self._error(
                f"Ollama request failed: {exc}", exc.__cause__ or exc, endpoint=endpoint,
            ) from exc
        finally:
            PRIMER.after(self.base_url, payload)
        try:
            data = response.json()
        except ValueError as exc:
            from app.failures import FailureClass

            raise ModelError(
                "Ollama returned a response that was not valid JSON.",
                provider=self.name, endpoint=endpoint, dependency="Ollama",
                failure_class=FailureClass.DATA_INTEGRITY,
            ) from exc
        message = data.get("message", {})
        _note_generation(data, model, self.base_url)
        return ModelResponse(
            content=message.get("content", ""),
            model=data.get("model", model),
            provider=self.name,
            tool_calls=message.get("tool_calls", []),
            usage={"prompt_tokens": data.get("prompt_eval_count"), "completion_tokens": data.get("eval_count")},
            raw=data,
            # Ollama reports "stop" when the model ended the reply and
            # "length" when num_predict ran out. Reading it is the difference
            # between knowing an answer finished and assuming it did.
            finish_reason=str(data.get("done_reason") or ("stop" if data.get("done") else "")),
        )

    def generate_stream(self, messages, *, on_chunk, cancel=None, temperature=None, max_tokens=None, tools=None):
        require_local_endpoint(self.base_url)
        if self.model.lower().endswith("cloud"):
            raise PermissionError("ZERO-COST: Ollama cloud models are blocked.")
        from app.models.streaming import stream_local
        model = self.model or next(iter(self.list_models()), "")
        if not model:
            raise ModelError("No local model is available for streaming")
        payload = {"model": model, "messages": normalize_messages(messages), "think": think_value(getattr(self, "think", False)),
                   "keep_alive": self._kept_for(), "options": {
                       "temperature": .2 if temperature is None else temperature,
                       "num_ctx": self.num_ctx, "num_predict": max_tokens if max_tokens is not None else 4096}}
        if tools:
            payload["tools"] = tools
        from app.models.prompt_cache import PRIMER

        PRIMER.before(self.base_url, payload)
        try:
            PRIMER.ready(self.base_url, payload, cancel)
            return stream_local(self, payload, on_chunk=on_chunk, cancel=cancel)
        except Exception as exc:
            # Refused before any text arrived, so a second attempt cannot repeat words already shown.
            recover = SERVICE_RECOVERY
            if recover is None or not _refused(exc):
                raise
            ok, detail = recover()
            if not ok:
                raise ModelError(f"HAYAT's local model service is not running and could not be brought back: {detail}",
                                 provider=self.name, endpoint=self.base_url, dependency="Ollama") from exc
            return stream_local(self, payload, on_chunk=on_chunk, cancel=cancel)
        finally:
            PRIMER.after(self.base_url, payload)

    def generate_vision(self, prompt: str, image_path: str | Path, temperature: float | None = None, max_tokens: int | None = None) -> ModelResponse:
        path = Path(image_path)
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        return self.generate([{"role": "user", "content": prompt, "images": [encoded]}], temperature=temperature, max_tokens=max_tokens)


class OpenAICompatibleProvider(ModelProvider):
    def __init__(self, name: str, base_url: str, model: str = "", api_key: str = "", timeout: float = 120.0) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def list_models(self) -> list[str]:
        require_local_endpoint(self.base_url)
        response = httpx.get(
            f"{self.base_url}/models", headers=self.headers, timeout=discovery_timeout(self.base_url), trust_env=False, verify=verify_for(self.base_url),
        )
        response.raise_for_status()
        return [item["id"] for item in response.json().get("data", [])]

    def generate(self, messages, tools=None, temperature=None, response_schema=None, max_tokens=None) -> ModelResponse:
        require_local_endpoint(self.base_url)
        model = self.model or next(iter(self.list_models()), "")
        if not model:
            raise ModelError(f"{self.name} has no configured or discoverable model.")
        payload: dict[str, Any] = {
            "model": model,
            "messages": normalize_messages(messages),
            "temperature": 0.2 if temperature is None else temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max(1, int(max_tokens))
        if tools:
            payload["tools"] = tools
        if response_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "agent_response", "strict": True, "schema": response_schema},
            }
        from app.models.streaming import post_cancellable

        try:
            response = post_cancellable(f"{self.base_url}/chat/completions", payload=payload, timeout=self.timeout,
                                        headers=self.headers)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise ModelError(f"{self.name} request failed: {exc}", provider=self.name,
                             endpoint=f"{self.base_url}/chat/completions") from exc
        data = response.json()
        message = data["choices"][0]["message"]
        return ModelResponse(
            content=message.get("content") or "",
            model=data.get("model", model),
            provider=self.name,
            tool_calls=message.get("tool_calls", []),
            usage=data.get("usage", {}),
            raw=data,
            finish_reason=str(data["choices"][0].get("finish_reason") or ""),
        )

    def generate_vision(self, prompt: str, image_path: str | Path, temperature: float | None = None, max_tokens: int | None = None) -> ModelResponse:
        path = Path(image_path)
        mime_type = mimetypes.guess_type(path.name)[0] or "image/png"
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        message = {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded}"}},
            ],
        }
        return self.generate([message], temperature=temperature, max_tokens=max_tokens)

    def generate_stream(self, messages, *, on_chunk, cancel=None, temperature=None, max_tokens=None):
        from app.models.streaming import stream_local
        model = self.model or next(iter(self.list_models()), "")
        if not model:
            raise ModelError("No compatible model is available for streaming")
        payload = {"model": model, "messages": normalize_messages(messages),
                   "temperature": .2 if temperature is None else temperature}
        if max_tokens is not None:
            payload["max_tokens"] = max(1, int(max_tokens))
        return stream_local(self, payload, compatible=True, on_chunk=on_chunk, cancel=cancel)


#: The last completed generation as the model server reported it: tokens written and the speed they came at.
#: Read by the Mind window's System tab (app/cognitive_telemetry.py); empty until a generation has finished.
LAST_GENERATION: dict[str, Any] = {}


#: A request that waited longer than this for its model had it loaded anew (warm: under 0.2 s; from the disk: 8-25 s).
LOADED_ANEW_NS = 2_000_000_000


def _note_generation(data: dict[str, Any], model: str, base_url: str = "") -> None:
    """Keep the server's own count and timing (eval_count / eval_duration); nothing is estimated."""
    try:
        from app.reply_meter import note_generation

        note_generation(data)
        if base_url and int(data.get("load_duration") or 0) > LOADED_ANEW_NS:
            from app.models.prompt_cache import PRIMER

            PRIMER.reloaded(base_url, model)
        tokens = int(data.get("eval_count") or 0)
        nanoseconds = int(data.get("eval_duration") or 0)
        if tokens <= 0 or nanoseconds <= 0:
            return
        from datetime import UTC, datetime

        LAST_GENERATION.update({
            "model": str(data.get("model") or model), "tokens": tokens,
            "tokens_per_second": round(tokens / (nanoseconds / 1e9), 1),
            "prompt_tokens": data.get("prompt_eval_count"),
            # How long reading the prompt took, and how much of it the server reused from the last request: the
            # part of a reply's wait that comes before the first word.
            "prompt_ms": round(int(data.get("prompt_eval_duration") or 0) / 1e6),
            "prompt_cached_tokens": data.get("prompt_eval_cached_count"),
            "load_ms": round(int(data.get("load_duration") or 0) / 1e6),
            "at": datetime.now(UTC).isoformat(timespec="seconds")})
    except (TypeError, ValueError):
        return
