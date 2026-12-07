"""Opt-in recording of unexpected SoundCloud responses for later diagnosis."""
import json
import logging
import re
import threading
from collections import deque
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import requests

logger = logging.getLogger(__name__)

BODY_LIMIT = 8192
REDACTED = '[REDACTED]'
REDACTED_PARAMS = frozenset(('client_id', 'app_version', 'oauth_token', 'secret_token'))
RESPONSE_HEADERS = ('content-type', 'retry-after', 'x-request-id', 'server', 'date')
_PARAM_PATTERN = re.compile(r'\b(' + '|'.join(sorted(REDACTED_PARAMS)) + r')=[^&\s\'"<>]*', re.IGNORECASE)
_MIN_SECRET_LENGTH = 8
_MISSING = object()


def redact_url(url: str | None) -> str | None:
    """Drop credential and secret query parameters from a URL."""
    if not url:
        return url
    try:
        parts = urlsplit(url)
        query = urlencode([
            (key, value) for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if key.lower() not in REDACTED_PARAMS
        ])
        return parts._replace(query=query, fragment='').geturl()
    except ValueError:
        return _PARAM_PATTERN.sub(rf'\1={REDACTED}', url)


class ErrorCapture:
    """Keep recent records in memory and append each one to a JSONL file."""

    def __init__(self, path: Path | None, limit: int = 100):
        self.path = Path(path) if path is not None else None
        self._records = deque(maxlen=max(limit, 0))
        self._lock = threading.Lock()

    @property
    def records(self) -> list[dict]:
        with self._lock:
            return list(self._records)

    def clear(self) -> None:
        with self._lock:
            self._records.clear()

    def record(
        self, kind: str, *, method: str, url: str | None,
        response: requests.Response | None = None, data=_MISSING,
        error: BaseException | None = None, detail: str | None = None,
        strict: bool = False, secrets: Iterable[str] = (),
    ) -> dict:
        secrets = sorted(
            {secret for secret in secrets if isinstance(secret, str) and len(secret) >= _MIN_SECRET_LENGTH},
            key=len, reverse=True,
        )

        def scrub(text: str) -> str:
            text = _PARAM_PATTERN.sub(rf'\1={REDACTED}', text)
            for secret in secrets:
                text = text.replace(secret, REDACTED)
            return text

        entry = {
            'timestamp': datetime.now(UTC).isoformat(timespec='milliseconds'),
            'kind': kind,
            'method': method,
            'url': scrub(redact_url(url) or ''),
            'strict_reads': strict,
        }
        if response is not None:
            entry['status'] = response.status_code
            entry['headers'] = {
                name: response.headers[name] for name in RESPONSE_HEADERS if name in response.headers
            }
            content = response.content or b''
            entry['body'] = scrub(content[:BODY_LIMIT].decode(response.encoding or 'utf-8', errors='replace'))
            entry['body_truncated'] = len(content) > BODY_LIMIT
        if data is not _MISSING:
            text = json.dumps(data, ensure_ascii=False, default=str)
            entry['data'] = scrub(text[:BODY_LIMIT])
            entry['data_truncated'] = len(text) > BODY_LIMIT
        if error is not None:
            entry['error'] = {'type': type(error).__name__, 'message': scrub(str(error))}
        if detail is not None:
            entry['detail'] = scrub(detail)

        line = json.dumps(entry, ensure_ascii=False)
        with self._lock:
            self._records.append(entry)
            if self.path is not None:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    with self.path.open('a', encoding='utf-8') as file:
                        file.write(line + '\n')
                except OSError:
                    logger.warning('Could not write the SoundCld error capture file %s', self.path.name)
        return entry
