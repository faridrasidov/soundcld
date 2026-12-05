import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from soundcld import SoundCloud
from soundcld.resource import BasicTrack


HOMEPAGE = (
    '<script>window.__sc_version = "200";</script>'
    '<script>window.__sc_hydration = '
    '[{"hydratable":"apiClient","data":{"id":"renewed-client"}}];</script>'
)


def test_expired_credentials_auto_renewal(offline_state, http, response, track_payload):
    http.side_effect = [
        response(401),
        response(html=HOMEPAGE),
        response(payload={"collection": []}),
        response(payload=track_payload),
    ]

    client = SoundCloud()
    track = client.get_track(701)

    assert isinstance(track, BasicTrack)
    assert (track.id, track.title) == (701, "Test Track")
    assert client.data["client_id"] == "renewed-client"
    saved = json.loads((offline_state / "data.json").read_text(encoding="utf-8"))
    assert saved["client_id"] == "renewed-client"
    assert saved["app_version"] == "200"

    initial_probe, homepage, validation, track_request = (
        call.args[0] for call in http.call_args_list
    )
    assert parse_qs(urlsplit(initial_probe.url).query)["client_id"] == ["test-client"]
    assert homepage.url == "https://soundcloud.com/"
    assert parse_qs(urlsplit(validation.url).query)["client_id"] == ["renewed-client"]
    track_url = urlsplit(track_request.url)
    assert track_url.path == "/tracks/701"
    assert parse_qs(track_url.query)["app_version"] == ["200"]


@pytest.mark.parametrize("status", [401, 403])
def test_mid_flight_credential_recovery(http, response, track_payload, status):
    http.side_effect = [
        response(payload={"collection": []}),
        response(status),
        response(html=HOMEPAGE),
        response(payload={"collection": []}),
        response(payload=track_payload),
    ]
    client = SoundCloud()

    track = client.get_track(701)

    assert isinstance(track, BasicTrack)
    assert track.id == 701
    assert http.call_count == 5
    original = urlsplit(http.call_args_list[1].args[0].url)
    retry = urlsplit(http.call_args_list[-1].args[0].url)
    assert original.path == retry.path == "/tracks/701"
    assert parse_qs(original.query)["client_id"] == ["test-client"]
    assert parse_qs(retry.query)["client_id"] == ["renewed-client"]
    assert parse_qs(retry.query)["app_version"] == ["200"]


def test_rejected_candidate_keeps_the_previous_configuration(offline_state, http, response):
    cache = offline_state / "data.json"
    previous = cache.read_bytes()
    http.side_effect = [response(401), response(html=HOMEPAGE), response(403)]

    client = SoundCloud()

    assert client.data == json.loads(previous)
    assert cache.read_bytes() == previous
    assert http.call_count == 3


def test_discovery_tries_bundles_after_an_invalid_hydration_candidate(account, http, response):
    asset = "https://a-v2.sndcdn.com/assets/test-fixture.js"
    bundled_id = "a" * 32
    http.side_effect = [
        response(html=HOMEPAGE + f'<script src="{asset}"></script>'),
        response(403),
        response(html=f'client_id:"{bundled_id}"'),
        response(payload={"collection": []}),
    ]

    assert account.generate_client_id()
    assert account.data["client_id"] == bundled_id

    _, initial_probe, bundle, final_probe = (call.args[0] for call in http.call_args_list)
    assert bundle.url == asset
    for probe, client_id in [(initial_probe, "renewed-client"), (final_probe, bundled_id)]:
        url = urlsplit(probe.url)
        assert url.path == "/search/tracks"
        assert parse_qs(url.query)["client_id"] == [client_id]
        assert parse_qs(url.query)["app_version"] == ["200"]
        assert "Authorization" not in probe.headers
        assert "Cookie" not in probe.headers


def test_strict_discovery_opt_out_uses_only_the_selected_cache(offline_state, http, response):
    selected = offline_state / "selected"
    client = SoundCloud(config_dir=selected, allow_id_discovery=False)

    assert client.data["client_id"] is None
    assert not client.generate_client_id()
    http.assert_not_called()
    assert not selected.exists()

    http.side_effect = [response(403)]
    assert client.get_track(701) is None
    http.assert_called_once()


@pytest.mark.parametrize("corrupt_cache", [False, True])
def test_discovery_bootstraps_an_empty_or_corrupt_cache(offline_state, http, response, corrupt_cache):
    cache = offline_state / "data.json"
    if corrupt_cache:
        cache.write_text("{", encoding="utf-8")
    else:
        cache.unlink()
    http.side_effect = [response(html=HOMEPAGE), response(payload={"collection": []})]

    client = SoundCloud(auto_id_gen=False)

    assert client.data["client_id"] == "renewed-client"
    assert json.loads(cache.read_text(encoding="utf-8"))["app_version"] == "200"


def test_failed_atomic_replace_keeps_the_previous_cache(offline_state, monkeypatch, http, response):
    cache = offline_state / "data.json"
    previous = cache.read_bytes()
    client = SoundCloud(auto_id_gen=False)
    http.side_effect = [response(html=HOMEPAGE), response(payload={"collection": []})]

    def reject_replace(self, target):
        raise PermissionError("file is in use")

    monkeypatch.setattr(Path, "replace", reject_replace)

    assert client.generate_client_id()
    assert client.data["client_id"] == "renewed-client"
    assert cache.read_bytes() == previous
    assert list(offline_state.iterdir()) == [cache]
