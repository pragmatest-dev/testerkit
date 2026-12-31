"""Unit tests for the ``DaemonManager`` reuse-decision seam.

These exercise ``_can_reuse`` / ``_daemon_identity`` as pure functions —
no daemon is spawned. Constructing a ``DaemonManager`` subclass against a
``tmp_path`` directory is fine (it only sets ``self._dir``); only
``acquire()`` spawns a process, and these tests never call it.
"""

from __future__ import annotations

import importlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import psutil
import pytest
from filelock import FileLock, Timeout

from testerkit.data import _daemon_lifecycle
from testerkit.data._daemon_lifecycle import (
    DaemonManager,
    MaintenanceTimeout,
    _installed_version,
    _pid_alive,
    _still_running,
    maintenance_marker,
    write_state_atomic,
)


class _ToyManager(DaemonManager):
    """Minimal concrete subclass — just enough class attrs to construct."""

    _state_name = "_toy.json"
    _lock_name = "_toy.lock"
    _ready_name = "_toy_ready"
    _pid_name = "_toy_pid"


def _every_command_is(monkeypatch: pytest.MonkeyPatch, *command: object) -> None:
    """Make every process look as if *command* had started it."""
    monkeypatch.setattr(psutil.Process, "cmdline", lambda self: [str(arg) for arg in command])


@pytest.fixture
def killed(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """The pids of the daemons a manager would have killed; none is."""
    pids: list[int] = []
    monkeypatch.setattr(
        DaemonManager, "_kill_daemon", staticmethod(lambda service: pids.append(service.pid))
    )
    return pids


class _FingerprintManager(DaemonManager):
    """Toy subclass keying reuse on a fingerprint instead of version.

    Proves the seam: a subclass can override both hooks to change the
    reuse policy without touching ``acquire()``.
    """

    _state_name = "_fp.json"
    _lock_name = "_fp.lock"
    _ready_name = "_fp_ready"
    _pid_name = "_fp_pid"

    def _daemon_identity(self) -> dict[str, Any]:
        return {"fingerprint": "abc"}

    def _can_reuse(self, running_state: dict[str, Any]) -> bool:
        return running_state.get("fingerprint") == "abc"


def test_default_daemon_identity_is_testerkit_version(tmp_path: Path) -> None:
    mgr = _ToyManager(tmp_path)
    assert mgr._daemon_identity() == {"testerkit_version": _installed_version()}


def test_default_can_reuse_older_running_version_is_false(tmp_path: Path) -> None:
    mgr = _ToyManager(tmp_path)
    # An old running daemon (0.0.1) is older than whatever is installed
    # (always >= 0.0.1 in practice) so the client should NOT reuse it.
    assert mgr._can_reuse({"testerkit_version": "0.0.1"}) is False


def test_default_can_reuse_equal_running_version_is_true(tmp_path: Path) -> None:
    mgr = _ToyManager(tmp_path)
    assert mgr._can_reuse({"testerkit_version": _installed_version()}) is True


def test_default_can_reuse_newer_running_version_is_true(tmp_path: Path) -> None:
    mgr = _ToyManager(tmp_path)
    # A running daemon "from the future" (higher version than installed)
    # is still reusable under the ratchet: only strictly-older is rejected.
    assert mgr._can_reuse({"testerkit_version": "999.0.0"}) is True


def test_default_can_reuse_missing_version_defaults_to_0_0_0(tmp_path: Path) -> None:
    mgr = _ToyManager(tmp_path)
    # No testerkit_version key at all -> treated as "0.0.0", i.e. older ->
    # not reusable (matches current `.get("testerkit_version", "0.0.0")` default).
    assert mgr._can_reuse({}) is False


def test_fingerprint_seam_matching_fingerprint_reuses(tmp_path: Path) -> None:
    mgr = _FingerprintManager(tmp_path)
    assert mgr._daemon_identity() == {"fingerprint": "abc"}
    assert mgr._can_reuse({"fingerprint": "abc"}) is True


def test_fingerprint_seam_mismatched_fingerprint_respawns(tmp_path: Path) -> None:
    mgr = _FingerprintManager(tmp_path)
    assert mgr._can_reuse({"fingerprint": "xyz"}) is False
    assert mgr._can_reuse({}) is False


@pytest.mark.parametrize(
    ("module", "name"),
    [
        ("runs_duckdb_manager", "RunsDuckDBManager"),
        ("duckdb_manager", "DuckDBDaemonManager"),
    ],
)
def test_store_manager_reuses_on_fingerprint_and_same_or_newer_version(
    tmp_path: Path, module: str, name: str
) -> None:
    """Runs and events reuse a daemon only with a matching projection fingerprint
    AND a same-or-newer version. Pure — no daemon spawned."""
    mgr = getattr(importlib.import_module(f"testerkit.data.{module}"), name)(tmp_path)
    identity = mgr._daemon_identity()
    assert identity["testerkit_version"] == _installed_version()

    assert mgr._can_reuse(identity) is True
    assert mgr._can_reuse({**identity, "testerkit_version": "999.0.0"}) is True
    assert mgr._can_reuse({**identity, "testerkit_version": "0.0.1"}) is False
    assert mgr._can_reuse({**identity, "fingerprint": "deadbeef0000"}) is False
    newer_other = {"testerkit_version": "999.0.0", "fingerprint": "deadbeef0000"}
    assert mgr._can_reuse(newer_other) is False
    assert mgr._can_reuse({"testerkit_version": "999.0.0"}) is False  # pre-fingerprint daemon
    assert mgr._can_reuse({}) is False


def test_state_file_reader_never_sees_a_truncated_file(tmp_path: Path) -> None:
    """An unlocked reader must always see complete JSON while the state file
    is being rewritten (no truncate-then-write window)."""
    state = tmp_path / "_toy.json"
    write_state_atomic(state, {"pid": 1, "refs": []})
    stop = threading.Event()
    bad: list[Exception] = []

    def reader() -> None:
        while not stop.is_set():
            try:
                json.loads(state.read_text())
            except ValueError as exc:
                bad.append(exc)

    t = threading.Thread(target=reader)
    t.start()
    try:
        for i in range(2000):
            write_state_atomic(state, {"pid": i, "refs": list(range(200))})
    finally:
        stop.set()
        t.join()
    assert not bad


def test_spawn_command_carries_an_absolute_dir_from_a_relative_one(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """A relative data dir must not reach the daemon as-is: it would index
    relative ``file_path``s that break for any reader in another cwd."""

    class _Module(_ToyManager):
        _daemon_module = "toy.module"

    monkeypatch.chdir(tmp_path)
    cmd = _Module(Path("data/runs"))._spawn_cmd()
    assert Path(cmd[-1]).is_absolute()
    assert cmd[-1] == str((tmp_path / "data" / "runs").resolve())


# -- Daemon log cap (scaling) ---------------------------


def test_daemon_log_tail_reads_only_the_end_of_a_huge_log(tmp_path: Path) -> None:
    """A multi-GB log must not be loaded whole when a spawn fails."""
    from testerkit.data import _daemon_lifecycle as lc

    log = tmp_path / "_daemon.log"
    filler = b"old line that must never be read\n" * 20_000  # ~660 KB, > the tail window
    log.write_bytes(filler + b"Traceback: the real failure\n")
    window = lc._LOG_TAIL_BYTES
    assert log.stat().st_size > window

    out = lc._daemon_log_tail(log)

    assert "the real failure" in out
    # Only the last window was read: far fewer lines than the file holds.
    assert len(out) <= window + 200


def test_daemon_log_rotates_when_over_the_cap(tmp_path: Path, monkeypatch) -> None:
    from testerkit.data import _daemon_lifecycle as lc

    monkeypatch.setattr(lc, "_LOG_MAX_BYTES", 1000)
    monkeypatch.setattr(lc, "_LOG_BACKUPS", 2)
    log = tmp_path / "_daemon.log"

    for generation in range(5):
        log.write_bytes(f"gen{generation}\n".encode() * 300)  # 1.5+ KB, over the cap
        lc.rotate_daemon_log(log)
        assert log.stat().st_size == 0  # current log restarts empty

    backups = sorted(p.name for p in tmp_path.glob("_daemon.log.*"))
    assert backups == ["_daemon.log.1", "_daemon.log.2"]  # bounded: no more than _LOG_BACKUPS
    assert b"gen4" in (tmp_path / "_daemon.log.1").read_bytes()
    assert b"gen3" in (tmp_path / "_daemon.log.2").read_bytes()


def test_daemon_log_under_the_cap_is_left_alone(tmp_path: Path) -> None:
    from testerkit.data import _daemon_lifecycle as lc

    log = tmp_path / "_daemon.log"
    log.write_bytes(b"small\n")
    lc.rotate_daemon_log(log)
    assert log.read_bytes() == b"small\n"
    assert not list(tmp_path.glob("_daemon.log.*"))


class _AcquirableManager(_ToyManager):
    """A manager whose ``acquire`` takes the lock but spawns nothing."""

    def _spawn(self) -> None:
        pass

    def _read_pid(self) -> int:
        return 1

    def _register_cleanup(self) -> None:
        pass


def _hold_lock(mgr: DaemonManager, seconds: float, marker: bool) -> threading.Thread:
    """Hold the manager's lock (a slow index rebuild) for *seconds*, with or without the marker."""
    held = threading.Event()

    def run() -> None:
        with FileLock(mgr._dir / mgr._lock_name):
            if marker:
                with maintenance_marker(mgr._dir, "a slow rebuild"):
                    held.set()
                    time.sleep(seconds)
            else:
                held.set()
                time.sleep(seconds)

    thread = threading.Thread(target=run)
    thread.start()
    assert held.wait(5)
    return thread


def test_acquire_waits_for_a_live_maintenance_job_and_says_so_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_daemon_lifecycle, "_LOCK_TIMEOUT", 0.3)
    mgr = _AcquirableManager(tmp_path)
    thread = _hold_lock(mgr, 1.5, marker=True)
    with pytest.warns(UserWarning, match="Waiting for a slow rebuild") as seen:
        mgr.acquire()  # past the 0.3 s lock timeout, so it only returns by waiting
    thread.join()
    assert sum("Waiting for a slow rebuild" in str(w.message) for w in seen) == 1
    assert not (tmp_path / _daemon_lifecycle._MAINTENANCE_NAME).exists()


def test_acquire_gives_up_after_the_bound_naming_the_cause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_daemon_lifecycle, "_LOCK_TIMEOUT", 0.2)
    monkeypatch.setattr(_daemon_lifecycle, "_MAINTENANCE_WAIT", 0.5)
    mgr = _AcquirableManager(tmp_path)
    thread = _hold_lock(mgr, 2.0, marker=True)
    with pytest.warns(UserWarning), pytest.raises(MaintenanceTimeout, match="a slow rebuild"):
        mgr.acquire()
    thread.join()


def test_pid_alive_never_signals_a_process(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected_signal(pid: int, sig: int) -> None:
        pytest.fail(f"liveness check sent signal {sig} to {pid}")

    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    with subprocess.Popen(
        [sys.executable, "-c", "import sys; sys.stdin.read()"],
        stdin=subprocess.PIPE,
        creationflags=flags,
    ) as child:
        monkeypatch.setattr(os, "kill", unexpected_signal)
        assert _pid_alive(child.pid)
        child.communicate(timeout=10)
        assert child.returncode == 0
        assert not _pid_alive(child.pid)
    assert not _pid_alive(0)
    assert not _pid_alive(1 << 100)


def test_a_marker_from_a_dead_process_is_ignored_and_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_daemon_lifecycle, "_LOCK_TIMEOUT", 0.2)
    monkeypatch.setattr(_daemon_lifecycle, "_STARTING_WAIT", 0.2)
    mgr = _AcquirableManager(tmp_path)
    dead = subprocess.Popen(["true"])
    dead.wait()
    marker = tmp_path / _daemon_lifecycle._MAINTENANCE_NAME
    write_state_atomic(marker, {"pid": dead.pid, "started": time.time(), "what": "old"})
    thread = _hold_lock(mgr, 1.0, marker=False)
    with pytest.raises(Timeout) as err:
        mgr.acquire()
    thread.join()
    assert not isinstance(err.value, MaintenanceTimeout)
    assert not marker.exists()


def test_with_no_marker_the_wait_ends_after_a_start_could_have(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_daemon_lifecycle, "_LOCK_TIMEOUT", 0.2)
    monkeypatch.setattr(_daemon_lifecycle, "_STARTING_WAIT", 0.2)
    mgr = _AcquirableManager(tmp_path)
    thread = _hold_lock(mgr, 1.0, marker=False)
    began = time.monotonic()
    with pytest.raises(Timeout):
        mgr.acquire()
    assert time.monotonic() - began < 0.9
    thread.join()


def test_a_client_waits_while_another_starts_the_daemon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A start may take longer than the plain lock timeout; giving up ended the run."""
    monkeypatch.setattr(_daemon_lifecycle, "_LOCK_TIMEOUT", 0.05)
    mgr = _AcquirableManager(tmp_path)
    thread = _hold_lock(mgr, 0.3, marker=False)
    mgr.acquire()
    thread.join()


@pytest.mark.parametrize("replaced_by_another", [True, False])
def test_a_stuck_daemon_is_replaced_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    killed: list[int],
    replaced_by_another: bool,
) -> None:
    """Every client that found it stuck used to kill the daemon the one before had started."""
    stuck, fresh = os.getppid(), os.getpid()  # two live processes
    _every_command_is(monkeypatch, "testerkit.data.toy", tmp_path)
    mgr = _AcquirableManager(tmp_path)
    monkeypatch.setattr(mgr, "_read_pid", lambda: fresh)
    monkeypatch.setattr(mgr, "_post_spawn_state", lambda: {"location": "fresh"})

    def serve(pid: int, location: str) -> None:
        state = _running(mgr, pid)
        write_state_atomic(state, {**json.loads(state.read_text()), "location": location})

    def probe(location: str) -> bool:
        if replaced_by_another:
            serve(fresh, "fresh")
        return location == "fresh"

    serve(stuck, "stuck")
    assert mgr.acquire_answering("toy", probe) == "fresh"
    assert killed == ([] if replaced_by_another else [stuck])


def test_a_daemon_registered_as_its_own_client_still_idles_out(tmp_path: Path) -> None:
    """The events daemon seals abandoned sessions through its own client code, which
    registers the daemon's pid; that must not keep it running forever."""

    class Manager(DaemonManager):
        _state_name = "s.json"
        _lock_name = "s.lock"
        _ready_name = "s.ready"
        _pid_name = "s.pid"

    state = tmp_path / "s.json"
    state.write_text(json.dumps({"pid": os.getpid(), "refs": [os.getpid()]}))
    thread = threading.Thread(
        target=Manager(tmp_path).monitor_refs,
        kwargs={"idle_timeout": 0.1, "poll_interval": 0.02},
        daemon=True,  # a failure must not leave the run waiting on it
    )
    thread.start()
    thread.join(timeout=10)

    assert not thread.is_alive()
    assert json.loads(state.read_text())["refs"] == []


def _running(mgr: DaemonManager, pid: int) -> Path:
    """The files a live daemon leaves in its folder."""
    state = mgr._dir / mgr._state_name
    served = {"daemon_dir": str(mgr._dir), "daemon_dir_id": mgr._dir_id()}
    write_state_atomic(state, {"pid": pid, "refs": [], **served, **mgr._daemon_identity()})
    (mgr._dir / mgr._ready_name).write_text("ok")
    return state


@pytest.mark.parametrize("call", ["acquire", "force_restart"])
def test_a_copied_folder_leaves_the_original_daemon_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, call: str
) -> None:
    """Copying a project while its daemon runs copies the daemon's state. Reusing it would
    store the copy's runs in the original; killing it would stop the original's."""
    original, copy = tmp_path / "original", tmp_path / "copy"
    original.mkdir()
    _running(_AcquirableManager(original), os.getpid())
    shutil.copytree(original, copy)
    killed: list[int] = []
    monkeypatch.setattr(DaemonManager, "_kill_daemon", staticmethod(killed.append))

    mgr = _AcquirableManager(copy)
    assert mgr.read_state() == {}
    getattr(mgr, call)()

    assert killed == []
    assert _AcquirableManager(original).read_state()["pid"] == os.getpid()
    if call == "acquire":
        assert mgr.read_state()["daemon_dir"] == str(copy)


def test_a_moved_or_linked_folder_is_not_a_copy(tmp_path: Path) -> None:
    folder = tmp_path / "project"
    folder.mkdir()
    _running(_ToyManager(folder), os.getpid())
    (tmp_path / "link").symlink_to(folder)
    assert _ToyManager(tmp_path / "link").read_state()
    moved = folder.rename(tmp_path / "renamed")
    assert _ToyManager(moved).read_state()
    # A new project at the old path does not make the moved one a copy of it.
    folder.mkdir()
    assert _ToyManager(moved).read_state()
    assert not _ToyManager(folder).read_state()


def test_a_moved_projects_daemon_leaves_the_new_project_at_its_old_path_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It quits, because the state names another daemon, and takes none of its files along."""
    new = os.getppid()  # a live process that is not this one
    _every_command_is(monkeypatch, "testerkit.data.toy", tmp_path)
    state = _running(_ToyManager(tmp_path), new)
    (tmp_path / "_toy_pid").write_text(str(new))
    old = _ToyManager(tmp_path)
    old.monitor_refs(idle_timeout=60, poll_interval=0.01)
    old.cleanup_state_files()
    assert (
        state.exists() and (tmp_path / "_toy_ready").exists() and (tmp_path / "_toy_pid").exists()
    )

    # `daemon stop` names the daemon it killed, which stays a live pid until its parent reaps it.
    old.cleanup_state_files(new)
    assert not state.exists()


@pytest.mark.parametrize("version", [_installed_version(), "0.0.1"])
@pytest.mark.parametrize("command", [None, ("testerkit.data.toy", "/another/folder")])
@pytest.mark.parametrize("call", ["acquire", "force_restart"])
def test_another_program_with_the_daemons_old_number_is_not_stopped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    killed: list[int],
    call: str,
    command: tuple[str, ...] | None,
    version: str,
) -> None:
    """A crash leaves the state file, and the system gives its process number to a new process:
    another program (here pytest), or the daemon of another folder."""
    if command:
        _every_command_is(monkeypatch, *command)
    mgr = _AcquirableManager(tmp_path)
    state = _running(mgr, os.getpid())
    write_state_atomic(state, {**json.loads(state.read_text()), "testerkit_version": version})

    assert mgr.running() is None
    getattr(mgr, call)()

    assert killed == []
    assert mgr.read_state().get("pid") != os.getpid()


def test_a_daemon_from_before_a_rename_is_replaced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, killed: list[int]
) -> None:
    """It still reads and writes under the old path."""
    folder = tmp_path / "project"
    folder.mkdir()
    _every_command_is(monkeypatch, "python", "-m", "testerkit.data.toy", folder)
    _running(_AcquirableManager(folder), os.getpid())
    moved = _AcquirableManager(folder.rename(tmp_path / "renamed"))

    moved.acquire()

    assert killed == [os.getpid()]
    assert moved.read_state()["daemon_dir"] == str(tmp_path / "renamed")


def test_the_folders_own_daemon_is_stopped_also_after_a_move(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, killed: list[int]
) -> None:
    folder = tmp_path / "project"
    folder.mkdir()
    _every_command_is(monkeypatch, "python", "-m", "testerkit.data.toy", folder)
    _running(_ToyManager(folder), os.getpid())
    moved = _ToyManager(folder.rename(tmp_path / "renamed"))

    moved.force_restart()

    assert killed == [os.getpid()] and moved.read_state() == {}


def test_a_client_whose_number_was_reused_is_not_counted(monkeypatch: pytest.MonkeyPatch) -> None:
    client = psutil.Process()
    seen = {client.pid: client}
    assert _still_running(client.pid, seen)
    # What psutil saw: a process that began at another time.
    monkeypatch.setattr(client, "_ident", (client.pid, 0.0))
    assert not _still_running(client.pid, seen)


def test_acquiring_a_running_daemon_only_starts_nothing(tmp_path: Path) -> None:
    mgr = _AcquirableManager(tmp_path)
    with pytest.raises(RuntimeError, match="no events service is running"):
        mgr.acquire_running("events")
    assert not (tmp_path / "_toy_state.json").exists() and mgr.read_state() == {}
