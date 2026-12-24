"""Pytest configuration for TesterKit tests.

Storage routing
---------------

The repo-root ``testerkit.yaml`` sets ``data_dir: data``.
The outer pytest, run from the repo root, resolves
``resolve_data_dir()`` → ``<repo>/data`` via the
project-config ancestor walk. So **every test's storage stays
project-local** instead of polluting the global
``~/.local/share/testerkit/data`` store an operator might also
use for real hardware data.

Pytester / subprocess tests run with CWD = ``pytester.path``
(``/tmp/pytest-of-ryanf/...``) — their ancestor walk doesn't see
the repo's ``testerkit.yaml``. We pin ``TESTERKIT_HOME`` to point at
the same project-local dir so they fall through to the same
storage; one canonical-singleton per project across outer + inner
pytest = no per-test daemon spawning.
"""

import contextlib
import faulthandler
import io
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextvars import Token
from pathlib import Path
from typing import TextIO

import pytest
from filelock import FileLock, Timeout

from testerkit.data._process import end_process, process_state
from testerkit.models.names_and_units import reset_project_root, set_project_root
from testerkit.prompts import core as prompts_core
from testerkit.prompts.core import set_terminal_scope

pytest_plugins = ["pytester", "tests.event_loop_guard"]

# Auto-confirm any interactive dialogs so tests don't block.
os.environ.setdefault("TESTERKIT_AUTO_CONFIRM", "confirm")
# Off AWS, the S3 client probes the EC2 instance-metadata endpoint for credentials and waits
# for its timeouts (~14 s per S3 backend construction, measured). Tests never use it.
os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")
# Every test runs as CI does, so a prompt nobody answers fails at once instead of waiting
# (Y218 (120)). Set here, not only per test: module fixtures and collection start runs too.
os.environ["CI"] = "true"

# One test session per machine. Several worktrees / agents / commit hooks running the suite at
# once (each spawning daemons and xdist workers) overloaded WSL until it hung. The controlling
# pytest process takes an exclusive OS lock for its whole session; a second session waits.
# xdist workers skip it (their controller holds it); pytester inner sessions never load this
# conftest. The lock is released when the process exits, however it exits.
_SESSION_LOCK_PATH = Path(
    os.environ.get(
        "TESTERKIT_TEST_SESSION_LOCK",
        str(Path(tempfile.gettempdir()) / "testerkit-test-session.lock"),
    )
)


# Every session appends one line here: when it got the lock, how long it waited, who it is and
# who held the lock before it. Shows whether the one-at-a-time rule still costs real time.
_LOCK_WAIT_LOG = Path(tempfile.gettempdir()) / "testerkit-test-lock-waits.log"


def _this_session() -> str:
    args = " ".join(sys.argv[1:])
    return f"pid={os.getpid()} cwd={os.getcwd()} args={args[:200]}"


def _end_the_run_when_a_worker_dies(config: pytest.Config) -> None:
    """No replacement for a dead xdist worker. When one dies on the last remaining test,
    xdist (3.8.0, ``--dist loadgroup``) starts a replacement, gives it nothing and waits for
    ever. Without one the run fails, naming the test; tests still queued may not run.

    Set here, not in ``addopts``, which ``-p no:xdist`` would reject as an unknown option."""
    if getattr(config.option, "numprocesses", None) and config.option.maxworkerrestart is None:
        config.option.maxworkerrestart = "0"


def pytest_configure(config: pytest.Config) -> None:
    global _real_stderr
    # pytest points fd 2 at a capture file while a test runs; keep the real one for the guards.
    _real_stderr = open(os.dup(2), "w", errors="replace", closefd=False)  # noqa: SIM115
    _end_the_run_when_a_worker_dies(config)
    if hasattr(config, "workerinput"):
        return
    started = time.monotonic()
    me = _this_session()
    holder = _lock_the_machine(config, me)
    waited = time.monotonic() - started
    with contextlib.suppress(OSError), open(_LOCK_WAIT_LOG, "a") as log:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        log.write(f"{stamp} waited={waited:.1f}s {me} | behind: {holder or '-'}\n")


def _say_waiting() -> None:
    message = f"testerkit tests: another test session holds {_SESSION_LOCK_PATH}; waiting…"
    print(message, file=sys.stderr, flush=True)


def _lock_the_machine(config: pytest.Config, me: str) -> str:
    """Take the machine-wide lock, held until this process ends. Returns who held it, "" for
    nobody."""
    if sys.platform == "win32":
        # No fcntl. A locked file cannot be read there, so who holds it is not said.
        lock = config.stash[_SESSION_LOCK_KEY] = FileLock(_SESSION_LOCK_PATH)
        try:
            lock.acquire(blocking=False)
        except Timeout:
            _say_waiting()
            lock.acquire()
            return "another session"
        return ""
    import fcntl

    fd = config.stash[_SESSION_LOCK_KEY] = os.open(
        _SESSION_LOCK_PATH, os.O_CREAT | os.O_RDWR, 0o666
    )
    holder = ""
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        holder = os.pread(fd, 1024, 0).decode(errors="replace").strip()
        _say_waiting()
        fcntl.flock(fd, fcntl.LOCK_EX)
    os.ftruncate(fd, 0)
    os.pwrite(fd, me.encode(), 0)  # read by the next session that has to wait
    return holder


_SESSION_LOCK_KEY: pytest.StashKey[object] = pytest.StashKey()

# Memory guard. Some test grows a worker to ~10 GB WHILE it runs (then frees most of it), which
# hung WSL. A daemon thread in every test process samples its own resident memory twice a
# second; past the limit it logs the test that is running at that moment and ends the process
# at once, so a runaway fails loudly with a name instead of taking the machine down.
_RSS_LIMIT_GB = float(os.environ.get("TESTERKIT_TEST_RSS_LIMIT_GB", "3"))
_MEMORY_GUARD_LOG = Path(tempfile.gettempdir()) / "testerkit-memory-guard.log"
_current_test = {"nodeid": "(collection / session setup)"}

# Time limit. A test that waits for ever holds the machine-wide lock and blocks every other
# session, so one over the limit (setup, call and teardown together) has every thread's stack
# printed under its name and its process ended; collection and the end of the session have
# the same limit. Under xdist a worker that ends this way fails the run (it is not replaced,
# so tests still queued may not run). Not covered: a worker waiting between tests, and the
# xdist controller waiting on its workers.
_TIME_LIMIT_S = float(os.environ.get("TESTERKIT_TEST_TIME_LIMIT_S", "120"))
_deadline: float | None = None
_real_stderr: TextIO = sys.stderr


def _start_clock(what: str) -> None:
    global _deadline
    _current_test["nodeid"] = what
    _deadline = time.monotonic() + _TIME_LIMIT_S
    # The guard thread cannot run while C code holds the interpreter lock; faulthandler's
    # own thread can, so it ends the process a little later, without the name.
    faulthandler.dump_traceback_later(_TIME_LIMIT_S + 10, file=_real_stderr, exit=True)


def _stop_clock() -> None:
    global _deadline
    faulthandler.cancel_dump_traceback_later()
    _deadline = None


def _end_overdue_process() -> None:
    message = (
        f"\ntime limit: test process {os.getpid()} ran {_current_test['nodeid']} for over "
        f"{_TIME_LIMIT_S:g} s — every thread's stack follows"
    )
    print(message, file=_real_stderr, flush=True)
    faulthandler.dump_traceback(file=_real_stderr, all_threads=True)
    os._exit(3)


def _rss_gb() -> float:
    """This process's resident memory; 0 (no memory guard) where there is no ``/proc``."""
    if sys.platform != "linux":
        return 0.0
    with open("/proc/self/status") as status:
        for line in status:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1048576
    return 0.0


def _guard_watch() -> None:
    while True:
        if _deadline is not None and time.monotonic() > _deadline:
            _end_overdue_process()
        rss = _rss_gb()
        if rss > _RSS_LIMIT_GB:
            message = (
                f"memory guard: test process {os.getpid()} reached {rss:.1f} GB while running "
                f"{_current_test['nodeid']} (limit {_RSS_LIMIT_GB} GB) — a test or fixture "
                "is using runaway memory"
            )
            with open(_MEMORY_GUARD_LOG, "a") as log:
                log.write(message + "\n")
            print(message, file=sys.stderr, flush=True)
            os._exit(3)
        time.sleep(0.5)


def pytest_sessionstart(session: pytest.Session) -> None:
    threading.Thread(target=_guard_watch, name="testerkit-guard", daemon=True).start()
    # The xdist controller collects nothing: its clock would run through the whole session.
    if not _is_xdist_controller(session.config):
        _start_clock("collection")


def _is_xdist_controller(config: pytest.Config) -> bool:
    return bool(getattr(config.option, "numprocesses", None)) and not hasattr(config, "workerinput")


def pytest_collection_finish(session: pytest.Session) -> None:
    _stop_clock()


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item: pytest.Item) -> Iterator[None]:
    _start_clock(item.nodeid)
    try:
        return (yield)
    finally:
        _stop_clock()


@pytest.hookimpl(tryfirst=True)
def pytest_sessionfinish(session: pytest.Session) -> None:
    # Never stopped: a process that cannot exit (a thread that is never joined) ends too.
    _start_clock("the end of the session")


def pytest_enter_pdb() -> None:
    """Someone at the debugger is not a hung test."""
    _stop_clock()


def _project_data_dir() -> Path:
    """Resolve the project-local data dir from this conftest's location.

    Walks up from this file to find ``testerkit.yaml``, reads its
    ``data_dir`` field. We don't use ``resolve_data_dir`` here
    because it'd require importing testerkit, which triggers a chain
    of imports before pytest's collector runs — slow startup.
    """
    repo_root = Path(__file__).resolve().parent.parent
    yaml_path = repo_root / "testerkit.yaml"
    if yaml_path.exists():
        # Tiny hand-parser: looks for a line ``data_dir: <value>``.
        # Avoids the YAML import cost during pytest startup; the
        # project ``testerkit.yaml`` is hand-written and stable.
        for line in yaml_path.read_text().splitlines():
            if line.strip().startswith("data_dir:"):
                value = line.split(":", 1)[1].strip().strip('"').strip("'")
                # Strip trailing comment, if any.
                value = value.split("#", 1)[0].strip()
                return (repo_root / value).resolve()
    return repo_root / ".tmp" / "test-data"


_PROJECT_DATA = _project_data_dir()

# Pin ``TESTERKIT_HOME`` so pytester subprocesses (whose CWD is a
# tmp_path with no ``testerkit.yaml`` ancestor) inherit the same
# project-local store via the env-var fallback in
# ``resolve_data_dir``. Set to the parent of the data dir
# so ``TESTERKIT_HOME/data`` matches what the outer pytest gets
# from the repo's ``testerkit.yaml``.
os.environ.setdefault("TESTERKIT_HOME", str(_PROJECT_DATA.parent))

# Pre-create the events_dir so the runs daemon's subscription
# wires up on first spawn (see
# ``_runs_duckdb_daemon._start_event_subscriber``).
(_PROJECT_DATA / "events").mkdir(parents=True, exist_ok=True)


def _daemon_pids(data_dir: Path) -> list[int]:
    """Pids of the live store daemons whose pid files sit under ``data_dir``, the runs daemon
    first (it watches the events daemon, so it must be gone before that one is stopped)."""
    pids: list[tuple[bool, int]] = []
    for pid_file in data_dir.rglob("*_pid"):
        try:
            pid = int(pid_file.read_text().strip())
            if sys.platform == "linux":
                cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
            else:  # no /proc: a live pid from a pid file of ours is taken to be the daemon
                cmdline = b"testerkit.data" if process_state(pid) == "running" else b""
        except (ValueError, OSError):
            continue  # unreadable, dead, or not a pid file of ours
        if b"testerkit.data" in cmdline:  # not a pid some other process reused
            pids.append((not pid_file.name.startswith("_runs"), pid))
    return [pid for _, pid in sorted(pids)]


def _is_gone(pid: int) -> bool:
    """True once ``pid`` has exited. A zombie (state ``Z``) counts as gone, and is reaped when
    it is our own child (a daemon the test process spawned), which would otherwise stay in
    ``/proc`` until the test process waits on it."""
    if sys.platform != "linux":
        return process_state(pid) != "running"
    try:
        os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        pass  # not our child: only the state check below applies
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return True
    return stat.rsplit(")", 1)[1].split()[0] == "Z"


def _stop_scratch_daemons(data_dir: Path) -> None:
    """Stop every store daemon whose pid file lives under ``data_dir``, runs daemon first.

    All four store managers write a ``*_pid`` file (``_runs_duckdb_pid``,
    ``_duckdb_pid``, ``_flight_pid``, ``_files_catalog_pid``). A stray daemon would keep
    serving the about-to-be-wiped dir (and leak its ~95 gRPC threads). Each is signalled and
    waited for before the next, so the runs daemon cannot attach to, or bring back, the events
    daemon after it is told to stop. Best-effort: dead or reused pids and permission errors are
    ignored.
    """
    for pid in _daemon_pids(data_dir):
        try:
            end_process(pid)
        except OSError:
            continue
        for _ in range(100):  # up to 5 s
            if _is_gone(pid):
                break
            time.sleep(0.05)
        else:
            try:
                end_process(pid, force=True)
            except OSError:
                pass


@pytest.fixture
def stop_scratch_project_daemons(tmp_path: Path) -> Iterator[None]:
    """Stop store daemons that a scaffolded project under ``tmp_path`` started.

    Scaffolds write ``data_dir: data``, so running ``pytest`` or a
    ``testerkit`` store command inside one spawns daemons bound to that
    project's data dir, and nothing else ever stops them. Tests that
    scaffold a project into ``tmp_path`` and run TesterKit in it use this
    fixture (enforced by ``tests/test_conventions.py``).
    """
    yield
    _stop_scratch_daemons(tmp_path)


@pytest.fixture
def use_project_root() -> Iterator[Callable[[Path | None], None]]:
    """Make a folder the project whose ``dimensions:`` / ``units:`` apply, for one test.

    pytest itself runs in this repo's project, so a test that writes its own
    ``testerkit.yaml`` under ``tmp_path`` points the names and units at it with
    ``use_project_root(tmp_path)``; ``use_project_root(None)`` clears the choice, so the
    working directory's project applies.
    """
    tokens: list[Token[Path | None]] = []

    def use(root: Path | None) -> None:
        tokens.append(set_project_root(root))

    yield use
    for token in reversed(tokens):
        reset_project_root(token)


@pytest.fixture(autouse=True)
def _keep_main_module() -> Iterator[None]:
    """NiceGUI's user simulation runs a page entry file as ``__main__`` and drops the module
    when it ends; a later test that starts a spawned process (multiprocessing) then fails with
    ``KeyError: '__main__'``. Put it back. (Global, not scoped to ``tests/test_ui``: NiceGUI
    page tests also live in ``tests/test_data_dir_config_errors.py`` and others.)"""
    main = sys.modules.get("__main__")
    yield
    if main is not None:
        sys.modules["__main__"] = main


@pytest.fixture(autouse=True)
def _keep_testerkit_packages() -> Iterator[None]:
    """NiceGUI 4's user simulation drops a page's module from ``sys.modules`` when it ends, and
    every parent package with it, ``testerkit`` included. The next import then builds a new,
    empty ``testerkit`` beside its still-imported submodules, and
    ``monkeypatch.setattr("testerkit.api.app...")`` fails in a later test. Put them back."""
    packages = {
        name: module
        for name, module in sys.modules.items()
        if name.partition(".")[0] == "testerkit" and hasattr(module, "__path__")
    }
    yield
    sys.modules.update(packages)


@pytest.fixture(autouse=True)
def _reset_filestore_singleton():
    """Clear the process-wide ``get_filestore()`` singleton after each test.

    Tests that monkeypatch ``resolve_data_dir`` to a ``tmp_path`` can cache a
    tmp-bound FileStore in the module singleton (ref resolution in
    ``data/backends/parquet.py`` reaches for ``get_filestore()``). Without a
    reset that instance leaks into the next test, whose ``/api/files`` route
    then resolves against the deleted tmp dir and 404s. Reset on teardown so
    no test inherits a stale singleton.
    """
    yield
    from testerkit.data.files import _reset_for_tests

    _reset_for_tests()


@pytest.fixture(autouse=True)
def _in_ci(monkeypatch: pytest.MonkeyPatch) -> None:
    """A prompt with no timeout fails at once under ``CI`` (Y218 (120)), so no test waits."""
    monkeypatch.setenv("CI", "true")


@pytest.fixture
def prompts_may_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """For a test about waiting for an answer, and nothing else: ``CI`` is unset, so a prompt
    waits. The test must answer it or give it a timeout (``tests/test_conventions.py``)."""
    monkeypatch.delenv("CI", raising=False)


@pytest.fixture(autouse=True)
def _auto_confirm_not_held() -> Iterator[None]:
    """A run holds the auto-confirm switch it was launched with. A test that sets the switch
    and asks in this process stands for a launch of its own."""
    held = prompts_core._held_auto_confirm[:]
    prompts_core._held_auto_confirm.clear()
    yield
    prompts_core._held_auto_confirm[:] = held


class _TerminalStdin(io.TextIOWrapper):
    def isatty(self) -> bool:  # a terminal that is really a pipe the test writes to
        return True


class Terminal:
    """What the operator types: lines written to a pipe that stands in for stdin."""

    def __init__(self, write_fd: int) -> None:
        self._fd = write_fd

    def type(self, text: str) -> None:
        os.write(self._fd, text.encode())


_XDIST_FLAGS = ("-n", "--numprocesses", "--dist", "--maxprocesses", "--tx")


@pytest.fixture
def pytester(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    """``pytester`` whose in-process runs do not load xdist, unless the run asks for it.

    With xdist loaded, an in-process run counts as an xdist controller, and
    pytest-rerunfailures then opens a listening socket and a thread that nothing closes.
    Every in-process run (``runpytest``, ``runpytest_inprocess``) goes through ``inline_run``.
    """
    inline_run = pytester.inline_run

    def without_xdist(*args, **kwargs):
        if not any(str(arg).startswith(_XDIST_FLAGS) for arg in args):
            args = ("-p", "no:xdist", *args)
        return inline_run(*args, **kwargs)

    monkeypatch.setattr(pytester, "inline_run", without_xdist)
    return pytester


@pytest.fixture()
def terminal(monkeypatch: pytest.MonkeyPatch) -> Iterator[Terminal]:
    """``sys.stdin`` as a terminal the test types into (``terminal.type("2\\n")``)."""
    read_fd, write_fd = os.pipe()
    stdin = _TerminalStdin(os.fdopen(read_fd, "rb"))
    monkeypatch.setattr("sys.stdin", stdin)
    # The suite's own pytest hands the real terminal back around a prompt, which would replace
    # this stand-in; these tests are of the prompt, not of pytest's capture.
    previous_scope = set_terminal_scope(None)
    yield Terminal(write_fd)
    set_terminal_scope(previous_scope)
    os.close(write_fd)
    stdin.close()
