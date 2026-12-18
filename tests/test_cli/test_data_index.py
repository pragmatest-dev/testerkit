"""``testerkit data index list|build|rm|prune`` — runs-index epoch lifecycle tooling
(#53 P4/P5, see docs/_internal/explorations/derived-index-versioning.md §6/§7).

``list``/``rm``/``prune`` operate purely on-disk (glob epoch files + read-only
DuckDB opens + the ``_epochs.json`` ledger) and never spawn a daemon, so they
use fake epoch files built directly with ``duckdb.connect`` in ``tmp_path``
(no daemon-spawning constructor is used — see ``tests/test_conventions.py``).

``build`` is the one command that MUST spawn/warm a real daemon; per
CLAUDE.md's Test Storage Convention, that single integration test uses the
canonical project data dir (``resolve_data_dir()``, this repo's ``testerkit.yaml``
points it at ``data/``) instead of a per-test ``tmp_path`` daemon.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, cast

import duckdb
import pytest
from click import testing as click_testing
from click.testing import CliRunner

from testerkit.cli import data_cmd, main
from testerkit.cli.data_cmd import (
    _epoch_size_bytes,
    _format_bytes,
    _fp12_from_index_path,
    _humanize_ago,
    _ingest_counts,
    _poll_until_warm,
    old_epoch_hint,
)
from testerkit.data import _duckdb_daemon as events_daemon
from testerkit.data import _runs_duckdb_daemon as daemon
from testerkit.data import runs_duckdb_manager
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore

if TYPE_CHECKING:
    from testerkit.data._flight_query import FlightQueryClient


class _FakeFlight:
    """Scripted stand-in for ``FlightQueryClient`` — returns the given
    ``(reconciled, ok)`` pairs in order, repeating the last one forever. Lets
    the build warmth poll be tested without spawning a daemon."""

    def __init__(self, pairs: list[tuple[int, int]]) -> None:
        self._pairs = pairs
        self._i = 0

    def query(self, sql: str) -> list[dict[str, int]]:
        r, ok = self._pairs[min(self._i, len(self._pairs) - 1)]
        self._i += 1
        return [{"reconciled": r, "ok": ok}]


def _fake(pairs: list[tuple[int, int]]) -> FlightQueryClient:
    return cast("FlightQueryClient", _FakeFlight(pairs))


# A fp12 that is (astronomically) never the real projection fingerprint —
# used to stand in for a "some other version's" non-current epoch.
_OTHER_FP12 = "a1b2c3d4e5f6"
_OTHER_FP12_2 = "112233445566"


def _write_epoch_file(
    path: Path,
    *,
    testerkit_version: str,
    schema_version: str,
    fingerprint: str,
    n_runs: int,
) -> None:
    """Build a minimal-but-real epoch file: ``_index_meta`` + ``runs_materialized``,
    exactly the two tables ``testerkit data index`` reads. No daemon involved —
    a plain ``duckdb.connect`` write, closed before the CLI reads it back.
    """
    conn = duckdb.connect(str(path))
    try:
        conn.execute("CREATE TABLE _index_meta (key VARCHAR PRIMARY KEY, value VARCHAR)")
        conn.execute(
            "INSERT INTO _index_meta (key, value) VALUES (?, ?), (?, ?), (?, ?), (?, ?)",
            [
                "testerkit_version",
                testerkit_version,
                "schema_version",
                schema_version,
                "projection_fingerprint",
                fingerprint,
                "built_at",
                datetime.now(UTC).isoformat(),
            ],
        )
        conn.execute("CREATE TABLE runs_materialized (run_id VARCHAR)")
        for i in range(n_runs):
            conn.execute("INSERT INTO runs_materialized VALUES (?)", [f"run-{i}"])
    finally:
        conn.close()


def _write_ledger(runs_dir: Path, entries: dict[str, dict[str, object]]) -> None:
    (runs_dir / "_epochs.json").write_text(json.dumps(entries, indent=2, sort_keys=True))


def _iso(delta: timedelta) -> str:
    return (datetime.now(UTC) - delta).isoformat()


def _current_fp12() -> str:
    return daemon._projection_fingerprint()[:12]


# ── small helpers (unit-level) ───────────────────────────────────────────


def test_fp12_from_index_path() -> None:
    assert _fp12_from_index_path(Path("_index.a1b2c3d4e5f6.duckdb")) == "a1b2c3d4e5f6"


def test_format_bytes() -> None:
    assert _format_bytes(500) == "500 B"
    assert _format_bytes(2048) == "2.0 KB"
    assert _format_bytes(5 * 1024 * 1024) == "5.0 MB"
    assert _format_bytes(2 * 1024 * 1024 * 1024) == "2.00 GB"


def test_humanize_ago_buckets() -> None:
    assert _humanize_ago(None) == "unknown"
    assert _humanize_ago("not-a-timestamp") == "unknown"
    assert _humanize_ago(_iso(timedelta(seconds=5))) == "just now"
    assert _humanize_ago(_iso(timedelta(minutes=2))) == "2m ago"
    assert _humanize_ago(_iso(timedelta(hours=3))) == "3h ago"
    assert _humanize_ago(_iso(timedelta(days=6))) == "6 days ago"
    assert _humanize_ago(_iso(timedelta(days=1))) == "1 day ago"


def test_ingest_counts() -> None:
    assert _ingest_counts(_fake([(5, 3)])) == (5, 3)  # reconciled=5, ok=3 (2 quarantined)

    class _Empty:
        def query(self, sql: str) -> list[dict[str, int]]:
            return []

    assert _ingest_counts(cast("FlightQueryClient", _Empty())) == (0, 0)


def test_poll_until_warm_returns_when_reconciled() -> None:
    # reconciled == disk_count at the first read (2 ok + 1 quarantined) → warm, no wait.
    assert _poll_until_warm(_fake([(3, 2)]), 3, stall_s=0.05, poll_interval_s=0.01) == (3, 2, False)


def test_poll_until_warm_advances_then_warms() -> None:
    client = _fake([(1, 1), (2, 2), (3, 3)])
    assert _poll_until_warm(client, 3, stall_s=1.0, poll_interval_s=0.01) == (3, 3, False)


def test_poll_until_warm_stalls_on_unreconcilable() -> None:
    """The round-1 stall-guard: a file that never reconciles (e.g. a parquet
    from a NEWER testerkit version — deferred, no ``_ingested`` row) must make the
    poll *settle*, not spin to the timeout ceiling."""
    client = _fake([(2, 2)])  # never reaches disk_count=3
    reconciled, ok, timed_out = _poll_until_warm(
        client, 3, timeout_s=5.0, stall_s=0.05, poll_interval_s=0.01
    )
    assert (reconciled, ok) == (2, 2)
    assert timed_out is False  # settled via stall guard, NOT the 5s timeout


def test_epoch_size_bytes_includes_wal(tmp_path: Path) -> None:
    db = tmp_path / "_index.abc123456789.duckdb"
    db.write_bytes(b"x" * 100)
    without_wal = _epoch_size_bytes(db)
    assert without_wal == 100

    wal = Path(f"{db}.wal")
    wal.write_bytes(b"y" * 50)
    assert _epoch_size_bytes(db) == 150


# ── list ──────────────────────────────────────────────────────────────────


def test_list_empty_state(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["data", "index", "list", "--data-dir", str(tmp_path)])
    assert result.exit_code == 0
    assert "No index epochs yet" in result.output
    assert "testerkit data index build" in result.output


def test_list_renders_current_marker_seen_by_and_footer(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)

    current_fp12 = _current_fp12()
    schema = CURRENT_SCHEMA_VERSION[SchemaStore.RUNS]

    _write_epoch_file(
        runs_dir / f"_index.{current_fp12}.duckdb",
        testerkit_version="0.3.1",
        schema_version=schema,
        fingerprint=current_fp12 + "f" * 52,
        n_runs=3,
    )
    _write_epoch_file(
        runs_dir / f"_index.{_OTHER_FP12}.duckdb",
        testerkit_version="0.3.0",
        schema_version="0.1",
        fingerprint=_OTHER_FP12 + "0" * 52,
        n_runs=5,
    )
    _write_ledger(
        runs_dir,
        {
            current_fp12: {"seen_by": ["0.3.1"], "last_seen": _iso(timedelta(minutes=2))},
            _OTHER_FP12: {
                "seen_by": ["0.2.4", "0.3.0"],
                "last_seen": _iso(timedelta(days=6)),
            },
        },
    )

    runner = CliRunner()
    result = runner.invoke(main, ["data", "index", "list", "--data-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    out = result.output

    assert "FINGERPRINT" in out and "SEEN BY" in out and "LAST SEEN" in out
    current_line = next(line for line in out.splitlines() if current_fp12 in line)
    assert current_line.lstrip().startswith("*")  # current-marker on the current row
    other_line = next(line for line in out.splitlines() if _OTHER_FP12 in line)
    assert not other_line.lstrip().startswith("*")  # no marker on the non-current row
    assert "0.2.4, 0.3.0" in out  # SEEN BY set, sorted, comma-joined
    assert "2m ago" in out
    assert "6 days ago" in out
    assert "2 index files" in out
    assert f"current = {current_fp12} (" in out
    # current epoch (last seen 2m ago) sorts before the 6-day-old one
    assert out.index(current_fp12) < out.index(_OTHER_FP12)


def test_old_epoch_hint(tmp_path: Path) -> None:
    """The setup-time hint counts only NON-current epochs, is None when there
    are none (empty dir or current-only), and is size-gated — a tiny older
    epoch stays silent under the default threshold but fires when it's lowered."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    current_fp12 = _current_fp12()

    assert old_epoch_hint(str(tmp_path)) is None  # empty → no hint

    _write_epoch_file(
        runs_dir / f"_index.{current_fp12}.duckdb",
        testerkit_version="0.3.1",
        schema_version="0.1",
        fingerprint=current_fp12 + "f" * 52,
        n_runs=1,
    )
    assert old_epoch_hint(str(tmp_path)) is None  # current-only → no hint

    _write_epoch_file(
        runs_dir / f"_index.{_OTHER_FP12}.duckdb",
        testerkit_version="0.3.0",
        schema_version="0.1",
        fingerprint=_OTHER_FP12 + "0" * 52,
        n_runs=1,
    )
    # A tiny (~tens of KB) older epoch is below the default 1 GiB gate → silent.
    assert old_epoch_hint(str(tmp_path)) is None
    # Lower the gate: now the hint fires and counts the one non-current epoch.
    hint = old_epoch_hint(str(tmp_path), min_bytes=0)
    assert hint is not None
    assert "1 older index epoch" in hint
    assert "testerkit data index prune" in hint


def test_list_falls_back_to_unknown_seen_by_without_ledger(tmp_path: Path) -> None:
    """No ledger entry at all: SEEN BY falls back to the file's own BUILT BY."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    _write_epoch_file(
        runs_dir / f"_index.{_OTHER_FP12}.duckdb",
        testerkit_version="0.3.0",
        schema_version="0.1",
        fingerprint=_OTHER_FP12 + "0" * 52,
        n_runs=1,
    )

    runner = CliRunner()
    result = runner.invoke(main, ["data", "index", "list", "--data-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "0.3.0" in result.output  # BUILT BY and the SEEN BY fallback
    assert "unknown" in result.output  # LAST SEEN, no ledger entry


# ── prune ────────────────────────────────────────────────────────────────────


def _prune_fixture(tmp_path: Path) -> tuple[Path, str]:
    """Current epoch (very old last_seen — must survive anyway) + two
    old/stale non-current epochs + ledger. Returns (data_dir, current_fp12)."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    current_fp12 = _current_fp12()

    _write_epoch_file(
        runs_dir / f"_index.{current_fp12}.duckdb",
        testerkit_version="0.3.1",
        schema_version="0.1",
        fingerprint=current_fp12 + "f" * 52,
        n_runs=1,
    )
    _write_epoch_file(
        runs_dir / f"_index.{_OTHER_FP12}.duckdb",
        testerkit_version="0.3.0",
        schema_version="0.1",
        fingerprint=_OTHER_FP12 + "0" * 52,
        n_runs=1,
    )
    _write_epoch_file(
        runs_dir / f"_index.{_OTHER_FP12_2}.duckdb",
        testerkit_version="0.2.9",
        schema_version="0.1",
        fingerprint=_OTHER_FP12_2 + "0" * 52,
        n_runs=1,
    )
    _write_ledger(
        runs_dir,
        {
            # Current: ancient last_seen — must be kept anyway (never reaped).
            current_fp12: {"seen_by": ["0.3.1"], "last_seen": _iso(timedelta(days=400))},
            _OTHER_FP12: {"seen_by": ["0.3.0"], "last_seen": _iso(timedelta(days=90))},
            _OTHER_FP12_2: {"seen_by": ["0.2.9"], "last_seen": _iso(timedelta(days=91))},
        },
    )
    return tmp_path, current_fp12


def test_prune_no_epochs(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["data", "index", "prune", "--data-dir", str(tmp_path)])
    assert result.exit_code == 0
    assert "No index epochs to prune" in result.output


def test_prune_dry_run_reaps_old_keeps_current(tmp_path: Path) -> None:
    data_dir, current_fp12 = _prune_fixture(tmp_path)
    runs_dir = data_dir / "runs"

    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "data",
            "index",
            "prune",
            "--data-dir",
            str(data_dir),
            "--keep-last",
            "0",
            "--older-than",
            "30d",
            "--dry-run",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "current epoch" in result.output
    assert "Would reclaim" in result.output
    assert _OTHER_FP12 in result.output
    assert _OTHER_FP12_2 in result.output
    # dry-run deletes nothing
    assert (runs_dir / f"_index.{current_fp12}.duckdb").exists()
    assert (runs_dir / f"_index.{_OTHER_FP12}.duckdb").exists()
    assert (runs_dir / f"_index.{_OTHER_FP12_2}.duckdb").exists()


def test_prune_actually_reaps(tmp_path: Path) -> None:
    data_dir, current_fp12 = _prune_fixture(tmp_path)
    runs_dir = data_dir / "runs"

    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "data",
            "index",
            "prune",
            "--data-dir",
            str(data_dir),
            "--keep-last",
            "0",
            "--older-than",
            "30d",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "Removed 2 epoch(s)" in result.output

    assert (runs_dir / f"_index.{current_fp12}.duckdb").exists()  # current survives
    assert not (runs_dir / f"_index.{_OTHER_FP12}.duckdb").exists()
    assert not (runs_dir / f"_index.{_OTHER_FP12_2}.duckdb").exists()

    ledger = json.loads((runs_dir / "_epochs.json").read_text())
    assert set(ledger) == {current_fp12}  # reaped entries removed too


def test_prune_keep_last_overrides_older_than(tmp_path: Path) -> None:
    """--keep-last N keeps the N most-recently-seen epochs even past --older-than."""
    data_dir, current_fp12 = _prune_fixture(tmp_path)
    runs_dir = data_dir / "runs"

    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "data",
            "index",
            "prune",
            "--data-dir",
            str(data_dir),
            "--keep-last",
            "1",
            "--older-than",
            "30d",
        ],
    )
    assert result.exit_code == 0, result.output
    # _OTHER_FP12 (90d, more recent of the two) is kept by --keep-last 1;
    # _OTHER_FP12_2 (91d) is reaped.
    assert (runs_dir / f"_index.{current_fp12}.duckdb").exists()
    assert (runs_dir / f"_index.{_OTHER_FP12}.duckdb").exists()
    assert not (runs_dir / f"_index.{_OTHER_FP12_2}.duckdb").exists()


def test_prune_never_reaps_unknown_age(tmp_path: Path) -> None:
    """An epoch with no ledger entry at all is never reaped (unknowable age)."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    current_fp12 = _current_fp12()
    _write_epoch_file(
        runs_dir / f"_index.{current_fp12}.duckdb",
        testerkit_version="0.3.1",
        schema_version="0.1",
        fingerprint=current_fp12 + "f" * 52,
        n_runs=1,
    )
    _write_epoch_file(
        runs_dir / f"_index.{_OTHER_FP12}.duckdb",
        testerkit_version="0.3.0",
        schema_version="0.1",
        fingerprint=_OTHER_FP12 + "0" * 52,
        n_runs=1,
    )
    # No _epochs.json at all — _OTHER_FP12 has unknowable age.

    runner = CliRunner()
    result = runner.invoke(
        main,
        [
            "data",
            "index",
            "prune",
            "--data-dir",
            str(tmp_path),
            "--keep-last",
            "0",
            "--older-than",
            "0d",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "unknown age" in result.output
    assert (runs_dir / f"_index.{_OTHER_FP12}.duckdb").exists()


# ── rm ────────────────────────────────────────────────────────────────────


def test_rm_no_match(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    _write_epoch_file(
        runs_dir / f"_index.{_OTHER_FP12}.duckdb",
        testerkit_version="0.3.0",
        schema_version="0.1",
        fingerprint=_OTHER_FP12 + "0" * 52,
        n_runs=1,
    )
    runner = CliRunner()
    result = runner.invoke(
        main, ["data", "index", "rm", "deadbeef0000", "--data-dir", str(tmp_path)]
    )
    assert result.exit_code != 0
    assert "No index epoch matches" in result.output


def test_rm_ambiguous_prefix(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    for fp12 in ("aaaa11111111", "aaaa22222222"):
        _write_epoch_file(
            runs_dir / f"_index.{fp12}.duckdb",
            testerkit_version="0.3.0",
            schema_version="0.1",
            fingerprint=fp12 + "0" * 52,
            n_runs=1,
        )
    runner = CliRunner()
    result = runner.invoke(main, ["data", "index", "rm", "aaaa", "--data-dir", str(tmp_path)])
    assert result.exit_code != 0
    assert "ambiguous" in result.output


def test_rm_removes_noncurrent_epoch(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    _write_epoch_file(
        runs_dir / f"_index.{_OTHER_FP12}.duckdb",
        testerkit_version="0.3.0",
        schema_version="0.1",
        fingerprint=_OTHER_FP12 + "0" * 52,
        n_runs=1,
    )
    _write_ledger(
        runs_dir,
        {_OTHER_FP12: {"seen_by": ["0.3.0"], "last_seen": _iso(timedelta(days=1))}},
    )

    runner = CliRunner()
    result = runner.invoke(main, ["data", "index", "rm", _OTHER_FP12, "--data-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "Removed index epoch" in result.output
    assert not (runs_dir / f"_index.{_OTHER_FP12}.duckdb").exists()
    ledger = json.loads((runs_dir / "_epochs.json").read_text())
    assert _OTHER_FP12 not in ledger


def test_rm_refuses_current_without_force(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    current_fp12 = _current_fp12()
    _write_epoch_file(
        runs_dir / f"_index.{current_fp12}.duckdb",
        testerkit_version="0.3.1",
        schema_version="0.1",
        fingerprint=current_fp12 + "f" * 52,
        n_runs=1,
    )
    runner = CliRunner()
    result = runner.invoke(main, ["data", "index", "rm", current_fp12, "--data-dir", str(tmp_path)])
    assert result.exit_code != 0
    assert "CURRENT epoch" in result.output
    assert (runs_dir / f"_index.{current_fp12}.duckdb").exists()


def test_rm_force_removes_current(tmp_path: Path) -> None:
    """``--force`` on the current epoch: no daemon is running for this
    tmp_path, so ``force_restart()`` finds no state file and no-ops (never
    spawns) — this exercises the force path without a live daemon."""
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    current_fp12 = _current_fp12()
    _write_epoch_file(
        runs_dir / f"_index.{current_fp12}.duckdb",
        testerkit_version="0.3.1",
        schema_version="0.1",
        fingerprint=current_fp12 + "f" * 52,
        n_runs=1,
    )
    runner = CliRunner()
    result = runner.invoke(
        main, ["data", "index", "rm", current_fp12, "--force", "--data-dir", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert not (runs_dir / f"_index.{current_fp12}.duckdb").exists()


# ── events store (Y218 (172): same commands, same policy) ──────────────────


def _write_events_epoch(
    path: Path, *, fingerprint: str, n_events: int, table: str = "events"
) -> None:
    conn = duckdb.connect(str(path))
    try:
        conn.execute("CREATE TABLE _index_meta (key VARCHAR PRIMARY KEY, value VARCHAR)")
        conn.execute(
            "INSERT INTO _index_meta VALUES (?, ?), (?, ?), (?, ?)",
            [
                "testerkit_version",
                "0.7.0",
                "schema_version",
                "0.1",
                "projection_fingerprint",
                fingerprint,
            ],
        )
        conn.execute(f"CREATE TABLE {table} (id VARCHAR)")
        for i in range(n_events):
            conn.execute(f"INSERT INTO {table} VALUES (?)", [f"e-{i}"])
    finally:
        conn.close()


def _events_fixture(tmp_path: Path) -> tuple[Path, str]:
    """Events dir: current epoch (ancient last_seen) + one 90-day-old + one 5-day-old epoch."""
    events_dir = tmp_path / "events"
    events_dir.mkdir(parents=True)
    cur = events_daemon._projection_fingerprint()[:12]
    for fp12 in (cur, _OTHER_FP12, _OTHER_FP12_2):
        _write_events_epoch(
            events_dir / f"_index.{fp12}.duckdb", fingerprint=fp12 + "0" * 52, n_events=2
        )
    _write_ledger(
        events_dir,
        {
            cur: {"seen_by": ["0.7.0"], "last_seen": _iso(timedelta(days=400))},
            _OTHER_FP12: {"seen_by": ["0.6.0"], "last_seen": _iso(timedelta(days=90))},
            _OTHER_FP12_2: {"seen_by": ["0.6.1"], "last_seen": _iso(timedelta(days=5))},
        },
    )
    return events_dir, cur


def test_list_shows_runs_and_events_epochs(tmp_path: Path) -> None:
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    _write_epoch_file(
        runs_dir / f"_index.{_OTHER_FP12}.duckdb",
        testerkit_version="0.3.0",
        schema_version="0.1",
        fingerprint=_OTHER_FP12 + "0" * 52,
        n_runs=1,
    )
    events_dir, cur = _events_fixture(tmp_path)
    result = CliRunner().invoke(main, ["data", "index", "list", "--data-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert any("runs" in ln and _OTHER_FP12 in ln for ln in lines)
    events_cur = next(ln for ln in lines if "events" in ln and cur in ln)
    assert events_cur.lstrip().startswith("*")
    assert any("events" in ln and _OTHER_FP12_2 in ln for ln in lines)
    assert f"events current = {cur}" in result.output
    assert "4 index files" in result.output


def test_rm_events_current_refused(tmp_path: Path) -> None:
    events_dir, cur = _events_fixture(tmp_path)
    result = CliRunner().invoke(main, ["data", "index", "rm", cur, "--data-dir", str(tmp_path)])
    assert result.exit_code != 0
    assert "CURRENT epoch" in result.output
    assert (events_dir / f"_index.{cur}.duckdb").exists()


def test_rm_events_noncurrent(tmp_path: Path) -> None:
    events_dir, _cur = _events_fixture(tmp_path)
    result = CliRunner().invoke(
        main, ["data", "index", "rm", _OTHER_FP12, "--data-dir", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert f"events/{_OTHER_FP12}" in result.output
    assert not (events_dir / f"_index.{_OTHER_FP12}.duckdb").exists()
    assert _OTHER_FP12 not in json.loads((events_dir / "_epochs.json").read_text())


def test_prune_events_respects_dormancy_and_current(tmp_path: Path) -> None:
    events_dir, cur = _events_fixture(tmp_path)
    result = CliRunner().invoke(
        main,
        ["data", "index", "prune", "--data-dir", str(tmp_path), "--keep-last", "0"],
    )
    assert result.exit_code == 0, result.output
    assert "Removed 1 epoch(s)" in result.output
    assert (events_dir / f"_index.{cur}.duckdb").exists()  # current, though ancient
    assert (events_dir / f"_index.{_OTHER_FP12_2}.duckdb").exists()  # 5d < 30d dormancy
    assert not (events_dir / f"_index.{_OTHER_FP12}.duckdb").exists()  # 90d dormant


def test_prune_dry_run_events_deletes_nothing(tmp_path: Path) -> None:
    events_dir, _cur = _events_fixture(tmp_path)
    result = CliRunner().invoke(
        main,
        ["data", "index", "prune", "--data-dir", str(tmp_path), "--keep-last", "0", "--dry-run"],
    )
    assert result.exit_code == 0, result.output
    assert f"events/{_OTHER_FP12}" in result.output
    assert (events_dir / f"_index.{_OTHER_FP12}.duckdb").exists()


def test_old_epoch_hint_counts_events(tmp_path: Path) -> None:
    events_dir, _cur = _events_fixture(tmp_path)
    hint = old_epoch_hint(str(tmp_path), min_bytes=0)
    assert hint is not None
    assert "2 older index epoch" in hint


# ── build (integration — the one command that must spawn/warm a daemon) ──


def test_build_warmth_counts_quarantined_as_reconciled(tmp_path: Path) -> None:
    """Regression: `build`'s warmth poll must count *terminal* `_ingested` states
    (ok + quarantined), not just `ok`. A quarantined file (incompatible schema)
    never becomes `ok`, so an `ok >= disk_count` gate is unreachable and would
    spin the poll to its full deadline while the daemon sits idle — the exact
    bug that made a 4.5s rebuild masquerade as a 120s one.
    """
    db = tmp_path / "idx.duckdb"
    conn = duckdb.connect(str(db))
    try:
        conn.execute("CREATE TABLE _ingested (path VARCHAR, status VARCHAR)")
        conn.executemany(
            "INSERT INTO _ingested VALUES (?, ?)",
            [(f"f{i}", "ok") for i in range(242)]
            + [("bad1", "quarantined"), ("bad2", "quarantined")],
        )
        row = conn.execute(
            "SELECT count(*) AS reconciled, "
            "count(*) FILTER (WHERE status = 'ok') AS ok FROM _ingested"
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    reconciled, ok = row
    disk_count = 244
    assert reconciled == disk_count  # terminal states reach disk_count → warm
    assert ok == 242  # 'ok' alone never reaches 244 → would spin forever (the bug)


def test_build_warms_the_canonical_runs_index() -> None:
    """Uses the canonical project data dir (this repo's testerkit.yaml → ``data/``),
    the same shared singleton daemon every other CLI test in the suite uses
    (e.g. tests/test_yield/test_cli.py) — NOT a per-test ``tmp_path`` daemon.

    Doesn't pass ``--rebuild`` (that would discard the shared canonical index
    every other concurrently-run test also depends on); a plain ``build``
    blocks until warm and is idempotent, so this is safe to run any time.
    """
    runner = CliRunner()
    result = runner.invoke(main, ["data", "index", "build"])
    assert result.exit_code == 0, result.output
    assert "runs index from" in result.output
    assert "(fp " in result.output
    assert "schema" in result.output


_NEW_STORE_TABLES = {"channels": "channel_index", "files": "file_catalog"}


def _store_epochs_fixture(tmp_path: Path, store: str) -> tuple[Path, str]:
    """A channels/files dir: its current epoch (ancient last_seen) + a 90-day-old one."""
    store_dir = tmp_path / store
    store_dir.mkdir(parents=True)
    cur = data_cmd._INDEX_STORES[[s.name for s in data_cmd._INDEX_STORES].index(store)]
    cur_fp = cur.current_fp12()
    for fp12 in (cur_fp, _OTHER_FP12):
        _write_events_epoch(
            store_dir / f"_index.{fp12}.duckdb",
            fingerprint=fp12 + "0" * 52,
            n_events=3,
            table=_NEW_STORE_TABLES[store],
        )
    _write_ledger(
        store_dir,
        {
            cur_fp: {"seen_by": ["0.7.0"], "last_seen": _iso(timedelta(days=400))},
            _OTHER_FP12: {"seen_by": ["0.6.0"], "last_seen": _iso(timedelta(days=90))},
        },
    )
    return store_dir, cur_fp


def test_list_shows_channels_and_files_epochs(tmp_path: Path) -> None:
    _store_epochs_fixture(tmp_path, "channels")
    _store_epochs_fixture(tmp_path, "files")
    result = CliRunner().invoke(main, ["data", "index", "list", "--data-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    for store in ("channels", "files"):
        assert store in result.output
        assert f"{store} current = " in result.output
    assert "4 index files" in result.output


def test_rm_and_prune_cover_channels_and_files(tmp_path: Path) -> None:
    ch_dir, ch_cur = _store_epochs_fixture(tmp_path, "channels")
    files_dir, files_cur = _store_epochs_fixture(tmp_path, "files")
    runner = CliRunner()

    refused = runner.invoke(
        main, ["data", "index", "rm", ch_cur, "--data-dir", str(tmp_path)]
    )  # current epoch is never removable without --force
    assert refused.exit_code != 0
    assert "CURRENT epoch" in refused.output
    assert (ch_dir / f"_index.{ch_cur}.duckdb").exists()

    removed = runner.invoke(main, ["data", "index", "rm", _OTHER_FP12, "--data-dir", str(tmp_path)])
    assert removed.exit_code != 0  # prefix matches in both stores: ambiguous
    assert "ambiguous" in removed.output

    pruned = runner.invoke(
        main,
        ["data", "index", "prune", "--data-dir", str(tmp_path), "--keep-last", "0"],
    )
    assert pruned.exit_code == 0, pruned.output
    for store_dir, cur in ((ch_dir, ch_cur), (files_dir, files_cur)):
        assert (store_dir / f"_index.{cur}.duckdb").exists()
        assert not (store_dir / f"_index.{_OTHER_FP12}.duckdb").exists()


def test_old_epoch_hint_counts_channels_and_files(tmp_path: Path) -> None:
    _store_epochs_fixture(tmp_path, "channels")
    _store_epochs_fixture(tmp_path, "files")
    hint = old_epoch_hint(str(tmp_path), min_bytes=0)
    assert hint is not None
    assert "2 older index epoch" in hint


def _rebuild_fixture(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Path]:
    """Current epoch files for all four stores under *tmp_path*, daemons stubbed out."""
    current: dict[str, Path] = {}
    runs_dir = tmp_path / "runs"
    runs_dir.mkdir(parents=True)
    current["runs"] = runs_dir / f"_index.{data_cmd._RUNS_STORE.current_fp12()}.duckdb"
    current["runs"].write_bytes(b"x")
    events_dir, events_fp = _events_fixture(tmp_path)
    current["events"] = events_dir / f"_index.{events_fp}.duckdb"
    for store in ("channels", "files"):
        store_dir, fp = _store_epochs_fixture(tmp_path, store)
        current[store] = store_dir / f"_index.{fp}.duckdb"
    monkeypatch.setattr(runs_duckdb_manager.RunsDuckDBManager, "force_restart", lambda self: None)
    monkeypatch.setattr(data_cmd._IndexStore, "force_restart", lambda self, d: None)
    monkeypatch.setattr(data_cmd._IndexStore, "start_daemon", lambda self, d: True)
    monkeypatch.setattr(runs_duckdb_manager, "acquire", lambda d: None)
    return current


def _rebuild(tmp_path: Path, *args: str) -> click_testing.Result:
    return CliRunner().invoke(
        main,
        ["data", "index", "build", "--rebuild", "--background", "--data-dir", str(tmp_path), *args],
    )


def test_rebuild_without_store_lists_the_choices_with_file_counts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    current = _rebuild_fixture(monkeypatch, tmp_path)
    day = tmp_path / "channels" / "2026-01-01"
    day.mkdir()
    (day / "scope.ch1_abcdef12.arrow").write_bytes(b"seg")
    result = _rebuild(tmp_path)
    assert result.exit_code != 0
    for store in ("runs", "events", "channels", "files", "all"):
        assert f"--store {store}" in result.output
    assert "rebuilds from 1 channel segment" in result.output
    assert all(path.exists() for path in current.values())  # nothing discarded


@pytest.mark.parametrize("store", ["runs", "events", "channels", "files"])
def test_rebuild_store_discards_only_that_store(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, store: str
) -> None:
    current = _rebuild_fixture(monkeypatch, tmp_path)
    result = _rebuild(tmp_path, "--store", store)
    assert result.exit_code == 0, result.output
    for name, path in current.items():
        assert path.exists() is (name != store)


def test_rebuild_store_all_discards_all_four(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    current = _rebuild_fixture(monkeypatch, tmp_path)
    result = _rebuild(tmp_path, "--store", "all")
    assert result.exit_code == 0, result.output
    assert not any(path.exists() for path in current.values())


def test_prune_requires_store(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        main, ["data", "prune", "--older-than", "30d", "--data-dir", str(tmp_path)]
    )
    assert result.exit_code != 0
    assert "--store" in result.output
    for choice in ("channels", "files", "events", "runs", "all"):
        assert choice in result.output


def test_prune_store_all_covers_four_stores_and_repeats(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[tuple[str, ...]] = []

    def fake_prune_all(
        data_dir: Path, older_than: str, *, data_types: tuple[str, ...], **kw: object
    ):
        seen.append(data_types)
        return {}

    monkeypatch.setattr("testerkit.data.retention.prune_all", fake_prune_all)
    runner = CliRunner()
    base = ["data", "prune", "--older-than", "30d", "--data-dir", str(tmp_path)]
    assert runner.invoke(main, [*base, "--store", "all"]).exit_code == 0
    assert runner.invoke(main, [*base, "--store", "files", "--store", "events"]).exit_code == 0
    assert seen == [("runs", "events", "channels", "files"), ("files", "events")]


def test_reindex_covers_channels_and_files(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    current = _rebuild_fixture(monkeypatch, tmp_path)
    from testerkit.data.channels.flight_manager import FlightDaemonManager
    from testerkit.data.duckdb_manager import DuckDBDaemonManager
    from testerkit.data.files.catalog_manager import FilesCatalogManager

    for cls in (FlightDaemonManager, DuckDBDaemonManager, FilesCatalogManager):
        monkeypatch.setattr(cls, "force_restart", lambda self: None)
    result = CliRunner().invoke(main, ["data", "reindex", "--data-dir", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert not any(path.exists() for path in current.values())
