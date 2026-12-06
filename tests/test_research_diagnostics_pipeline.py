"""Deterministic end-to-end research and local recovery fault injections."""
from __future__ import annotations

import base64
import hashlib
import io
import re
import sqlite3
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest


ANIMAL = "A wild jaguar can run at up to 80 kilometers per hour over a short distance."
CAPITAL = "The capital city of Australia is Canberra, where the national parliament meets."
TECHNICAL = "The Widget 2 API returns HTTP 400 when a pagination cursor is malformed."
DISPUTED = (
    "The Rivermere reservoir filter removed 68 percent of suspended silt in the May trial.",
    "The Rivermere reservoir filter removed 90 percent of suspended silt in the May trial.",
)
DEEP = (
    "Widget 2 enables safe mode by default after a new installation.",
    "Widget 2 accepts uploads up to a maximum size of 25 MB per file.",
    "Widget 2 pagination uses the continuation cursor to select the next page.",
)
CASES = {
    "ambiguous": ("How fast is a jaguar?", "normal", (ANIMAL,)),
    "simple": ("What is the capital city of Australia?", "normal", (CAPITAL,)),
    "technical": ("What HTTP status does the Widget 2 API return for a malformed pagination cursor?", "normal", (TECHNICAL,)),
    "controversial": ("Is it true that the Rivermere reservoir filter removed suspended silt in the May trial?", "adversarial", DISPUTED),
    "deep": ("Compare Widget 2 safe mode defaults, maximum upload size and pagination behavior", "deep", DEEP),
}
PUBLISHERS = {
    "ambiguous": [
        ("https://motoring.example.test/jaguar", "Jaguar car engine speed", "Jaguar car engine horsepower increases with its racing tune."),
        ("https://wildlife.example.gov/jaguar", "Wild jaguar animal speed", ANIMAL),
    ],
    "simple": [
        ("https://information.example.gov/country", "Capital city of Australia", CAPITAL),
        ("https://media.example.test/capital", "Australia's capital city", CAPITAL),
        ("https://college.example.test/capital", "Capital city quiz", "This Capital City quiz provides games and regional geography classes."),
    ],
    "technical": [
        ("https://docs.example.test/widget/api", "Widget 2 API status and pagination cursor", TECHNICAL),
        ("https://docs.example.test/widget/api?utm_source=index", "Widget 2 API pagination", TECHNICAL),
        ("https://blog.example.test/widget", "Widget 2 API notes", "The Widget 2 API includes a console for local developers."),
    ],
    "controversial": [
        ("https://lab.example.gov/filter", "Rivermere reservoir filter trial results", DISPUTED[0]),
        ("https://municipality.example.org/filter", "Rivermere reservoir filter trial results", DISPUTED[1]),
    ],
    "deep": [
        ("https://docs.example.net/widget", "Widget 2 safe mode defaults", DEEP[0]),
        ("https://support.example.org/widget", "Widget 2 upload size", DEEP[1]),
        ("https://docs.example.com/widget", "Widget 2 pagination behavior", DEEP[2]),
    ],
}


def run_case(folder, name, *, fault=None, external_requests=True, http_limit=None):
    """Run the same transport-instrumented cases against a checkout or Git baseline."""
    from unittest.mock import patch

    from app.context_budget import estimate_tokens
    from app.models.base import ModelResponse
    from app.research.manager import ResearchManager
    from app.research.models import SearchResult
    from app.research.search import SearchProviderChain, _search_get

    query, level, expected = CASES[name]
    rows = PUBLISHERS[name]
    documents = {url.split("?")[0]: (title, statement) for url, title, statement in rows}
    queries, requests, model_calls = [], [], []

    class Index:
        name = "fixture"

        def search(self, text, limit, *args):
            _search_get("https://index.example.test/search", params={"q": text}, timeout=1)
            queries.append(text)
            return [SearchResult(title, url, statement, rank=index + 1)
                    for index, (url, title, statement) in enumerate(rows)][:limit]

    class Model:
        def generate(self, messages, **kwargs):
            content = "\n".join(f"- {item} [{index}]" for index, item in enumerate(expected, 1))
            input_tokens = sum(estimate_tokens(message.content) for message in messages)
            output_tokens = estimate_tokens(content)
            model_calls.append((input_tokens, output_tokens))
            return ModelResponse(content, "fixture", "local-fixture",
                                 usage={"prompt_tokens": input_tokens, "completion_tokens": output_tokens})

    def serve_index(url, **kwargs):
        requests.append(("index", url, 200))
        return httpx.Response(200, request=httpx.Request("GET", url))

    def serve_page(request):
        url = str(request.url).split("?")[0]
        status = (fault(request, requests) if fault is not None else None) or 200
        requests.append(("page", url, status))
        title, statement = documents[url]
        content = f"<html><head><title>{title}</title></head><body><main><p>{statement}</p></main></body></html>"
        return httpx.Response(status, text=content, headers={"content-type": "text/html"})

    settings = {"database": str(folder / "evidence.db"), "respect_robots_txt": False,
                "max_concurrency": 1, "per_domain_delay_seconds": 0, "external_requests": external_requests}
    if http_limit is not None:
        settings["max_http_requests"] = http_limit
    engine = ResearchManager(settings, Model(), SearchProviderChain([Index()]))
    engine.fetcher.client = httpx.Client(transport=httpx.MockTransport(serve_page))
    try:
        with patch("app.research.search.httpx.get", side_effect=serve_index), \
             patch.object(engine.fetcher, "validate_url", side_effect=lambda url: url):
            started = time.perf_counter()
            result = engine.research(query, level, remember=False)
            wall_ms = (time.perf_counter() - started) * 1000
    finally:
        engine.close()
    cited = {int(number) for number in re.findall(r"\[(\d+)\]", result.answer)}
    answer_body = re.split(r"\nSources:?\n", result.answer, maxsplit=1)[0]
    cited_urls = {source.final_url for index, source in enumerate(result.sources, 1) if index in cited}
    displayed = [claim for claim in result.claims if claim.text in answer_body]
    supported = {claim.text for claim in displayed
                 if any(evidence.source_url in cited_urls and evidence.excerpt == claim.text
                        and str(evidence.support_type) == "DIRECT" and evidence.source_hash in {
                            source.content_hash for source in result.sources if source.final_url == evidence.source_url}
                        for evidence in claim.evidence)}
    return result, {
        "fixture_expected_findings": len(expected),
        "fixture_findings_in_answer": sum(statement in answer_body for statement in expected),
        "displayed_claims": len(displayed),
        "displayed_claims_with_matching_citation": len(supported),
        "relevant_page_attempts": sum(kind == "page" and documents[url][1] in expected for kind, url, _ in requests),
        "all_page_attempts": sum(kind == "page" for kind, _, _ in requests),
        "duplicate_answer_sentences": sum(max(0, answer_body.count(statement) - 1) for statement in expected),
        "index_queries": len(queries),
        "http_attempts": len(requests),
        "failed_http_attempts": sum(status >= 400 for _, _, status in requests),
        "model_calls": len(model_calls),
        "fixture_model_estimated_input_tokens": sum(count[0] for count in model_calls),
        "fixture_model_estimated_output_tokens": sum(count[1] for count in model_calls),
        "wall_ms": round(wall_ms, 2),
    }


@pytest.mark.parametrize("name", CASES)
def test_answers_are_relevant_cited_and_bounded(tmp_path, name):
    result, measured = run_case(tmp_path, name)
    assert measured["fixture_findings_in_answer"] == measured["fixture_expected_findings"]
    assert measured["displayed_claims_with_matching_citation"] == measured["displayed_claims"]
    assert measured["duplicate_answer_sentences"] == 0
    assert result.metrics.http_requests == measured["http_attempts"]
    assert "calibrated confidence" not in result.answer.lower()
    if name == "ambiguous":
        assert measured["relevant_page_attempts"] == measured["all_page_attempts"] == 1
    elif name == "simple":
        assert measured["http_attempts"] == 2
    elif name == "controversial":
        assert result.metrics.claims_disputed == 2
    elif name == "technical":
        assert measured["all_page_attempts"] == 1


def test_transient_http_failure_and_physical_request_ceiling(tmp_path):
    def one_failure(request, history):
        return 503 if not any(kind == "page" for kind, _, _ in history) else 200

    recovered, metrics = run_case(tmp_path / "recovered", "simple", fault=one_failure)
    assert recovered.complete and metrics["failed_http_attempts"] == 1 and metrics["http_attempts"] == 3
    limited, metrics = run_case(tmp_path / "limited", "simple", fault=one_failure, http_limit=2)
    assert not limited.complete and metrics["http_attempts"] == 2
    local, metrics = run_case(tmp_path / "local", "simple", external_requests=False)
    assert not local.complete and metrics["http_attempts"] == 0


def test_different_pages_with_the_same_origin_cannot_corroborate():
    from app.research.claims import ClaimExtractor
    from app.research.independence import SourceIndependenceAnalyzer
    from app.research.models import SourceDocument
    from app.research.verifier import EvidenceVerifier

    sources = []
    for suffix, extra in (("net", "The site includes a photograph and a sidebar."),
                          ("org", "The newsletter includes travel information and local history.")):
        url = f"https://outlet.example.{suffix}/report"
        body = f"{CAPITAL} {extra}"
        sources.append(SourceDocument(url, url, "Report", f"outlet.example.{suffix}", body,
                                      datetime.now(UTC).isoformat(), 200, "text/html",
                                      hashlib.sha256(body.encode()).hexdigest(), len(body),
                                      metadata={"original_url": "https://publisher.example.com/report"}))
    SourceIndependenceAnalyzer().annotate(sources)
    extracted = [claim for source in sources for claim in ClaimExtractor().extract("capital of Australia", source, CAPITAL)]
    verified, _, _ = EvidenceVerifier().verify_claims(extracted, sources)
    assert len(verified) == 1 and len(verified[0].evidence) == 2
    assert len({item.independence_group for item in verified[0].evidence}) == 1
    assert all(item.claim_id == verified[0].claim_id for item in verified[0].evidence)


def test_event_writer_retries_locked_database_and_reports_permanent_loss(tmp_path, monkeypatch):
    from app.events import EventBus
    from app.execution import execution_scope

    bus = EventBus(tmp_path / "events.db")
    connect = bus._connect
    calls = 0

    @contextmanager
    def flaky():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise sqlite3.OperationalError("database is locked")
        with connect() as db:
            yield db

    @contextmanager
    def broken():
        raise sqlite3.OperationalError("disk I/O error")
        yield

    try:
        monkeypatch.setattr(bus, "_connect", flaky)
        with execution_scope(session_id="s", turn_id="t", task_id="x"):
            bus.publish("MODEL_STARTED", "brain")
        assert bus.flush()
        row, = bus.recent()
        assert (row["session_id"], row["turn_id"], row["task_id"]) == ("s", "t", "x")
        assert row["event_id"] and bus.stats()["write_retries"] == 1
        monkeypatch.setattr(bus, "_connect", broken)
        bus.publish("TURN_FAILED", "brain")
        assert not bus.flush() and bus.stats()["write_failures"] == 1
    finally:
        bus.close()


def test_investigation_requires_linked_verified_recovery(tmp_path):
    from app.events import EventBus
    from app.execution import execution_scope
    from app.failures import FailureLog
    from app.investigation import Investigator
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    bus = EventBus(tmp_path / "events.db")
    failures = FailureLog(bus)
    registry = ToolRegistry(PermissionManager({"default": "ALLOW", "permissions": {}}, tmp_path))
    registry.events, registry.failures = bus, failures

    def broken_tool():
        try:
            raise ConnectionRefusedError("fixture refused")
        except ConnectionRefusedError as error:
            raise RuntimeError("reader stopped") from error

    registry.register("failing_read", "Demonstrate causal identity.", {"type": "object"},
                      "low", "filesystem_read", broken_tool)
    started = datetime.now(UTC)
    try:
        with execution_scope(session_id="s", turn_id="one", task_id="task"):
            failed = registry.execute("failing_read")
        assert not failed.success and failed.failure_class == "DEPENDENCY_DOWN"
        other = failures.record(stage="unrelated", session_id="other")
        with execution_scope(session_id="s", turn_id="two"):
            bus.publish("TURN_COMPLETED", "voice")
        investigator = Investigator(bus.path, event_bus=bus)
        result = investigator.investigate(start=started, end=datetime.fromisoformat(other.timestamp))
        assert len(result.failures) == 1
        assert result.failures[0]["call_id"] == failed.call_id
        assert result.failures[0]["root_exception"] == "ConnectionRefusedError"
        assert result.recovery["verified_recoveries"] == 0
        record = failures.get(failed.failure_id)
        with execution_scope(session_id="s", turn_id="three"):
            failures.record_recovery(record, verified=True, evidence="Read fixture returned the expected record.")
        result = investigator.investigate(start=started, end=datetime.now(UTC) + timedelta(seconds=1))
        assert result.recovery["verified_recoveries"] == 1
    finally:
        bus.close()


def test_large_preview_is_bounded_and_preserves_original(tmp_path):
    from PIL import Image

    from app.gallery import register_gallery_tools
    from app.image_preview import MAX_PREVIEW_BYTES
    from app.safety.permissions import PermissionManager
    from app.tools.registry import ToolRegistry

    path = tmp_path / "render.bmp"
    Image.new("RGB", (4000, 4000), "#4488ff").save(path)
    original = (path.stat().st_size, path.stat().st_mtime_ns)
    assert original[0] > 32 * 1024 * 1024
    permissions = PermissionManager({"default": "ALLOW", "permissions": {}, "allowed_roots": ["."]}, tmp_path)
    registry = ToolRegistry(permissions)
    register_gallery_tools(registry, permissions, SimpleNamespace(scan=lambda _: {"clean": True}), None, None)
    result = registry.execute("image_preview", {"path": str(path)})
    assert result.success, result.error
    payload = base64.b64decode(result.output["png"], validate=True)
    assert len(payload) <= MAX_PREVIEW_BYTES
    with Image.open(io.BytesIO(payload)) as thumbnail:
        thumbnail.load()
        assert thumbnail.size == (result.output["width"], result.output["height"]) == (480, 480)
    assert original == (path.stat().st_size, path.stat().st_mtime_ns)


def test_local_path_query_never_reaches_a_provider(tmp_path):
    from app.research.manager import ResearchManager

    engine = ResearchManager({"database": str(tmp_path / "knowledge.db")},
                             search_provider=SimpleNamespace(search=lambda *_a, **_kw: pytest.fail("Outbound search")))
    try:
        with pytest.raises(PermissionError, match="without local paths"):
            engine.research(r"Search the web for the local file C:\work\private_notes.txt")
    finally:
        engine.close()


def test_agent_verifies_one_read_retry_and_never_replays_a_possible_write(tmp_path):
    from app.events import EventBus
    from app.failures import FailureLog
    from tests.test_parallel_steps import _agent, step

    bus = EventBus(tmp_path / "events.db")
    try:
        agent, clock, _, registry = _agent(tmp_path, [step("flaky_lookup", "read")])
        registry.events, registry.failures = bus, FailureLog(bus)
        outcome = agent.run("read the fixture")
        assert outcome.complete and clock.attempts["read"] == 2
        assert bus.flush()
        retry, = bus.recent(event_type="RECOVERY_VERIFIED")
        failed, = bus.recent(event_type="TOOL_FAILED")
        assert retry["task_id"] == failed["task_id"] == outcome.task_id
        assert retry["payload"]["failure_id"] == failed["payload"]["failure_id"]
        writes = []

        def partial_write(name):
            writes.append(name)
            raise TimeoutError("write acknowledgement was lost")

        writer, _, _, write_registry = _agent(tmp_path, [step("save_note", "write")])
        write_registry.get("save_note").handler = partial_write
        assert not writer.run("write the fixture").complete
        assert writes == ["write"]
    finally:
        bus.close()
