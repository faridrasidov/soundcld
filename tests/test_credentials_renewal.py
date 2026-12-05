import json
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
        response(),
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
        response(),
        response(status),
        response(html=HOMEPAGE),
        response(),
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
