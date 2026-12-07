from urllib.parse import parse_qs, urlsplit

import pytest

from soundcld import SoundCloud
from soundcld.errors import SoundCloudResponseError
from soundcld.resource import BasicTrack, BasicUser, TrackStreamItem, TrackStreamRepostItem, WebProfile


def test_wrapped_resource_lists_return_models(http, response):
    profile = {"url": "https://example.invalid/artist", "network": "website", "title": "Artist"}
    http.side_effect = [response(payload={"collection": [profile]})]
    client = SoundCloud(auto_id_gen=False)

    result, = client.get_web_profiles(42)

    assert isinstance(result, WebProfile)
    assert result.url == profile["url"]


def test_account_id_reads_follow_continuations_only_up_to_the_limit(account, http, response):
    http.side_effect = [
        response(),
        response(payload={"collection": [701], "next_href": "?cursor=next"}),
        response(payload=[702, 703]),
    ]

    assert account.get_my_liked_track_ids(limit=2) == [701, 702]

    assert http.call_count == 3
    initial = urlsplit(http.call_args_list[1].args[0].url)
    continued = urlsplit(http.call_args_list[2].args[0].url)
    assert initial.path == continued.path == "/me/track_likes/ids"
    assert parse_qs(initial.query)["limit"] == ["2"]
    assert parse_qs(continued.query)["cursor"] == ["next"]


def test_mixed_search_tries_a_basic_model_after_full_model_type_mismatch(http, response, user_payload):
    user = dict(
        user_payload, type="unrecognized", last_modified=None,
        creator_subscriptions=[], creator_subscription={"product": {"id": "fixture"}},
        followings_count="not-an-integer", groups_count=0, playlist_count=0, track_count=0,
    )
    http.side_effect = [response(payload=[user])]
    client = SoundCloud(auto_id_gen=False, strict_reads=True)

    result, = client.get_search_all("artist")

    assert type(result) is BasicUser
    assert result.id == 42
    assert result.last_modified is None


def test_typed_search_discards_model_outside_its_requested_types(http, response, user_payload, track_payload):
    http.side_effect = [response(payload={"collection": [user_payload, track_payload]})]
    client = SoundCloud(auto_id_gen=False)

    result, = client.get_search_tracks("track")

    assert isinstance(result, BasicTrack)
    assert result.id == 701


def test_reposts_exclude_ordinary_stream_entries(http, response, user_payload, track_payload):
    stream = {"type": "track", "user": user_payload, "uuid": "stream", "track": track_payload}
    repost = dict(stream, type="track-repost", uuid="repost")
    http.side_effect = [
        response(payload={"collection": [stream, repost]}),
        response(payload={"collection": [stream, repost]}),
    ]
    client = SoundCloud(auto_id_gen=False)

    assert [type(entry) for entry in client.get_user_streams(42)] == [TrackStreamItem, TrackStreamRepostItem]
    assert [type(entry) for entry in client.get_user_reposts(42)] == [TrackStreamRepostItem]


@pytest.mark.parametrize("payload", [{"collection": None}, {"unknown": []}, {"collection": [{}]}])
def test_strict_reads_reject_malformed_collections_and_items(http, response, payload):
    http.side_effect = [response(payload=payload)]
    client = SoundCloud(auto_id_gen=False, strict_reads=True)

    with pytest.raises(SoundCloudResponseError):
        list(client.get_search_all("artist"))
