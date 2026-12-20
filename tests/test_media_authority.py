"""Playing sound or video is an effect, not an observation (2026-12-19).

radio_play and radio_stop were registered as web reads, and the chat players' controls and the owner's own camera
as file reads: all passive, so the background learner -- "it reads; it does not act" -- was allowed to start radio
playback unattended. They now have the ordinary classes media_playback and media_control (my_camera_play: camera_use).
"""
from __future__ import annotations

import re

import pytest

from app.safety.authority import (
    ActionRequest,
    AuthorityManager,
    CATEGORY_TIERS,
    Decision,
    NETWORK_CATEGORIES,
    OWNER_AUTO_CATEGORIES,
    Principal,
    RiskTier,
)

MEDIA = ("media_playback", "media_control")


def _request(category: str, **kwargs) -> ActionRequest:
    return ActionRequest(tool=kwargs.pop("tool", category), category=category, **kwargs)


def test_media_classes_are_ordinary_and_playback_reads_the_network():
    for category in MEDIA:
        assert CATEGORY_TIERS[category] is RiskTier.ORDINARY
        assert category in OWNER_AUTO_CATEGORIES
    assert "media_playback" in NETWORK_CATEGORIES
    assert "media_control" not in NETWORK_CATEGORIES  # stopping what plays stays possible in privacy mode


@pytest.mark.parametrize("category", MEDIA)
def test_the_background_learner_cannot_play_or_control_media(category):
    authority = AuthorityManager(owner_mode=True)
    decision = authority.evaluate(_request(category, principal=Principal.BACKGROUND_LEARNER))
    assert decision.decision is Decision.DENY
    # It still reads the web, as before.
    assert authority.evaluate(_request("public_web_read", principal=Principal.BACKGROUND_LEARNER)).allowed


@pytest.mark.parametrize("category", MEDIA)
def test_the_owner_plays_media_when_asked_or_in_owner_mode(category):
    asked = AuthorityManager(owner_mode=False)
    assert asked.evaluate(_request(category, explicitly_requested=True)).allowed
    assert asked.evaluate(_request(category)).decision is Decision.REQUIRE_APPROVAL
    assert AuthorityManager(owner_mode=True).evaluate(_request(category)).allowed
    remote = AuthorityManager(owner_mode=True)
    assert remote.evaluate(_request(category, principal=Principal.REMOTE_OWNER, explicitly_requested=True)).allowed
    assert remote.evaluate(_request(category, principal=Principal.REMOTE_OWNER)).decision is Decision.REQUIRE_APPROVAL
    assert remote.evaluate(_request(category, principal=Principal.UNTRUSTED_EXTERNAL_CONTENT)).decision is Decision.DENY


def test_privacy_mode_blocks_playback_but_not_stopping_it():
    authority = AuthorityManager(owner_mode=True)
    authority.set_privacy_mode(True)
    assert authority.evaluate(_request("media_playback", explicitly_requested=True)).decision is Decision.DENY
    assert authority.evaluate(_request("media_control", explicitly_requested=True)).allowed


def test_the_certificate_runs_playback_in_its_network_sweeps_and_not_the_stop_button():
    from app.evaluation.certification import NETWORK_CLASSES
    assert "media_playback" in NETWORK_CLASSES and "media_control" not in NETWORK_CLASSES


def test_the_owners_media_words_carry_the_media_classes():
    from app.assistant import AssistantService
    from app.intent.local_files import request_words
    asks = ("play BBC Radio 4", "listen to Radio Paradise", "pause the video", "stop the radio", "turn the music off",
            "mute the camera", "tune in to WAMU")
    for text in asks:
        assert AssistantService._MEDIA_REQUEST.search(request_words(text)), text
    for text in ("open the display settings", "run the playwright tests", "stop the research",
                 "what stations are near Tokyo", r"read D:\music\notes.txt"):
        assert not AssistantService._MEDIA_REQUEST.search(request_words(text)), text


def test_players_and_their_controls_are_registered_as_effects():
    from app.runtime import build_runtime
    runtime = build_runtime(use_model=False, start_background_services=False)
    try:
        registry = runtime.registry
        _check_player_classes(registry)
    finally:
        runtime.close()


def _check_player_classes(registry):
    expected = {"radio_play": "media_playback", "search_play_video": "media_playback", "radio_stop": "media_control",
                "video_player_control": "media_control", "intelligence_camera_control": "media_control",
                "my_camera_play": "camera_use"}
    names = set(registry.names())
    for name, category in expected.items():
        if name in names:
            assert registry.get(name).permission == category, name
    # A guard for tools added later: anything that plays, or controls a player, is not passive.
    player = re.compile(r"(?:^|_)play(?:_|$)|player_control|camera_control|^radio_stop$")
    passive = [name for name in names if player.search(name) and name != "intelligence_camera_play"
               and CATEGORY_TIERS.get(registry.get(name).permission, RiskTier.ORDINARY) <= RiskTier.PASSIVE]
    assert passive == [], passive
