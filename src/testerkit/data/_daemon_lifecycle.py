"""Ref-counted daemon lifecycle base class.

``DaemonManager`` handles the common pattern shared by ``duckdb_manager``
and ``flight_manager``:

- Acquire / release with PID-list state files and file locks
- Detached process spawning with readiness polling
- atexit / signal cleanup
- Daemon-side ref monitoring with idle timeout

Subclasses set class-level file names and override ``_spawn_cmd()``.
"""

from __future__ import annotations

import atexit
import contextlib
import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import psutil
from filelock import BaseFileLock, FileLock, Timeout

from testerkit.config_errors import warn
from testerkit.renamed import check_renamed_service_variables

logger = logging.getLogger(__name__)

# 300s (5 min) so daemons survive routine UI page switches. The
# previous 10s was timed to die exactly between operator
# navigations, causing every page click to wait for a fresh spawn
# (~1s python startup + parquet rediscovery, observed as ~10s
# loads with multi-daemon pages). Override via env var if a
# constrained dev environment needs more aggressive shutdown.
_IDLE_TIMEOUT = float(os.environ.get("TESTERKIT_SERVICE_IDLE_TIMEOUT_SECONDS", "300"))
_POLL_INTERVAL = 2  # seconds between daemon ref-count checks

# Spawn timeout — how long a client waits for a freshly-spawned
# daemon to write its ready file. The python interpreter startup
# alone is ~500ms; loading the testerkit package + DuckDB + Flight
# adds another second; on slow CI runners or under contention
# (multiple tests spawning daemons concurrently), this can stretch
# past the previous 10s ceiling. 30s is a safer ceiling that still
# surfaces real spawn failures (corrupt index, unbindable port).
_SPAWN_TIMEOUT = float(os.environ.get("TESTERKIT_SERVICE_SPAWN_TIMEOUT_SECONDS", "30"))

# Default number of CPUs a daemon process pins itself to. gRPC's pollers +
# EventEngine workers, Arrow's thread pool, and DuckDB's executor all size
# themselves to the visible core count, so an unpinned Flight daemon on a
# 24-core box spawns ~96 threads. Since every store × directory is its own
# daemon, the aggregate trips WSL's pids cgroup at ~30 daemons. Query daemons
# are I/O-bound, so a small core budget costs no meaningful throughput.
# Override (or disable with <= 0) via ``TESTERKIT_SERVICE_CPU_CAP``.
_CPU_CAP = int(os.environ.get("TESTERKIT_SERVICE_CPU_CAP", "4"))

# ``_daemon.log`` cap. Daemons append stdout/stderr forever; one log reached
# 742 MB. The log rotates (copy + truncate, so a live daemon's append handle
# stays valid) once it passes ``_LOG_MAX_BYTES``, keeping ``_LOG_BACKUPS`` older
# files. ``_LOG_TAIL_BYTES`` bounds how much a failed spawn reads for context.
_LOG_MAX_BYTES = 4 * 1024 * 1024
_LOG_BACKUPS = 3
_LOG_TAIL_BYTES = 64 * 1024

# Track acquired managers so atexit/signal can release them all
_acquired: dict[str, DaemonManager] = {}


def _taskset_prefix(dir_key: str) -> list[str]:
    """Return a ``taskset -c <cpus>`` command prefix that pins a spawned daemon
    to a small core set, or ``[]`` when capping is off/unsupported/unneeded.

    Prepended to the spawn command rather than set from inside the daemon:
    gRPC, Arrow, and DuckDB all read the core count when they are *imported*,
    and importing ``testerkit`` already pulls in pyarrow — so affinity has to be
    set before the Python process starts. ``taskset`` does that and, unlike a
    fork-time ``preexec_fn``, is safe to use from a multithreaded parent. It
    ``exec``s into the command, so the ``-m <module> <dir>`` tail (and thus
    daemon process-matching) is preserved.

    Each Flight daemon otherwise sizes its gRPC pollers + EventEngine workers,
    Arrow pool, and DuckDB executor to the full core count (~96 threads on a
    24-core box); since every store × directory is its own daemon, the
    aggregate trips WSL's pids cgroup at ~30 daemons. Query daemons are
    I/O-bound, so a small core budget costs no meaningful throughput.

    ``dir_key`` (the daemon's directory) offsets the chosen core window by a
    stable hash so different projects' daemons spread across cores instead of
    all piling onto cpus 0..cap-1. ``TESTERKIT_SERVICE_CPU_CAP`` overrides the cap;
    <= 0 disables it.
    """
    if _CPU_CAP <= 0 or not hasattr(os, "sched_getaffinity"):
        return []
    taskset = shutil.which("taskset")
    if taskset is None:
        return []
    try:
        available = sorted(os.sched_getaffinity(0))
    except OSError:
        return []
    n = len(available)
    if _CPU_CAP >= n:
        return []  # already at/under the cap — don't restrict
    offset = zlib.crc32(dir_key.encode()) % n
    chosen = sorted({available[(offset + i) % n] for i in range(_CPU_CAP)})
    return [taskset, "-c", ",".join(str(c) for c in chosen)]


def daemon_duckdb_config() -> dict[str, Any]:
    """DuckDB ``connect(config=...)`` sizing the executor pool to the process's
    *allowed* cores — for a daemon's long-lived index connection.

    DuckDB defaults its thread pool to ``hardware_concurrency()`` (the whole
    machine), ignoring CPU affinity — so a daemon pinned by :func:`_taskset_prefix`
    to a few cores otherwise spawns ~24 oversubscribed executor threads on those
    cores. Sizing to ``sched_getaffinity`` drops that to the pin with no
    throughput loss (you can't outrun the cores you're pinned to). It also
    auto-scopes: a client that opens the same index unpinned reads its full core
    count, so only daemons shrink. No-op on platforms without ``sched_getaffinity``.
    """
    # The external file cache keeps every parquet/arrow file a daemon ever read in
    # memory (~0.75 MB per run file, measured while re-ingesting): an ingest of N
    # files grows the daemon's RSS linearly with N. Indexing reads each file once,
    # so the cache has nothing to give back.
    config: dict[str, Any] = {"enable_external_file_cache": False}
    if not hasattr(os, "sched_getaffinity"):
        return config
    try:
        config["threads"] = max(1, len(os.sched_getaffinity(0)))
    except OSError:
        pass
    return config


def rotate_daemon_log(log_path: Path) -> None:
    """Rotate ``log_path`` when it exceeds ``_LOG_MAX_BYTES``.

    Shifts ``.1`` -> ``.2`` ... (dropping the oldest beyond ``_LOG_BACKUPS``),
    copies the log to ``.1`` and truncates it in place. Copy + truncate rather
    than rename because the daemon holds the file open in append mode.
    """
    try:
        if log_path.stat().st_size <= _LOG_MAX_BYTES:
            return
        for i in range(_LOG_BACKUPS, 1, -1):
            older = log_path.with_name(f"{log_path.name}.{i - 1}")
            if older.exists():
                older.replace(log_path.with_name(f"{log_path.name}.{i}"))
        shutil.copyfile(log_path, log_path.with_name(f"{log_path.name}.1"))
        os.truncate(log_path, 0)
    except OSError:
        return  # best effort — never let log housekeeping break a daemon


def _daemon_log_tail(log_path: Path, n: int = 25) -> str:
    """Return the last ``n`` significant lines of a daemon log for error context.

    Reads only the last ``_LOG_TAIL_BYTES`` of the file. Drops the high-volume
    Arrow Acero alignment warnings so a real traceback (e.g. a DuckDB
    BinderException from a schema-drifted index) isn't buried.
    """
    try:
        with log_path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - _LOG_TAIL_BYTES))
            lines = fh.read().decode(errors="replace").splitlines()
    except OSError:
        return "(no service log)"
    significant = [ln for ln in lines if "poorly aligned" not in ln]
    tail = (significant or lines)[-n:]
    return "--- service log tail ---\n" + "\n".join(tail)


def _installed_version() -> str:
    """Return the installed testerkit version string."""
    from testerkit import __version__

    return __version__


def _version_tuple(v: str) -> tuple[int, ...]:
    """Parse a version string into a comparable tuple of ints."""
    parts: list[int] = []
    for segment in v.split("."):
        digits = ""
        for ch in segment:
            if ch.isdigit():
                digits += ch
            else:
                break
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


# How long ``acquire`` waits for the daemon lock before it looks for a maintenance marker.
_LOCK_TIMEOUT = 10.0
# With no marker, whoever holds the lock may be starting the daemon: wait as long as a start may
# take, plus stopping the old one and reading the new one's PID. Giving up sooner ends a run
# before it has tested anything.
_STARTING_WAIT = _SPAWN_TIMEOUT + _LOCK_TIMEOUT
# The lock is held for about a millisecond unless a daemon is being started.
_LOCK_POLL = 0.01

# While a live process has left a maintenance marker (``data prune`` rebuilding an index
# under the lock), ``acquire`` keeps waiting this long (seconds) before it gives up.
_MAINTENANCE_NAME = "_maintenance.json"
_MAINTENANCE_WAIT = 1800.0


class MaintenanceTimeout(Timeout):
    """The daemon lock stayed held by a maintenance job (a live process) past the wait bound."""

    def __init__(self, lock_file: str, what: str, pid: int, waited: float) -> None:
        super().__init__(lock_file)
        self.what, self.pid, self.waited = what, pid, waited

    def __reduce__(self) -> tuple[Any, ...]:
        return self.__class__, (self._lock_file, self.what, self.pid, self.waited)

    def __str__(self) -> str:
        return (
            f"Gave up after {self.waited:.0f}s waiting for {self.what} (process {self.pid}) "
            f"to release '{self._lock_file}'. Wait for it to finish, or stop that process."
        )


@contextlib.contextmanager
def maintenance_marker(daemon_dir: Path, what: str) -> Iterator[None]:
    """Mark *daemon_dir* as under maintenance (this pid, start time, *what*) so clients
    that need its daemon wait instead of timing out. Removed on exit."""
    marker = daemon_dir / _MAINTENANCE_NAME
    write_state_atomic(marker, {"pid": os.getpid(), "started": time.time(), "what": what})
    try:
        yield
    finally:
        marker.unlink(missing_ok=True)


def read_maintenance(daemon_dir: Path) -> dict[str, Any] | None:
    """The live maintenance marker in *daemon_dir*, or ``None``. A marker whose process is
    dead (or that cannot be read) is removed."""
    marker = daemon_dir / _MAINTENANCE_NAME
    try:
        data = json.loads(marker.read_text())
        pid = int(data["pid"])
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        marker.unlink(missing_ok=True)
        return None
    if not _pid_alive(pid):
        marker.unlink(missing_ok=True)
        return None
    return data


def write_state_atomic(state: Path, data: dict[str, Any]) -> None:
    """Write the daemon state file so a reader never sees it truncated.

    Readers that don't take the lock (tests, status tools) must see either the
    old or the new content — ``write_text`` truncates first. Write a sibling
    temp file, then ``os.replace`` it into place.
    """
    tmp = state.with_name(f"{state.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data))
    os.replace(tmp, state)


def _check_pid_liveness(pid: int) -> bool | None:
    """Check without sending a signal. Return None if the OS cannot tell us."""
    if pid <= 0:
        return False
    try:
        return psutil.pid_exists(pid)
    except (ProcessLookupError, OverflowError):
        # A file name can carry numbers too large to be process IDs.
        return False
    except PermissionError:
        return True
    except OSError:
        return None


def _pid_alive(pid: int) -> bool:
    """Whether the process is known to exist."""
    return _check_pid_liveness(pid) is True


def _still_running(pid: int, seen: dict[int, psutil.Process]) -> bool:
    """Whether the process first *seen* under *pid* still runs. Another program that got the
    number since is not it."""
    try:
        if pid not in seen:
            seen[pid] = psutil.Process(pid)
        if seen[pid].is_running():
            return True
    except (psutil.Error, ValueError):
        pass
    seen.pop(pid, None)
    return False


# The daemons this process started, which are meant to outlive it. A ``Popen`` collected while
# its process runs warns "subprocess is still running", which fails a run under
# ``filterwarnings = error``; holding the handle prevents that.
_started: list[subprocess.Popen] = []
_started_lock = threading.Lock()  # daemons of different dirs start from different threads


def _keep(proc: subprocess.Popen) -> None:
    """Hold *proc*'s handle, and let go of (and reap) the daemons that have since ended."""
    with _started_lock:
        _started[:] = [kept for kept in _started if kept.poll() is None]
        _started.append(proc)


class TesterKitUpdatedError(RuntimeError):
    """This program still runs an older TesterKit than a running service it cannot use."""

    __test__ = False  # the name starts like a test class


_update_notice: str | None = None


def note_update(message: str) -> None:
    global _update_notice
    _update_notice = message


def update_notice() -> str | None:
    """What this process was last told about a newer service, for a program that ends with
    its own closing lines: the refusal itself may only have reached a log."""
    return _update_notice


def _this_program() -> str:
    """The command this process was started with, shortened to what names it."""
    return " ".join([Path(sys.argv[0]).name, *sys.argv[1:3]]).strip() or "python"


class DaemonManager:
    """Base class for ref-counted daemon lifecycle management.

    Subclasses set the four ``_*_name`` class variables. The simple
    case (DuckDB events / runs daemons) sets ``_daemon_module`` and
    ``_port_file`` and inherits the default ``_spawn_cmd`` /
    ``_post_spawn_state`` shown below. Daemons that need extra
    arguments (e.g. ``FlightDaemonManager`` passes host/port) override
    those methods directly.
    """

    _state_name: str
    _lock_name: str
    _ready_name: str
    _pid_name: str
    # Optional class-level shortcuts for the common DuckDB-style daemons.
    # Set by subclasses; ``None`` means the subclass overrides
    # ``_spawn_cmd`` / ``_post_spawn_state`` directly.
    _daemon_module: str | None = None
    _port_file: str | None = None

    def __init__(self, daemon_dir: Path) -> None:
        # Absolute, so the spawned daemon (and every ``file_path`` it indexes)
        # never depends on the cwd of whichever process spawned or reads it.
        self._dir = daemon_dir.resolve()

    # -- Client-side API -----------------------------------------------------

    @contextlib.contextmanager
    def _hold_lock(self) -> Iterator[None]:
        """Hold the daemon lock. After ``_LOCK_TIMEOUT`` without it, a lock held beside a live
        maintenance marker is waited for (said once) up to ``_MAINTENANCE_WAIT``; with no
        live marker, up to ``_STARTING_WAIT`` in all."""
        path = self._dir / self._lock_name
        lock = FileLock(path, timeout=_LOCK_TIMEOUT, poll_interval=_LOCK_POLL)
        try:
            lock.acquire()
        except Timeout:
            marker = read_maintenance(self._dir)
            if marker is None:
                lock.acquire(timeout=max(0.0, _STARTING_WAIT - _LOCK_TIMEOUT))
            else:
                self._wait_for_maintenance(lock, marker)
        try:
            yield
        finally:
            lock.release()

    def _wait_for_maintenance(self, lock: BaseFileLock, marker: dict[str, Any]) -> None:
        """Take *lock* once the job that left *marker* is done."""
        what, pid = str(marker.get("what", "maintenance")), int(marker["pid"])
        warn(
            f"Waiting for {what} (process {pid}, started "
            f"{time.strftime('%H:%M:%S', time.localtime(float(marker.get('started', 0))))}) "
            f"to finish before starting the service in {self._dir}.",
            stacklevel=4,
        )
        began = time.monotonic()
        while True:
            try:
                lock.acquire(timeout=min(_LOCK_TIMEOUT, 5.0))
                return
            except Timeout:
                waited = time.monotonic() - began
                if read_maintenance(self._dir) is None:
                    raise
                if waited >= _MAINTENANCE_WAIT:
                    raise MaintenanceTimeout(lock.lock_file, what, pid, waited) from None

    def acquire(self) -> None:
        """Acquire a reference to the daemon, starting it if needed."""
        check_renamed_service_variables()
        self._dir.mkdir(parents=True, exist_ok=True)
        state = self._dir / self._state_name
        # Worked out before the lock: the first time in a process it imports the daemon's
        # module and builds its schema, and every other client would wait for that.
        self._daemon_identity()

        with self._hold_lock():
            self._drop_copied_state()
            if state.exists():
                try:
                    data = json.loads(state.read_text())
                    if service := self._service(data):
                        if self._serves_this_folder(data) and not self._can_reuse(data):
                            self._refuse_newer(data, service)
                        if self._can_reuse(data) and self._serves_this_folder(data):
                            refs: list[int] = data.get("refs", [])
                            if os.getpid() not in refs:
                                refs.append(os.getpid())
                            data["refs"] = refs
                            write_state_atomic(state, data)
                            self._register_cleanup()
                            return
                        else:
                            # Expected after an upgrade or a renamed folder: a log line, not a
                            # warning, so a project with ``filterwarnings = error`` still
                            # starts its run.
                            logger.warning(
                                "Restarting %s service (running instance is incompatible with "
                                "this client)",
                                type(self).__name__,
                            )
                            self._kill_daemon(service)
                            state.unlink(missing_ok=True)
                            (self._dir / self._ready_name).unlink(missing_ok=True)
                            (self._dir / self._pid_name).unlink(missing_ok=True)
                except (json.JSONDecodeError, OSError, KeyError, TypeError) as exc:
                    logger.warning("Stale service state, respawning: %s", exc)
                state.unlink(missing_ok=True)

            self._spawn()
            pid = self._read_pid()

            data = {
                "pid": pid,
                "refs": [os.getpid()],
                "daemon_dir": str(self._dir),
                "daemon_dir_id": self._dir_id(),
                **self._daemon_identity(),
            }
            data.update(self._post_spawn_state())
            write_state_atomic(state, data)

        self._register_cleanup()

    def acquire_running(self, label: str) -> str:
        """Acquire a ref to this folder's daemon only if one is running that this client can
        use, and return its Flight location. Raises otherwise: it starts and replaces nothing."""
        with self._hold_lock():
            data = self.read_state()
            service = self._service(data)
            if service and not self._can_reuse(data):
                self._refuse_newer(data, service)
            if not (service and self._can_reuse(data)):
                raise RuntimeError(f"no {label} service is running: {self._dir}")
            if os.getpid() not in data.setdefault("refs", []):
                data["refs"].append(os.getpid())
            write_state_atomic(self._dir / self._state_name, data)
            self._register_cleanup()
        return wait_for_location(self, self._dir, label)

    def release(self) -> None:
        """No-op. The daemon prunes dead client PIDs itself via
        monitor_refs() every poll cycle — no blocking lock needed on
        the caller's exit path. Ctrl+C on ``testerkit serve`` is instant."""
        return

    def read_state(self) -> dict:
        """Read the current state file. Returns empty dict if missing, or if it came with a
        copy of another folder."""
        state = self._dir / self._state_name
        if not state.exists():
            return {}
        try:
            data = json.loads(state.read_text())
        except (json.JSONDecodeError, OSError):
            return {}
        return {} if self._is_copied(data) else data

    def _is_copied(self, data: dict[str, Any]) -> bool:
        """Whether this state describes the daemon of another folder: the project this one was
        copied from. A copy is a new folder on the disk; one that was moved, renamed or is
        reached by a second path is still the same, whatever is at its old path now."""
        served = data.get("daemon_dir_id")
        if served is None or served == self._dir_id():
            return False
        try:  # the id of one folder can change when its disk is mounted again
            return not os.path.samefile(data["daemon_dir"], self._dir)
        except (KeyError, TypeError, OSError):
            return True

    def _serves_this_folder(self, data: dict[str, Any]) -> bool:
        """False for a daemon started before the folder was moved or renamed: it still reads
        and writes under the old path."""
        served = data.get("daemon_dir", str(self._dir))
        try:
            return os.path.samefile(served, self._dir)
        except OSError:
            return False

    def _dir_id(self) -> list[int]:
        """What the file system knows the folder by."""
        found = self._dir.stat()
        return [found.st_dev, found.st_ino]

    def _drop_copied_state(self) -> None:
        """Forget a daemon that belongs to the folder this one was copied from. It is still
        serving that folder, so it is left running. Called with the lock held."""
        state = self._dir / self._state_name
        if state.exists() and not self.read_state():
            for name in (self._state_name, self._ready_name, self._pid_name):
                (self._dir / name).unlink(missing_ok=True)

    def _service(self, data: dict[str, Any]) -> psutil.Process | None:
        """The running daemon that the state *data* describes, or ``None``.

        A process number alone does not prove it: after a crash the state file stays, and the
        system may give the number to another program, which must never be stopped. A daemon's
        command names its module and its folder (the recorded one, if it was moved since)."""
        try:
            process = psutil.Process(data["pid"])
            command = process.cmdline()
        except (KeyError, TypeError, ValueError, psutil.Error):
            return None
        folder = data.get("daemon_dir", str(self._dir))
        ours = folder in command and any(arg.startswith("testerkit.data.") for arg in command)
        return process if ours else None

    def running(self) -> psutil.Process | None:
        """This folder's daemon, or ``None`` when none runs. Starts nothing."""
        return self._service(self.read_state())

    @staticmethod
    def _kill_daemon(service: psutil.Process) -> None:
        """Kill a daemon process and wait for it to exit."""
        try:
            service.terminate()
            service.wait(timeout=2)
        except psutil.TimeoutExpired:
            with contextlib.suppress(psutil.Error):
                service.kill()
        except psutil.Error:
            pass

    def acquire_answering(self, label: str, probe: Callable[[str], bool]) -> str:
        """Acquire the daemon and return its Flight location, replacing one that is alive but
        does not answer *probe* (a crashed or stuck Flight thread).

        Several clients find a stuck daemon at once. Only the first replaces it; the others
        wait for the lock and use the new one, which is a different process by then."""
        self.acquire()
        location = wait_for_location(self, self._dir, label)
        pid = self.read_state().get("pid")
        if probe(location):
            return location
        # A log line, not a warning, so a project with ``filterwarnings = error`` keeps its run.
        logger.warning("%s service at %s is not responding; replacing it", label, location)
        with self._hold_lock():
            running = self.read_state()
            if running.get("pid") == pid:
                self._refuse_newer(running, self._service(running))
                self._stop_and_forget()
        self.acquire()
        return wait_for_location(self, self._dir, label)

    def force_restart(self, *, while_stopped: Callable[[], None] | None = None) -> None:
        """Kill a running daemon unconditionally so it rebuilds on next access.

        ``while_stopped`` runs after the daemon is gone and before the lock is released,
        so no new daemon can start (or open the index) while it works."""
        with FileLock(self._dir / self._lock_name, timeout=10):
            self.refuse_newer_running()
            self._stop_and_forget()
            if while_stopped is not None:
                while_stopped()

    def _stop_and_forget(self) -> None:
        """Kill this folder's daemon, if one runs, and drop its files. Called with the lock held."""
        self._drop_copied_state()
        state = self._dir / self._state_name
        if state.exists():
            try:
                data = json.loads(state.read_text())
                if service := self._service(data):
                    self._kill_daemon(service)
            except (json.JSONDecodeError, OSError, KeyError, TypeError):
                pass
            state.unlink(missing_ok=True)
        (self._dir / self._ready_name).unlink(missing_ok=True)
        (self._dir / self._pid_name).unlink(missing_ok=True)

    # -- Subclass hooks ------------------------------------------------------

    def _daemon_identity(self) -> dict[str, Any]:
        """The compatibility identity stamped into the state file on spawn —
        what ``_can_reuse`` later compares against.

        Default: the testerkit version (the version-ratchet). A subclass with a
        projection fingerprint overrides this to add e.g. ``{"fingerprint":
        ...}`` so reuse can key on it.
        """
        return {"testerkit_version": _installed_version()}

    def _can_reuse(self, running_state: dict[str, Any]) -> bool:
        """Whether THIS client may reuse the running daemon described by
        ``running_state`` (its state-file dict).

        Default reproduces the version ratchet exactly: reuse iff the
        running daemon's version is >= ours (an older-or-equal client rides
        a newer daemon; a newer client does not reuse an older one — it
        respawns/upgrades). A subclass keying on a fingerprint also requires
        an exact match of it.
        """
        daemon_version = running_state.get("testerkit_version", "0.0.0")
        return _version_tuple(daemon_version) >= _version_tuple(_installed_version())

    def _is_newer(self, running_state: dict[str, Any]) -> bool:
        """Whether the running daemon belongs to a newer TesterKit than this program."""
        daemon_version = running_state.get("testerkit_version", "0.0.0")
        return _version_tuple(daemon_version) > _version_tuple(_installed_version())

    def _refuse_newer(self, running_state: dict[str, Any], service: psutil.Process | None) -> None:
        """Called before a running daemon this program cannot use would be stopped: an older
        program never stops a newer service.

        Raises:
            TesterKitUpdatedError: The daemon is a newer TesterKit's.
        """
        if not self._is_newer(running_state):
            return
        theirs = running_state.get("testerkit_version")
        mine = _installed_version()
        # A program that started after the service did was never talking to an older one: what
        # is old is its installation, and restarting it would change nothing.
        if service is not None and psutil.Process().create_time() > service.create_time():
            message = (
                f"The service in {self._dir} belongs to a newer TesterKit ({theirs}) than "
                f"this environment has ({mine}). Update TesterKit in this environment: "
                f"{sys.prefix}"
            )
        else:
            message = (
                f"TesterKit was updated: the service in {self._dir} belongs to a newer "
                f"TesterKit ({theirs}) than this program runs ({mine}). Restart this "
                f"program: {_this_program()} (process {os.getpid()})."
            )
        note_update(message)
        raise TesterKitUpdatedError(message)

    def refuse_newer_running(self) -> None:
        """Before files that a running service knows of are deleted.

        Raises:
            TesterKitUpdatedError: The running service is a newer TesterKit's.
        """
        state = self.read_state()
        if service := self._service(state):
            self._refuse_newer(state, service)

    def _spawn_cmd(self) -> list[str]:
        """Command to spawn the daemon process.

        Default uses ``_daemon_module`` if set: ``python -m <module>
        <dir>``. Subclasses with extra args override this method.
        """
        if self._daemon_module is None:
            raise NotImplementedError(
                f"{type(self).__name__} must set _daemon_module or override _spawn_cmd"
            )
        return [sys.executable, "-m", self._daemon_module, str(self._dir)]

    def _post_spawn_state(self) -> dict:
        """Extra fields to store in state file after spawn.

        Default uses ``_port_file`` if set: read the port file the
        daemon writes before signalling ready, return ``{"location":
        ...}``. Subclasses without a port file override or fall back
        to the empty default.
        """
        if self._port_file is None:
            return {}
        return {"location": (self._dir / self._port_file).read_text().strip()}

    # -- Daemon-side API -----------------------------------------------------

    def write_ready(self) -> None:
        """Write PID and ready files, update state. Called from daemon.

        If the ready file was already written (e.g. Flight writes its port
        file with actual content), this will not overwrite it — subclasses
        that pre-write the ready file should call this after.
        """
        (self._dir / self._pid_name).write_text(str(os.getpid()))
        ready = self._dir / self._ready_name
        if not ready.exists():
            ready.write_text("ok")

        lock = FileLock(self._dir / self._lock_name, timeout=10)
        state = self._dir / self._state_name
        with lock:
            if state.exists():
                try:
                    data = json.loads(state.read_text())
                    data["pid"] = os.getpid()
                    write_state_atomic(state, data)
                except (json.JSONDecodeError, OSError, TypeError) as exc:
                    warn(
                        f"Failed to update service state: {exc}",
                        stacklevel=2,
                    )

    def update_state(self, **extra: object) -> None:
        """Merge extra fields into the state file. Called from daemon."""
        lock = FileLock(self._dir / self._lock_name, timeout=10)
        state = self._dir / self._state_name
        with lock:
            if state.exists():
                try:
                    data = json.loads(state.read_text())
                    data.update(extra)
                    write_state_atomic(state, data)
                except (json.JSONDecodeError, OSError, TypeError) as exc:
                    warn(
                        f"Failed to update service state: {exc}",
                        stacklevel=2,
                    )

    def monitor_refs(
        self,
        *,
        idle_timeout: float = _IDLE_TIMEOUT,
        poll_interval: float = _POLL_INTERVAL,
        busy: Callable[[], bool] | None = None,
    ) -> None:
        """Block until refs drop to zero and idle timeout expires.

        Called from daemon processes to know when to shut down. ``busy`` reports work the
        daemon still has queued (nothing holds a ref for it); while it returns true the
        daemon is not idle, so it does not shut down and drop that work.
        """
        state = self._dir / self._state_name
        lock = FileLock(self._dir / self._lock_name, timeout=10)
        idle_since: float | None = None
        clients: dict[int, psutil.Process] = {}

        log_path = self._dir / "_daemon.log"
        while True:
            time.sleep(poll_interval)
            rotate_daemon_log(log_path)

            with lock:
                if not state.exists():
                    break
                try:
                    data = json.loads(state.read_text())
                    if data.get("pid") != os.getpid():
                        break  # another daemon's: this one's folder was moved
                    refs: list[int] = data.get("refs", [])
                    # The daemon is never its own client: work it does through its own
                    # client code (the events daemon sealing abandoned sessions) registers
                    # its pid, which would otherwise keep it running forever.
                    live = [p for p in refs if p != os.getpid() and _still_running(p, clients)]
                    if live != refs:
                        data["refs"] = live
                        write_state_atomic(state, data)
                        refs = live
                except (json.JSONDecodeError, OSError):
                    break

            if not refs and not (busy is not None and busy()):
                if idle_since is None:
                    idle_since = time.monotonic()
                elif time.monotonic() - idle_since >= idle_timeout:
                    break
            else:
                idle_since = None

    def replaced(self, pid: int | None = None) -> bool:
        """Whether a live daemon other than *pid* (default: this process) serves this path. A
        project was moved and a new one made at its old path: the files here are the new
        project's, which would lose its daemon if this one removed them."""
        try:
            owner = int((self._dir / self._pid_name).read_text().strip())
        except (OSError, ValueError):
            return False
        if owner == (pid or os.getpid()):
            return False
        return self._service({**self.read_state(), "pid": owner}) is not None

    def cleanup_state_files(self, pid: int | None = None) -> None:
        """Remove the state, ready and PID files of daemon *pid*: by default this process, on
        its way out. ``daemon stop`` names the one it killed, which may still count as alive.

        Another live daemon's files stay: see :meth:`replaced`."""
        if not self._dir.is_dir():
            return
        with FileLock(self._dir / self._lock_name, timeout=5):
            if self.replaced(pid):
                return
            (self._dir / self._state_name).unlink(missing_ok=True)
            (self._dir / self._ready_name).unlink(missing_ok=True)
            (self._dir / self._pid_name).unlink(missing_ok=True)

    # -- Internal ------------------------------------------------------------

    def _spawn(self) -> None:
        """Spawn daemon as a detached process, wait for ready file.

        stdout/stderr are appended to ``_daemon.log`` in the daemon's
        directory. Without a log sink the daemon's warnings (ingest
        failures, schema-drift rebuilds, exceptions) vanish into
        ``/dev/null`` and a misbehaving daemon looks identical to a
        healthy one. With it, ``tail -f`` on the file shows the
        actual reason a query is empty / slow / wrong.
        """
        ready_file = self._dir / self._ready_name
        ready_file.unlink(missing_ok=True)

        # Prefix with ``taskset`` (when available) so gRPC/Arrow/DuckDB size
        # their thread pools to a small core budget — they read the core count
        # at import, before any daemon code (or even ``import testerkit``) runs.
        cmd = _taskset_prefix(str(self._dir)) + self._spawn_cmd()
        log_path = self._dir / "_daemon.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        rotate_daemon_log(log_path)
        log_handle = open(log_path, "ab", buffering=0)
        kwargs: dict = {
            "stdout": log_handle,
            "stderr": subprocess.STDOUT,
            "close_fds": True,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = (
                subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
            )
        else:
            kwargs["start_new_session"] = True

        try:
            proc = subprocess.Popen(cmd, **kwargs)
        finally:
            # Daemon inherits the file descriptor; we close ours so
            # the parent process doesn't keep the log file open.
            log_handle.close()
        _keep(proc)

        deadline = time.monotonic() + _SPAWN_TIMEOUT
        while time.monotonic() < deadline:
            if ready_file.exists():
                return
            if proc.poll() is not None:
                raise RuntimeError(
                    f"Service exited (code {proc.returncode}) before signaling ready. "
                    f"dir={self._dir}, cmd={cmd}\n{_daemon_log_tail(log_path)}"
                )
            time.sleep(0.05)

        proc.kill()
        proc.wait(timeout=2)
        raise RuntimeError(
            f"Service failed to start within {_SPAWN_TIMEOUT}s. dir={self._dir}, "
            f"cmd={cmd}\n{_daemon_log_tail(log_path)}"
        )

    def _read_pid(self) -> int:
        """Read the daemon PID from its PID file."""
        pid_file = self._dir / self._pid_name
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if pid_file.exists():
                try:
                    return int(pid_file.read_text().strip())
                except ValueError:
                    pass
            time.sleep(0.05)
        raise RuntimeError("Service did not write PID file")

    def _register_cleanup(self) -> None:
        key = str(self._dir) + ":" + self._state_name
        if key in _acquired:
            return
        _acquired[key] = self

        def _cleanup() -> None:
            mgr = _acquired.pop(key, None)
            if mgr is not None:
                try:
                    mgr.release()
                except Exception:  # noqa: BLE001 — deliberately broad for atexit cleanup
                    pass

        atexit.register(_cleanup)

        # No signal handlers — release() is a no-op so there is nothing
        # to do on SIGINT/SIGTERM. pytest and uvicorn both manage their
        # own signal handling; installing a handler here only interferes.


def wait_for_location(mgr: DaemonManager, store_dir: Path, label: str) -> str:
    """Poll the daemon's state file until it writes its Flight location (up to 5s).

    Shared by every store's manager (events / runs / files). ``label`` names
    the store in the timeout error.
    """
    deadline = time.monotonic() + 5.0
    while True:
        location = mgr.read_state().get("location")
        if location:
            return location
        if time.monotonic() >= deadline:
            raise RuntimeError(
                f"{label} service started but no location in state after 5s: {store_dir}"
            )
        time.sleep(0.05)
