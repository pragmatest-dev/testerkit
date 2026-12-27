"""How many test sessions run on this machine at once: one full suite, or two narrowed runs.

Several suites at once overloaded WSL until it hung. There are two slots, each a file with an OS
lock. A narrowed run (only test files are named) takes one; anything else takes both, so nothing
runs beside it. A second narrowed run also waits until ``NEEDED_MB`` of memory are available. The
locks end with the process that holds them, however it ends.

``tests/conftest.py`` uses it, and ``scripts/check-server-compat.sh`` runs it as a program, with
the numbers of two open files that the shell keeps.
"""

import contextlib
import fcntl
import os
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from pathlib import Path

NEEDED_MB = 5000
SLOTS = (
    first := Path(
        os.environ.get(
            "TESTERKIT_TEST_SESSION_LOCK",
            str(Path(tempfile.gettempdir()) / "testerkit-test-session.lock"),
        )
    ),
    first.with_name(first.name + ".2"),
)
# Every session appends one line: when it started, how long it waited, who it is and who ran.
WAIT_LOG = Path(tempfile.gettempdir()) / "testerkit-test-lock-waits.log"


def is_narrowed(args: Sequence[str]) -> bool:
    """Whether pytest's *args* name only test files, or tests in them. A folder doesn't count."""
    return bool(args) and all(Path(arg.partition("::")[0]).is_file() for arg in args)


def available_mb() -> int:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    return 0


def _locked(fd: int) -> bool:
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _one_of(fds: Sequence[int], memory: Callable[[], int]) -> int | None:
    """Lock one of the two slots, or neither when both are taken or memory is short."""
    for fd, other in (fds, tuple(reversed(fds))):
        if not _locked(fd):
            continue
        if _locked(other):
            fcntl.flock(other, fcntl.LOCK_UN)
            return fd
        if memory() >= NEEDED_MB:
            return fd
        fcntl.flock(fd, fcntl.LOCK_UN)
    return None


def take(
    fds: Sequence[int],
    narrowed: bool,
    me: str,
    *,
    memory: Callable[[], int] = available_mb,
    pause: Callable[[float], None] = time.sleep,
) -> list[int]:
    """Wait for a slot (*narrowed*) or for both, and return the locked files of *fds*."""
    started = time.monotonic()
    running = " + ".join(
        text for fd in fds if (text := os.pread(fd, 1024, 0).decode(errors="replace").strip())
    )
    told = False

    def tell() -> None:
        nonlocal told
        if not told:
            print(f"testerkit tests: waiting for: {running}", file=sys.stderr, flush=True)
        told = True

    if narrowed:
        while (mine := _one_of(fds, memory)) is None:
            tell()
            pause(1)
        held = [mine]
    else:
        # Blocking waits, so narrowed runs that keep asking can't get in first.
        for fd in fds:
            if not _locked(fd):
                tell()
                fcntl.flock(fd, fcntl.LOCK_EX)
        held = list(fds)
    for fd in held:
        os.ftruncate(fd, 0)
        os.pwrite(fd, me.encode(), 0)
    with contextlib.suppress(OSError), open(WAIT_LOG, "a") as log:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        behind = running if told else "-"
        log.write(f"{stamp} waited={time.monotonic() - started:.1f}s {me} | behind: {behind}\n")
    return held


def open_slots() -> list[int]:
    return [os.open(path, os.O_CREAT | os.O_RDWR, 0o666) for path in SLOTS]


if __name__ == "__main__":
    # The shell that opened the files keeps the lock after this program ends.
    take([int(sys.argv[1]), int(sys.argv[2])], narrowed=True, me=sys.argv[3])
