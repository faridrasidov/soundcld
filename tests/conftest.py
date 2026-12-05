import json
from unittest.mock import Mock

import pytest
from requests import Response
from requests.adapters import HTTPAdapter

from soundcld import SoundCloud


def reject_http(request, **kwargs):
    pytest.fail(f"Unexpected offline HTTP request: {request.method} {request.url}")


@pytest.fixture(autouse=True)
def offline_state(request, monkeypatch, tmp_path):
    if request.node.get_closest_marker("live"):
        return

    data_file = tmp_path / "data.json"
    data_file.write_text(
        json.dumps({"user_id": None, "client_id": "test-client", "app_version": "100"}),
        encoding="utf-8",
    )
    monkeypatch.setenv("SOUNDCLD_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(HTTPAdapter, "send", Mock(side_effect=reject_http))
    return tmp_path


@pytest.fixture
def http(monkeypatch):
    send = Mock(side_effect=reject_http)
    monkeypatch.setattr(HTTPAdapter, "send", send)
    return send


@pytest.fixture
def response():
    def build(status=200, *, payload=None, html=""):
        result = Response()
        result.status_code = status
        content = html if payload is None else json.dumps(payload)
        result._content = content.encode("utf-8")
        result._content_consumed = True
        return result

    return build


@pytest.fixture
def session_cookies():
    return {
        "moe_uuid": "test-moe",
        "oauth_token": "test-oauth-42",
        "sc_anonymous_id": "test-anonymous",
        "datadome": "test-datadome",
    }


@pytest.fixture
def account(offline_state, session_cookies):
    (offline_state / "cookies.json").write_text(json.dumps(session_cookies), encoding="utf-8")
    return SoundCloud(auth=True, auto_id_gen=False)


@pytest.fixture
def user_payload():
    return {
        "id": 42,
        "kind": "user",
        "last_modified": "2024-01-02T03:04:05Z",
        "permalink": "test-artist",
        "permalink_url": "https://soundcloud.com/test-artist",
        "uri": "https://api.soundcloud.com/users/42",
        "urn": "soundcloud:users:42",
        "username": "Test Artist",
        "verified": False,
        "badges": {"pro": False, "pro_unlimited": False, "verified": False},
    }


@pytest.fixture
def track_payload(user_payload):
    return {
        "id": 701,
        "kind": "track",
        "title": "Test Track",
        "permalink": "test-track",
        "permalink_url": "https://soundcloud.com/test-artist/test-track",
        "uri": "https://api.soundcloud.com/tracks/701",
        "urn": "soundcloud:tracks:701",
        "user_id": user_payload["id"],
        "user": user_payload,
        "duration": 1000,
        "full_duration": 1000,
        "public": True,
        "sharing": "public",
        "commentable": True,
        "downloadable": False,
        "has_downloads_left": False,
        "media": {"transcodings": []},
        "monetization_model": "NOT_APPLICABLE",
        "policy": "ALLOW",
        "state": "finished",
        "streamable": True,
        "track_authorization": "test-track-authorization",
        "waveform_url": "https://example.invalid/waveform.json",
    }


@pytest.fixture
def playlist_payload(user_payload):
    def build(track_ids=(701,), **overrides):
        return {
            "id": 80,
            "kind": "playlist",
            "title": "Old playlist",
            "description": "Old description",
            "genre": "Electronic",
            "tag_list": "old-tag",
            "permalink": "playlist",
            "permalink_url": "https://soundcloud.com/test-artist/sets/playlist",
            "duration": 1000,
            "public": True,
            "sharing": "public",
            "uri": "https://api.soundcloud.com/playlists/80",
            "user_id": user_payload["id"],
            "user": user_payload,
            "managed_by_feeds": False,
            "set_type": None,
            "is_album": False,
            "release_date": None,
            "track_count": len(track_ids),
            "tracks": [
                {"id": track_id, "kind": "track", "monetization_model": "NOT_APPLICABLE", "policy": "ALLOW"}
                for track_id in track_ids
            ],
            **overrides,
        }

    return build
