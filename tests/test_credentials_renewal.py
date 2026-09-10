import json

from soundcld import SoundCloud
from soundcld.api_handler import confDirectory


def test_expired_credentials_auto_renewal():
    # Force expired credentials into data.json
    with open(confDirectory, "w", encoding="utf-8") as f:
        json.dump({
            "user_id": None,
            "client_id": "EXPIRED_TEST_CLIENT_ID",
            "app_version": "12345"
        }, f, indent=4)

    # Instantiate client with auto_id_gen
    sc = SoundCloud()
    assert sc.data.get("client_id") != "EXPIRED_TEST_CLIENT_ID"

    # Verify updated in data.json
    with open(confDirectory, "r", encoding="utf-8") as f:
        saved = json.load(f)
    assert saved.get("client_id") == sc.data.get("client_id")

    # Verify can fetch track
    track = sc.get_track(1727047206)
    assert track is not None
    assert track.title is not None


def test_mid_flight_credential_recovery():
    sc = SoundCloud()
    original_client_id = sc.data.get("client_id")

    # Corrupt client_id to simulate token expiration
    sc.data["client_id"] = "CORRUPTED_MID_FLIGHT_ID"

    # Should recover on 401, re-fetch, and succeed
    track = sc.get_track(1727047206)
    assert track is not None
    assert track.title is not None
    assert sc.data.get("client_id") != "CORRUPTED_MID_FLIGHT_ID"
