"""
Api Handler Of SoundCld
"""
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from functools import wraps
from typing import Iterator, List, Union

import requests

from soundcld.request_handler import (
    CollectionGetReq,
    DeleteReq,
    GetReq,
    ListGetReq,
    PostReq,
    PutReq,
)
from soundcld.resource import (
    BasicAlbumPlaylist,
    BasicComment,
    BasicTrack,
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

scriptDirectory = os.path.dirname(os.path.abspath(__file__))
confDirectory = scriptDirectory + '/data.json'
cookieDirectory = scriptDirectory + '/cookies.json'
headerDirectory = scriptDirectory + '/headers.json'


def update_cookies_after(func):
    @wraps(func)
    def wrapper(self, *args, **kwargs):
        result = func(self, *args, **kwargs)
        self._update_cookies()
        return result

    return wrapper


@dataclass
class BaseSound:
    """
    SoundCloud Core Class
    """
    auth: bool = False
    auto_id_gen: bool = True

    my_account_id: int = None
    cookies: dict = None
    headers: dict = None

    def __post_init__(self) -> None:
        self.data = {}
        oauth_key = ''
        self.__get_conf_last()
        if self.auth:
            self.__get_cookies()
            oauth_key = self.cookies['oauth_token']
        self.__get_headers(oauth_key=oauth_key)
        if self.auto_id_gen:
            if not self.data.get('client_id') or not self.is_client_id_valid():
                self.generate_client_id()
        elif not self.data.get('client_id'):
            self.generate_client_id()
        self.__set_conf_last()

    def __get_conf_last(self) -> None:
        if os.path.exists(confDirectory):
            with open(confDirectory, 'r', encoding='utf-8') as file:
                config = json.load(file)
            self.data['user_id'] = config['user_id']
            self.data['client_id'] = config['client_id']
            self.data['app_version'] = config['app_version']
        else:
            dump_json = {
                'user_id': None,
                'client_id': None,
                'app_version': None
            }
            with open(confDirectory, 'w', encoding='utf-8') as file:
                json.dump(dump_json, file, indent=4)
            self.__get_conf_last()
            print('There Is No Data File')

    def __set_conf_last(self) -> None:
        config = {
            'user_id': self.data['user_id'],
            'client_id': self.data['client_id'],
            'app_version': self.data['app_version'],
        }
        with open(confDirectory, 'w', encoding='utf-8') as file:
            json.dump(config, file, indent=4)

    def _update_cookies(self):
        cookie = {
            'moe_uuid': self.cookies['moe_uuid'],
            'oauth_token': self.cookies['oauth_token'],
            'sc_anonymous_id': self.cookies['sc_anonymous_id'],
            'datadome': self.cookies['datadome']
        }
        with open(cookieDirectory, 'w', encoding='utf-8') as file:
            json.dump(cookie, file, indent=4)

    def __get_cookies(self) -> None:
        if os.path.exists(cookieDirectory):
            with open(cookieDirectory, 'r', encoding='utf-8') as file:
                self.cookies = json.load(file)
            if self.cookies['oauth_token']:
                temp = self.cookies['oauth_token'].split('-')
                self.my_account_id = temp[2]
        else:
            dump_json = {
                'moe_uuid': None,
                'oauth_token': None,
                'sc_anonymous_id': None
            }
            with open(cookieDirectory, 'w', encoding='utf-8') as file:
                json.dump(dump_json, file, indent=4)
            self.__get_cookies()
            print('There Is No Data In Cookies File')

    def __get_headers(self, oauth_key: str) -> None:
        if os.path.exists(headerDirectory):
            to_add = ''
            if self.auth and oauth_key:
                elem = 'auth'
                to_add = f'OAuth {oauth_key}'
            else:
                elem = 'non_auth'
            with open(headerDirectory, 'r', encoding='utf-8') as file:
                self.headers = json.load(file)[elem]
            if self.auth:
                self.headers['Authorization'] = to_add
        else:
            print('There Is No Headers File')

    def _get_user(self, req: str) -> User:
        return GetReq[User](self, req, User)()

    def _get_users(self, req: str, **param) -> Iterator[User]:
        return CollectionGetReq[User](self, req, User)(**param)

    def _get_track(self, req: str) -> BasicTrack:
        return GetReq[BasicTrack](self, req, BasicTrack)()

    def _get_track_list(self, req: str, **param) -> List[BasicTrack]:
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

    def _get_searches(self, req: str, **param) -> Iterator[SearchItem]:
        if self.data.get('user_id'):
            param['user_id'] = self.data['user_id']
        return CollectionGetReq[SearchItem](self, req, SearchItem)(**param)

    def _get_reposts(self, req: str, **param) -> Iterator[StreamItem]:
        return CollectionGetReq[StreamItem](self, req, StreamItem)(**param)

    def _get_streams(self, req: str, **param) -> Iterator[RepostItem]:
        return CollectionGetReq[RepostItem](self, req, RepostItem)(**param)

    def _get_comments(self, req: str, **param) -> Iterator[Comment]:
        return CollectionGetReq[Comment](self, req, Comment)(**param)

    def _get_basic_comments(self, req: str, **param) -> Iterator[BasicComment]:
        return CollectionGetReq[BasicComment](self, req, BasicComment)(**param)

    def _get_id_list(self, req: str, **param) -> list:
        if self.is_logged_in():
            return ListGetReq[int](self, req, int)(**param)
        return ['Not Logged in']

    def _get_conversations(self, req: str, **param) -> Union[Iterator[Conversation], List[str]]:
        if self.is_logged_in():
            return CollectionGetReq[Conversation](self, req, Conversation)(**param)
        return ['Not Logged in']

    def _get_conversation_messages(self, req: str, **param) -> Union[Iterator[Message], List[str]]:
        if self.is_logged_in():
            return CollectionGetReq[Message](self, req, Message)(**param)
        return ['Not Logged in']

    def _get_web_profile_list(self, req: str) -> List[WebProfile]:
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
        """
        Gets Client ID, App Version And User ID
        """
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5'
        }
        try:
            req = requests.get('https://soundcloud.com/', headers=headers, timeout=20)
            req.raise_for_status()
        except Exception as err:
            print(f'Failed to fetch soundcloud.com: {err}')
            return False

        app_version = re.search(r'window\.__sc_version\s*=\s*["\'](\d+)["\']', req.text)
        if not app_version:
            app_version = re.search(r'"app_version"\s*:\s*["\']([^"\']+)["\']', req.text)
        if app_version:
            self.data['app_version'] = app_version.group(1)
        else:
            print('app_version not found')

        found_client_id = None
        hydration_match = re.search(r'window\.__sc_hydration\s*=\s*(\[.+?\]);</script>', req.text)
        if hydration_match:
            try:
                hydration_data = json.loads(hydration_match.group(1))
                for item in hydration_data:
                    hydratable = item.get('hydratable')
                    item_data = item.get('data')
                    if hydratable == 'apiClient' and isinstance(item_data, dict):
                        found_client_id = item_data.get('id') or item_data.get('client_id')
                    elif hydratable in ('user', 'userId', 'account') and isinstance(item_data, (int, str)):
                        self.data['user_id'] = item_data
            except Exception as err:
                print(f'Error parsing hydration data: {err}')

        if not found_client_id:
            m = re.search(r'client_id["\']?\s*[:=]\s*["\']([a-zA-Z0-9]{32})["\']', req.text)
            if m:
                found_client_id = m.group(1)

        if not found_client_id:
            asset_file = re.compile(r'src=["\'](https://a-v2\.sndcdn\.com/assets/[^"\']+\.js)["\']')
            matches = asset_file.findall(req.text)
            for script_url in reversed(matches):
                try:
                    r = requests.get(script_url, headers=headers, timeout=10)
                    if r.status_code == 200:
                        m = re.search(r'client_id["\']?\s*[:=]\s*["\']([a-zA-Z0-9]{32})["\']', r.text)
                        if m:
                            found_client_id = m.group(1)
                            break
                except Exception:
                    continue

        if not found_client_id:
            print('client_id not found')
            return False

        self.data['client_id'] = found_client_id
        if self.is_client_id_valid():
            self.__set_conf_last()
            return True
        else:
            print('Generated client_id is not valid')
            return False

    def is_client_id_valid(self) -> bool:
        """
        Checks Is Client ID valid
        """
        client_id = self.data.get('client_id')
        if not client_id:
            return False
        try:
            link = 'https://api-v2.soundcloud.com/tracks/1727047206'
            resp = requests.get(link, params={'client_id': client_id},
                                headers=self.headers, timeout=10)
            return resp.status_code == 200
        except Exception:
            return False

    def is_logged_in(self) -> bool:
        """
        Checks Do You Logged In Your Account
        {Do You Added Your Credentials To cookies.json}
        """
        if self.cookies:
            if all(self.cookies.values()):
                if os.path.exists(confDirectory):
                    time_diff = self.__valid_time_diff()
                    if 0 < time_diff < 60:
                        self.__save_validate_time()
                        return True
                link = f'https://api-v2.soundcloud.com/users/{self.my_account_id}/conversations'
                param = {
                    'limit': 10,
                    'offset': 0,
                    'linked_partitioning': 1
                }
                req = requests.get(link, params=param,
                                   cookies=self.cookies,
                                   headers=self.headers,
                                   timeout=20)
                if req.status_code == 200:
                    self.__save_validate_time()
                    return True
        return False

    def __save_validate_time(self):
        json_dict = {
            'user_id': self.data['user_id'],
            'client_id': self.data['client_id'],
            'app_version': self.data['app_version'],
            'last_validate': datetime.now().isoformat()
        }
        with open(confDirectory, 'w', encoding='utf-8') as file:
            json.dump(json_dict, file, indent=4)

    @staticmethod
    def __valid_time_diff() -> float:
        with open(confDirectory, 'r', encoding='utf-8') as file:
            loaded_json = json.load(file)
            if 'last_validate' in loaded_json.keys():
                try:
                    saved_time = datetime.fromisoformat(loaded_json['last_validate'])
                except ValueError:
                    return -1
            else:
                return -1
        return (datetime.now() - saved_time).total_seconds()
