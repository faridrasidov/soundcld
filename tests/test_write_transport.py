import json
from urllib.parse import parse_qs, urlsplit

import pytest
from requests import Request, Timeout

from soundcld import api_handler
from soundcld.errors import SoundCloudCookieSaveError


def test_profile_write_keeps_fields_in_json_and_preserves_read_headers(
    account, http, response, user_payload, track_payload
):
    profile = dict(
        user_payload, description="Old profile", creator_subscriptions=[],
        creator_subscription={"product": {"id": "fixture"}}, followings_count=0,
        groups_count=0, playlist_count=0, track_count=0,
    )
    http.side_effect = [
        response(), response(payload=profile), response(204), response(), response(payload=track_payload),
    ]
    original_headers = account.headers.copy()

    assert account.change_my_profile_info(description="Café set & notes") is True
    assert account.get_track(701).id == 701

    _, _, options, mutation, next_read = (call.args[0] for call in http.call_args_list)
    assert (options.method, mutation.method, next_read.method) == ("OPTIONS", "PUT", "GET")
    assert urlsplit(options.url).path == urlsplit(mutation.url).path == "/me"
    assert options.body is None
    assert int(options.headers.get("Content-Length", 0)) == 0
    assert options.headers["Origin"] == "https://soundcloud.com"
    assert options.headers["x-datadome-clientid"] == "test-datadome"
    assert mutation.headers["x-datadome-clientid"] == "test-datadome"
    assert mutation.headers["Authorization"] == "OAuth test-oauth-42"
    assert parse_qs(urlsplit(mutation.url).query) == {
        "client_id": ["test-client"], "app_version": ["100"], "app_locale": ["en"],
    }
    assert int(mutation.headers["Content-Length"]) == len(mutation.body)
    assert json.loads(mutation.body)["description"] == "Café set & notes"
    assert "Content-Length" not in next_read.headers
    assert "x-datadome-clientid" not in next_read.headers
    assert account.headers == original_headers


def test_playlist_metadata_stays_in_the_playlist_json_envelope(account, http, response, user_payload):
    playlist = {
        "id": 80, "kind": "playlist", "title": "Old playlist", "permalink": "playlist",
        "permalink_url": "https://soundcloud.com/test-artist/sets/playlist",
        "duration": 1000, "public": False, "sharing": "private", "secret_token": "fixture-private",
        "uri": "https://api.soundcloud.com/playlists/80", "user_id": 42, "user": user_payload,
        "managed_by_feeds": False, "set_type": "", "is_album": False, "track_count": 1,
        "tracks": [{"id": 701, "kind": "track", "monetization_model": "NOT_APPLICABLE", "policy": "ALLOW"}],
    }
    http.side_effect = [response(), response(payload=playlist), response(204), response()]

    assert account.edit_playlist_info(80, title="Updated playlist") is True

    request = http.call_args.args[0]
    assert request.method == "PUT"
    assert urlsplit(request.url).path == "/playlists/80"
    assert parse_qs(urlsplit(request.url).query) == {
        "client_id": ["test-client"], "app_version": ["100"], "app_locale": ["en"],
    }
    payload = json.loads(request.body)
    assert set(payload) == {"playlist"}
    assert payload["playlist"]["title"] == "Updated playlist"
    assert payload["playlist"]["secret_token"] == "fixture-private"
    assert payload["playlist"]["tracks"] == [701]
    assert payload["playlist"]["last_modified"].endswith("Z")


@pytest.mark.parametrize("status", [403, 503])
def test_rejected_options_stops_before_mutating(account, http, response, status):
    http.side_effect = [response(), response(status)]

    assert account.create_playlist("Playlist", 701) is False

    assert [call.args[0].method for call in http.call_args_list] == ["GET", "OPTIONS"]


@pytest.mark.parametrize("status, accepted", [(204, True), (403, False)])
def test_delete_reports_the_http_outcome_and_omits_absent_client_params(account, http, response, status, accepted):
    account.data["app_version"] = None
    http.side_effect = [response(), response(200), response(status)]

    assert account.delete_playlist(701) is accepted

    _, options, mutation = (call.args[0] for call in http.call_args_list)
    assert options.method == "OPTIONS"
    assert mutation.method == "DELETE"
    url = urlsplit(mutation.url)
    assert url.path == "/playlists/701"
    assert parse_qs(url.query) == {"client_id": ["test-client"], "app_locale": ["en"]}


@pytest.mark.parametrize("redirect_method", ["OPTIONS", "POST"])
def test_write_redirect_is_not_followed(account, http, response, redirect_method):
    redirect = response(307)
    redirect.url = "https://api-v2.soundcloud.com/playlists"
    redirect.request = Request(redirect_method, redirect.url).prepare()
    redirect.headers["Location"] = "https://example.invalid/elsewhere"
    http.side_effect = [response(), redirect] if redirect_method == "OPTIONS" else [response(), response(204), redirect]

    assert account.create_playlist("Playlist", 701) is False

    requests = [call.args[0] for call in http.call_args_list]
    expected_methods = ["GET", "OPTIONS"] if redirect_method == "OPTIONS" else ["GET", "OPTIONS", "POST"]
    assert [prepared.method for prepared in requests] == expected_methods
    assert all(urlsplit(prepared.url).hostname == "api-v2.soundcloud.com" for prepared in requests)


def test_mutation_timeout_propagates_without_retry(account, http, response):
    http.side_effect = [response(), response(204), Timeout()]

    with pytest.raises(Timeout):
        account.create_playlist("Playlist", 701)

    assert [call.args[0].method for call in http.call_args_list] == ["GET", "OPTIONS", "POST"]


def test_datadome_cookie_keeps_padding_and_ignores_response_attributes(account, offline_state, http, response):
    mutation = response(204)
    mutation.headers["X-Set-Cookie"] = 'datadome="updated=="; Path=/; Secure; HttpOnly; Partitioned'
    http.side_effect = [response(), response(204), mutation]

    assert account.like_track(701) is True

    saved_cookies = json.loads((offline_state / "cookies.json").read_text(encoding="utf-8"))
    assert account.cookies["datadome"] == saved_cookies["datadome"] == "updated=="


@pytest.mark.parametrize("header", [
    "not_datadome=other; Path=/datadome",
    "not_datadome=other datadome=ignored",
    "datadome=; Max-Age=0",
    'datadome="bad;value"; Path=/',
])
def test_non_session_or_invalid_cookie_never_replaces_datadome(account, offline_state, http, response, header):
    cookie_file = offline_state / "cookies.json"
    previous = cookie_file.read_bytes()
    mutation = response(204)
    mutation.headers["X-Set-Cookie"] = header
    http.side_effect = [response(), response(204), mutation]

    assert account.like_track(701) is True

    assert account.cookies["datadome"] == "test-datadome"
    assert cookie_file.read_bytes() == previous


@pytest.mark.parametrize("status", [201, 403])
def test_cookie_save_failure_preserves_the_distinction_between_acceptance_and_rejection(
    account, offline_state, http, response, monkeypatch, status
):
    cookie_file = offline_state / "cookies.json"
    previous = cookie_file.read_bytes()
    mutation = response(status)
    mutation.headers["X-Set-Cookie"] = "datadome=refreshed==; Path=/"
    http.side_effect = [response(), response(204), mutation]

    def reject_save(*args):
        raise PermissionError("private path")

    monkeypatch.setattr(api_handler, "write_json", reject_save)

    if status == 201:
        with pytest.raises(SoundCloudCookieSaveError, match="accepted the write"):
            account.create_playlist("Playlist", 701)
    else:
        assert account.create_playlist("Playlist", 701) is False

    assert account.cookies["datadome"] == "refreshed=="
    assert cookie_file.read_bytes() == previous
    assert http.call_count == 3


def test_corrupt_cookie_file_reports_save_failure_without_overwriting_it(account, offline_state, http, response):
    cookie_file = offline_state / "cookies.json"
    cookie_file.write_text("{", encoding="utf-8")
    mutation = response(204)
    mutation.headers["X-Set-Cookie"] = "datadome=refreshed; Path=/"
    http.side_effect = [response(), response(204), mutation]

    with pytest.raises(SoundCloudCookieSaveError):
        account.like_track(701)

    assert account.cookies["datadome"] == "refreshed"
    assert cookie_file.read_text(encoding="utf-8") == "{"
