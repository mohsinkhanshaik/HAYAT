"""HAYAT's model server is measured on this computer and set to the way of reading that is fastest here."""

from __future__ import annotations

import json
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from app import portable
from app.intent.models import IntentKind
from app.models import server_tuning
from app.models.server_tuning import ALWAYS, NEVER, TOOL, cut_off, direct_plan, measure, report_lines, standing_line

# Seconds before the first word, read on 2026-12-21 with the real brain (tokens of new text, seconds).
COPYING = [(86, 1.72), (273, 2.46), (617, 2.90), (942, 3.20), (1996, 6.80)]
IN_PLACE = [(86, 0.50), (273, 0.87), (617, 1.49), (942, 2.06), (1996, 4.25)]


def test_the_way_that_was_faster_is_chosen():
    assert cut_off(COPYING, IN_PLACE) == NEVER                       # this laptop: copying never paid
    assert cut_off(IN_PLACE, COPYING) == ALWAYS                      # a computer where it always does
    slow_processor = [(86, 0.6), (273, 2.3), (617, 5.1), (942, 7.6), (1996, 15.0)]
    assert cut_off(COPYING, slow_processor) == 448                   # it pays from somewhere between 273 and 617 on
    assert cut_off(IN_PLACE, IN_PLACE) == ALWAYS                     # no difference: the server's own default stays
    assert cut_off([], []) == ALWAYS


def test_one_lucky_reading_does_not_decide():
    noisy = [(86, 0.45), (273, 2.4), (617, 2.9), (942, 3.2), (1996, 6.8)]
    assert cut_off(noisy, IN_PLACE) == NEVER


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "README.md").write_text("HAYAT reads this guide aloud and learns from it every day. " * 400, encoding="utf-8")
    return tmp_path


def _servers(times):
    """Stand-ins for the two servers: each answers with the seconds its way of reading takes."""
    asked = []

    @contextmanager
    def server(settings, root):
        asked.append(settings)
        yield settings[portable.COPY_FROM]

    def post(url, model):
        rows = dict(times[int(url)])

        def send(body):
            words = len(body["prompt"].split())
            tokens = min(rows, key=lambda count: abs(count - (words - 1310)))
            return {"prompt_eval_count": 3000 + tokens, "prompt_eval_cached_count": 3000, "prompt_eval_duration": int(rows[tokens] * 1e9)}

        return send

    return server, post, asked


def test_measuring_keeps_the_setting_and_the_server_starts_with_it(folder, monkeypatch):
    monkeypatch.delenv(portable.COPY_FROM, raising=False)
    server, post, asked = _servers({ALWAYS: COPYING, NEVER: IN_PLACE})
    said = []
    found = measure("brain", folder, server=server, post=post, pause=0, progress=said.append)
    assert [one[portable.COPY_FROM] for one in asked] == ["32", "2048"] and len(said) == 2
    assert found["copy_from_tokens"] == NEVER and found["changed"]
    assert portable.environment(folder)[portable.COPY_FROM] == "2048"
    assert "reads with the brain's parts where they are" in report_lines(found)[0]
    assert "used from the next start" in report_lines(found)[-1]
    assert "Fastest on this computer, measured on" in standing_line(folder)
    assert measure("brain", folder, server=server, post=post, pause=0)["changed"] is False


def test_a_setting_belongs_to_the_computer_it_was_measured_on(folder, monkeypatch):
    monkeypatch.delenv(portable.COPY_FROM, raising=False)
    assert portable.COPY_FROM not in portable.environment(folder)    # never measured: the server's own default
    portable.save_server_settings({"copy_from_tokens": 2048, "computer": "another one, 4 threads"}, folder)
    assert portable.server_settings(folder) == {}
    portable.save_server_settings({"copy_from_tokens": "many", "computer": portable.this_computer()}, folder)
    assert portable.server_settings(folder) == {}
    portable.save_server_settings({"copy_from_tokens": 448, "computer": portable.this_computer()}, folder)
    assert portable.environment(folder)[portable.COPY_FROM] == "448"
    monkeypatch.setenv(portable.COPY_FROM, "100")                    # what the owner sets comes first
    assert portable.environment(folder)[portable.COPY_FROM] == "100"


def test_a_setting_belongs_to_the_brain_it_was_measured_with(folder, monkeypatch):
    """The name stays when the weights behind it are exchanged: a smaller build reads fastest with the copy, today's without it (28 December 2026)."""
    monkeypatch.delenv(portable.COPY_FROM, raising=False)

    def install(digest: str) -> None:
        place = portable.manifest_candidates(portable.models_dir(folder), "brain")[0]
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_text(json.dumps({"layers": [{"mediaType": "application/vnd.ollama.image.params", "digest": "sha256:p"},
                                                {"mediaType": "application/vnd.ollama.image.model", "digest": digest}]}), encoding="utf-8")

    server, post, _asked = _servers({ALWAYS: COPYING, NEVER: IN_PLACE})
    install("sha256:one")
    assert measure("brain", folder, server=server, post=post, pause=0)["weights"] == "sha256:one" and portable.server_settings(folder)
    install("sha256:two")
    assert portable.server_settings(folder) == {} and "since it was exchanged" in standing_line(folder)
    install("sha256:one")
    assert portable.server_settings(folder) and "Fastest on this computer" in standing_line(folder)


def test_a_measurement_that_was_disturbed_changes_nothing(folder):
    server, post, _asked = _servers({ALWAYS: COPYING, NEVER: IN_PLACE})
    with pytest.raises(RuntimeError, match="was used while I measured"):
        measure("brain", folder, server=server, post=post, pause=0, disturbed=lambda: True)
    assert not (folder / portable.SERVER_SETTINGS).exists()


def test_without_hayats_own_server_there_is_nothing_to_set(folder):
    with pytest.raises(RuntimeError, match="not in its folder"):
        measure("brain", folder)
    runtime = SimpleNamespace(model=SimpleNamespace(name="ollama", model="brain", base_url="http://localhost:11434"))
    with pytest.raises(RuntimeError, match="not using the model server in its own folder"):
        server_tuning.measure_here(runtime)


def test_the_servers_memory_of_old_prompts_is_limited(tmp_path, monkeypatch):
    monkeypatch.delenv("LLAMA_ARG_CACHE_RAM", raising=False)
    assert portable.environment(tmp_path)["LLAMA_ARG_CACHE_RAM"] == "2048"
    monkeypatch.setenv("LLAMA_ARG_CACHE_RAM", "4096")
    assert portable.environment(tmp_path)["LLAMA_ARG_CACHE_RAM"] == "4096"


@pytest.mark.parametrize("text", [
    "Measure how fast your brain reads on this computer", "measure your reading speed", "tune your model server for this laptop",
    "make yourself answer faster on this computer", "test your brain's reading speed",
])
def test_he_can_ask_for_it(text):
    from app.intent.router import IntentRouter

    assert direct_plan(text, [TOOL])["tool"] == TOOL
    intent = IntentRouter().route(text)
    assert intent.intent is IntentKind.ACTION and intent.entities["modality"] == "own_speed"


@pytest.mark.parametrize("text", [
    "how fast do you read?", "measure the speed of my internet", "make my laptop faster", "how can I read faster?",
    "test the brain of the operation", "can you make yourself useful on this computer?",
])
def test_other_talk_about_speed_does_not_measure(text):
    assert direct_plan(text, [TOOL]) is None


def test_a_brain_loaded_anew_is_read_to_again(monkeypatch):
    """After ten idle minutes the server drops the brain, and with it everything it had read."""
    from app.models import local, prompt_cache

    told = []
    monkeypatch.setattr(prompt_cache, "PRIMER", SimpleNamespace(reloaded=lambda url, model: told.append((url, model))))
    local._note_generation({"load_duration": 90_000_000, "eval_count": 5, "eval_duration": 1}, "brain", "http://local")
    assert not told
    local._note_generation({"load_duration": 9_400_000_000, "eval_count": 5, "eval_duration": 1}, "brain", "http://local")
    assert told == [("http://local", "brain")]


def test_the_file_says_what_was_measured(folder):
    server, post, _asked = _servers({ALWAYS: COPYING, NEVER: IN_PLACE})
    measure("brain", folder, server=server, post=post, pause=0)
    kept = json.loads((folder / portable.SERVER_SETTINGS).read_text(encoding="utf-8"))
    assert kept["computer"] == portable.this_computer() and len(kept["readings"]) == len(server_tuning.SIZES)
    assert set(kept["readings"][0]) == {"tokens", "copied_seconds", "in_place_seconds"}


def test_stop_ends_the_measurement_at_once(folder, monkeypatch):
    import threading
    import time

    import httpx

    from app.models.streaming import GenerationCancelled, cancel_scope

    stop, asked = threading.Event(), threading.Event()

    def slow(*_args, **_kwargs):
        asked.set()
        time.sleep(2)
        raise httpx.ConnectError("the server was stopped")

    monkeypatch.setattr(httpx, "post", slow)

    @contextmanager
    def server(settings, root):
        yield "http://127.0.0.1:9"

    threading.Thread(target=lambda: (asked.wait(5), stop.set()), daemon=True).start()
    began = time.monotonic()
    with cancel_scope(stop), pytest.raises(GenerationCancelled):
        measure("brain", folder, server=server, pause=0)
    assert time.monotonic() - began < 1.5 and not (folder / portable.SERVER_SETTINGS).exists()
