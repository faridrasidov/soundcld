from urllib.parse import parse_qs, urlsplit

import pytest
from requests import Request, Timeout
from requests.exceptions import JSONDecodeError
from requests.utils import DEFAULT_ACCEPT_ENCODING

from soundcld import SoundCloud
from soundcld.errors import (
    SoundCloudHTTPError,
    SoundCloudPaginationError,
    SoundCloudResponseError,
    SoundCloudTransportError,
)


def test_search_follows_relative_continuations_after_empty_pages(http, response, user_payload):
    http.side_effect = [
        response(payload={"collection": [], "next_href": "?cursor=empty"}),
        response(payload={"collection": [], "next_href": "?cursor=results"}),
        response(payload={"collection": [user_payload]}),
    ]
    client = SoundCloud(auto_id_gen=False)

    results = client.get_search_all("artist", limit=1)
    http.assert_not_called()
    assert [item.id for item in results] == [42]
    _, first_cursor, second_cursor = (call.args[0].url for call in http.call_args_list)
    assert first_cursor == "https://api-v2.soundcloud.com/search?cursor=empty"
    assert second_cursor == "https://api-v2.soundcloud.com/search?cursor=results"


def test_repeated_continuation_does_not_request_the_page_again(http, response, user_payload):
    http.side_effect = [
        response(payload={"collection": [user_payload], "next_href": "?cursor=page-two"}),
        response(payload={
            "collection": [],
            "next_href": "https://API-V2.soundcloud.com:443/search?client_id=rotated&cursor=page-two",
        }),
    ]
    client = SoundCloud(auto_id_gen=False)

    assert [item.id for item in client.get_search_all("artist")] == [42]
    assert http.call_count == 2


@pytest.mark.parametrize("next_href", [
    "https://example.invalid/anything",
    "http://api-v2.soundcloud.com/search",
    "https://api-v2.soundcloud.com:8443/search",
    "https://user@api-v2.soundcloud.com/search",
])
def test_authenticated_continuations_stay_on_the_https_api(account, http, response, user_payload, next_href):
    account.strict_reads = True
    http.side_effect = [response(payload={"collection": [user_payload], "next_href": next_href})]

    items = account.get_search_all("artist")
    assert next(items).id == 42
    with pytest.raises(SoundCloudPaginationError):
        next(items)

    http.assert_called_once()
    assert http.call_args.args[0].headers["Authorization"] == "OAuth test-oauth-42"


@pytest.mark.parametrize("destination", ["/tracks/702", "https://example.invalid/tracks/702"])
def test_redirect_checks_destination_before_forwarding_session(
    account, http, response, track_payload, destination
):
    redirected = response(302)
    redirected.url = "https://api-v2.soundcloud.com/tracks/701"
    redirected.request = Request("GET", redirected.url).prepare()
    redirected.headers["Location"] = destination
    http.side_effect = [redirected, response(payload=dict(track_payload, id=702))]
    account.strict_reads = True

    if destination.startswith("/"):
        assert account.get_track(701).id == 702
        assert http.call_count == 2
        last_request = http.call_args.args[0]
        assert urlsplit(last_request.url).path == "/tracks/702"
        assert last_request.headers["Authorization"] == "OAuth test-oauth-42"
        assert "datadome=test-datadome" in last_request.headers["Cookie"]
    else:
        with pytest.raises(SoundCloudPaginationError):
            account.get_track(701)
        http.assert_called_once()


def test_strict_reads_distinguish_http_errors_from_empty_results(http, response):
    http.side_effect = [response(204), response(404), response(404)]
    strict = SoundCloud(auto_id_gen=False, strict_reads=True)
    compatible = SoundCloud(auto_id_gen=False)

    assert list(strict.get_search_all("artist")) == []
    with pytest.raises(SoundCloudHTTPError) as failure:
        strict.get_track(701)
    assert failure.value.status_code == 404
    assert compatible.get_track(701) is None


def test_strict_reads_classify_transport_and_json_failures(http, response):
    http.side_effect = [Timeout(), response(html="not JSON"), Timeout(), response(html="not JSON")]
    strict = SoundCloud(auto_id_gen=False, strict_reads=True)
    compatible = SoundCloud(auto_id_gen=False)

    with pytest.raises(SoundCloudTransportError):
        strict.get_track(701)
    with pytest.raises(SoundCloudResponseError):
        strict.get_track(701)
    with pytest.raises(Timeout):
        compatible.get_track(701)
    with pytest.raises(JSONDecodeError):
        compatible.get_track(701)


def test_tag_uses_one_path_segment_and_omits_absent_query_fields(http, response):
    http.side_effect = [response(payload={"collection": []})]
    client = SoundCloud(auto_id_gen=False)
    client.data["app_version"] = None

    assert list(client.get_track_by_tag("lo/fi?mix#1")) == []

    prepared = http.call_args.args[0]
    target = urlsplit(prepared.url)
    assert target.path == "/recent-tracks/lo%2Ffi%3Fmix%231"
    assert parse_qs(target.query) == {"client_id": ["test-client"], "app_locale": ["en"]}
    assert prepared.headers["Accept-Encoding"] == DEFAULT_ACCEPT_ENCODING
