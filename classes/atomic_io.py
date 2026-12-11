"""Atomic file writes: a crash or power loss mid-write never leaves a half-written file.

The text goes to a temporary file in the target's directory, is flushed to disk, and then
``os.replace`` swaps it in, so readers see either the old file or the whole new one.
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


def write_text_atomic(path: str | Path, text: str, encoding: str = "utf-8") -> None:
    """Write ``text`` to ``path`` atomically (temp file in the same directory + ``os.replace``).

    On any error the temporary file is removed and the old ``path`` is left untouched.
    """
    target = Path(path)
    directory = target.parent if str(target.parent) else Path(".")
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as f:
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
