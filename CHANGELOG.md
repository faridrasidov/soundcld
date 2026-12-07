# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Authentication and credentials

- Store new credentials in a configurable user directory and read legacy package files as a fallback.
- Validate discovered client IDs before replacing the cached configuration. `allow_id_discovery=False` disables bootstrap and automatic renewal.
- Keep login validation in memory for up to 60 seconds per session, guard account calls, and redact session data from diagnostics.

### Reads and pagination

- Normalize bare and wrapped API collections, enforce resource types, and follow safe continuation links while retaining lazy iteration.
- Add `strict_reads=True` for structured HTTP, transport, response, and pagination errors.
- Limit eager account ID reads to the requested count and confirm client ID rejection before renewing on an ambiguous 401 or 403.
- Encode tag paths, omit missing query values, and let Requests advertise supported compression formats.

### Writes

- Share the `OPTIONS` and JSON transport across PUT, POST, and DELETE. Stop on a rejected preflight and keep mutation fields out of query strings.
- Return booleans for HTTP outcomes and raise `SoundCloudCookieSaveError` if an accepted write's updated cookie cannot be saved.
- Preserve complete DataDome cookie values and keep write headers separate from read headers.

### Profiles and playlists

- Accept a flat list of track IDs for playlist creation and put visibility inside the playlist object.
- Preserve omitted profile and playlist fields, send explicit empty text, and handle playlist and release type changes consistently.
- Return `False` on failed or incomplete playlist lookups, report missing track IDs before removing anything, and serialize edits to the same playlist within each process.

### Error capture

- Add an opt-in error capture mode. `capture_errors=True`, a file path, or `SOUNDCLD_CAPTURE_ERRORS` records unexpected HTTP statuses, invalid JSON, unexpected shapes, undecodable items, pagination and transport failures, and rejected writes. Records go to a JSONL file and to `captured_errors`, with credentials redacted.

### Packaging and tests

- Include the offline pytest configuration, fixtures, and tox configuration in the source archive, and exclude local credential files.
- Require Python 3.11 or later and drop support for Python 3.8, 3.9, and 3.10.
- Replace flake8 and pylint with Ruff, configured in `pyproject.toml`, and modernize type annotations.
- Run tox on Python 3.11 through 3.13 from one shared wheel, with an isolated configuration directory, plus `lint`, `fix`, and opt-in `live` environments.
- Run credential-free GitHub Actions checks on `dev` and `master` with Python 3.11 through 3.13. Ruff runs once in a separate job, pip downloads are cached, and superseded runs are cancelled.

### Added
- Automatic mid-flight client ID renewal and a single request retry when the API rejects the client ID.
- Robust `client_id` extraction in `ApiHandler` supporting `window.__sc_hydration` `apiClient` payloads with fallback to HTML pattern matching and full asset bundle inspection.
- Automated tests in `tests/test_credentials_renewal.py` for startup credential renewal and mid-flight 401 recovery.
- Standard comprehensive `.gitignore` template for Python development, builds, tests, IDEs, and local credential files.

### Changed
- Defaulted `auto_id_gen` to `True` in `BaseSound` so expired credentials in `data.json` are automatically validated and renewed on client startup.
- Validate the anonymous search response when checking a cached client ID.
- Report invalid resource shapes through `strict_reads` and skip invalid entries with default reads.
- Updated `created_at`, `display_date`, and `last_modified` fields in `BaseItem`, `User`, `Comment`, `Like`, and `StreamRepost` models to be `Optional[datetime]`.
- Updated dacite datetime type hook to safely handle `None` values returned by the SoundCloud API.

### Fixed
- Fixed `MissingValueError: missing value for field "created_at"` occurring when API requests return HTTP 401/403 on expired credentials.
- Fixed `ParserError` when SoundCloud API returns `null` for user or resource `created_at` fields.
- Fixed `generate_client_id()` failing to locate client IDs due to SoundCloud frontend bundle changes.

## [1.0.0] - 2024-10-12

### Added
- Core `SoundCloud` API wrapper supporting internal V2 API endpoints without requiring an official API key.
- Request handling architecture (`GetReq`, `PutReq`, `PostReq`, `DeleteReq`, `ComplexReq`).
- Resource models powered by dataclasses and `dacite` (`Track`, `User`, `PlaylistAlbum`, `Comment`, `Like`, `StreamRepost`, `Visual`, `WebProfile`, `Conversation`, `Message`).
- Cookie-based authentication support via `cookies.json`.
- Playlist CRUD operations: create, delete, update info, add tracks, remove tracks.
- Profile info modification endpoints.
- User likes, reposts, comments, web profiles, and conversation endpoints.
- Local credential caching in `data.json` to reduce initial request overhead.
- Search endpoints for tracks, users, albums, playlists, and all resources.
- Automated test suite using `pytest` and GitHub Actions CI workflow.
