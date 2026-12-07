"""
Request Handler Of SoundCld
"""
import logging
import re
import urllib.parse
from collections.abc import Iterator
from dataclasses import dataclass
from http.cookies import CookieError, SimpleCookie
from itertools import islice
from typing import ClassVar, Generic, TypeVar, Union, get_args, get_origin

import requests
from dacite import DaciteError
from requests.structures import CaseInsensitiveDict

from soundcld.errors import (
    SoundCloudHTTPError,
    SoundCloudPaginationError,
    SoundCloudReadError,
    SoundCloudResponseError,
    SoundCloudTransportError,
)
from soundcld.resource import (
    AlbumPlaylist,
    BasicAlbumPlaylist,
    BasicTrack,
    BasicUser,
    PlaylistLike,
    PlaylistStreamItem,
    PlaylistStreamRepostItem,
    Track,
    TrackLike,
    TrackStreamItem,
    TrackStreamRepostItem,
    User,
)

T = TypeVar('T')
logger = logging.getLogger(__name__)

RESOURCE_TYPES = {
    'user': (User, BasicUser),
    'track': (Track, BasicTrack, TrackStreamItem),
    'playlist': (AlbumPlaylist, BasicAlbumPlaylist, PlaylistStreamItem),
    'album': (AlbumPlaylist, BasicAlbumPlaylist),
    'like': (TrackLike, PlaylistLike),
    'playlist-repost': (PlaylistStreamRepostItem,),
    'track-repost': (TrackStreamRepostItem,),
}
CLIENT_ID_ERROR = re.compile(
    r'\b(?:(?:invalid|expired|missing|unknown|rejected|required) (?:a )?client id'
    r'|client id (?:is )?(?:invalid|expired|missing|unknown|rejected|required))\b'
)


def _convert_resource(data, return_type: T):
    if return_type is int and type(data) is int:
        return data
    if not isinstance(data, dict) or not data or return_type is int:
        raise SoundCloudResponseError('Unexpected SoundCloud resource shape')

    candidates = (return_type,)
    if get_origin(return_type) is Union:
        allowed = get_args(return_type)
        candidates = dict.fromkeys(
            model
            for discriminator in (data.get('type'), data.get('kind'))
            if isinstance(discriminator, str)
            for model in RESOURCE_TYPES.get(discriminator, ())
            if model in allowed
        )
    for model in candidates:
        try:
            return model.from_dict(data)
        except (DaciteError, ValueError, TypeError, OverflowError):
            continue
    raise SoundCloudResponseError('No matching SoundCloud resource model')


def client_id_rejected(response: requests.Response) -> bool:
    """Recognize API errors that specifically identify the client ID."""
    if response.status_code not in (401, 403):
        return False
    try:
        payload = response.json()
    except ValueError:
        return False
    if not isinstance(payload, dict):
        return False

    details = [payload, payload.get('error')]
    if isinstance(payload.get('errors'), list):
        details.extend(payload['errors'])
    for detail in details:
        if isinstance(detail, dict):
            messages = [detail.get(key) for key in ('error', 'error_message', 'error_description', 'message', 'code')]
        else:
            messages = [detail]
        for message in messages:
            if isinstance(message, str):
                normalized = re.sub(r'[^a-z0-9]+', ' ', message.lower()).strip()
                if CLIENT_ID_ERROR.search(normalized):
                    return True
    return False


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

    def _capture(self, kind: str, method: str, url: str | None, *, error: BaseException | None = None, **details) -> None:
        """Record an unexpected response when the client enabled error capture."""
        if error is not None:
            error._soundcld_captured = True
        capture = getattr(self.client, '_capture', None)
        if capture is None:
            return
        secrets = [(getattr(self.client, 'data', None) or {}).get('client_id')]
        secrets.extend((getattr(self.client, 'cookies', None) or {}).values())
        try:
            capture.record(
                kind, method=method, url=url, error=error,
                strict=bool(getattr(self.client, 'strict_reads', False)), secrets=secrets, **details,
            )
        except Exception:  # diagnostics must never change the request outcome
            logger.warning('Could not capture the unexpected SoundCloud response', exc_info=True)


@dataclass
class GetReq(BaseReq, Generic[T]):
    """
    Core Class To Send GET Request
    To Soundcloud
    """
    return_type: T

    @staticmethod
    def _with_query(url: str, params: dict) -> str:
        parts = urllib.parse.urlsplit(url)
        supplied = urllib.parse.urlencode(
            {key: value for key, value in params.items() if value is not None},
            quote_via=urllib.parse.quote,
        )
        query = '&'.join(part for part in (parts.query, supplied) if part)
        return parts._replace(query=query).geturl()

    def _trusted_url(self, url: str, relative_to: str) -> str:
        if not isinstance(url, str) or not url or '\\' in url or any(
            character.isspace() or ord(character) < 32 for character in url
        ):
            raise SoundCloudPaginationError('Invalid SoundCloud continuation or redirect')
        api = urllib.parse.urlsplit(self.base)
        try:
            target = urllib.parse.urlsplit(urllib.parse.urljoin(relative_to, url))
            trusted = (
                target.scheme == 'https' and target.hostname == api.hostname
                and target.port in (None, 443) and target.username is None and target.password is None
            )
        except ValueError:
            raise SoundCloudPaginationError('Invalid SoundCloud continuation or redirect') from None
        if not trusted:
            raise SoundCloudPaginationError('SoundCloud continuation or redirect left the API origin')
        return target._replace(netloc=api.netloc, path=target.path or '/', fragment='').geturl()

    def _get_response(self, url: str):
        redirects = set()
        with requests.Session() as session:
            session.cookies.update(self.client.cookies or {})
            for _ in range(session.max_redirects + 1):
                url = self._trusted_url(url, self.base)
                if url in redirects:
                    raise SoundCloudPaginationError('SoundCloud API repeated a redirect')
                redirects.add(url)
                try:
                    response = session.get(url, timeout=20, allow_redirects=False, headers=self.client.headers)
                except (requests.RequestException, ValueError) as error:
                    self._capture('transport', 'GET', url, error=error)
                    if getattr(self.client, 'strict_reads', False):
                        transport_error = SoundCloudTransportError('Could not complete the SoundCloud request')
                        transport_error._soundcld_captured = True
                        raise transport_error from None
                    raise
                if not response.is_redirect:
                    return response, url
                with response:
                    url = self._trusted_url(response.headers['Location'], url)
        raise SoundCloudPaginationError('SoundCloud API exceeded the redirect limit')

    def _should_renew(self, response: requests.Response, url: str) -> bool:
        if (
            response.status_code not in (401, 403)
            or not getattr(self.client, 'auto_id_gen', False)
            or not getattr(self.client, 'allow_id_discovery', True)
        ):
            return False
        if client_id_rejected(response):
            return True
        params = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        client_id = params.get('client_id', [self.client.data.get('client_id')])[0]
        app_version = params.get('app_version', [self.client.data.get('app_version')])[0]
        return self.client._probe_client_id(client_id, app_version) is False

    def _load_href(self, url: str):
        response, response_url = self._get_response(url)
        with response:
            if not self._should_renew(response, response_url) or not self.client.generate_client_id():
                return self._response_json(response, response_url), response_url

        parts = urllib.parse.urlsplit(response_url)
        query = '&'.join(
            part for part in parts.query.split('&') if part
            and urllib.parse.unquote_plus(part.partition('=')[0]) not in ('client_id', 'app_version')
        )
        retry_url = self._with_query(
            parts._replace(query=query).geturl(),
            {key: self.client.data.get(key) for key in ('client_id', 'app_version')},
        )
        response, response_url = self._get_response(retry_url)
        with response:
            return self._response_json(response, response_url), response_url

    def _response_json(self, response: requests.Response, url: str | None = None):
        if response.status_code == 204:
            return None
        if response.status_code not in (200, 201):
            error = SoundCloudHTTPError(response.status_code)
            self._capture('http_status', 'GET', url, response=response, error=error)
            raise error
        try:
            return response.json()
        except ValueError as decode_error:
            self._capture('invalid_json', 'GET', url, response=response, error=decode_error)
            if getattr(self.client, 'strict_reads', False):
                error = SoundCloudResponseError('SoundCloud returned invalid JSON')
                error._soundcld_captured = True
                raise error from None
            raise

    def _report_read_error(self, error: SoundCloudReadError, url: str | None = None) -> None:
        if not getattr(error, '_soundcld_captured', False):
            kind = 'pagination' if isinstance(error, SoundCloudPaginationError) else 'unexpected_shape'
            self._capture(kind, 'GET', url or self.resource_url, error=error)
        if getattr(self.client, 'strict_reads', False):
            raise error
        logger.warning('%s', error)

    def _decode_item(self, data):
        try:
            return _convert_resource(data, self.return_type)
        except SoundCloudResponseError as error:
            self._capture(
                'decode_failed', 'GET', getattr(self, '_current_url', None) or self.resource_url,
                error=error, data=data, detail=f'expected {getattr(self.return_type, "__name__", self.return_type)}',
            )
            self._report_read_error(error)
            return None

    @staticmethod
    def _page_items(data, singleton: bool):
        if data is None or isinstance(data, list):
            return data or [], None
        if isinstance(data, dict):
            if isinstance(data.get('collection'), list):
                return data['collection'], data.get('next_href')
            if singleton and 'collection' not in data:
                return [data], None
        raise SoundCloudResponseError('Unexpected SoundCloud collection shape')

    @staticmethod
    def _page_key(url: str):
        parts = urllib.parse.urlsplit(url)
        params = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        return parts.path, tuple(sorted(
            pair for pair in params if pair[0] not in ('client_id', 'app_version', 'app_locale')
        ))

    def _iter_items(self, *, follow_pages: bool, singleton: bool = False) -> Iterator[T]:
        seen = set()
        url = self._with_query(self.resource_url, self.params)
        try:
            while True:
                requested_page = self._page_key(url)
                if requested_page in seen:
                    raise SoundCloudPaginationError('SoundCloud API repeated a continuation')
                self._current_url = url
                data, response_url = self._load_href(url)
                self._current_url = response_url
                returned_page = self._page_key(response_url)
                if returned_page in seen:
                    raise SoundCloudPaginationError('SoundCloud API repeated a page')
                seen.update((requested_page, returned_page))
                try:
                    items, next_href = self._page_items(data, singleton)
                except SoundCloudResponseError as error:
                    self._capture('unexpected_shape', 'GET', response_url, error=error, data=data)
                    raise
                for raw_item in items:
                    item = self._decode_item(raw_item)
                    if item is not None:
                        yield item
                if not follow_pages or next_href is None or next_href == '':
                    break
                try:
                    url = self._trusted_url(next_href, response_url)
                except SoundCloudPaginationError as error:
                    self._capture(
                        'pagination', 'GET', response_url, error=error, detail=f'next_href: {next_href!r}',
                    )
                    raise
        except SoundCloudReadError as error:
            self._report_read_error(error, getattr(self, '_current_url', None))

    def __call__(self, **kwargs) -> T | None:
        self._call_params(**kwargs)
        self._current_url = self._with_query(self.resource_url, self.params)
        try:
            data, _ = self._load_href(self._current_url)
        except SoundCloudReadError as error:
            self._report_read_error(error, self._current_url)
            return None
        return self._decode_item(data) if data is not None else None


@dataclass
class ListGetReq(GetReq, Generic[T]):
    """
    Class To Send GET Requests Which
    Returns List Of Return Type Data.
    """

    def __call__(self, **kwargs) -> list[T]:
        self._call_params(**kwargs)
        is_id_list = self.return_type is int
        items = self._iter_items(follow_pages=is_id_list, singleton=True)
        limit = self.params.get('limit')
        if is_id_list and type(limit) is int and limit >= 0:
            items = islice(items, limit)
        return list(items)


@dataclass
class CollectionGetReq(GetReq, Generic[T]):
    """
    Class To Send GET Requests Which
    Returns Collection Of Return Type Data.
    """

    def __call__(self, **kwargs) -> Iterator[T]:
        self._call_params(**kwargs)
        yield from self._iter_items(follow_pages=True)


class ComplexReq(BaseReq):
    """Send an authenticated write after a successful OPTIONS request."""

    method: ClassVar[str]

    def __call__(self, **payload) -> bool:
        self._call_params()
        params = {name: value for name, value in self.params.items() if value is not None}
        cookies = self.client.cookies.copy()
        headers = CaseInsensitiveDict(self.client.headers)
        headers.pop('Content-Length', None)
        headers['x-datadome-clientid'] = cookies['datadome']

        with requests.options(
            self.resource_url, headers=headers.copy(), cookies=cookies,
            timeout=20, allow_redirects=False,
        ) as response:
            if not 200 <= response.status_code < 300:
                self._capture('options_rejected', 'OPTIONS', self.resource_url, response=response)
                logger.warning('SoundCloud OPTIONS for %s returned HTTP %s', self.method, response.status_code)
                return False

        with requests.request(
            self.method, self.resource_url, params=params, json=payload,
            headers=headers, cookies=cookies, timeout=20, allow_redirects=False,
        ) as response:
            self._update_datadome(response, cookies)
            if 200 <= response.status_code < 300:
                logger.debug('SoundCloud %s returned HTTP %s', self.method, response.status_code)
                return True
            self._capture('write_rejected', self.method, self.resource_url, response=response)
            logger.warning('SoundCloud %s returned HTTP %s', self.method, response.status_code)
            return False

    def _update_datadome(self, response: requests.Response, sent_cookies: dict) -> None:
        pair = response.headers.get('x-set-cookie', '').partition(';')[0]
        if pair.partition('=')[0].strip() != 'datadome':
            return
        parsed = SimpleCookie()
        try:
            parsed.load(pair)
        except CookieError:
            return
        morsel = parsed.get('datadome')
        if morsel is None:
            return

        value = morsel.value
        current = self.client.cookies
        if (
            value.strip() and value.isascii() and value.isprintable()
            and not any(character in value for character in ' ",;\\')
            and current is not None and current.get('oauth_token') == sent_cookies['oauth_token']
            and current.get('datadome') == sent_cookies['datadome']
        ):
            current['datadome'] = value


class PutReq(ComplexReq):
    method = 'PUT'


class DeleteReq(ComplexReq):
    method = 'DELETE'


class PostReq(ComplexReq):
    method = 'POST'
