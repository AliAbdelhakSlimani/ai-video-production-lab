"""Safe file access: atomic JSON, hashes, episode locks and schema checks."""
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import socket
from functools import lru_cache
from pathlib import Path

import jsonschema

from .errors import LabError

CODE_ROOT = Path(__file__).resolve().parent.parent
STILLS = {".png", ".jpg", ".jpeg", ".webp"}
SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def check_slug(value, what="id"):
    if not isinstance(value, str) or not SLUG.match(value):
        raise LabError(f"Invalid {what} {value!r}: use lowercase letters, digits, - and _")
    return value


def read_json(path):
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LabError(f"Not found: {path}") from None
    except json.JSONDecodeError as e:
        raise LabError(f"{path} is not valid JSON: {e}") from None


def write_json(path, data):
    """Write to a temporary file, then swap it in, so a crash leaves the old file intact."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


@lru_cache(maxsize=None)
def _validator(kind):
    schema = read_json(CODE_ROOT / "config" / "schemas" / f"{kind}.schema.json")
    return jsonschema.Draft202012Validator(schema)


def validate(kind, data):
    errors = sorted(_validator(kind).iter_errors(data), key=lambda e: list(e.path))
    if errors:
        e = errors[0]
        where = "/".join(map(str, e.path)) or "top level"
        raise LabError(f"Invalid {kind} manifest at {where}: {e.message}")
    return data


@contextlib.contextmanager
def lock(directory):
    """One writer per folder. Works on Linux, macOS and Windows."""
    path = Path(directory) / ".episode.lock"
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            owner = path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:  # released in this very moment
            owner = "just released, try again"
        raise LabError(
            f"{Path(directory).name} is in use ({owner}). If that process is gone, remove {path}"
        ) from None
    try:
        os.write(fd, f"pid {os.getpid()} on {socket.gethostname()} since {now()}".encode())
        os.close(fd)
        yield
    finally:
        path.unlink(missing_ok=True)
