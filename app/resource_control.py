"""Owner-facing memory profiles and safe HAYAT-only memory release.

No process, driver, Windows service, or unrelated application is terminated.
The controller changes only HAYAT's Ollama request hints, unloads models from
the local Ollama API on explicit request, clears HAYAT caches, and asks Windows
to trim this process's working set.
"""
from __future__ import annotations

import gc
import logging
import os
import sys
import threading
import time
from enum import StrEnum
from typing import Any, Iterable

import httpx

from app.http_trust import verify_for
from app.logging import log_swallowed
from app import concurrency
from app.portable import CONTEXT_LENGTH

_log = logging.getLogger(__name__)


class ResourceMode(StrEnum):
    ECO = "eco"
    BALANCED = "balanced"
    PERFORMANCE = "performance"
    ADAPTIVE = "adaptive"


#: Balanced was 8,192 tokens. In the 2026-12-05 championship, run through the whole assistant in that window, 15 of 36
#: hard answers were cut off before their end: ~3,500 tokens of HAYAT's instructions left the brain too little room,
#: and the DEEP advisor was cut off too. HAYAT's brains since Qwen3.6 are hybrid models whose context cache lives in
#: only 10 attention layers, so the doubled window is cheap: Qwen4 on this laptop, 8,192 -> 16,384 tokens, 6.7 -> 6.5
#: GB of VRAM used (Ollama moves a little more to RAM), prompt reading 219 -> 218 tok/s, writing ~32 tok/s either way.
#: 2026-12-08: measured again from 4,096 to 65,536 (app/portable.py, CONTEXT_LENGTH): nothing changes up to 32,768, so
#: Balanced and Performance use that, the window the context budget asks for on deep questions and long threads. Eco
#: was 4,096, smaller than HAYAT's own ~3,800-token instructions with any answer; it saves memory by unloading sooner,
#: and its window is the smallest that holds the instructions and an ordinary reply.
PROFILES: dict[ResourceMode, dict[str, Any]] = {
    ResourceMode.ECO: {"keep_alive": "2m", "num_ctx": 8192},
    ResourceMode.BALANCED: {"keep_alive": "10m", "num_ctx": CONTEXT_LENGTH},
    ResourceMode.PERFORMANCE: {"keep_alive": "30m", "num_ctx": CONTEXT_LENGTH},
}


class ResourceController:
    def __init__(self, runtime: Any, mode: ResourceMode | str = ResourceMode.BALANCED) -> None:
        self.runtime = runtime
        self._mode = ResourceMode(str(mode))
        self._lock = threading.RLock()
        self._last_release: dict[str, Any] | None = None
        self._looked = float("-inf")
        self.set_mode(self._mode)

    @property
    def mode(self) -> ResourceMode:
        return self._mode

    def set_mode(self, mode: ResourceMode | str) -> dict[str, Any]:
        selected = ResourceMode(str(mode))
        profile = self._profile(selected)
        changed = 0
        with self._lock:
            for provider in self._ollama_providers():
                provider.keep_alive = profile["keep_alive"]
                provider.num_ctx = profile["num_ctx"]
                provider.context_length = profile["num_ctx"]
                changed += 1
            self._mode = selected
        return {"mode": selected.value, **profile, "providers_updated": changed}

    def unload_models(self) -> dict[str, Any]:
        unloaded: list[str] = []
        errors: list[str] = []
        endpoints = {str(provider.base_url).rstrip("/") for provider in self._ollama_providers()}
        for base_url in sorted(endpoints):
            try:
                response = httpx.get(f"{base_url}/api/ps", timeout=3.0, verify=verify_for(base_url, env=True))
                response.raise_for_status()
                names = [str(row.get("name") or row.get("model") or "").strip()
                         for row in response.json().get("models", [])]
                for name in filter(None, names):
                    result = httpx.post(
                        f"{base_url}/api/generate",
                        json={"model": name, "prompt": "", "stream": False, "keep_alive": 0},
                verify=verify_for(base_url, env=True),
                        timeout=15.0,
                    )
                    result.raise_for_status()
                    unloaded.append(name)
            except Exception as exc:
                errors.append(f"{base_url}: {type(exc).__name__}")
        return {"unloaded": unloaded, "count": len(unloaded), "errors": errors,
                "external_processes_terminated": False}

    def release_memory(self, *, unload_models: bool = True) -> dict[str, Any]:
        with self._lock:
            before = self._memory_snapshot()
            model_result = self.unload_models() if unload_models else {
                "unloaded": [], "count": 0, "errors": [],
                "external_processes_terminated": False,
            }
            cleared = self._clear_runtime_caches()
            window = sys.modules.get("app.gui_resources")          # with a window open, only its own thread may free what Tk made
            collected = window.collect_unused() if window is not None else gc.collect()
            trimmed = self._trim_working_set()
            after = self._memory_snapshot()
            report = {
                "mode": self._mode.value, "before": before, "after": after,
                "released_process_bytes": max(0, before["rss_bytes"] - after["rss_bytes"]),
                "gc_objects": collected, "caches_cleared": cleared,
                "working_set_trimmed": trimmed, "models": model_result,
                "drivers_removed": False, "system_services_stopped": False,
                "unrelated_processes_terminated": False,
            }
            self._last_release = report
            return report

    #: Seconds between two looks at whether the brain is ready while somebody is at HAYAT's window.
    LOOK_AGAIN_SECONDS = 20.0

    def ready(self) -> dict[str, Any]:
        """Somebody is at HAYAT's window: have the brain loaded and the conversation read before they have finished typing.

        After ten quiet minutes the model server gives the memory back, and the next message then waited for the load and
        for 4,000 to 8,000 tokens to be read: 46, 52 and 80 seconds in the owner's session of 26 December."""
        now = time.monotonic()
        with self._lock:
            if now - self._looked < self.LOOK_AGAIN_SECONDS:
                return {"preloading": False, "reason": "looked a moment ago"}
            self._looked = now
        from app.models.prompt_cache import PRIMER

        PRIMER.wake()
        return self.preload_brain(verify=False)

    @staticmethod
    def _note_load(answered: Any, base_url: str, model: str) -> None:
        """Tell the reading ahead that the server has just loaded the model: what it had read before is gone."""
        from app.models.local import LOADED_ANEW_NS
        from app.models.prompt_cache import PRIMER

        try:
            took = int((answered.json() or {}).get("load_duration") or 0)
        except (AttributeError, TypeError, ValueError):
            return
        if took > LOADED_ANEW_NS:
            PRIMER.reloaded(base_url, model)

    def preload_brain(self, *, poster: Any = None, wait: bool = False, verify: bool = True) -> dict[str, Any]:
        """Load HAYAT's answer model now, in the background, so the first reply does not pay the load.

        HAYAT's 35B foundation takes about 23 s to load from cold. Loading it
        while the window opens moves that wait off the owner's first question.
        The request asks for the same window and residency the resource mode
        gave the provider, so Ollama does not reload it on the first turn; vision
        and DEEP advice share the same loaded weights. Nothing is loaded when the
        memory check says the model would not fit, or when it is already warm.
        """
        provider = getattr(self.runtime, "model", None)
        model = str(getattr(provider, "model", "") or "")
        base_url = str(getattr(provider, "base_url", "") or "").rstrip("/")
        if getattr(provider, "name", "") != "ollama" or not model or not base_url:
            return {"preloading": False, "reason": "HAYAT's answer model is not a local Ollama model."}
        resources = getattr(self.runtime, "model_resources", None)
        if resources is not None and hasattr(resources, "can_load"):
            try:
                admission = resources.can_load(model)
            except Exception:
                log_swallowed(_log, "checking memory before preloading HAYAT's model")
                admission = {}
            if admission.get("already_warm"):
                concurrency.thread(target=self._prime_conversation, args=(provider,), name="prompt-prime",
                                 daemon=True, context=concurrency.FRESH).start()
                return {"preloading": False, "model": model, "reason": "already loaded"}
            # The brain is preloaded whenever it fits the machine at all: Ollama spreads it over GPU and RAM, and a
            # momentary shortage of free RAM (other programs open) must not leave HAYAT cold and unable to answer.
            if admission and not admission.get("allowed", True) and not admission.get("fits_machine"):
                return {"preloading": False, "model": model, "reason": "the model is larger than this machine's memory"}
        payload = {"model": model, "keep_alive": getattr(provider, "keep_alive", "10m"),
                   "options": {"num_ctx": int(getattr(provider, "num_ctx", 0) or 8192)}}
        post = poster or httpx.post

        def load() -> None:
            try:
                answered = post(f"{base_url}/api/generate", json=payload, timeout=180)
                self._note_load(answered, base_url, model)
            except Exception as exc:
                log_swallowed(_log, "preloading HAYAT's answer model")
                # Nothing listening (HAYAT's service did not start, or stopped): bring it back now rather than when the
                # owner's first question finds it down. The restart's own check loads the brain at this window.
                if not self._restore_service(exc):
                    return
            if verify:
                self._verify_brain()
            self._prime_conversation(provider)

        worker = concurrency.thread(target=load, name="brain-preload", daemon=True, context=concurrency.FRESH)
        worker.start()
        if wait:
            worker.join(timeout=200)
        return {"preloading": True, "model": model, "num_ctx": payload["options"]["num_ctx"]}

    def _restore_service(self, error: BaseException) -> bool:
        """Have the supervisor bring HAYAT's model service back when ``error`` shows nothing listening; True if it did."""
        recover = getattr(self.runtime, "_service_recovery", None)
        from app.models.local import _refused

        if not callable(recover) or not _refused(error):
            return False
        try:
            recovered, _detail = recover()
        except Exception:
            log_swallowed(_log, "bringing HAYAT's model service back before the first question")
            return False
        return bool(recovered)

    def _verify_brain(self) -> None:
        """A real short reply from the brain, recorded by the supervisor: readiness is a reply, not a listening port.

        Only where the runtime may also restart the service (never under ordinary tests), so a check never reaches a
        real model server from a test."""
        supervisor = getattr(self.runtime, "supervisor", None)
        if supervisor is None or not callable(getattr(self.runtime, "_service_recovery", None)):
            return
        try:
            supervisor.inspect(verify_generation=True)
        except Exception:
            log_swallowed(_log, "checking that HAYAT's brain answers")

    def _prime_conversation(self, provider: Any) -> bool:
        """Have the model server read the conversation prompt's fixed start now, before the owner's first message.

        Its cache is empty when the service starts, so the first reply read the whole ~3,800-token prompt first (about
        18 s on this machine); primed, it reads only its own ~700 tokens (live stress test, 2026-11-15)."""
        conversation = getattr(self.runtime, "conversation", None)
        starter = getattr(conversation, "prompt_start", None)
        if not callable(starter):
            return False
        offered = getattr(conversation, "offered_functions", None)
        try:
            from app.models.prompt_cache import PRIMER

            return PRIMER.prime_start(str(getattr(provider, "base_url", "") or ""), str(getattr(provider, "model", "")),
                                      starter(), num_ctx=int(getattr(provider, "num_ctx", 0) or 8192),
                                      keep_alive=getattr(provider, "keep_alive", "10m"),
                                      tools=offered(provider) if callable(offered) else None)
        except Exception:
            log_swallowed(_log, "keeping the conversation prompt ready after the brain loaded")
            return False

    def status(self) -> dict[str, Any]:
        profile = self._profile(self._mode)
        return {"mode": self._mode.value, **profile, "memory": self._memory_snapshot(),
                "last_release": self._last_release}

    def _profile(self, mode: ResourceMode) -> dict[str, Any]:
        """Return a real model window, never the fiction of an infinite one.

        Adaptive mode follows the context budget's live machine ceiling.  It
        can grow after a resident model is unloaded and shrink when memory is
        tight, while paged recall remains available beyond the model window.
        """
        if mode is not ResourceMode.ADAPTIVE:
            return dict(PROFILES[mode])
        budget = getattr(self.runtime, "context_budget", None)
        try:
            ceiling = int((budget.status() if budget is not None else {}).get("machine_ceiling") or CONTEXT_LENGTH)
        except Exception:
            ceiling = CONTEXT_LENGTH
        ceiling = max(4096, min(65536, ceiling))
        return {"keep_alive": "15m", "num_ctx": ceiling}

    def _ollama_providers(self) -> Iterable[Any]:
        candidates: list[Any] = []
        router = getattr(self.runtime, "router", None)
        if router is not None:
            candidates.extend(getattr(router, "providers", {}).values())
        for path in (
            ("model",), ("vision", "provider"), ("agent", "planner", "model"),
            ("conversation", "model"), ("conversation", "classification_model"),
            ("conversation", "reasoning_model"),
            # The DEEP-mode advisor is a router copy, not one of router.providers.
            # It shares HAYAT's foundation, so a different window would make
            # Ollama reload the model between every chat turn and its advice.
            ("escalation", "provider"),
        ):
            value = self.runtime
            for part in path:
                value = getattr(value, part, None)
                if value is None:
                    break
            if value is not None:
                candidates.append(value)
        seen: set[int] = set()
        for provider in candidates:
            if id(provider) in seen:
                continue
            seen.add(id(provider))
            if getattr(provider, "name", "") == "ollama" and hasattr(provider, "base_url"):
                yield provider

    def _clear_runtime_caches(self) -> list[str]:
        cleared: list[str] = []
        for name in ("router", "model_resources", "retrieval", "embeddings", "research"):
            component = getattr(self.runtime, name, None)
            if component is None:
                continue
            if name == "router":
                if hasattr(component, "_availability"):
                    component._availability = None
                    component._availability_expires = 0.0
                    cleared.append("provider availability")
                continue
            clear = getattr(component, "clear_cache", None)
            if callable(clear):
                try:
                    clear()
                    cleared.append(name)
                except Exception:
                    log_swallowed(_log, "clearing a component cache")
            elif hasattr(component, "_cache"):
                try:
                    component._cache = None
                    cleared.append(name)
                except Exception:
                    log_swallowed(_log, "dropping a component cache")
        return cleared

    @staticmethod
    def _memory_snapshot() -> dict[str, int | float]:
        try:
            import psutil

            process = psutil.Process(os.getpid())
            memory = process.memory_info()
            system = psutil.virtual_memory()
            return {
                "rss_bytes": int(memory.rss), "private_bytes": int(getattr(memory, "private", 0)),
                "system_available_bytes": int(system.available),
                "system_percent": float(system.percent),
            }
        except Exception:
            return {"rss_bytes": 0, "private_bytes": 0,
                    "system_available_bytes": 0, "system_percent": 0.0}

    @staticmethod
    def _trim_working_set() -> bool:
        if os.name != "nt":
            return False
        try:
            import ctypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            process = kernel32.GetCurrentProcess()
            return bool(kernel32.SetProcessWorkingSetSize(process, -1, -1))
        except Exception:
            return False
