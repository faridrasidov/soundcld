"""Errors raised by SoundCloud clients with strict_reads enabled."""


class SoundCloudReadError(Exception):
    """Base class for failures encountered while reading the SoundCloud API."""


class SoundCloudHTTPError(SoundCloudReadError):
    def __init__(self, status_code: int):
        self.status_code = status_code
        super().__init__(f'SoundCloud read returned HTTP {status_code}')


class SoundCloudTransportError(SoundCloudReadError):
    """The HTTP request could not be completed."""


class SoundCloudResponseError(SoundCloudReadError):
    """The API returned invalid JSON or a payload the client could not decode."""


class SoundCloudPaginationError(SoundCloudResponseError):
    """A continuation or redirect could not be followed safely."""
