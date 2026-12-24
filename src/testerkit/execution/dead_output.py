"""Point output that nothing reads any more at the null device.

A closed terminal answers a write with an error, and so does a pipe whose reader has ended.
Both would end a run in the middle of its cleanup, so a run whose terminal or starter is gone
drops that output before it goes on.
"""

from __future__ import annotations

import errno
import os
import stat
from collections.abc import Callable
from typing import Any

#: What a write gets when its reader has gone: a pipe, a terminal.
DEAD_OUTPUT = (errno.EPIPE, errno.EIO)


def _standard_streams() -> dict[tuple[int, int], bool]:
    """The terminals, pipes and sockets on descriptors 0 to 2: (device, inode) -> a terminal.
    A file is left out: what is redirected into one stays readable."""
    found: dict[tuple[int, int], bool] = {}
    for fd in (0, 1, 2):
        try:
            info = os.fstat(fd)
            terminal = os.isatty(fd)
        except OSError:
            continue
        if terminal or stat.S_ISFIFO(info.st_mode) or stat.S_ISSOCK(info.st_mode):
            found[info.st_dev, info.st_ino] = terminal
    return found


# Read when the module is loaded: before pytest's capture takes the descriptors.
_streams = _standard_streams()


def _output_is_terminal() -> bool:
    try:
        return os.isatty(1)
    except OSError:
        return False


_stdout_was_terminal = _output_is_terminal()


def forget(info: os.stat_result) -> None:
    """Never drop this one: what was on a standard stream is something else (a lifeline)."""
    _streams.pop((info.st_dev, info.st_ino), None)


def stdout_was_terminal() -> bool:
    """Whether standard output was a terminal when the process started."""
    return _stdout_was_terminal


def tolerate(*streams: Any) -> None:
    """A write to one of *streams* whose reader has gone (``| tee`` ended) drops that output
    instead of raising: a ``print`` must not end a cleanup half-way.

    The write is replaced on the stream's raw file, so every holder of the stream has it.
    """
    for stream in streams:
        buffer = getattr(stream, "buffer", None)
        raw = getattr(buffer, "raw", buffer)
        if raw is None or getattr(raw, "_tolerates_dead_output", False):
            continue
        raw.write = _tolerant(raw.write, raw.fileno)
        raw._tolerates_dead_output = True


def _tolerant(write: Callable[[Any], Any], fileno: Callable[[], int]) -> Callable[[Any], Any]:
    def tolerant(data: Any) -> Any:
        try:
            return write(data)
        except OSError as exc:
            if exc.errno not in DEAD_OUTPUT:
                raise
            info = os.fstat(fileno())
            if (info.st_dev, info.st_ino) not in _streams:
                raise
            drop(only=(info.st_dev, info.st_ino))
            return memoryview(data).nbytes

    return tolerant


def drop(*, terminals_only: bool = False, only: tuple[int, int] | None = None) -> None:
    """Replace every open descriptor that is one of the standard streams the process started
    with by the null device: copies (pytest's) and what a tool started from now on inherits too.

    *terminals_only* leaves pipes and sockets, whose reader may well be alive: a process that
    another one started keeps writing to it though the terminal has closed. *only* (device,
    inode) drops that one.

    Safe in a signal handler: no lock, no buffered I/O.
    """
    wanted = {key for key, terminal in _streams.items() if terminal or not terminals_only}
    if only is not None:
        wanted = {only}
    if not wanted:
        return
    try:
        names = os.listdir("/proc/self/fd" if os.path.isdir("/proc/self/fd") else "/dev/fd")
        descriptors = [int(name) for name in names]
    except (OSError, ValueError):
        descriptors = list(range(256))
    try:
        null = os.open(os.devnull, os.O_RDWR)
    except OSError:
        return
    for fd in descriptors:
        if fd == null:
            continue
        try:
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) in wanted:
                os.dup2(null, fd, inheritable=os.get_inheritable(fd))
        except OSError:  # closed since it was listed
            continue
    os.close(null)
