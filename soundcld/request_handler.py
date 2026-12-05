"""
Request Handler Of SoundCld
"""
import json
import logging
import re
import urllib.parse
from dataclasses import dataclass
from typing import Optional, Dict, Generic, TypeVar, get_origin, Union, List

import requests
from dacite import MissingValueError

from soundcld.resource import (
    PlaylistLike, TrackLike,
    AlbumPlaylist, BasicAlbumPlaylist,
    PlaylistStreamItem, PlaylistStreamRepostItem,
    TrackStreamItem, TrackStreamRepostItem,
    Track, BasicTrack,
    User, BasicUser
)

T = TypeVar('T')
logger = logging.getLogger(__name__)


def _convert_dict(data, return_type: T):
    if not data or not isinstance(data, dict):
        return None
    union = get_origin(return_type) is Union
    data_type = ''
    union_types = {
        'user': [User, BasicUser],
        'track': [Track, BasicTrack, TrackStreamItem],
        'playlist': [AlbumPlaylist, BasicAlbumPlaylist, PlaylistStreamItem],
        'like': [TrackLike, PlaylistLike],
        'playlist-repost': [PlaylistStreamRepostItem],
        'track-repost': [TrackStreamRepostItem]
    }
    try:
        if union:
            if 'kind' in data.keys():
                data_type = data['kind']
            if 'type' in data.keys():
                data_type = data['type']
            if data_type in union_types:
                for t in union_types[data_type]:
                    try:
                        return t.from_dict(data)
                    except MissingValueError:
                        pass
        else:
            return return_type.from_dict(data)
        raise ValueError('No matching SoundCloud resource model')
    except Exception as err:
        logger.warning('Could not decode SoundCloud response as %s (%s)', return_type, type(err).__name__)
        return None


@dataclass
class BaseReq(Generic[T]):
    """
    Core Class To Send Request To Soundcloud
    """
    base = "https://api-v2.soundcloud.com"
    resource_url = params = headers = ''
    client: T
    format_url: str

    def _call_params(self, **kwargs) -> None:
        self.resource_url = self.base + self.format_url
        self.params = kwargs
        self.params.update({
            'client_id': self.client.data.get('client_id'),
            'app_version': self.client.data.get('app_version'),
            'app_locale': 'en'
        })


@dataclass
class GetReq(BaseReq, Generic[T]):
    """
    Core Class To Send GET Request
    To Soundcloud
    """
    return_type: T

    def _load_href(self, url: str, param: Optional[Dict[str, Union[str, int]]] = None) -> Dict[str, Union[str, int]]:
        if param is None:
            param = {}
        params = urllib.parse.urlencode(param, quote_via=urllib.parse.quote) if param else None
        with requests.get(url=url, params=params, timeout=20,
                          cookies=self.client.cookies,
                          headers=self.client.headers) as req:
            if (
                req.status_code in (401, 403) and getattr(self.client, 'auto_id_gen', False)
                and getattr(self.client, 'allow_id_discovery', True)
            ):
                print(f'Credentials unauthorized or expired (HTTP {req.status_code}). Renewing client_id...')
                if self.client.generate_client_id():
                    if param:
                        param['client_id'] = self.client.data.get('client_id')
                        if self.client.data.get('app_version'):
                            param['app_version'] = self.client.data.get('app_version')
                        params = urllib.parse.urlencode(param, quote_via=urllib.parse.quote)
                    if 'client_id=' in url:
                        url = re.sub(r'client_id=[a-zA-Z0-9_-]+', f'client_id={self.client.data.get("client_id")}', url)
                    if 'app_version=' in url and self.client.data.get('app_version'):
                        url = re.sub(r'app_version=[a-zA-Z0-9_-]+', f'app_version={self.client.data.get("app_version")}', url)
                    with requests.get(url=url, params=params, timeout=20,
                                      cookies=self.client.cookies,
                                      headers=self.client.headers) as retry_req:
                        if retry_req.status_code in [200, 201]:
                            return retry_req.json()
                        req = retry_req
            if req.status_code not in [200, 201]:
                print(f'Something Went Wrong. Error {req.status_code}')
                return {}
            req.raise_for_status()
            return req.json()

    def __call__(self, **kwargs) -> Optional[T]:
        self._call_params(**kwargs)
        data = self._load_href(self.resource_url, param=self.params)
        return _convert_dict(data, self.return_type)


@dataclass
class ListGetReq(GetReq, Generic[T]):
    """
    Class To Send GET Requests Which
    Returns List Of Return Type Data.
    """

    def __call__(self, **kwargs) -> List[T]:
        self._call_params(**kwargs)
        resources = []
        data = self._load_href(self.resource_url, param=self.params)
        if not data or not isinstance(data, (dict, list)):
            return resources
        if isinstance(data, dict) and 'collection' in data:
            for ids in data['collection']:
                resources.append(ids)
        elif isinstance(data, list):
            for resource in data:
                item = _convert_dict(resource, self.return_type)
                if item is not None:
                    resources.append(item)
        elif isinstance(data, dict):
            item = _convert_dict(data, self.return_type)
            if item is not None:
                resources.append(item)
        return resources


@dataclass
class CollectionGetReq(GetReq, Generic[T]):
    """
    Class To Send GET Requests Which
    Returns Collection Of Return Type Data.
    """

    def __call__(self, **kwargs):
        self._call_params(**kwargs)
        data = self._load_href(self.resource_url, self.params)
        if not data or not isinstance(data, dict):
            return
        while 'collection' in data.keys() and data['collection']:
            for result in data['collection']:
                item = _convert_dict(result, self.return_type)
                if item is not None:
                    yield item
            if 'next_href' in data.keys() and data['next_href'] is not None:
                data = self._load_href(data['next_href'], param={})
                if not data or not isinstance(data, dict):
                    break
            else:
                break


@dataclass
class ComplexReq:
    """
    Core Class To Handle Complex
    Requests Common Functionality.
    """

    def _load_option(self, client, url, payload):
        self.complex_cookies = client.cookies
        self.complex_headers = client.headers
        self.complex_headers['Content-Length'] = '0'
        self.complex_headers['x-datadome-clientid'] = client.cookies['datadome']
        if payload:
            my_payload = json.dumps(payload)
            my_payload = my_payload.replace(': "', ':"')
            my_payload = my_payload.replace(', ', ',')
            self.complex_headers['Content-Length'] = f'{len(my_payload)}'
        with requests.options(
                url=url,
                timeout=20,
                cookies=self.complex_cookies,
                headers=self.complex_headers
        ) as req:
            if not f'{req.status_code}'.startswith('2'):
                print(f'Something Went Wrong. Can\'t Get Options.'
                      f'Error {req.status_code}')
                return {'status': 'err'}
            else:
                logger.debug('SoundCloud OPTIONS returned HTTP %s', req.status_code)
            req.raise_for_status()

    @staticmethod
    def _update_datadome(req: requests.Response, client):
        if 'x-set-cookie' in req.headers.keys():
            x_set_cookie = req.headers['x-set-cookie']
            x_set_cookie = x_set_cookie.split(';')
            for item in x_set_cookie:
                if 'datadome' in item:
                    x_set_datadome_cookie = item.split('=')[1]
                    client.cookies['datadome'] = x_set_datadome_cookie
                    break


@dataclass
class PutReq(BaseReq, ComplexReq):
    """
    Core Class To Send PUT Request
    To Soundcloud
    """

    def _load_href(
            self,
            url: str,
            param: dict,
            payload: dict
    ) -> Dict:
        params = urllib.parse.urlencode(
            param,
            quote_via=urllib.parse.quote
        )
        self._load_option(client=self.client, url=url, payload=payload)
        req = requests.put(
            url=url,
            params=params,
            json=payload,
            timeout=20,
            cookies=self.complex_cookies,
            headers=self.complex_headers
        )
        self._update_datadome(req=req, client=self.client)
        if not f'{req.status_code}'.startswith('2'):
            print(f'Something Went Wrong. Error {req.status_code}')
            return {'status': 'err'}
        logger.debug('SoundCloud PUT returned HTTP %s', req.status_code)
        req.raise_for_status()
        return {'status': 'ok'}

    def __call__(self, **kwargs):
        self._call_params(**kwargs)
        data = self._load_href(self.resource_url, self.params, kwargs)
        if data['status'] == 'ok':
            print('User Information Updated.')
        else:
            print('User Information Not Updated.')


@dataclass
class DeleteReq(BaseReq, ComplexReq):
    """
    Core Class To Send Delete Request
    To Soundcloud
    """

    def _load_href(
            self,
            url: str,
            param: dict,
            payload: dict
    ) -> Dict:
        params = urllib.parse.urlencode(
            param,
            quote_via=urllib.parse.quote
        )
        self._load_option(client=self.client, url=url, payload=payload)
        req = requests.delete(
            url=url,
            params=params,
            json=payload,
            timeout=20,
            cookies=self.complex_cookies,
            headers=self.complex_headers
        )
        self._update_datadome(req=req, client=self.client)
        if not f'{req.status_code}'.startswith('2'):
            print(f'Something Went Wrong. Error {req.status_code}')
            return {'status': 'err'}
        logger.debug('SoundCloud DELETE returned HTTP %s', req.status_code)
        req.raise_for_status()
        return {'status': 'ok'}

    def __call__(self, **kwargs):
        self._call_params(**kwargs)
        data = self._load_href(self.resource_url, self.params, kwargs)
        if data['status'] == 'ok':
            print('User Information Updated.')
        else:
            print('User Information Not Updated.')


@dataclass
class PostReq(BaseReq, ComplexReq):
    """
    Core Class To Send Post Request
    To Soundcloud
    """

    def _load_href(
            self,
            url: str,
            param: dict,
            payload: dict
    ) -> Dict:
        params = urllib.parse.urlencode(
            param,
            quote_via=urllib.parse.quote
        )
        self._load_option(client=self.client, url=url, payload=payload)
        req = requests.post(
            url=url,
            params=params,
            json=payload,
            timeout=20,
            cookies=self.complex_cookies,
            headers=self.complex_headers
        )
        self._update_datadome(req=req, client=self.client)
        if not f'{req.status_code}'.startswith('2'):
            print(f'Something Went Wrong. Error {req.status_code}')
            return {'status': 'err'}
        logger.debug('SoundCloud POST returned HTTP %s', req.status_code)
        req.raise_for_status()
        return {'status': 'ok'}

    def __call__(self, **kwargs):
        self._call_params(**kwargs)
        data = self._load_href(self.resource_url, self.params, kwargs)

        if data['status'] == 'ok':
            print('User Information Updated.')
        else:
            print('User Information Not Updated.')
