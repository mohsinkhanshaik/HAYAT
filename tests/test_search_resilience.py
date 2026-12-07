from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest

from app.research.models import SearchResult
from app.research.search import BraveSearch, SearchProviderChain, build_search_provider


def result(url):
    return SearchResult('Title', url, '', 'provider-supplied-wrong-domain')


def test_search_filters_scope_deduplicates_and_preserves_original_records():
    original = result('https://docs.example.com/page?utm_source=search')
    rows = [result('http://[malformed'), result('http://localhost/x'), result('http://10.1.2.3/x'), result('https://user:password@example.com'),
            result('https://example.com.evil.org/x'), original, result('https://docs.example.com/page'),
            result('https://example.com/other')]
    chain = SearchProviderChain([SimpleNamespace(name='fake', search=lambda *_: rows)])
    found = chain.search('topic', domains=['*.EXAMPLE.COM'])
    assert [row.domain for row in found] == ['docs.example.com', 'example.com']
    assert [row.rank for row in found] == [1, 2] and original.domain == 'provider-supplied-wrong-domain'
    assert chain.last_errors == []


def test_invalid_provider_output_does_not_prevent_fallback():
    chain = SearchProviderChain([SimpleNamespace(name='bad', search=lambda *_: [None, result('file:///secret')]),
                                SimpleNamespace(name='good', search=lambda *_: [result('https://example.com')])])
    assert chain.search('topic')[0].provider == 'good'
    assert chain.last_errors == ['bad: no usable results']


def test_concurrent_searches_keep_their_own_errors():
    barrier = Barrier(2)
    def search(query, *_):
        barrier.wait(timeout=5)
        raise RuntimeError(query)
    chain = SearchProviderChain([SimpleNamespace(name='fake', search=search)])
    def run(query):
        chain.search(query)
        barrier.wait(timeout=5)
        return chain.last_errors
    with ThreadPoolExecutor(2) as pool:
        a, b = list(pool.map(run, ['alpha', 'beta']))
    assert a == ['fake: RuntimeError: alpha'] and b == ['fake: RuntimeError: beta']
    assert not chain.last_errors


@pytest.mark.parametrize('period', ['day', 'week', 'month', 'year'])
def test_brave_is_blocked_before_any_request(monkeypatch, period):
    def get(_url, **kwargs):
        pytest.fail('A paid search request was attempted')
    monkeypatch.setattr('app.research.search.httpx.get', get)
    with pytest.raises(PermissionError, match='ZERO-COST'):
        BraveSearch('fake-key').search('topic', recency=period)


def test_explicit_free_provider_does_not_contact_other_providers(monkeypatch):
    monkeypatch.delenv('AI_SEARCH_PROVIDER', raising=False)
    monkeypatch.setenv('BRAVE_SEARCH_API_KEY', 'fake-key')
    chain = build_search_provider({'search_provider': 'bing', 'paid_search_allowed': True})
    assert [provider.name for provider in chain.providers] == ['bing_rss']


# --- A reply that is not a results page is a failure, not "nothing found" (certification, changed_schema) ---------

DDG_NO_RESULTS = (b'<form class="header__form"></form><div id="links" class="results"><div class="result results_links '
                  b'result--no-result"><div class="no-results">No results found for "x"</div></div></div>')


def _reply(content, kind="text/html"):
    import httpx

    return httpx.Response(200, headers={"content-type": kind}, content=content,
                          request=httpx.Request("GET", "https://search.example/"))


@pytest.mark.parametrize("content, kind", [
    (b'{"certification": "a changed response", "data": null}', "application/json"),
    (b'<html><body><div class="anomaly-modal">Unfortunately, bots use DuckDuckGo too.</div></body></html>', "text/html"),
    (b"<html></html>", "text/html"),
])
def test_duckduckgo_says_when_its_reply_was_not_a_results_page(monkeypatch, content, kind):
    from app.research import search

    monkeypatch.setattr(search, "_search_get", lambda url, **options: _reply(content, kind))
    with pytest.raises(ValueError, match="not a results page"):
        search.DuckDuckGoHtmlSearch().search("traffic cameras")


def test_a_real_empty_results_page_is_still_nothing_found(monkeypatch):
    from app.research import search

    monkeypatch.setattr(search, "_search_get", lambda url, **options: _reply(DDG_NO_RESULTS))
    assert search.DuckDuckGoHtmlSearch().search("traffic cameras") == []
    monkeypatch.setattr(search, "_search_get", lambda url, **options: _reply(b"<rss><channel></channel></rss>", "application/rss+xml"))
    assert search.BingRssSearch().search("traffic cameras") == []
    monkeypatch.setattr(search, "_search_get", lambda url, **options: _reply(b"<error>changed</error>", "application/xml"))
    with pytest.raises(ValueError, match="not an RSS results feed"):
        search.BingRssSearch().search("traffic cameras")


def test_searxng_needs_a_results_list(monkeypatch):
    import httpx

    from app.research import search

    monkeypatch.setattr(httpx, "get", lambda url, **options: _reply(b'{"data": null}', "application/json"))
    with pytest.raises(ValueError, match="no results list"):
        search.SearxngSearch("http://127.0.0.1:8888").search("traffic cameras")
    monkeypatch.setattr(httpx, "get", lambda url, **options: _reply(b'{"results": []}', "application/json"))
    assert search.SearxngSearch("http://127.0.0.1:8888").search("traffic cameras") == []


def test_a_chain_whose_providers_all_answered_wrongly_reached_no_search(monkeypatch):
    """Every provider answered, none with a results page: unreached(), so tools say nothing was searched."""
    from app.research import search

    monkeypatch.setattr(search, "_search_get", lambda url, **options: _reply(b'{"data": null}', "application/json"))
    chain = search.SearchProviderChain([search.DuckDuckGoHtmlSearch(), search.BingRssSearch()])
    assert chain.search("traffic cameras") == []
    assert len(search.unreached(chain.last_errors)) == 2
    monkeypatch.setattr(search, "_search_get", lambda url, **options: _reply(DDG_NO_RESULTS))
    chain = search.SearchProviderChain([search.DuckDuckGoHtmlSearch()])
    assert chain.search("traffic cameras") == [] and search.unreached(chain.last_errors) == []
