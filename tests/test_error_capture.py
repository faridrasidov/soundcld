import json
import logging

import pytest
from requests import ConnectionError as RequestsConnectionError

from soundcld import SoundCloud
from soundcld.errors import (
    SoundCloudHTTPError,
    SoundCloudResponseError,
    SoundCloudTransportError,
)


@pytest.fixture
def capturing(offline_state):
    return SoundCloud(auto_id_gen=False, capture_errors=True)


@pytest.fixture
def capturing_account(offline_state, session_cookies):
    (offline_state / "cookies.json").write_text(json.dumps(session_cookies), encoding="utf-8")
    return SoundCloud(auth=True, auto_id_gen=False, capture_errors=True)


def file_records(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def assert_no_secrets(record, *secrets):
    serialized = json.dumps(record)
    for secret in secrets:
        assert secret not in serialized


def test_capture_is_off_by_default(offline_state, http, response):
    http.side_effect = [response(500, payload={"error": "boom"})]
    client = SoundCloud(auto_id_gen=False)

    assert client.get_track(701) is None
    assert client.captured_errors == []
    assert not (offline_state / "errors.jsonl").exists()


def test_http_error_is_recorded_in_memory_and_file(offline_state, capturing, http, response):
    http.side_effect = [response(500, payload={"error": "upstream exploded"})]

    assert capturing.get_track(701) is None

    [record] = capturing.captured_errors
    assert record["kind"] == "http_status"
    assert record["method"] == "GET"
    assert record["status"] == 500
    assert "upstream exploded" in record["body"]
    assert record["url"].startswith("https://api-v2.soundcloud.com/tracks/701")
    assert record["error"]["type"] == "SoundCloudHTTPError"
    assert_no_secrets(record, "test-client", "client_id")
    assert file_records(offline_state / "errors.jsonl") == [record]


def test_strict_reads_still_raise_after_capture(capturing, http, response):
    capturing.strict_reads = True
    http.side_effect = [response(404, payload={})]

    with pytest.raises(SoundCloudHTTPError):
        capturing.get_track(701)
    assert [record["kind"] for record in capturing.captured_errors] == ["http_status"]
    assert capturing.captured_errors[0]["strict_reads"] is True


@pytest.mark.parametrize("strict", [False, True])
def test_invalid_json_is_recorded_once(capturing, http, response, strict):
    capturing.strict_reads = strict
    http.side_effect = [response(html="<html>blocked</html>")]

    with pytest.raises(SoundCloudResponseError if strict else ValueError):
        capturing.get_track(701)
    [record] = capturing.captured_errors
    assert record["kind"] == "invalid_json"
    assert record["body"] == "<html>blocked</html>"


def test_unexpected_collection_shape_is_recorded(capturing, http, response):
    http.side_effect = [response(payload={"collection": "not a list"})]

    assert list(capturing.get_search_all("artist")) == []
    [record] = capturing.captured_errors
    assert record["kind"] == "unexpected_shape"
    assert json.loads(record["data"]) == {"collection": "not a list"}


def test_undecodable_item_is_recorded_and_skipped(capturing, http, response, user_payload):
    http.side_effect = [response(payload={"collection": [{"kind": "user", "id": "broken"}, user_payload]})]

    assert [item.id for item in capturing.get_search_all("artist")] == [42]
    [record] = capturing.captured_errors
    assert record["kind"] == "decode_failed"
    assert json.loads(record["data"]) == {"kind": "user", "id": "broken"}
    assert record["detail"].startswith("expected ")


def test_untrusted_continuation_is_recorded(capturing, http, response, user_payload):
    next_href = "https://example.invalid/search?client_id=test-client"
    http.side_effect = [response(payload={"collection": [user_payload], "next_href": next_href})]

    assert [item.id for item in capturing.get_search_all("artist")] == [42]
    [record] = capturing.captured_errors
    assert record["kind"] == "pagination"
    assert "example.invalid" in record["detail"]
    assert_no_secrets(record, "test-client")


def test_repeated_page_is_recorded_as_pagination(capturing, http, response, user_payload):
    http.side_effect = [
        response(payload={"collection": [user_payload], "next_href": "?cursor=again"}),
        response(payload={"collection": [], "next_href": "?cursor=again"}),
    ]

    list(capturing.get_search_all("artist"))
    assert [record["kind"] for record in capturing.captured_errors] == ["pagination"]


@pytest.mark.parametrize("strict", [False, True])
def test_transport_failure_is_recorded_once(capturing, http, strict):
    capturing.strict_reads = strict
    http.side_effect = [RequestsConnectionError("refused for /tracks/701?client_id=test-client")]

    with pytest.raises(SoundCloudTransportError if strict else RequestsConnectionError):
        capturing.get_track(701)
    [record] = capturing.captured_errors
    assert record["kind"] == "transport"
    assert "status" not in record
    assert_no_secrets(record, "test-client")


def test_rejected_write_is_recorded_without_session_data(capturing_account, http, response, session_cookies):
    rejected = response(403, payload={"error": "nope"})
    rejected.headers["x-set-cookie"] = "datadome=test-new-datadome; Path=/"
    rejected.headers["Content-Type"] = "application/json"
    http.side_effect = [response(), response(200), rejected]

    assert capturing_account.like_track(701) is False

    [record] = capturing_account.captured_errors
    assert (record["kind"], record["method"], record["status"]) == ("write_rejected", "PUT", 403)
    assert record["headers"] == {"content-type": "application/json"}
    assert_no_secrets(record, *session_cookies.values(), "test-new-datadome", "Authorization", "test-client")


def test_rejected_options_is_recorded(capturing_account, http, response):
    http.side_effect = [response(), response(405)]

    assert capturing_account.like_track(701) is False
    [record] = capturing_account.captured_errors
    assert (record["kind"], record["method"], record["status"]) == ("options_rejected", "OPTIONS", 405)


def test_capture_limit_bounds_memory_but_not_file(offline_state, http, response):
    client = SoundCloud(auto_id_gen=False, capture_errors=True, capture_limit=2)
    http.side_effect = [response(500, payload={}) for _ in range(3)]

    for track_id in (1, 2, 3):
        client.get_track(track_id)

    assert [record["url"].split("?")[0][-1] for record in client.captured_errors] == ["2", "3"]
    assert len(file_records(offline_state / "errors.jsonl")) == 3
    client.clear_captured_errors()
    assert client.captured_errors == []


def test_custom_path_and_environment_variable(offline_state, monkeypatch, http, response):
    custom = offline_state / "nested" / "capture.jsonl"
    monkeypatch.setenv("SOUNDCLD_CAPTURE_ERRORS", str(custom))
    client = SoundCloud(auto_id_gen=False)
    http.side_effect = [response(500, payload={})]

    client.get_track(701)
    assert len(file_records(custom)) == 1

    monkeypatch.setenv("SOUNDCLD_CAPTURE_ERRORS", "1")
    assert SoundCloud(auto_id_gen=False)._capture.path == offline_state / "errors.jsonl"
    assert SoundCloud(auto_id_gen=False, capture_errors=False).captured_errors == []
    assert SoundCloud(auto_id_gen=False, capture_errors=False)._capture is None


def test_unwritable_capture_file_keeps_the_call_working(offline_state, http, response, caplog):
    blocker = offline_state / "blocker"
    blocker.write_text("", encoding="utf-8")
    client = SoundCloud(auto_id_gen=False, capture_errors=blocker / "errors.jsonl")
    http.side_effect = [response(500, payload={})]

    with caplog.at_level(logging.WARNING):
        assert client.get_track(701) is None
    assert len(client.captured_errors) == 1
    assert "Could not write the SoundCld error capture file" in caplog.text


def test_large_bodies_are_truncated(capturing, http, response):
    http.side_effect = [response(500, html="x" * 20000)]

    capturing.get_track(701)
    [record] = capturing.captured_errors
    assert len(record["body"]) == 8192
    assert record["body_truncated"] is True
