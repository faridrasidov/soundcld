import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from urllib.parse import urlsplit

import pytest

import soundcld
from soundcld import SoundCloud


def written_playlist(http):
    return json.loads(http.call_args.args[0].body)["playlist"]


@pytest.mark.parametrize("track_ids, is_public, expected_ids, sharing", [
    (701, True, [701], "public"),
    ([701, 702, 701], False, [701, 702, 701], "private"),
])
def test_playlist_creation_accepts_flat_ids_and_nested_visibility(
    account, http, response, track_ids, is_public, expected_ids, sharing
):
    http.side_effect = [response(), response(204), response(201)]

    assert account.create_playlist("Playlist", trak_id=track_ids, is_public=is_public) is True

    prepared = http.call_args.args[0]
    assert prepared.method == "POST"
    assert urlsplit(prepared.url).path == "/playlists"
    assert json.loads(prepared.body) == {"playlist": {
        "title": "Playlist", "tracks": expected_ids, "sharing": sharing,
        "_resource_id": "f-", "_resource_type": "playlist",
    }}


def test_nested_track_ids_are_rejected_before_options(account, http, response):
    http.side_effect = [response()]

    with pytest.raises(TypeError, match="track IDs must be integers"):
        account.create_playlist("Playlist", [[701], [702]])

    http.assert_called_once()
    assert http.call_args.args[0].method == "GET"


@pytest.mark.parametrize("method, current, requested, expected", [
    ("add_track_to_playlist", [701, 702], 703, [701, 702, 703]),
    ("add_track_to_playlist", [701, 702], [702, 703], [701, 702, 702, 703]),
    ("remove_track_from_playlist", [701, 702, 701, 703], [701, 703], [702, 701]),
])
def test_track_edits_preserve_playlist_order_and_duplicate_occurrences(
    account, http, response, playlist_payload, method, current, requested, expected
):
    http.side_effect = [response(), response(payload=playlist_payload(current)), response(204), response(204)]

    assert getattr(account, method)(80, requested) is True

    assert [call.args[0].method for call in http.call_args_list] == ["GET", "GET", "OPTIONS", "PUT"]
    assert written_playlist(http) == {"tracks": expected}


def test_batch_remove_reports_all_missing_occurrences_without_mutating(account, http, response, playlist_payload):
    http.side_effect = [response(), response(payload=playlist_payload([701, 702]))]

    with pytest.raises(ValueError, match=r"missing track IDs \[701, 999\]"):
        account.remove_track_from_playlist(80, [701, 701, 999])

    assert [call.args[0].method for call in http.call_args_list] == ["GET", "GET"]


@pytest.mark.parametrize("lookup", ["missing", "truncated", "different playlist"])
@pytest.mark.parametrize("method, args, kwargs", [
    ("add_track_to_playlist", (702,), {}),
    ("remove_track_from_playlist", (701,), {}),
    ("edit_playlist_info", (), {"title": "Updated"}),
])
def test_playlist_edits_stop_on_failed_or_incomplete_lookups(
    account, http, response, playlist_payload, lookup, method, args, kwargs
):
    replies = {
        "missing": response(404),
        "truncated": response(payload=playlist_payload(track_count=3)),
        "different playlist": response(payload=playlist_payload(id=900)),
    }
    http.side_effect = [response(), replies[lookup]]

    assert getattr(account, method)(80, *args, **kwargs) is False

    assert [call.args[0].method for call in http.call_args_list] == ["GET", "GET"]


@pytest.mark.parametrize("release_type", ["album", "compilation", "single", "ep"])
def test_release_formats_retain_playlist_kind(account, http, response, playlist_payload, release_type):
    http.side_effect = [response(), response(payload=playlist_payload()), response(204), response(200)]

    assert account.edit_playlist_info(80, playlist_type=release_type, release_date="2024-01-02") is True

    payload = written_playlist(http)
    assert payload["kind"] == payload["_resource_type"] == "playlist"
    assert payload["set_type"] == release_type
    assert payload["is_album"] is True
    assert payload["release_date"] == "2024-01-02"


def test_switching_to_a_regular_playlist_does_not_require_a_release_date(account, http, response, playlist_payload):
    release = playlist_payload(set_type="album", is_album=True)
    http.side_effect = [response(), response(payload=release), response(204), response(200)]

    assert account.edit_playlist_info(80, playlist_type="playlist") is True

    payload = written_playlist(http)
    assert payload["kind"] == "playlist"
    assert payload["set_type"] is None
    assert payload["is_album"] is False
    assert payload["release_date"] is None


def test_release_type_change_keeps_the_existing_release_date(account, http, response, playlist_payload):
    original_date = "2024-01-02T00:00:00Z"
    http.side_effect = [
        response(), response(payload=playlist_payload(release_date=original_date)), response(204), response(200),
    ]

    assert account.edit_playlist_info(80, playlist_type="single") is True

    assert written_playlist(http)["release_date"] == original_date


def test_release_date_can_be_cleared_on_a_regular_playlist(account, http, response, playlist_payload):
    current = playlist_payload(release_date="2024-01-02T00:00:00Z")
    http.side_effect = [response(), response(payload=current), response(204), response(200)]

    assert account.edit_playlist_info(80, release_date="") is True

    assert written_playlist(http)["release_date"] is None


@pytest.mark.parametrize("current_type, release_date, changes", [
    (None, None, {"playlist_type": "album"}),
    ("single", "2024-01-02T00:00:00Z", {"release_date": ""}),
])
def test_release_formats_require_an_effective_date_for_type_or_date_changes(
    account, http, response, playlist_payload, current_type, release_date, changes
):
    current = playlist_payload(set_type=current_type, is_album=bool(current_type), release_date=release_date)
    http.side_effect = [response(), response(payload=current)]

    assert account.edit_playlist_info(80, **changes) is False

    assert [call.args[0].method for call in http.call_args_list] == ["GET", "GET"]


@pytest.mark.parametrize("changes, message", [
    ({"playlist_type": "other"}, "playlist_type must be"),
    ({"release_date": "2024-02-31"}, "release_date must be YYYY-MM-DD"),
    ({"release_date": "20240201"}, "release_date must be YYYY-MM-DD"),
])
def test_invalid_release_arguments_do_not_reach_playlist_endpoint(account, http, response, changes, message):
    http.side_effect = [response()]

    with pytest.raises(ValueError, match=message):
        account.edit_playlist_info(80, **changes)

    http.assert_called_once()


def test_overlapping_edits_to_one_playlist_serialize_across_clients(
    account, session_cookies, http, response, playlist_payload, monkeypatch
):
    another_client = SoundCloud(auth=True, auto_id_gen=False, cookies=session_cookies)
    first_write_started = Event()
    second_lock_requested = Event()
    allow_first_write = Event()
    original_lock = soundcld._playlist_lock
    locks = []
    tracks = [701]
    history = []

    def observe_lock(playlist_id):
        lock = original_lock(playlist_id)
        locks.append(lock)
        if len(locks) == 2:
            second_lock_requested.set()
        return lock

    def send(request, **kwargs):
        path = urlsplit(request.url).path
        if path == "/users/42/conversations":
            return response()
        assert path == "/playlists/80"
        if request.method == "GET":
            history.append(("GET", tracks.copy()))
            return response(payload=playlist_payload(tracks))
        if request.method == "OPTIONS":
            return response(204)
        assert request.method == "PUT"
        replacement = json.loads(request.body)["playlist"]["tracks"]
        if replacement[-1] == 702:
            first_write_started.set()
            assert allow_first_write.wait(timeout=5)
        tracks[:] = replacement
        history.append(("PUT", tracks.copy()))
        return response(204)

    monkeypatch.setattr(soundcld, "_playlist_lock", observe_lock)
    http.side_effect = send

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(account.add_track_to_playlist, 80, 702)
        try:
            assert first_write_started.wait(timeout=5)
            second = executor.submit(another_client.add_track_to_playlist, 80, 703)
            assert second_lock_requested.wait(timeout=5)
            assert locks[0] is locks[1]
            assert history == [("GET", [701])]
        finally:
            allow_first_write.set()
        assert first.result(timeout=5) is True
        assert second.result(timeout=5) is True

    assert history == [
        ("GET", [701]), ("PUT", [701, 702]), ("GET", [701, 702]), ("PUT", [701, 702, 703]),
    ]
