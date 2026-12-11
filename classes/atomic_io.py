"""Atomic file writes: a crash or power loss mid-write never leaves a half-written file.

The text goes to a temporary file in the target's directory, is flushed to disk, and then
``os.replace`` swaps it in, so readers see either the old file or the whole new one.
"""
from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path
from typing import Any


def _file_mode(target: Path) -> int:
    """The existing file's permission bits, else what ``open()`` would create under the umask."""
    try:
        return stat.S_IMODE(target.stat().st_mode)
    except OSError:
        umask = os.umask(0)
        os.umask(umask)
        return 0o666 & ~umask


def write_text_atomic(path: str | Path, text: str, encoding: str = "utf-8") -> None:
    """Write ``text`` to ``path`` atomically (temp file in the same directory + ``os.replace``).

    On any error the temporary file is removed and the old ``path`` is left untouched.
    """
    target = Path(path)
    directory = target.parent if str(target.parent) else Path(".")
    mode = _file_mode(target)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as f:
            # mkstemp makes the file private (0600); give it the mode a plain open() would have.
            os.chmod(tmp_name, mode)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def write_json_atomic(path: str | Path, data: Any, indent: int | None = 2) -> None:
    """Serialize ``data`` first (so a serialization error never touches the file), then write it atomically."""
    write_text_atomic(path, json.dumps(data, indent=indent))
