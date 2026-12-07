<div align="center">
  <h1>SoundCld</h1>
  <p>
      Python API handler for the SoundCloud Internal V2 API,
      allowing interaction without an API key.
  </p>

<!-- Badges -->

<a href="https://github.com/faridrasidov/soundcld" title="Go to GitHub repo"><img src="https://img.shields.io/static/v1?label=faridrasidov&message=soundcld&color=white&logo=github" alt="faridrasidov - soundcld"></a>
<a href="https://github.com/faridrasidov/soundcld/actions/workflows/ci.yml"><img src="https://github.com/faridrasidov/soundcld/actions/workflows/ci.yml/badge.svg" alt="soundcld - CI Tests"></a>

<a href="https://github.com/faridrasidov/soundcld"><img src="https://img.shields.io/github/stars/faridrasidov/soundcld?style=social" alt="stars - soundcld"></a>
<a href="https://github.com/faridrasidov/soundcld"><img src="https://img.shields.io/github/forks/faridrasidov/soundcld?style=social" alt="forks - soundcld"></a>
</div>

## Table of Contents
- [Installation](#installation)
- [Usage](#usage)
- [Specifications](#specifications)
- [Authentication](#authentication)
- [Reads and pagination](#reads-and-pagination)
- [Writes](#writes)
- [Error capture](#error-capture)
- [Testing](#testing)
- [Changelog](#changelog)
- [License](#license)


<a name="installation"></a>
## Installation:
**Global Installation**
```shell
$ git clone https://github.com/faridrasidov/soundcld
$ cd soundcld
$ pip install .
```
**Virtual Environment**
```shell
$ git clone https://github.com/faridrasidov/soundcld
$ cd soundcld
$ path/to/your/venv/pip install .
```

<a name="usage"></a>
## Usage
```python
from soundcld import SoundCloud

sc = SoundCloud(auth=False, auto_id_gen=False)
assert sc.is_client_id_valid()
search = sc.get_search_all("GRXGVR")
for item in search:
    print(item.permalink, item.kind)
```

<a name="specifications"></a>
## Specifications

- **You Can Change Your Profile Info**
- **45 Get Api Requests Has Been Handled.(Some Of Them Require Auth)**
- **7 Put Api Requests Has Been Handled. (All Of Them Require Auth)**
- **1 Post Api Requests Has Been Handled. (All Of Them Require Auth)**
- **2 Delete Api Requests Has Been Handled. (All Of Them Require Auth)**
- The client caches validated client IDs in `data.json`.


<a name="authentication"></a>
## Authentication

Use `SoundCloud(auth=True)` for account methods. Put the four values from your signed-in SoundCloud session in `cookies.json` in the configuration directory.

```json
{
  "moe_uuid": "<moe_uuid>",
  "oauth_token": "<oauth_token>",
  "sc_anonymous_id": "<sc_anonymous_id>",
  "datadome": "<datadome>"
}
```

The default directory is `%LOCALAPPDATA%/soundcld` on Windows and `$XDG_CONFIG_HOME/soundcld` on other platforms, with `~/.config/soundcld` as the fallback. Set `SOUNDCLD_CONFIG_DIR` or pass `config_dir=` to select a directory. The constructor argument takes precedence.

With the default directory, the client can also read existing configuration from the installed `soundcld/` folder when the corresponding new file is missing. New client IDs and cookie updates are saved to the user directory. A custom directory is isolated from those package files.

The client saves the following keys to `data.json` after validating a discovered ID.

```json
{
  "user_id": "<user_id>",
  "client_id": "<client_id>",
  "app_version": "<app_version>"
}
```

`auto_id_gen=False` reuses a saved ID and still allows discovery when the cache is empty. Set `allow_id_discovery=False` to skip client ID validation and discovery at startup and disable automatic renewal during requests. Ordinary API calls still use the network.

With an unavailable session, account writes return `False`, owner streams and tracks return empty iterators, and ID and conversation methods retain their `['Not Logged in']` result.

## Reads and pagination

Search and other collection methods return lazy iterators. They follow continuation links on the HTTPS SoundCloud API, including when a page has zero items. In these methods, `limit` is the requested page size. Account ID methods return lists and stop at `limit` total IDs.

Pass `strict_reads=True` to raise a `SoundCloudReadError` for failed data requests, malformed responses, or invalid continuations. Import it from `soundcld.errors`. The module also exposes `SoundCloudHTTPError` with `status_code`, `SoundCloudTransportError`, `SoundCloudResponseError`, and `SoundCloudPaginationError`. Iterator errors are raised when you consume the affected page or item.

By default, unsuccessful HTTP reads retain the `None` or empty result behavior, invalid entries are skipped, and transport or JSON decoding exceptions still propagate from `requests`. Account login checks keep the return values described in [Authentication](#authentication).

## Writes

Profile, like, and playlist writes return `True` on an HTTP success. They return `False` when the session is unavailable or SoundCloud rejects the `OPTIONS` check or write. The initial `OPTIONS` request has no body. Write payloads are sent as JSON, with client parameters in the query.

Transport exceptions from Requests still propagate. A write is attempted once, and write redirects are declined. If SoundCloud accepts a write and the updated cookie cannot be saved locally, the method raises `SoundCloudCookieSaveError` from `soundcld.errors`. The updated cookie remains in memory, and the write has already been accepted.

### Profile and playlist edits

Leave a text argument at `None` to keep its value, or pass `""` to send an explicit clear. For a regular playlist, `release_date=""` clears the date. Switching to an album, compilation, single, or EP uses the supplied `YYYY-MM-DD` date or the date already on the playlist. Switching to a regular playlist works without a release date.

`create_playlist` accepts a single track ID or a list of IDs, and sends the chosen visibility inside the `playlist` object. Track additions and removals preserve order and duplicate occurrences. A removal takes one occurrence per requested ID and raises `ValueError` with the missing IDs if the complete batch cannot be applied.

An incomplete playlist track list returns `False`. Failed lookups also return `False` with the default read behavior, and `strict_reads=True` exposes lookup errors as usual. Edits to the same playlist are serialized across SoundCld clients within one process. A change from another process or from the SoundCloud site between the read and PUT can still be overwritten. Support for server-side conditional playlist writes remains unverified.

## Error capture

Error capture records unexpected SoundCloud responses so you can see what went wrong. It is off by default and does not change what a method returns or raises.

```python
sc = SoundCloud(capture_errors=True)
sc.get_track(123)
for record in sc.captured_errors:
    print(record["kind"], record.get("status"), record["url"])
```

`capture_errors=True` appends one JSON object per line to `errors.jsonl` in the configuration directory. Pass a path to write elsewhere. Without the argument, the client reads `SOUNDCLD_CAPTURE_ERRORS`: `1` uses the default file and any other value is used as the path. `capture_errors=False` turns capture off whatever the variable says.

`sc.captured_errors` holds the most recent `capture_limit` records (default 100), and `sc.clear_captured_errors()` empties that list. The file keeps every record.

Each record has `timestamp`, `kind`, `method`, `url`, and `strict_reads`, and where they apply `status`, `headers`, `body`, `data`, `error`, and `detail`. `kind` is one of `http_status`, `invalid_json`, `unexpected_shape`, `decode_failed`, `pagination`, `transport`, `options_rejected`, or `write_rejected`. Response bodies and raw items are cut at 8 KiB.

Records never include request headers, cookies, or write payloads. The `client_id`, `app_version`, `oauth_token`, and `secret_token` query parameters are removed, and the client ID and session cookie values are replaced with `[REDACTED]` wherever they appear. Records can still contain SoundCloud response data, including private data from your account, so review the file before you share it.

## Testing

Install the test dependencies and run the offline suite.

```shell
python -m pip install ".[dev]"
python -m pytest
```

Lint with Ruff. Its configuration is in `pyproject.toml`.

```shell
python -m ruff check .
```

To run the SoundCloud integration suite explicitly, use `python -m pytest -m live`.
The live suite covers reads. For authenticated checks, set `SOUNDCLD_CONFIG_DIR` to an isolated test-account directory. Use a disposable private playlist for manual write checks.

The source archive includes the offline test configuration and fixtures. CI runs the offline suite on Python 3.11 through 3.13. The playlist update and batch track lookup fixtures follow the [recorded web playlist request](https://gist.github.com/JBou/0538a57df21a2b3479c152ab7d4601e7?permalink_comment_id=3718019) and the [yt-dlp batch lookup](https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/soundcloud.py#L3621-L3633).

<a name="changelog"></a>
## Changelog
See [CHANGELOG.md](CHANGELOG.md) for details on changes and version history.


<a name="license"></a>
## License
`Soundcld` source code is licensed under the terms of the Boost Software License. See [LICENSE](https://github.com/faridrasidov/soundcld/blob/master/LICENCE.txt) for more information.
