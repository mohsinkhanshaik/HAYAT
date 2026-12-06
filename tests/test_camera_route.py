"""Public cameras may connect directly while the rest of HAYAT stays on the privacy route (the owner's choice).

Measured 2026-11-15, one request per network: 80 of 81 camera catalogs loaded directly in under a second, 30 of 81
through Tor -- Caltrans, all 25 TxDOT districts, NYC, London, Madrid, Quebec and others refused Tor exits or timed out.
"""
from types import SimpleNamespace

import pytest

from app import privacy_masks
from app.privacy_masks import ROUTE, cameras_direct, masks_request, set_cameras_direct
from app.research.fetcher import PublicFetcher


@pytest.fixture
def tor_on(monkeypatch, tmp_path):
    monkeypatch.setattr(privacy_masks, "SETTINGS_FILE", tmp_path / "privacy.json")
    before = ROUTE.proxy
    ROUTE.set("socks5://127.0.0.1:9052")
    yield
    ROUTE.set(before)


def test_the_owners_camera_choice_is_kept_beside_the_tor_setting(tmp_path, monkeypatch):
    monkeypatch.setattr(privacy_masks, "SETTINGS_FILE", tmp_path / "route.json")
    privacy_masks.SETTINGS_FILE.write_text('{"tor_for_hayat": true}', encoding="utf-8")
    assert cameras_direct() is False
    set_cameras_direct(True)
    assert cameras_direct() is True
    assert '"tor_for_hayat": true' in privacy_masks.SETTINGS_FILE.read_text(encoding="utf-8")   # untouched
    set_cameras_direct(False)
    assert cameras_direct() is False


def test_only_the_camera_fetcher_leaves_the_mask_and_only_when_the_owner_allows(tor_on):
    allowed = {"value": True}
    cameras = PublicFetcher("HAYAT-PublicIntelligence/1.0", direct=lambda: allowed["value"])
    everything_else = PublicFetcher("HAYAT-PublicIntelligence/1.0")
    assert cameras._route()[0] is None                          # direct
    assert everything_else._route()[0] == "socks5://127.0.0.1:9052"   # the rest stays on Tor
    direct_route = cameras._route()
    allowed["value"] = False
    assert cameras._route()[0] == "socks5://127.0.0.1:9052"       # the choice taken back: through Tor again
    assert cameras._route() != direct_route                      # a changed route rebuilds the connection
    with pytest.raises(PermissionError):                         # a Tor-only read is never sent direct
        allowed["value"] = True
        cameras.fetch("https://example.com/", require_tor=True)


def test_without_the_mask_the_camera_fetcher_is_an_ordinary_fetcher():
    ROUTE.set(None)
    cameras = PublicFetcher("HAYAT-PublicIntelligence/1.0", direct=lambda: True)
    assert cameras._route() == ROUTE.snapshot()


def test_camera_networks_use_the_camera_fetcher_and_a_replaced_fetcher_serves_them_too(tmp_path):
    from app.intelligence.feeds import BY_KEY
    from app.intelligence.manager import IntelligenceManager

    shared, cameras, fake = SimpleNamespace(close=lambda: None), SimpleNamespace(close=lambda: None), SimpleNamespace()
    manager = IntelligenceManager(tmp_path / "intel.db", shared, enabled=False)
    manager.camera_fetcher = cameras
    camera_feed = next(feed for key, feed in BY_KEY.items() if key.startswith("cameras_"))
    other_feed = next(feed for key, feed in BY_KEY.items() if not key.startswith("cameras"))
    assert manager._fetcher_for(camera_feed) is cameras and manager._fetcher_for(other_feed) is shared
    manager.fetcher = fake                    # a test's fake, or a replacement: it serves the cameras too
    assert manager._fetcher_for(camera_feed) is fake and manager.camera_fetcher is fake


@pytest.mark.parametrize("text,tool", [
    ("let cameras connect directly", "cameras_route_direct"),
    ("let the cameras bypass tor", "cameras_route_direct"),
    ("route cameras through tor", "cameras_route_masked"),
    ("show me cameras in Dallas", None),
])
def test_the_camera_route_is_switched_in_plain_words(text, tool):
    request = masks_request(text)
    assert (request or {}).get("tool") == tool


def test_a_camera_timeout_through_tor_names_the_switch_that_fixes_it(tor_on):
    from app.intelligence.services import ExplorationServices

    set_cameras_direct(False)
    assert "let cameras connect directly" in ExplorationServices._route_hint()
    set_cameras_direct(True)
    assert ExplorationServices._route_hint() == ""


def test_queensland_adapter_uses_publisher_stills_and_explicit_key(monkeypatch):
    from app.intelligence.feeds import BY_KEY, configured, normalize
    from app.intelligence.providers import camera_url
    feed = BY_KEY["cameras_queensland"]
    monkeypatch.delenv(feed.key_env, raising=False)
    assert not configured(feed)
    url = "https://cameras.qldtraffic.qld.gov.au/Darling_Downs/TSRC/test-2.jpg"
    rows, rejected = normalize(feed, {"features": [{"geometry": {"coordinates": [151.9, -27.5]},
        "properties": {"id": 1, "description": "Road junction", "image_url": url}}]})
    assert rejected == 0 and rows["cameras_queensland:1"]["details"]["image_url"] == url
    assert not camera_url(url.replace("qld.gov.au", "example.org"), feed.key)
    assert not camera_url(url + "?token=other", feed.key)
