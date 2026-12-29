"""Atomic file write helpers.

Prevent data corruption from crashes during Parquet/JSON writes by
writing to a temporary file in the same directory, then atomically
renaming to the final path via ``os.replace()``.
"""

from __future__ import annotations

import errno
import os
import stat
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq


def atomic_write_table(table: pa.Table, path: Path) -> None:
    """Write a PyArrow table to Parquet atomically.

    Writes to a temp file in the same directory, then ``os.replace()``
    to the final path. On failure, the temp file is cleaned up and no
    partial file is left at ``path``.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    os.close(fd)
    try:
        pq.write_table(table, tmp_path)
        os.replace(tmp_path, path)
    except BaseException as e:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        if isinstance(e, Exception):
            _name_output(e, tmp_path, str(path))
        raise


@contextmanager
def atomic_output(path: Path) -> Iterator[Path]:
    """Give a temporary name to write to, and move it to ``path`` when the block ends well.

    For libraries that write a file by name. The temporary file has the same
    suffix. A link at ``path`` stays and its target is written. An existing file
    keeps its permissions, and a read-only one is refused; a new file gets the
    usual permissions. On failure the temporary file is removed, a file already
    at ``path`` stays as it was, and the error names ``path``.
    """
    target = Path(os.path.realpath(path))
    partial = target.with_name(f".{target.stem}.{uuid4().hex}{path.suffix}")
    try:
        mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else None
        if mode is not None and not os.access(target, os.W_OK):
            raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), str(path))
        yield partial
        if mode is not None:
            os.chmod(partial, mode)
        os.replace(partial, target)
    except Exception as e:
        _name_output(e, str(partial), str(path))
        raise
    finally:
        partial.unlink(missing_ok=True)


def _name_output(error: Exception, partial: str, path: str) -> None:
    """Put the output file's name where an error names the temporary file."""
    error.args = tuple(a.replace(partial, path) if isinstance(a, str) else a for a in error.args)
    if not isinstance(error, OSError):
        return
    if error.strerror:
        error.strerror = error.strerror.replace(partial, path)
    if error.filename is not None and str(error.filename) == partial:
        error.filename = path
        del error.filename2


def atomic_write_text(text: str, path: Path) -> None:
    """Write text to a file atomically.

    Same pattern as ``atomic_write_table``: temp file + ``os.replace()``.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    closed = False
    try:
        os.write(fd, text.encode("utf-8"))
        os.close(fd)
        closed = True
        os.replace(tmp_path, path)
    except BaseException:
        if not closed:
            os.close(fd)
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise
