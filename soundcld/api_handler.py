"""
Api Handler Of SoundCld
"""
import json
import logging
import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import wraps
from pathlib import Path
from time import monotonic
from typing import Union

import requests

from soundcld._capture import ErrorCapture
from soundcld._credential_store import cookie_file_lock, default_config_dir, read_json, write_json
from soundcld.errors import SoundCloudCookieSaveError
from soundcld.request_handler import (
    BaseReq,
    CollectionGetReq,
    DeleteReq,
    GetReq,
    ListGetReq,
    PostReq,
    PutReq,
    client_id_rejected,
)
from soundcld.resource import (
    BasicAlbumPlaylist,
    BasicComment,
    BasicTrack,
    BasicUser,
    Comment,
    Conversation,
    Like,
    Message,
    RepostItem,
    SearchItem,
    StreamItem,
    User,
    WebProfile,
)

logger = logging.getLogger(__name__)
scriptDirectory = os.path.dirname(os.path.abspath(__file__))
confDirectory = scriptDirectory + '/data.json'
cookieDirectory = scriptDirectory + '/cookies.json'
headerDirectory = scriptDirectory + '/headers.json'
COOKIE_KEYS = ('moe_uuid', 'oauth_token', 'sc_anonymous_id', 'datadome')
CAPTURE_FILE = 'errors.jsonl'
CAPTURE_ENV = 'SOUNDCLD_CAPTURE_ERRORS'
LOGIN_CACHE_SECONDS = 60
CLIENT_ID_PATTERN = re.compile(r'client_id["\']?\s*[:=]\s*["\']([a-zA-Z0-9]{32})["\']')
ASSET_PATTERN = re.compile(r'src=["\'](https://a-v2\.sndcdn\.com/assets/[^"\']+\.js)["\']')


def update_cookies_after(func):
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        previous = (self.cookies or {}).get('datadome')
        result = func(self, *args, **kwargs)
        if (
            (self.cookies or {}).get('datadome') != previous
            and self._cookie_account_id(self.cookies or {})
        ):
            try:
                self._update_cookies(previous)
            except (OSError, ValueError):
                if result is True:
                    raise SoundCloudCookieSaveError() from None
                logger.warning('Could not save the updated SoundCld cookie after a rejected write')
        return result

    return wrapper


@dataclass
class BaseSound:
    """
    SoundCloud Core Class
    """
    auth: bool = False
    auto_id_gen: bool = True

    my_account_id: int | str | None = None
    cookies: dict | None = field(default=None, repr=False)
    headers: dict | None = field(default=None, repr=False)
    config_dir: str | Path | None = None
    allow_id_discovery: bool = True
    strict_reads: bool = False
    capture_errors: bool | str | Path | None = None
    capture_limit: int = 100

    def __post_init__(self) -> None:
        selected_dir = self.config_dir or os.environ.get('SOUNDCLD_CONFIG_DIR')
        self._use_legacy_files = not selected_dir
        self.config_dir = Path(selected_dir).expanduser() if selected_dir else default_config_dir()
        self._data_path = self.config_dir / 'data.json'
        self._cookie_path = self.config_dir / 'cookies.json'
        self._validated_session = None
        self._login_valid_until = 0.0
        self._capture = self._build_capture()
        self._load_client_data()
        self._load_cookies()
        self._load_headers()
        if self.allow_id_discovery:
            client_id = self.data['client_id']
            if not client_id or (
                self.auto_id_gen and self._probe_client_id(client_id, self.data['app_version']) is False
            ):
                self.generate_client_id()

    def _build_capture(self) -> ErrorCapture | None:
        setting = self.capture_errors
        if setting is None:
            value = os.environ.get(CAPTURE_ENV, '').strip()
            lowered = value.lower()
            if lowered in ('', '0', 'false', 'no', 'off'):
                return None
            setting = True if lowered in ('1', 'true', 'yes', 'on') else value
        if setting is True:
            return ErrorCapture(self.config_dir / CAPTURE_FILE, self.capture_limit)
        if not setting:
            return None
        return ErrorCapture(Path(setting).expanduser(), self.capture_limit)

    @property
    def captured_errors(self) -> list[dict]:
        """Recent unexpected responses recorded by the error capture mode."""
        return self._capture.records if self._capture is not None else []

    def clear_captured_errors(self) -> None:
        """Forget the in-memory records. The capture file is left unchanged."""
        if self._capture is not None:
            self._capture.clear()

    def _read_config(self, path: Path, legacy_path: str, *, strict: bool = False) -> dict | None:
        data = read_json(path, strict=strict)
        if data is None and self._use_legacy_files:
            return read_json(Path(legacy_path), strict=strict)
        return data

    def _load_client_data(self) -> None:
        saved = self._read_config(self._data_path, confDirectory) or {}
        client_id = saved.get('client_id')
        version = saved.get('app_version')
        user_id = saved.get('user_id')
        self.data = {
            'client_id': client_id if isinstance(client_id, str) and client_id.strip() else None,
            'app_version': version if type(version) in (str, int) else None,
            'user_id': user_id if type(user_id) in (str, int) else None,
        }

    @staticmethod
    def _cookie_account_id(cookies: dict) -> str | None:
        for key in COOKIE_KEYS:
            value = cookies.get(key)
            if not isinstance(value, str) or not value.strip() or not value.isascii() or not value.isprintable():
                return None
        token_parts = cookies['oauth_token'].split('-', 3)
        if len(token_parts) > 2 and token_parts[2].isascii() and token_parts[2].isdigit():
            return token_parts[2]
        return None

    def _load_cookies(self) -> None:
        self._cookies_from_disk = self.cookies is None
        self.my_account_id = None
        if not self.auth:
            self.cookies = None
            return

        cookies = self.cookies
        if self._cookies_from_disk:
            cookies = self._read_config(self._cookie_path, cookieDirectory)
        if cookies is None:
            try:
                with cookie_file_lock(self._cookie_path):
                    cookies = self._read_config(self._cookie_path, cookieDirectory)
                    if cookies is None:
                        cookies = dict.fromkeys(COOKIE_KEYS)
                        write_json(self._cookie_path, cookies)
            except OSError:
                logger.warning('Could not create SoundCld cookies.json')

        self.my_account_id = self._cookie_account_id(cookies) if isinstance(cookies, dict) else None
        self.cookies = None
        if self.my_account_id:
            self.cookies = {
                key: value for key, value in cookies.items()
                if isinstance(value, str) and value.isascii() and value.isprintable()
            }
        else:
            logger.warning('SoundCld account session is missing or incomplete')

    def _load_headers(self) -> None:
        templates = read_json(Path(headerDirectory)) or {}
        self._public_headers = templates.get('non_auth', {})
        if self.cookies:
            self.headers = dict(templates.get('auth', {}))
            self.headers['Authorization'] = f"OAuth {self.cookies['oauth_token']}"
        else:
            self.headers = self._public_headers.copy()

    def _update_cookies(self, previous_datadome: str) -> None:
        if not self._cookies_from_disk:
            return
        with cookie_file_lock(self._cookie_path):
            saved = self._read_config(self._cookie_path, cookieDirectory, strict=True) or {}
            if (
                saved.get('oauth_token') == self.cookies['oauth_token']
                and saved.get('datadome') == previous_datadome
            ):
                saved['datadome'] = self.cookies['datadome']
                write_json(self._cookie_path, saved)

    def _get_user(self, req: str) -> User:
        return GetReq[User](self, req, User)()

    def _get_users(self, req: str, **param) -> Iterator[User | BasicUser]:
        return CollectionGetReq(self, req, Union[User, BasicUser])(**param)

    def _get_track(self, req: str) -> BasicTrack:
        return GetReq[BasicTrack](self, req, BasicTrack)()

    def _get_track_list(self, req: str, **param) -> list[BasicTrack]:
        return ListGetReq[BasicTrack](self, req, BasicTrack)(**param)

    def _get_tracks(self, req: str, **param) -> Iterator[BasicTrack]:
        return CollectionGetReq[BasicTrack](self, req, BasicTrack)(**param)

    def _get_album_playlist(self, req: str) -> BasicAlbumPlaylist:
        return GetReq[BasicAlbumPlaylist](self, req, BasicAlbumPlaylist)()

    def _get_album_playlists(self, req: str) -> Iterator[BasicAlbumPlaylist]:
        return CollectionGetReq[BasicAlbumPlaylist](self, req, BasicAlbumPlaylist)()

    def _get_likes(self, req: str, **param) -> Iterator[Like]:
        return CollectionGetReq[Like](self, req, Like)(**param)

    def _get_resolve(self, resolve_link: str):
        return GetReq[SearchItem](self, '/resolve', SearchItem)(url=resolve_link)

    def _get_searches(self, req: str, return_type=SearchItem, **param) -> Iterator[SearchItem]:
        if self.data.get('user_id'):
            param['user_id'] = self.data['user_id']
        return CollectionGetReq(self, req, return_type)(**param)

    def _get_reposts(self, req: str, **param) -> Iterator[RepostItem]:
        return CollectionGetReq[RepostItem](self, req, RepostItem)(**param)

    def _get_streams(self, req: str, **param) -> Iterator[StreamItem]:
        return CollectionGetReq[StreamItem](self, req, StreamItem)(**param)

    def _get_comments(self, req: str, **param) -> Iterator[Comment]:
        return CollectionGetReq[Comment](self, req, Comment)(**param)

    def _get_basic_comments(self, req: str, **param) -> Iterator[BasicComment]:
        return CollectionGetReq[BasicComment](self, req, BasicComment)(**param)

    def _get_id_list(self, req: str, **param) -> list:
        if self.is_logged_in():
            return ListGetReq[int](self, req, int)(**param)
        return ['Not Logged in']

    def _get_conversations(self, req: str, **param) -> Iterator[Conversation] | list[str]:
        if self.is_logged_in():
            path = f'/users/{self.my_account_id}/conversations{req}'
            return CollectionGetReq[Conversation](self, path, Conversation)(**param)
        return ['Not Logged in']

    def _get_conversation_messages(self, req: str, **param) -> Iterator[Message] | list[str]:
        if self.is_logged_in():
            path = f'/users/{self.my_account_id}/conversations{req}'
            return CollectionGetReq[Message](self, path, Message)(**param)
        return ['Not Logged in']

    def _get_web_profile_list(self, req: str) -> list[WebProfile]:
        return ListGetReq[WebProfile](self, req, WebProfile)()

    @update_cookies_after
    def _post_payload(self, req: str, **payload: dict) -> bool:
        if self.is_logged_in():
            return PostReq(self, req)(**payload)
        return False

    @update_cookies_after
    def _put_payload(self, req: str, **payload: dict) -> bool:
        if self.is_logged_in():
            return PutReq(self, req)(**payload)
        return False

    @update_cookies_after
    def _delete_payload(self, req: str, **payload: dict) -> bool:
        if self.is_logged_in():
            return DeleteReq(self, req)(**payload)
        return False

    def generate_client_id(self) -> bool:
        """Discover and validate a replacement client configuration."""
        if not self.allow_id_discovery:
            return False

        headers = {
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36'
            ),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5'
        }
        try:
            with requests.get('https://soundcloud.com/', headers=headers, timeout=20) as response:
                response.raise_for_status()
                homepage = response.text
        except requests.RequestException:
            logger.warning('Could not fetch the SoundCloud homepage for client ID discovery')
            return False

        app_version = re.search(r'window\.__sc_version\s*=\s*["\'](\d+)["\']', homepage)
        if not app_version:
            app_version = re.search(r'"app_version"\s*:\s*["\']([^"\']+)["\']', homepage)
        version = app_version.group(1) if app_version else self.data['app_version']

        hydrated_ids = []
        user_id = self.data['user_id']
        hydration_match = re.search(
            r'window\.__sc_hydration\s*=\s*(\[.*?\])\s*;\s*</script>', homepage, re.DOTALL
        )
        if hydration_match:
            try:
                hydration_data = json.loads(hydration_match.group(1))
            except ValueError:
                hydration_data = []
                logger.warning('Could not parse SoundCloud homepage configuration')
            for item in hydration_data:
                if not isinstance(item, dict):
                    continue
                hydratable = item.get('hydratable')
                item_data = item.get('data')
                if hydratable == 'apiClient' and isinstance(item_data, dict):
                    candidate = item_data.get('id') or item_data.get('client_id')
                    if isinstance(candidate, str) and candidate.strip():
                        hydrated_ids.append(candidate)
                elif hydratable in ('user', 'userId', 'account') and type(item_data) in (str, int):
                    user_id = item_data

        tested_ids = set()
        for client_id in self._client_id_candidates(homepage, hydrated_ids, headers):
            if client_id in tested_ids:
                continue
            tested_ids.add(client_id)
            if self._validate_client_id(client_id, version):
                settings = {'client_id': client_id, 'app_version': version, 'user_id': user_id}
                self.data.update(settings)
                try:
                    write_json(self._data_path, settings)
                except OSError:
                    logger.warning('Could not save the validated SoundCld client configuration')
                return True

        logger.warning('Could not discover a valid SoundCloud client ID')
        return False

    @staticmethod
    def _client_id_candidates(homepage: str, hydrated_ids: list[str], headers: dict) -> Iterator[str]:
        yield from hydrated_ids
        yield from CLIENT_ID_PATTERN.findall(homepage)
        for script_url in dict.fromkeys(reversed(ASSET_PATTERN.findall(homepage))):
            try:
                with requests.get(script_url, headers=headers, timeout=10) as response:
                    bundle_ids = CLIENT_ID_PATTERN.findall(response.text) if response.status_code == 200 else []
            except requests.RequestException:
                continue
            yield from bundle_ids

    def is_client_id_valid(self) -> bool:
        """Check the client ID independently of the signed-in account."""
        return self._validate_client_id(self.data.get('client_id'), self.data.get('app_version'))

    def _validate_client_id(self, client_id: str | None, app_version: str | int | None) -> bool:
        return self._probe_client_id(client_id, app_version) is True

    def _probe_client_id(self, client_id: str | None, app_version: str | int | None) -> bool | None:
        """Return None when the anonymous check cannot establish a verdict."""
        if not client_id:
            return None
        params = {
            'client_id': client_id, 'app_locale': 'en',
            'q': 'soundcloud', 'limit': 1, 'linked_partitioning': 1,
        }
        if app_version is not None:
            params['app_version'] = app_version
        try:
            with requests.get(
                f'{BaseReq.base}/search/tracks', params=params,
                headers=self._public_headers, timeout=10, allow_redirects=False,
            ) as response:
                if response.status_code == 401 or client_id_rejected(response):
                    return False
                if response.status_code != 200:
                    return None
                result = response.json()
                if isinstance(result, dict) and isinstance(result.get('collection'), list):
                    return True
        except (requests.RequestException, ValueError):
            pass
        return None

    def is_logged_in(self) -> bool:
        """Validate this account session and cache successful checks briefly."""
        cookies = (self.cookies or {}).copy()
        account_id = self._cookie_account_id(cookies)
        if (
            not self.auth or not account_id or account_id != str(self.my_account_id)
            or self.headers.get('Authorization') != f"OAuth {cookies['oauth_token']}"
        ):
            self._validated_session = None
            return False

        session = (account_id, *(cookies[key] for key in COOKIE_KEYS))
        if self._validated_session == session and monotonic() < self._login_valid_until:
            return True

        self._validated_session = None
        if not self._probe_account(account_id, cookies):
            return False
        self._validated_session = session
        self._login_valid_until = monotonic() + LOGIN_CACHE_SECONDS
        return True

    def _probe_account(self, account_id: str, cookies: dict) -> bool:
        params = {'app_locale': 'en'}
        for key in ('client_id', 'app_version'):
            if self.data.get(key) is not None:
                params[key] = self.data[key]
        try:
            with requests.get(
                f'{BaseReq.base}/users/{account_id}/conversations',
                params=dict(params, limit=10, offset=0, linked_partitioning=1),
                cookies=cookies, headers=self.headers, timeout=10, allow_redirects=False,
            ) as response:
                if response.status_code == 200:
                    return True
                if response.status_code not in (403, 404, 405):
                    return False

            with requests.get(
                f'{BaseReq.base}/me', params=params, cookies=cookies,
                headers=self.headers, timeout=10, allow_redirects=False,
            ) as response:
                if response.status_code != 200:
                    return False
                profile = response.json()
                return isinstance(profile, dict) and str(profile.get('id')) == account_id
        except (requests.RequestException, ValueError):
            return False
