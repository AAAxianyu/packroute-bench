"""Deterministic JSON, file boundaries and diagnostics shared by CLI and library."""

import hashlib
import json
import math
import sys
from pathlib import Path


class Fault(ValueError):
    def __init__(self, message, kind="integrity"):
        self.kind = kind
        super().__init__(message)


def require(ok, message, kind="integrity"):
    if not ok:
        raise Fault(message, kind)


def integer(x, minimum=0, maximum=2**53 - 1):
    return type(x) is int and minimum <= x <= maximum


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(data):
    if not isinstance(data, bytes):
        data = canonical(data).encode()
    return hashlib.sha256(data).hexdigest()


def checksum(path):
    with safe(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unique(pairs):
    result = {}
    for key, val in pairs:
        require(key not in result, f"duplicate JSON key {key[:60]}")
        result[key] = val
    return result


def loads(data):
    def number(s):
        f = float(s)
        require(math.isfinite(f), "not a finite JSON number")
        return f

    try:
        obj = json.loads(data, object_pairs_hook=unique, parse_float=number, parse_constant=number)
        canonical(obj).encode()
        return obj
    except (RecursionError, ValueError, UnicodeError) as exc:
        raise Fault(f"invalid JSON: {str(exc)[:160]}") from exc


def safe(path):
    """Reject traversals and links, including linked parents. macOS maps /tmp to /private/tmp."""
    path = Path(path).absolute()
    require(".." not in path.parts, "use a direct path without '..'")
    for parent in (path, *path.parents):
        if (
            sys.platform == "darwin"
            and str(parent) in {"/tmp", "/var"}
            and parent.is_symlink()
            and parent.resolve() == Path("/private") / parent.name
        ):
            continue
        require(not parent.is_symlink(), f"symbolic link rejected: {parent.name}")
    return path


def read(path, limit=32 << 20):
    path = safe(path)
    require(
        path.is_file() and path.stat().st_size <= limit,
        f"{path.name}: missing, non-file or over {limit} bytes",
    )
    return path.read_bytes()


def load(path):
    try:
        return loads(read(path).decode("utf-8"))
    except (Fault, UnicodeError) as exc:
        raise Fault(f"{Path(path).name}: {exc}") from exc


def fresh(path):
    path = safe(path)
    require(
        not path.exists() or (path.is_dir() and not any(path.iterdir())),
        f"{path.name}: choose a new or empty directory",
    )
    path.mkdir(parents=True, exist_ok=True)
    return path


def write(path, data, readonly=False):
    path = safe(path)
    with path.open("xb") as stream:
        stream.write(data if isinstance(data, bytes) else data.encode())
    if readonly:
        path.chmod(0o444)


def save(path, obj, readonly=False):
    write(path, canonical(obj) + "\n", readonly)


def same(a, b, where):
    require(canonical(a) == canonical(b), f"{where}: expected digest {digest(b)}, got {digest(a)}")


def inventory(root, skip=()):
    root = safe(root)
    files = {}
    require(root.is_dir(), f"{root.name}: directory missing")
    for p in sorted(root.rglob("*")):
        safe(p)
        rel = p.relative_to(root).as_posix()
        if p.is_dir() or rel in skip:
            continue
        require(p.is_file(), f"unexpected file type {rel}")
        files[rel] = checksum(p)
    return files


def check_index(root, expected, skip=()):
    actual = inventory(root, skip)
    for name in sorted(actual.keys() | expected.keys()):
        require(
            name in actual and name in expected and actual[name] == expected[name],
            f"{name}: SHA-256 mismatch, file missing or not listed",
        )
