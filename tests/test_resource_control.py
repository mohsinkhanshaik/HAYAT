from __future__ import annotations

from types import SimpleNamespace

from app.portable import CONTEXT_LENGTH
from app.resource_control import ResourceController


def _runtime():
    provider = SimpleNamespace(name="ollama", base_url="http://localhost:11434",
                               keep_alive="30m", num_ctx=16384)
    router = SimpleNamespace(providers={"ollama": provider},
                             _availability={"ollama": ["model"]}, _availability_expires=10)
    return SimpleNamespace(router=router, model=provider, vision=None, agent=None,
                           conversation=None, model_resources=SimpleNamespace(_cache=(1, {})),
                           retrieval=None, embeddings=None, research=None), provider


def test_resource_profiles_update_every_live_ollama_reference_once():
    runtime, provider = _runtime()
    controller = ResourceController(runtime)
    result = controller.set_mode("eco")
    # Eco was 4,096: smaller than HAYAT's own ~3,800-token instructions with any answer (2026-12-08).
    assert result == {"mode": "eco", "keep_alive": "2m", "num_ctx": 8192,
                      "providers_updated": 1}
    assert provider.keep_alive == "2m" and provider.num_ctx == 8192
    assert provider.context_length == 8192
    result = controller.set_mode("performance")
    assert result["keep_alive"] == "30m" and provider.num_ctx == CONTEXT_LENGTH == 32768


def test_the_deep_mode_advisor_gets_the_same_window_as_hayat():
    """The advisor is a router copy sharing HAYAT's foundation; a different window reloads the model each turn."""
    from app.resource_control import PROFILES, ResourceMode

    runtime, provider = _runtime()
    advisor = SimpleNamespace(name="ollama", base_url="http://localhost:11435", keep_alive="30m", num_ctx=4096)
    runtime.escalation = SimpleNamespace(provider=advisor)
    result = ResourceController(runtime).set_mode("balanced")
    assert result["providers_updated"] == 2
    window = PROFILES[ResourceMode.BALANCED]["num_ctx"]
    assert advisor.num_ctx == provider.num_ctx == advisor.context_length == window == CONTEXT_LENGTH


def _brain_runtime(**admission):
    runtime, provider = _runtime()
    provider.model = "hayat:latest"
    runtime.model_resources = SimpleNamespace(can_load=lambda model: {"allowed": True, **admission})
    return runtime, provider


def test_the_brain_is_preloaded_with_the_window_the_mode_gave_it():
    runtime, _ = _brain_runtime()
    posted = []
    # balanced: 16K from 2026-12-05 (8K cut hard answers off), 32K since 2026-12-08 (measured free), 10 minutes
    controller = ResourceController(runtime)
    result = controller.preload_brain(poster=lambda url, json, timeout: posted.append((url, json)), wait=True)
    assert result == {"preloading": True, "model": "hayat:latest", "num_ctx": CONTEXT_LENGTH}
    assert posted == [("http://localhost:11434/api/generate",
                       {"model": "hayat:latest", "keep_alive": "10m", "options": {"num_ctx": CONTEXT_LENGTH}})]


def test_the_brain_is_not_preloaded_when_warm_or_when_it_would_not_fit():
    posted = []

    def poster(url, json, timeout):
        posted.append(json)

    warm, _ = _brain_runtime(already_warm=True)
    assert ResourceController(warm).preload_brain(poster=poster, wait=True)["reason"] == "already loaded"
    full, _ = _brain_runtime(allowed=False)  # larger than the whole machine (no fits_machine)
    assert ResourceController(full).preload_brain(poster=poster, wait=True)["reason"] == "the model is larger than this machine's memory"
    cloud, provider = _brain_runtime()
    provider.name = "openai"
    assert ResourceController(cloud).preload_brain(poster=poster, wait=True)["preloading"] is False
    assert posted == []


def test_a_failed_preload_is_logged_not_raised():
    runtime, _ = _brain_runtime()

    def poster(url, json, timeout):
        raise ConnectionError("Ollama is not running")

    assert ResourceController(runtime).preload_brain(poster=poster, wait=True)["preloading"] is True


def test_adaptive_profile_uses_live_machine_ceiling_without_claiming_infinity():
    runtime, provider = _runtime()
    runtime.context_budget = SimpleNamespace(status=lambda: {"machine_ceiling": 32768})
    controller = ResourceController(runtime)
    result = controller.set_mode("adaptive")
    assert result["num_ctx"] == 32768
    assert result["keep_alive"] == "15m"
    assert provider.context_length == 32768
    assert controller.status()["mode"] == "adaptive"


def test_release_memory_only_unloads_hayat_models_and_caches(monkeypatch):
    runtime, _ = _runtime()
    controller = ResourceController(runtime)
    calls = []

    class Response:
        def __init__(self, body=None):
            self.body = body or {}
        def raise_for_status(self):
            return None
        def json(self):
            return self.body

    monkeypatch.setattr("app.resource_control.httpx.get",
                        lambda *args, **kwargs: Response({"models": [{"name": "local-model"}]}))
    monkeypatch.setattr("app.resource_control.httpx.post",
                        lambda url, **kwargs: calls.append((url, kwargs["json"])) or Response())
    monkeypatch.setattr(controller, "_trim_working_set", lambda: True)
    snapshots = iter([
        {"rss_bytes": 500, "private_bytes": 700, "system_available_bytes": 1000, "system_percent": 80.0},
        {"rss_bytes": 300, "private_bytes": 500, "system_available_bytes": 1200, "system_percent": 75.0},
    ])
    monkeypatch.setattr(controller, "_memory_snapshot", lambda: next(snapshots))

    report = controller.release_memory()
    assert calls[0][1]["keep_alive"] == 0
    assert report["released_process_bytes"] == 200
    assert report["models"]["unloaded"] == ["local-model"]
    assert report["drivers_removed"] is False
    assert report["unrelated_processes_terminated"] is False
    assert runtime.router._availability is None and runtime.model_resources._cache is None


def test_a_preload_that_finds_the_service_down_brings_it_back_then_checks_a_real_reply():
    """2026-12-08: the preload failed against a port nobody served and nothing happened until the owner's first
    question. A refused preload now has the supervisor bring the service back, and the brain must then reply."""
    import httpx

    runtime, _ = _brain_runtime()
    recovered, verified = [], []
    runtime._service_recovery = lambda: recovered.append(1) or (True, "restarted")
    runtime.supervisor = SimpleNamespace(inspect=lambda verify_generation=False: verified.append(verify_generation))

    def refused(url, json, timeout):
        raise httpx.ConnectError("[WinError 10061] refused", request=httpx.Request("POST", url))

    ResourceController(runtime).preload_brain(poster=refused, wait=True)
    assert recovered == [1] and verified == [True]
    recovered.clear(), verified.clear()

    def slow(url, json, timeout):
        raise httpx.ReadTimeout("slow", request=httpx.Request("POST", url))

    ResourceController(runtime).preload_brain(poster=slow, wait=True)
    assert recovered == [] and verified == []  # slow is not down: nothing restarted, nothing claimed
