import json
import logging
from urllib.parse import parse_qs, urlsplit

import pytest
from requests import Timeout

from soundcld import SoundCloud, api_handler


def test_login_cache_expires_at_the_original_deadline(account, monkeypatch, http, response, offline_state):
    now = [10.0]
    monkeypatch.setattr(api_handler, "monotonic", lambda: now[0])
    http.side_effect = [response(), response(401)]
    source = offline_state / "data.json"
    original_cache = source.read_bytes()

    assert account.is_logged_in()
    now[0] = 45.0
    assert account.is_logged_in()
    now[0] = 69.0
    assert account.is_logged_in()
    http.assert_called_once()
    now[0] = 70.0
    assert not account.is_logged_in()
    assert http.call_count == 2
    assert source.read_bytes() == original_cache
    probe = urlsplit(http.call_args.args[0].url)
    assert probe.path == "/users/42/conversations"
    params = parse_qs(probe.query)
    assert params["client_id"] == ["test-client"]
    assert params["app_version"] == ["100"]


def test_validation_cache_is_scoped_to_the_session(account, session_cookies, http, response):
    another_account = SoundCloud(
        auth=True, auto_id_gen=False, cookies=dict(session_cookies, oauth_token="test-oauth-57")
    )
    http.side_effect = [response(), response(401)]

    assert account.is_logged_in()
    assert not another_account.is_logged_in()
    assert http.call_count == 2
    assert http.call_args.args[0].headers["Authorization"] == "OAuth test-oauth-57"


@pytest.mark.parametrize("profile_id, expected", [(42, True), (57, False)])
def test_login_can_fall_back_to_the_matching_profile(account, http, response, profile_id, expected):
    http.side_effect = [response(403), response(payload={"id": profile_id})]

    assert account.is_logged_in() is expected
    assert http.call_count == 2
    assert urlsplit(http.call_args.args[0].url).path == "/me"


def test_login_probe_timeout_fails_without_sending_the_account_request(account, http):
    http.side_effect = [Timeout()]

    assert account.get_my_liked_track_ids() == ["Not Logged in"]
    http.assert_called_once()


@pytest.mark.parametrize("method, args, suffix", [
    ("get_my_conversations_thumb", (), ""),
    ("get_my_unread_conversations", (), "/unread"),
    ("get_my_user_conversation", (57,), "/57/messages"),
])
def test_authenticated_conversation_requests_keep_their_routes(account, http, response, method, args, suffix):
    http.side_effect = [response(), response(payload={"collection": []})]

    assert list(getattr(account, method)(*args)) == []

    assert http.call_count == 2
    prepared = http.call_args.args[0]
    assert urlsplit(prepared.url).path == f"/users/42/conversations{suffix}"
    assert prepared.headers["Authorization"] == "OAuth test-oauth-42"


@pytest.mark.parametrize("override", [{"datadome": None}, {"oauth_token": "invalid"}, {"oauth_token": 42}])
def test_incomplete_or_invalid_cookies_are_rejected(offline_state, session_cookies, http, override):
    private_file = offline_state / "cookies.json"
    private_file.write_text(json.dumps(dict(session_cookies, **override)), encoding="utf-8")
    contents = private_file.read_bytes()

    client = SoundCloud(auth=True, auto_id_gen=False)

    assert not client.is_logged_in()
    assert client.my_account_id is None
    assert client.like_track(701) is False
    assert private_file.read_bytes() == contents
    http.assert_not_called()


def test_missing_cookie_file_creates_all_required_fields(offline_state, http, session_cookies):
    client = SoundCloud(auth=True, auto_id_gen=False)

    saved = json.loads((offline_state / "cookies.json").read_text(encoding="utf-8"))
    assert saved == dict.fromkeys(session_cookies)
    assert not client.is_logged_in()
    http.assert_not_called()


def test_anonymous_account_calls_skip_requests_and_cookie_writes(offline_state, http):
    client = SoundCloud(auto_id_gen=False)

    assert list(client.get_my_tracks()) == []
    assert list(client.get_my_streams()) == []
    assert list(client.get_my_reposts()) == []
    assert list(client.get_user_followings_not_followed_by_me(57)) == []
    assert client.get_my_following_ids() == ["Not Logged in"]
    assert client.get_my_user_conversation(57) == ["Not Logged in"]
    assert client.get_web_profiles(None) == []
    assert client.like_track(701) is False
    assert client.create_playlist("Playlist", 701) is False
    assert client.change_my_profile_info(city="Baku") is False
    assert client.add_track_to_playlist(10, 701) is False
    assert client.remove_track_from_playlist(10, 701) is False
    assert client.edit_playlist_info(10, title="Playlist") is False
    assert not (offline_state / "cookies.json").exists()
    http.assert_not_called()


def test_new_cookie_value_does_not_overwrite_newer_session_file(
    account, offline_state, session_cookies, http, response
):
    cookie_file = offline_state / "cookies.json"
    other_session = dict(session_cookies, oauth_token="test-oauth-57", datadome="other-session")
    cookie_file.write_text(json.dumps(other_session), encoding="utf-8")
    mutation = response(204)
    mutation.headers["x-set-cookie"] = "datadome=replacement; Path=/"
    http.side_effect = [response(), response(204), mutation]

    account.like_track(701)

    assert account.cookies["datadome"] == "replacement"
    assert json.loads(cookie_file.read_text(encoding="utf-8")) == other_session


def test_default_config_reads_legacy_files_and_saves_rotated_cookie_in_user_dir(
    monkeypatch, offline_state, session_cookies, http, response
):
    monkeypatch.delenv("SOUNDCLD_CONFIG_DIR")
    user_dir = offline_state / "user-config"
    monkeypatch.setattr(api_handler, "default_config_dir", lambda: user_dir)
    monkeypatch.setattr(api_handler, "confDirectory", str(offline_state / "data.json"))
    legacy_cookies = offline_state / "cookies.json"
    monkeypatch.setattr(api_handler, "cookieDirectory", str(legacy_cookies))
    legacy_cookies.write_text(json.dumps(session_cookies), encoding="utf-8")
    original_legacy = legacy_cookies.read_bytes()
    mutation = response(204)
    mutation.headers["x-set-cookie"] = "datadome=replacement; Path=/"
    http.side_effect = [response(), response(204), mutation]

    client = SoundCloud(auth=True, auto_id_gen=False)
    assert client.data["client_id"] == "test-client"
    client.like_track(701)

    saved = json.loads((user_dir / "cookies.json").read_text(encoding="utf-8"))
    assert saved == dict(session_cookies, datadome="replacement")
    assert legacy_cookies.read_bytes() == original_legacy
    assert not (user_dir / "data.json").exists()


def test_diagnostics_do_not_include_session_credentials_or_response_bodies(
    account, session_cookies, http, response, caplog, capsys
):
    caplog.set_level(logging.DEBUG, logger="soundcld.request_handler")
    http.side_effect = [
        response(payload={"kind": "unknown", "secret_token": "private-json"}),
        response(), response(204), response(201, payload={"secret_token": "private-write"}),
    ]

    assert account.get_resolve("https://soundcloud.com/test-artist") is None
    account.create_playlist("Playlist", 701)

    diagnostics = repr(account) + caplog.text + capsys.readouterr().out
    for protected in (*session_cookies.values(), "private-json", "private-write"):
        assert protected not in diagnostics
