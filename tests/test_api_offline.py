import json
from urllib.parse import parse_qs, urlsplit

import pytest

from soundcld import SoundCloud
from soundcld.resource import BasicTrack, BasicUser


@pytest.fixture
def account(offline_state):
    (offline_state / "cookies.json").write_text(
        json.dumps({
            "moe_uuid": "test-moe",
            "oauth_token": "test-oauth-42",
            "sc_anonymous_id": "test-anonymous",
            "datadome": "test-datadome",
        }),
        encoding="utf-8",
    )
    return SoundCloud(auth=True, auto_id_gen=False)


def test_search_loads_typed_results_lazily(http, response, user_payload, track_payload):
    next_page = "https://api-v2.soundcloud.com/search?cursor=test-next"
    http.side_effect = [
        response(payload={"collection": [user_payload], "next_href": next_page}),
        response(payload={"collection": [track_payload]}),
    ]
    client = SoundCloud(auto_id_gen=False)

    search = client.get_search_all("test artist & friends", limit=1)
    http.assert_not_called()

    artist = next(search)
    assert isinstance(artist, BasicUser)
    assert (artist.id, artist.permalink) == (42, "test-artist")
    http.assert_called_once()
    first_page = urlsplit(http.call_args.args[0].url)
    assert first_page.path == "/search"
    params = parse_qs(first_page.query)
    assert params["q"] == ["test artist & friends"]
    assert params["limit"] == ["1"]
    assert params["client_id"] == ["test-client"]

    remaining = list(search)
    assert [item.id for item in remaining] == [701]
    assert isinstance(remaining[0], BasicTrack)
    assert http.call_count == 2
    assert http.call_args.args[0].url == next_page


def test_resolve_sends_the_full_permalink(http, response, user_payload):
    http.side_effect = [response(payload=user_payload)]
    client = SoundCloud(auto_id_gen=False)

    artist = client.get_resolve("https://soundcloud.com/test-artist")

    assert isinstance(artist, BasicUser)
    assert artist.username == "Test Artist"
    http.assert_called_once()
    request = urlsplit(http.call_args.args[0].url)
    assert request.path == "/resolve"
    assert parse_qs(request.query)["url"] == ["https://soundcloud.com/test-artist"]


def test_get_tracks_sends_ids_and_builds_track_objects(http, response, track_payload):
    http.side_effect = [response(payload=[track_payload, dict(track_payload, id=702)])]
    client = SoundCloud(auto_id_gen=False)

    tracks = client.get_tracks([701, 702])

    assert [track.id for track in tracks] == [701, 702]
    assert all(isinstance(track, BasicTrack) for track in tracks)
    http.assert_called_once()
    request = urlsplit(http.call_args.args[0].url)
    assert request.path == "/tracks"
    assert parse_qs(request.query)["ids"] == ["701,702"]


def test_reading_account_likes_uses_the_configured_session(account, http, response):
    http.side_effect = [response(), response(payload={"collection": [701, 702]})]

    assert account.get_my_liked_track_ids(limit=2) == [701, 702]

    _, likes = (call.args[0] for call in http.call_args_list)
    request = urlsplit(likes.url)
    assert request.path == "/me/track_likes/ids"
    assert parse_qs(request.query)["limit"] == ["2"]
    assert likes.headers["Authorization"] == "OAuth test-oauth-42"


def test_create_playlist_sends_write_after_options(account, http, response):
    http.side_effect = [response(), response(204), response(201)]

    account.create_playlist("Test Playlist", 701)

    _, options, create = (call.args[0] for call in http.call_args_list)
    assert (options.method, create.method) == ("OPTIONS", "POST")
    assert urlsplit(options.url).path == urlsplit(create.url).path == "/playlists"
    assert create.headers["Authorization"] == "OAuth test-oauth-42"
    playlist = json.loads(create.body)["playlist"]
    assert playlist["title"] == "Test Playlist"
    assert playlist["tracks"] == [701]
