"""The xdist workers of a launched run, as its controller knows them.

The controller ends the launched session, so on Ctrl-\\ it first ends its workers, as a
multi-site orchestrator ends its sites: each is asked to end now, gets the grace period, and is
killed if it still runs. xdist gives a controller no handle on a worker's process, so each worker
writes a file named by its process id into a directory the controller hands it
(``workerinput``) and keeps that file locked until the process is gone.
"""

from __future__ import annotations

import os
import shutil
import signal
import tempfile
import time
from pathlib import Path

import pytest
from filelock import BaseFileLock, FileLock, Timeout

_DIR_INPUT = "testerkit_workers_dir"
_DIR_KEY: pytest.StashKey[Path] = pytest.StashKey()
_LOCK_KEY: pytest.StashKey[BaseFileLock] = pytest.StashKey()


def hand_directory(node_config: pytest.Config, workerinput: dict) -> bool:
    """In the controller, before a worker starts: tell it where to write itself down.

    Returns True the first time, when the directory is made.
    """
    directory = node_config.stash.get(_DIR_KEY, None)
    first = directory is None
    if directory is None:
        directory = node_config.stash[_DIR_KEY] = Path(tempfile.mkdtemp(prefix="testerkit-xdist-"))
        node_config.add_cleanup(lambda: shutil.rmtree(directory, ignore_errors=True))
    workerinput[_DIR_INPUT] = str(directory)
    return first


def write_down_worker(config: pytest.Config) -> None:
    """In a worker, once its signal handlers are in place: hold a lock named by this process.

    A worker on another host has no such directory and is not written down.
    """
    directory = getattr(config, "workerinput", {}).get(_DIR_INPUT)
    if directory is None or not Path(directory).is_dir():
        return
    lock = config.stash[_LOCK_KEY] = FileLock(Path(directory) / f"{os.getpid()}.lock")
    lock.acquire()  # never released: the system frees it when the process is gone


def _running(directory: Path) -> list[int]:
    pids = []
    for path in directory.glob("*.lock"):
        probe = FileLock(path)
        try:
            probe.acquire(blocking=False)
        except Timeout:
            pids.append(int(path.stem))
        else:
            probe.release()
    return pids


def _signal(pids: list[int], signum: int) -> None:
    for pid in pids:
        try:
            os.kill(pid, signum)
        except OSError:  # gone meanwhile
            pass


def end_workers(config: pytest.Config, grace: float) -> None:
    """Ctrl-\\: ask every worker to end now, wait *grace* seconds, kill those still running.

    Never called on Windows, which has no Ctrl-\\.
    """
    directory = config.stash[_DIR_KEY]
    _signal(_running(directory), signal.SIGQUIT)
    deadline = time.monotonic() + grace
    while _running(directory) and time.monotonic() < deadline:
        time.sleep(0.05)
    _signal(_running(directory), signal.SIGKILL)
