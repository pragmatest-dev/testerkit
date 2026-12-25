"""Replace a file that another process may be reading, and read such a file.

Windows refuses both while the other side has the file open (``PermissionError``): a rename onto
an open file, and an open in the moment of the rename. Both pass as soon as the other side is done,
so they are tried again there. Elsewhere each is one call.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

_T = TypeVar("_T")

# A reader holds a small file for microseconds and a large one for as long as it reads it. A file
# that stays refused this long is not being read: it is protected, and the error is raised.
_GIVE_UP_AFTER = 10.0


def _while_refused(operation: Callable[[], _T]) -> _T:
    if sys.platform != "win32":
        return operation()
    deadline = time.monotonic() + _GIVE_UP_AFTER
    pause = 0.001
    while True:
        try:
            return operation()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
        time.sleep(pause)
        pause = min(pause * 2, 0.05)


def replace_file(source: str | os.PathLike[str], target: str | os.PathLike[str]) -> None:
    """``os.replace``: *source* takes the place of *target* in one step."""
    _while_refused(lambda: os.replace(source, target))


def read_swapped_text(path: Path) -> str:
    """The text of a file that :func:`replace_file` writes."""
    return _while_refused(path.read_text)
