"""The files as unsaved changes leave them: what the loaders and folder walks see.

``store.pending_texts`` sets the changes. Outside it every function here answers for the disk.
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from fnmatch import fnmatchcase
from pathlib import Path
from types import MappingProxyType

_NONE: Mapping[str, str | None] = MappingProxyType({})
# Real path -> the text the file is to hold, or None for a file that is to be gone.
_PENDING: ContextVar[Mapping[str, str | None]] = ContextVar("_PENDING", default=_NONE)


def _key(path: Path) -> str:
    return os.path.realpath(path)


@contextmanager
def pending_texts(texts: Mapping[Path, str | None]) -> Iterator[None]:
    """Within the block, every loader and folder walk sees *texts* in place of the files.

    A path that is not on disk exists; a path mapped to ``None`` does not. A block inside
    another adds to it, and wins for a path both name.
    """
    token = _PENDING.set({**_PENDING.get(), **{_key(p): t for p, t in texts.items()}})
    try:
        yield
    finally:
        _PENDING.reset(token)


def any_pending() -> bool:
    """Whether anything is pending: nothing read now may be kept, or served from before."""
    return bool(_PENDING.get())


def is_pending(path: Path) -> bool:
    pending = _PENDING.get()
    return bool(pending) and _key(path) in pending


def pending_text(path: Path) -> str | None:
    """The text of a pending *path*, ``None`` when it is to be gone."""
    return _PENDING.get()[_key(path)]


def _holds_pending_file(folder: Path) -> bool:
    pending = _PENDING.get()
    if not pending:
        return False
    prefix = _key(folder) + os.sep
    return any(text is not None and key.startswith(prefix) for key, text in pending.items())


def is_file(path: Path) -> bool:
    return pending_text(path) is not None if is_pending(path) else path.is_file()


def is_dir(path: Path) -> bool:
    return path.is_dir() or _holds_pending_file(path)


def exists(path: Path) -> bool:
    if is_pending(path):
        return pending_text(path) is not None
    return path.exists() or _holds_pending_file(path)


def rglob(folder: Path, pattern: str) -> list[Path]:
    """The files below *folder* whose name matches *pattern*, sorted."""
    return _walk(folder, pattern, deep=True)


def glob(folder: Path, pattern: str) -> list[Path]:
    """The files directly in *folder* whose name matches *pattern*, sorted."""
    return _walk(folder, pattern, deep=False)


def _walk(folder: Path, pattern: str, *, deep: bool) -> list[Path]:
    found = list(folder.rglob(pattern) if deep else folder.glob(pattern))
    pending = _PENDING.get()
    if not pending:
        return sorted(found)
    files = {_key(path): path for path in found}
    prefix = _key(folder) + os.sep
    for key, text in pending.items():
        if text is None:
            files.pop(key, None)
        elif key.startswith(prefix):
            below = Path(key[len(prefix) :])
            if (deep or len(below.parts) == 1) and fnmatchcase(below.name, pattern):
                files.setdefault(key, folder / below)
    return sorted(files.values())
