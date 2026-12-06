"""First-use costs paid in the background, and the start-up imports kept off the critical path."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_language_identifier_loads_once_and_warming_loads_it(monkeypatch):
    from app import languages

    loads = []
    real = None
    try:
        from langid.langid import LanguageIdentifier

        real = LanguageIdentifier.from_modelstring
    except Exception:
        pytest.skip("langid is not installed")

    def counting(*args, **kwargs):
        loads.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(languages, "_identifier", None)
    monkeypatch.setattr(LanguageIdentifier, "from_modelstring", staticmethod(counting))
    languages.warm()
    assert loads == [1]
    assert languages.detect("Ceci est une phrase en français, assez longue pour être sûre.").code == "fr"
    languages.warm()
    assert loads == [1]                                  # the first conversation turn no longer pays for it


def test_router_warming_uses_a_copy_and_never_the_model():
    from app.intent.router import IntentRouter
    from app.warmup import warm_router

    class NoModel:
        def __getattr__(self, name):
            raise AssertionError(f"the warm-up asked the model ({name})")

    router = IntentRouter(NoModel())
    router.last_spelling = ["the owner's"]
    router._raw_text = "the owner's last message"
    assert warm_router(router, ("hi", "what time is it", "helo how r u")) == 3
    assert router.last_spelling == ["the owner's"] and router._raw_text == "the owner's last message"


def test_warm_up_is_off_under_tests_and_by_switch(monkeypatch):
    from app import warmup

    assert warmup.start(SimpleNamespace()) is None       # PYTEST_CURRENT_TEST is set here
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setenv("HAYAT_DISABLE_WARMUP", "1")
    assert warmup.start(SimpleNamespace()) is None


def test_warm_records_each_part_and_survives_a_failing_one(monkeypatch):
    from app import warmup

    monkeypatch.setattr(warmup, "warm_language", lambda: (_ for _ in ()).throw(RuntimeError("no langid")))
    routed = []
    monkeypatch.setattr(warmup, "warm_router", lambda router, samples=warmup.SAMPLES: routed.append(router) or 1)
    timings = warmup.warm(SimpleNamespace(intent_router="the router"))
    assert set(timings) == {"language", "router"} and routed == ["the router"]
    assert warmup.LAST == timings


def test_registering_the_invention_tools_does_not_import_sympy():
    """sympy took 0.58 s of every start-up just to register one tool; it now loads when a law is derived."""
    probe = (
        "import sys\n"
        "from app.tools.invention import register_invention_tools\n"
        "class R:\n"
        "    def __init__(self): self.tools = {}\n"
        "    def register(self, name, *args): self.tools[name] = args[-1]\n"
        "class Any:\n"
        "    def __getattr__(self, name): return lambda *a, **k: None\n"
        "r = R()\n"
        "register_invention_tools(r, Any(), Any(), Any())\n"
        "print('sympy' in sys.modules)\n"
        "out = r.tools['invention_derive_law'](units={'L': 'm', 'g': 'm/s^2'}, output='s')\n"
        "print('sympy' in sys.modules, type(out).__name__)\n"
    )
    result = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stderr[-800:]
    first, second = result.stdout.split()[:1], result.stdout.split()[1:]
    assert first == ["False"]
    assert second[0] == "True" and second[1] == "dict"
