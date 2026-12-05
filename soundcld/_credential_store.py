import json
import logging
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Optional


logger = logging.getLogger(__name__)


def default_config_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA" if os.name == "nt" else "XDG_CONFIG_HOME")
    return (Path(base) if base else Path.home() / ".config") / "soundcld"


def read_json(path: Path, *, strict: bool = False) -> Optional[dict]:
    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file)
        if not isinstance(data, dict):
            raise ValueError('Expected a SoundCld configuration object')
        return data
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        if strict:
            raise
        logger.warning("Could not read SoundCld configuration file %s", path.name)
        return {}


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as file:
            temporary_path = Path(file.name)
            json.dump(data, file, indent=4)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


@contextmanager
def cookie_file_lock(path: Path):
    """Lock the cookie read and replace together across client processes."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Lock a separate file so atomically replacing the JSON keeps the lock in place.
    with path.with_suffix(".json.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield
