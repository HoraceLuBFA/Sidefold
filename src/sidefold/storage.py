"""Private per-user state. No writes on import or read-only discovery."""

import hashlib
import json
import os
import tempfile
import unicodedata
from pathlib import Path


class Problem(Exception):
    """A user-correctable condition, safe to show in the local UI."""


class MoveRefused(Problem):
    """The native move itself returned an error. Verify the list before replanning."""


class SnapshotChanged(Problem):
    """A native precondition failed before the requested write."""


def norm(text):
    return unicodedata.normalize("NFC", text)


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def fingerprint(value):
    return digest(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    )


def read(path, fallback=None):
    if path.is_symlink():
        raise Problem(f"请将 {path.name} 恢复为普通文件。")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return fallback
    except (ValueError, OSError) as exc:
        raise Problem(f"请检查 {path.name} 的格式与访问权限，已保留原文件。") from exc


def atomic(path, value):
    """Replace one private file, flushing data before exposing the new name."""
    data = (
        value
        if isinstance(value, bytes)
        else json.dumps(value, ensure_ascii=False).encode("utf-8")
    )
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            name.unlink(missing_ok=True)
            raise
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


def data_path():
    return Path(
        os.environ.get(
            "SIDEFOLD_HOME", Path.home() / "Library/Application Support/Sidefold"
        )
    ).absolute()


def private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or path.stat().st_uid != os.getuid():
        raise Problem("请选用当前用户拥有的独立配置目录。")
    path.chmod(0o700)
    return path
