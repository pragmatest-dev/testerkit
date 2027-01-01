"""Data-growth suite: every operation's cost must stay flat as history grows.

Opt-in (``pytest -m scale``); excluded from the default run and the commit hook.
Builds isolated synthetic data folders of 1k / 10k / 100k runs (plus the events,
sessions, channel samples and files that scale with them) through the official
writers, caches them under ``.tmp/scale-data`` (never the repo's ``data/``), lets
the four daemons build their indexes, then times each operation per size.

PASS rule: the largest size's median is at most 2x the smallest size's, for every
operation (a 3 ms floor keeps sub-millisecond noise from failing a flat operation).
Daemon peak RSS during an index build, idle RSS and startup time follow the same
2x rule, and rebuild throughput (files/s) must not fall below half.

Environment:
    TESTERKIT_SCALE_SIZES    comma list of run counts (default 1000,10000,100000)
    TESTERKIT_SCALE_REBUILD  1 = discard every index first and measure the rebuild
    TESTERKIT_SCALE_DIR      where the cached folders live
"""

from __future__ import annotations

import json
import math
import multiprocessing as mp
import os
import statistics
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from testerkit.analysis.measurements_query import MeasurementsQuery
from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.data import duckdb_manager, runs_duckdb_manager
from testerkit.data.channels import flight_manager
from testerkit.data.channels.client import channel_query_client
from testerkit.data.event_store import EventStore
from testerkit.data.files import catalog_manager
from testerkit.data.run_store import RunStore
from tests.scale.dataset import (
    ROOT,
    RUNS_PER_SESSION,
    build_run,
    ensure_dataset,
    run_uuid,
)

pytestmark = pytest.mark.scale

SIZES = [int(s) for s in os.environ.get("TESTERKIT_SCALE_SIZES", "1000,10000,100000").split(",")]
REBUILD = os.environ.get("TESTERKIT_SCALE_REBUILD") == "1"
RESULTS = ROOT / "results.json"
RATIO_LIMIT = 2.0
NOISE_FLOOR_MS = 3.0
READY_TIMEOUT_S = 4 * 3600  # an index build over 100k runs is long; it runs in the background


# --------------------------------------------------------------------------- #
# Measuring                                                                    #
# --------------------------------------------------------------------------- #


def _rss_mb(pid: int) -> float:
    try:
        with open(f"/proc/{pid}/status") as status:
            for line in status:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def _daemon_pids(data_dir: Path) -> dict[str, int]:
    """Live daemon pid per store, from each store's state file."""
    out: dict[str, int] = {}
    for store, name in (
        ("runs", "_runs_duckdb.json"),
        ("events", "_duckdb.json"),
        ("channels", "_flight.json"),
        ("files", "_files_catalog.json"),
    ):
        try:
            out[store] = int(json.loads((data_dir / store / name).read_text())["pid"])
        except (OSError, KeyError, ValueError):
            continue
    return out


class RssSampler:
    """Peak resident memory of each store's daemon while a block runs."""

    def __init__(self, data_dir: Path) -> None:
        self._dir = data_dir
        self.peak: dict[str, float] = {}
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            for store, pid in _daemon_pids(self._dir).items():
                self.peak[store] = max(self.peak.get(store, 0.0), _rss_mb(pid))
            self._stop.wait(0.5)

    def __enter__(self) -> RssSampler:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()


def _time_ms(fn: Callable[[], Any], reps: int = 7, warm: int = 1) -> dict[str, float]:
    for _ in range(warm):
        fn()
    samples = []
    for _ in range(reps):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    return {
        "p50_ms": statistics.median(samples),
        "p95_ms": samples[min(len(samples) - 1, math.ceil(0.95 * len(samples)) - 1)],
    }


def _save(size_key: str, section: str, name: str, value: Any) -> None:
    data = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
    data.setdefault(size_key, {}).setdefault(section, {})[name] = value
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(json.dumps(data, indent=1, sort_keys=True))


# --------------------------------------------------------------------------- #
# Index build                                                                  #
# --------------------------------------------------------------------------- #


@dataclass
class Env:
    n: int
    data_dir: Path
    sessions: int
    run_ids: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"n{self.n}"


def _discard_indexes(data_dir: Path) -> None:
    """Stop this dataset's four daemons and delete their derived indexes."""
    runs_duckdb_manager.RunsDuckDBManager(data_dir / "runs").force_restart()
    duckdb_manager.DuckDBDaemonManager(data_dir / "events").force_restart()
    catalog_manager.FilesCatalogManager(data_dir / "files").force_restart()
    flight_manager.FlightDaemonManager(data_dir / "channels", "127.0.0.1", 0).force_restart()
    for store in ("runs", "events", "channels", "files"):
        for index in (data_dir / store).glob("_index.*"):
            index.unlink()
        (data_dir / store / "_epochs.json").unlink(missing_ok=True)


def _wait(what: str, ready: Callable[[], bool]) -> None:
    deadline = time.monotonic() + READY_TIMEOUT_S
    while not ready():
        if time.monotonic() > deadline:
            raise AssertionError(f"{what} did not become ready")
        time.sleep(1.0)


def _build_indexes(env: Env) -> dict[str, Any]:
    """Bring every daemon up on a (fresh or existing) index and wait until each
    holds the whole dataset. Returns wall time, files/s and peak RSS per store."""
    n, data_dir, sessions = env.n, env.data_dir, env.sessions
    expected_events = 3 * n + 2 * sessions
    stats: dict[str, Any] = {}
    with RssSampler(data_dir) as rss:
        t0 = time.perf_counter()
        runs_q = RunsQuery(_data_dir=data_dir)
        es = EventStore(_data_dir=data_dir)
        files_dir = data_dir / "files"
        catalog_manager.acquire(files_dir)
        with channel_query_client(data_dir / "channels") as channels:
            _wait("runs index", lambda: runs_q.count(include_incomplete=True) >= n)
            runs_s = time.perf_counter() - t0
            _wait(
                "events index",
                lambda: es._flight_query("SELECT count(*) AS n FROM events")[0]["n"]  # noqa: SLF001
                >= expected_events,
            )
            events_s = time.perf_counter() - t0
            _wait("channels index", lambda: channels.channel_registry().num_rows >= sessions)
            channels_s = time.perf_counter() - t0
            _wait(
                "files catalog",
                lambda: catalog_manager.query_catalog(
                    files_dir, "SELECT count(*) AS n FROM file_catalog"
                )[0]["n"]
                >= sessions,
            )
            files_s = time.perf_counter() - t0
        es.close()
        runs_q.close()
    stats["seconds"] = {
        "runs": runs_s,
        "events": events_s,
        "channels": channels_s,
        "files": files_s,
    }
    stats["runs_files_per_s"] = n / runs_s if runs_s else 0.0
    stats["events_per_s"] = expected_events / events_s if events_s else 0.0
    stats["peak_rss_mb"] = dict(rss.peak)
    return stats


@pytest.fixture(scope="session", params=SIZES, ids=[f"{s}" for s in SIZES])
def env(request: pytest.FixtureRequest) -> Iterator[Env]:
    n: int = request.param
    data_dir = ensure_dataset(f"n{n}", n)
    # ``resolve_data_dir()`` (the UUT list, explore) finds this dataset by project.
    project = data_dir.parent
    if not (project / "testerkit.yaml").exists():
        from testerkit.models.project import ProjectConfig
        from testerkit.store import _write_model

        _write_model(
            project / "testerkit.yaml",
            ProjectConfig(name=f"scale-{n}", data_dir="data").model_dump(exclude_none=True),
        )
    sessions = math.ceil(n / RUNS_PER_SESSION)
    environment = Env(n=n, data_dir=data_dir, sessions=sessions)
    build_file = project / "build.json"
    if REBUILD or not build_file.exists():
        _discard_indexes(data_dir)
        build = _build_indexes(environment)
        build_file.write_text(json.dumps(build))
    else:
        _build_indexes(environment)  # existing indexes: just make sure they are up
        build = json.loads(build_file.read_text())
    for key, value in build["seconds"].items():
        _save(environment.key, "build", f"{key}_seconds", value)
    _save(environment.key, "build", "runs_files_per_s", build["runs_files_per_s"])
    _save(environment.key, "build", "events_per_s", build["events_per_s"])
    for store, mb in build["peak_rss_mb"].items():
        _save(environment.key, "build", f"peak_rss_mb_{store}", mb)
    with RunsQuery(_data_dir=data_dir) as q:
        environment.run_ids = [r.run_id for r in q.list_recent(limit=50) if r.run_id]
    yield environment


# --------------------------------------------------------------------------- #
# Operations                                                                   #
# --------------------------------------------------------------------------- #


def _window() -> tuple[str, str]:
    today = datetime.now(UTC).date()
    return (today - timedelta(days=7)).isoformat(), today.isoformat()


def test_operations(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """Time every operation against this size's folder and record p50 / p95."""
    monkeypatch.chdir(env.data_dir.parent)  # project-relative lookups resolve to this folder
    data_dir = env.data_dir
    since, _until = _window()
    mid_run = str(run_uuid(env.n // 2))
    session_id = ""
    ops: dict[str, Callable[[], Any]] = {}
    heavy: set[str] = set()

    runs = RunsQuery(_data_dir=data_dir)
    steps = StepsQuery(_data_dir=data_dir)
    meas = MeasurementsQuery(_data_dir=data_dir)
    es = EventStore(_data_dir=data_dir)
    try:
        recent = runs.list_recent(limit=1)
        run_id = recent[0].run_id or ""
        session_id = recent[0].session_id or ""

        ops["runs.list_recent(50)"] = lambda: runs.list_recent(limit=50)
        ops["runs.get(run_id)"] = lambda: runs.get(mid_run)
        ops["runs.list_for_session"] = lambda: runs.list_for_session(session_id)
        ops["steps.list_for_run"] = lambda: steps.list_for_run(run_id)
        ops["run detail (RunStore.get_run+steps+measurements)"] = lambda: _run_detail(
            data_dir, run_id
        )
        ops["metrics.yield_overall (7d)"] = lambda: meas.yield_overall(since=since)
        ops["metrics.yield_summary (7d)"] = lambda: meas.yield_summary(since=since)
        ops["metrics.pareto (7d)"] = lambda: meas.pareto(since=since)
        ops["metrics.ppk (7d)"] = lambda: meas.ppk(since=since)
        ops["metrics.retest (7d)"] = lambda: meas.retest(since=since)
        ops["metrics.time_loss (7d)"] = lambda: meas.time_loss(since=since)
        ops["explore catalogue"] = lambda: (
            meas.measurement_identities(),
            meas.distinct_values("test_phase"),
        )
        ops["results count"] = lambda: runs.count()
        ops["results filter options"] = lambda: runs.distinct_filter_values()
        ops["results count_by_outcome"] = lambda: runs.count_by_outcome()
        ops["UUT list"] = _uut_list
        ops["Results page open (list+count+filters+outcomes)"] = lambda: (
            runs.list_recent(limit=50),
            runs.count(),
            runs.distinct_filter_values(),
            runs.count_by_outcome(),
        )
        ops["Metrics page open (all lenses, 7d)"] = lambda: (
            meas.yield_overall(since=since),
            meas.yield_summary(since=since),
            meas.pareto(since=since),
            meas.ppk(since=since),
            meas.retest(since=since),
            meas.time_loss(since=since),
        )
        ops["events.latest(100)"] = lambda: es.events(limit=100)
        ops["events.latest(10000) (events page cap)"] = lambda: es.events(limit=10000)
        ops["events.for_session"] = lambda: es.events(
            session_id=UUID(session_id) if session_id else None, limit=1000
        )
        heavy |= {
            "UUT list",
            "events.latest(10000) (events page cap)",
            "metrics.ppk (7d)",
            "Metrics page open (all lenses, 7d)",
        }

        with channel_query_client(data_dir / "channels") as channels:
            ops["channels.last_n(100)"] = lambda: channels.query("scale.vout", last_n=100)
            ops["channels.one session"] = lambda: channels.query(
                "scale.vout", session_id=session_id, max_points=500
            )
            ops["channels.registry"] = lambda: channels.channel_registry()
            ops["files.list_recent(50)"] = lambda: catalog_manager.list_recent(
                data_dir / "files", 50
            )

            for name, fn in ops.items():
                reps = 3 if name in heavy else 7
                result = _time_ms(fn, reps=reps)
                _save(env.key, "ops", name, result)

            _save(env.key, "ops", "ingest of one new run (save+notify+visible)", _ingest_one(env))
    finally:
        es.close()
        meas.close()
        steps.close()
        runs.close()

    for store, pid in _daemon_pids(data_dir).items():
        _save(env.key, "rss", f"idle_mb_{store}", _rss_mb(pid))
    for store, seconds in _startup_times(data_dir).items():
        _save(env.key, "startup", f"{store}_seconds", seconds)


def _run_detail(data_dir: Path, run_id: str) -> Any:
    store = RunStore(_data_dir=data_dir)
    try:
        return store.get_run(run_id), store.get_steps(run_id), store.get_measurements(run_id)
    finally:
        store.close()


def _uut_list() -> Any:
    from testerkit.ui.shared.services import uuts_from_runs

    return uuts_from_runs()


def _ingest_one(env: Env) -> dict[str, float]:
    """One new run, warm daemon: write the parquet, notify, wait until it is queryable."""
    from testerkit.data.backends.parquet import ParquetBackend

    backend = ParquetBackend(data_dir=env.data_dir)
    store = RunStore(_data_dir=env.data_dir)
    runs = RunsQuery(_data_dir=env.data_dir)
    samples = []
    try:
        for k in range(5):
            run = build_run(env.n + 1000 + int(time.time()) % 100000 * 7 + k, env.n)
            t0 = time.perf_counter()
            path = backend.save_test_run(run)
            store.notify_new_run(path)
            while runs.get(str(run.run_id)) is None:
                time.sleep(0.01)
            samples.append((time.perf_counter() - t0) * 1000.0)
    finally:
        runs.close()
        store.close()
    samples.sort()
    return {"p50_ms": statistics.median(samples), "p95_ms": samples[-1]}


def _startup_times(data_dir: Path) -> dict[str, float]:
    """Spawn-to-first-answer of each daemon on its existing index."""
    out: dict[str, float] = {}
    runs_dir, events_dir = data_dir / "runs", data_dir / "events"
    runs_duckdb_manager.RunsDuckDBManager(runs_dir).force_restart()
    t0 = time.perf_counter()
    q = RunsQuery(_data_dir=data_dir)
    q.list_recent(limit=1)
    out["runs"] = time.perf_counter() - t0
    q.close()
    duckdb_manager.DuckDBDaemonManager(events_dir).force_restart()
    t0 = time.perf_counter()
    e = EventStore(_data_dir=data_dir)
    e.events(limit=1)
    out["events"] = time.perf_counter() - t0
    e.close()
    catalog_manager.FilesCatalogManager(data_dir / "files").force_restart()
    t0 = time.perf_counter()
    catalog_manager.list_recent(data_dir / "files", 1)
    out["files"] = time.perf_counter() - t0
    flight_manager.FlightDaemonManager(data_dir / "channels", "127.0.0.1", 0).force_restart()
    t0 = time.perf_counter()
    with channel_query_client(data_dir / "channels") as channels:
        channels.channel_registry()
    out["channels"] = time.perf_counter() - t0
    return out


# --------------------------------------------------------------------------- #
# Four concurrent processes                                                    #
# --------------------------------------------------------------------------- #


def _writer_proc(data_dir: str, offset: int, seconds: float, out: Any) -> None:
    from testerkit.data.backends.parquet import ParquetBackend

    backend = ParquetBackend(data_dir=Path(data_dir))
    store = RunStore(_data_dir=data_dir)
    written = 0
    errors = 0
    deadline = time.monotonic() + seconds
    try:
        while time.monotonic() < deadline:
            run = build_run(offset + written, 10**6)
            try:
                store.notify_new_run(backend.save_test_run(run))
                written += 1
            except Exception:  # noqa: BLE001
                errors += 1
    finally:
        store.close()
    out.put(("writer", written, errors, []))


def _reader_proc(data_dir: str, seconds: float, out: Any) -> None:
    q = RunsQuery(_data_dir=data_dir)
    samples: list[float] = []
    errors = 0
    deadline = time.monotonic() + seconds
    try:
        while time.monotonic() < deadline:
            t0 = time.perf_counter()
            try:
                q.list_recent(limit=50)
                samples.append((time.perf_counter() - t0) * 1000.0)
            except Exception:  # noqa: BLE001
                errors += 1
    finally:
        q.close()
    out.put(("reader", len(samples), errors, samples))


def test_four_concurrent_processes() -> None:
    """Two writers and two readers on one folder: nothing errors and every write lands."""
    n = SIZES[0]
    data_dir = ensure_dataset("concurrency", n)
    project = Env(n=n, data_dir=data_dir, sessions=math.ceil(n / RUNS_PER_SESSION))
    _build_indexes(project)
    ctx = mp.get_context("spawn")
    out = ctx.Queue()
    seconds = 20.0
    procs = [
        ctx.Process(target=_writer_proc, args=(str(data_dir), n + 10**5 + i * 10**4, seconds, out))
        for i in range(2)
    ] + [ctx.Process(target=_reader_proc, args=(str(data_dir), seconds, out)) for _ in range(2)]
    for p in procs:
        p.start()
    results = [out.get(timeout=seconds + 300) for _ in procs]
    for p in procs:
        p.join()
    written = sum(r[1] for r in results if r[0] == "writer")
    errors = sum(r[2] for r in results)
    read_ms = sorted(ms for r in results if r[0] == "reader" for ms in r[3])
    assert errors == 0, results
    with RunsQuery(_data_dir=data_dir) as q:
        _wait("concurrent writes", lambda: q.count(include_incomplete=True) >= n + written)
    _save("concurrency", "summary", "writers_runs_per_s", written / seconds)
    _save("concurrency", "summary", "reader_p50_ms", statistics.median(read_ms))
    _save("concurrency", "summary", "reader_p95_ms", read_ms[int(0.95 * (len(read_ms) - 1))])
    for store, pid in _daemon_pids(data_dir).items():
        _save("concurrency", "summary", f"rss_mb_{store}", _rss_mb(pid))


# --------------------------------------------------------------------------- #
# Verdict                                                                      #
# --------------------------------------------------------------------------- #


def _flat(results: dict[str, Any], key: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for section, entries in results.get(key, {}).items():
        for name, value in entries.items():
            if isinstance(value, dict):
                out[f"{section}:{name}"] = value["p50_ms"]
            else:
                out[f"{section}:{name}"] = float(value)
    return out


def test_zz_growth_is_flat() -> None:
    """The largest size costs at most 2x the smallest, for every measured quantity."""
    if len(SIZES) < 2:
        pytest.skip("needs at least two sizes")
    results = json.loads(RESULTS.read_text())
    small, large = _flat(results, f"n{min(SIZES)}"), _flat(results, f"n{max(SIZES)}")
    rows, failures = [], []
    for name in sorted(small):
        if name not in large:
            continue
        a, b = small[name], large[name]
        is_time_ms = name.startswith("ops:")
        floor = NOISE_FLOOR_MS if is_time_ms else 0.0
        ratio = max(b, floor) / max(a, floor, 1e-9)
        # Throughput must not fall; sizes, seconds and RSS must not grow past the limit.
        if name.endswith("per_s"):
            ratio = max(a, 1e-9) / max(b, 1e-9)
        if name.startswith("build:") and name.endswith("_seconds"):
            continue  # an index build is linear in the data by nature; throughput is the test
        rows.append((name, a, b, ratio))
        if ratio > RATIO_LIMIT:
            failures.append(f"{name}: {a:.1f} -> {b:.1f} (x{ratio:.1f})")
    lines = [f"{n:<64} {a:>12.1f} {b:>12.1f}   x{r:.2f}" for n, a, b, r in rows]
    (ROOT / "table.txt").write_text(
        f"{'operation':<64} {min(SIZES):>12} {max(SIZES):>12}   ratio\n" + "\n".join(lines)
    )
    assert not failures, "grew with history:\n" + "\n".join(failures)
