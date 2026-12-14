"""Data retention and management commands."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import click

from testerkit.cli._common import _get_data_dir
from testerkit.cli.root import main
from testerkit.data.data_dir import global_data_dir
from testerkit.data.schema_dispatch import SchemaVersionRefused, dispatch, stamp_from_arrow_metadata
from testerkit.data.schema_versions import SchemaStore

if TYPE_CHECKING:
    from testerkit.data._flight_query import FlightQueryClient


@main.group()
def data():
    """Data retention and management."""
    pass


@data.command("prune")
@click.option("--older-than", required=True, help="Retention period (e.g. 30d, 90d)")
@click.option(
    "--type",
    "data_types",
    multiple=True,
    help="Data types to prune (e.g. channels, files, events)",
)
@click.option("--data-dir", default=None, help="Results directory")
@click.option("--dry-run", is_flag=True, help="Show what would be deleted")
@click.option(
    "--ext",
    "exts",
    multiple=True,
    help="Only prune files with these extensions (tiered retention, e.g. --ext tdms). Files only.",
)
def data_prune(
    older_than: str,
    data_types: tuple[str, ...],
    data_dir: str | None,
    dry_run: bool,
    exts: tuple[str, ...],
) -> None:
    """Delete date-partitioned data older than the specified period.

    Channels and files prune reference-aware (data a run references is kept);
    ``--ext`` further limits file pruning to specific types. Pruning events also
    drops those sessions from the event index and rebuilds the index file.
    """
    from testerkit.data.retention import prune_all

    data_dir_path = Path(_get_data_dir(data_dir))

    types = data_types or ("channels", "files", "events")
    ext_filter = frozenset(e.lower().lstrip(".") for e in exts) or None
    try:
        result = prune_all(
            data_dir_path, older_than, data_types=types, dry_run=dry_run, exts=ext_filter
        )
    except ValueError as e:
        raise click.BadParameter(str(e), param_hint="'--older-than'") from e

    total = 0
    for subdir, paths in result.items():
        for p in paths:
            prefix = "[dry-run] " if dry_run else ""
            click.echo(f"{prefix}Removed {subdir}/{p.name}")
            total += 1
    if total == 0:
        click.echo("Nothing to prune.")
    elif dry_run:
        click.echo(f"\n{total} items would be removed.")
    else:
        click.echo(f"\n{total} items removed.")


# Starter sentinels (what ``testerkit init`` writes: bench station ``starter``, part
# ``example_part``, fixture ``example_fixture``; SMOKE001 is the release smoke
# serial) — runs whose part / station / serial / fixture
# matches any of these are scaffold/example runs, skipped by default.
# The user can opt them in with --include-starter.
_STARTER_PART_IDS = {"example_part"}
_STARTER_STATION_IDS = {"starter"}
_STARTER_FIXTURE_IDS = {"example_fixture"}
_STARTER_UUT_SERIALS = {"SMOKE001"}


def _refused_stamp(parquet_path: Path) -> SchemaVersionRefused | None:
    """Return the refusal when the run parquet's schema stamp is not readable.

    The same whitelist check the runs daemon applies at ingest. An unreadable
    footer returns ``None`` (the copy proceeds exactly as before).
    """
    import pyarrow.parquet as pq

    try:
        metadata = pq.ParquetFile(parquet_path).schema_arrow.metadata
    except Exception:  # noqa: BLE001 — unreadable footer is not a stamp problem
        return None
    try:
        dispatch(SchemaStore.RUNS, stamp_from_arrow_metadata(metadata))
    except SchemaVersionRefused as exc:
        return exc
    return None


def _is_starter_parquet(parquet_path: Path) -> bool:
    """Return True if the parquet's first row matches any starter sentinel.

    Reads only the columns needed; one parquet = one run = small file.
    """
    import pyarrow.parquet as pq

    cols = ["part_definition", "station_definition", "uut_serial_number", "fixture_definition"]
    try:
        t = pq.read_table(parquet_path, columns=cols)
    except (FileNotFoundError, OSError, KeyError):
        return False
    if t.num_rows == 0:
        return False
    row0 = {c: t[c][0].as_py() for c in cols if c in t.column_names}
    if row0.get("part_definition") in _STARTER_PART_IDS:
        return True
    if row0.get("station_definition") in _STARTER_STATION_IDS:
        return True
    if row0.get("uut_serial_number") in _STARTER_UUT_SERIALS:
        return True
    if row0.get("fixture_definition") in _STARTER_FIXTURE_IDS:
        return True
    return False


def _copy_run_references(
    src_parquet: Path, src_data: Path, dst_data: Path, *, with_events: bool
) -> tuple[int, int]:
    """Copy the channel slices + files a run references into the destination store.

    Keeps the run whole in the global store (no dangling refs). ``file://`` keys
    copy by exact path (+ ``.meta.json`` sidecar so the catalog rebuilds); channel
    slices copy every matching segment. ``with_events`` also carries each session's
    event timeline. Returns ``(channel_segments_copied, files_copied)``.
    """
    import shutil

    from testerkit.data.backends.parquet import extract_refs

    channels, files = extract_refs(src_parquet)
    sessions = {sid for _, sid in channels}

    def _copy(rel: Path) -> bool:
        s, d = src_data / rel, dst_data / rel
        if not s.exists() or d.exists():
            return False
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, d)
        return True

    n_files = 0
    for key in files:
        if _copy(Path("files") / key):
            n_files += 1
        _copy(Path("files") / f"{key}.meta.json")  # sidecar → catalog rebuild
        parts = key.split("/")
        if len(parts) >= 2:
            sessions.add(parts[1])  # file://{date}/{session}/{filename}

    n_chan = 0
    chan_root = src_data / "channels"
    if chan_root.is_dir():
        for cid, sid in channels:
            for seg in chan_root.glob(f"*/{cid}_{sid[:8]}*.arrow"):
                if _copy(seg.relative_to(src_data)):
                    n_chan += 1

    if with_events:
        ev_root = src_data / "events"
        if ev_root.is_dir():
            for sid in sessions:
                for ev in ev_root.glob(f"*/{sid}-*.arrow"):
                    _copy(ev.relative_to(src_data))
    return n_chan, n_files


@data.command("promote")
@click.option(
    "--include-starter",
    is_flag=True,
    help="Also promote runs that match starter sentinels "
    "(example_part / starter / SMOKE001 / etc.). "
    "Default skips these as throwaway learning runs.",
)
@click.option("--dry-run", is_flag=True, help="Show what would be promoted; write nothing.")
@click.option(
    "--with-events",
    is_flag=True,
    help="Also carry each run's session event timeline (audit-grade archive).",
)
def data_promote(include_starter: bool, dry_run: bool, with_events: bool) -> None:
    """Move a starter project's local runs + their referenced data to the global store.

    Starter projects ship with ``data_dir: data`` in testerkit.yaml so
    learning runs (mock instruments, example_part, starter, etc.)
    don't pollute the platformdirs global store shared across projects
    on this machine. When you're ready to share data across projects,
    `testerkit data promote` copies non-starter runs **plus the channel/file
    data they reference** into the global store (the runs stay whole — no
    dangling refs), and removes the ``data_dir`` override from your
    testerkit.yaml. ``--with-events`` also carries each run's session events.

    Idempotent. Re-running promote after adding the flag picks up
    anything previously skipped.
    """
    import shutil

    from testerkit.connect import _find_project_config
    from testerkit.store import remove_project_key

    found = _find_project_config()
    if not found:
        raise click.ClickException(
            "No testerkit.yaml found in this directory or any parent. "
            "`testerkit data promote` runs inside a project directory."
        )
    project_root, project = found

    if not project.data_dir:
        raise click.ClickException(
            "This project's testerkit.yaml has no `data_dir` override, "
            "so it's already using the global store. Nothing to promote."
        )

    src_data = (project_root / project.data_dir).resolve()
    dst_data = global_data_dir().resolve()
    if src_data == dst_data:
        raise click.ClickException(
            f"Project data_dir resolves to the global store ({src_data}); nothing to promote."
        )

    src_runs_root = src_data / "runs" / "runs"
    if not src_runs_root.exists():
        click.echo(f"No runs found under {src_runs_root}; nothing to promote.")
        return

    parquets = sorted(src_runs_root.glob("*/*.parquet"))
    if not parquets:
        click.echo(f"No parquet files under {src_runs_root}; nothing to promote.")
        return

    to_copy: list[tuple[Path, Path]] = []
    skipped_starter = 0
    skipped_collision = 0
    refused: list[tuple[Path, SchemaVersionRefused]] = []

    for src in parquets:
        refusal = _refused_stamp(src)
        if refusal is not None:
            refused.append((src, refusal))
            continue
        is_starter = _is_starter_parquet(src)
        if is_starter and not include_starter:
            skipped_starter += 1
            continue
        # dst preserves the YYYY-MM-DD subdir from the source path.
        rel = src.relative_to(src_runs_root)
        dst = dst_data / "runs" / "runs" / rel
        if dst.exists():
            skipped_collision += 1
            continue
        to_copy.append((src, dst))

    click.echo(f"Source:      {src_data}")
    click.echo(f"Destination: {dst_data}")
    click.echo("")
    click.echo(f"Found {len(parquets)} run parquets total.")
    if skipped_starter:
        flag_hint = "" if include_starter else " (use --include-starter to include)"
        click.echo(f"  {skipped_starter} starter / example run(s) — skipped{flag_hint}")
    if skipped_collision:
        click.echo(f"  {skipped_collision} already in global store — skipped (idempotent)")
    for src, refusal in refused:
        click.echo(f"  {src.name}: refused — {refusal}")
    if refused:
        click.echo(f"  {len(refused)} run(s) refused (older schema) — not promoted")
    click.echo(f"  {len(to_copy)} to promote")

    if dry_run:
        click.echo("\n[dry-run] No files copied. testerkit.yaml unchanged.")
        return

    if not to_copy:
        click.echo("\nNothing to promote. testerkit.yaml unchanged.")
        return

    # Copy each run parquet + the channel/file data it references, so the run
    # stays whole in the global store (no dangling refs). Each is independent —
    # failures don't roll back, but files are skipped on collision so re-running
    # is safe.
    total_chan = total_files = 0
    for src, dst in to_copy:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        nc, nf = _copy_run_references(src, src_data, dst_data, with_events=with_events)
        total_chan += nc
        total_files += nf
    click.echo(
        f"\nCopied {len(to_copy)} run parquet(s) + {total_chan} channel segment(s) "
        f"+ {total_files} file(s) to {dst_data}/"
    )
    if with_events:
        click.echo("Carried each run's session event timeline (--with-events).")

    # Update testerkit.yaml — drop the data_dir override so future runs
    # and queries from this project use the global store. The store
    # preserves formatting + comments.
    testerkit_yaml = project_root / "testerkit.yaml"
    if remove_project_key(testerkit_yaml, "data_dir"):
        try:
            display_path = testerkit_yaml.relative_to(Path.cwd())
        except ValueError:
            display_path = testerkit_yaml
        click.echo(f"Updated {display_path}: removed `data_dir` override.")

    click.echo("")
    click.echo(
        "Future runs and `testerkit runs` queries from this project now use the global store."
    )
    click.echo(
        "The global store now holds the promoted runs + their referenced "
        "channel/file data, so they resolve there."
    )
    click.echo(
        f"The local {src_data} still has unpromoted/starter runs; remove it once "
        f"you've verified the global store:  rm -rf {src_data}"
    )


@data.command("reindex")
@click.option("--data-dir", default=None, help="Results directory")
def data_reindex(data_dir: str | None) -> None:
    """Kill index daemons and rebuild on next access.

    Use this when the index is out of date (e.g. after upgrading testerkit).
    """
    from testerkit.data.duckdb_manager import DuckDBDaemonManager
    from testerkit.data.runs_duckdb_manager import RunsDuckDBManager

    results = Path(_get_data_dir(data_dir))

    for subdir, mgr_cls in [
        ("events", DuckDBDaemonManager),
        ("runs", RunsDuckDBManager),
    ]:
        d = results / subdir
        if d.exists():
            mgr_cls(d).force_restart()
            # Glob covers every store's index files — a legacy single-file
            # ``_index.duckdb`` and the content-addressed epoch files
            # ``_index.<fp>.duckdb`` (runs + events, #53/#64) — force-drop every
            # epoch so the daemon rebuilds fresh.
            for idx in d.glob("_index*.duckdb"):
                _unlink_epoch_file(idx)

    click.echo("Index daemons stopped. Index will rebuild on next query.")


# ── testerkit data index — derived-index (DuckDB) epoch lifecycle (#53 P4/P5) ──
#
# See docs/_internal/explorations/derived-index-versioning.md §6 (retention)
# and §7 (this tooling). The runs derived index lives at content-addressed
# files ``<data_dir>/runs/_index.<fp12>.duckdb`` (P1, already shipped);
# multiple epochs can coexist. These commands render/build/prune them by
# human-recognizable identity, sourcing provenance from each file's
# ``_index_meta`` table and last-access from the shared ``_epochs.json``
# ledger — never by re-reading parquet directly.


def _fp12_from_index_path(path: Path) -> str:
    """Extract the 12-char fingerprint prefix from ``_index.<fp12>.duckdb``."""
    parts = path.name.split(".")
    return parts[1] if len(parts) >= 3 else path.stem


def _epoch_size_bytes(path: Path) -> int:
    """Epoch file size in bytes, including its ``.wal`` sidecar if present."""
    total = path.stat().st_size
    wal = Path(f"{path}.wal")
    if wal.exists():
        total += wal.stat().st_size
    return total


def _unlink_epoch_file(path: Path) -> None:
    """Remove an epoch DuckDB file and its ``.wal`` sidecar (both best-effort)."""
    path.unlink(missing_ok=True)
    Path(f"{path}.wal").unlink(missing_ok=True)


def _resolve_runs_dir(data_dir: str | None) -> Path:
    """The runs-index directory under the configured (or default) data dir.

    The single place the runs-index location is derived — the seam a future
    XDG runtime-dir move (see derived-index-versioning.md §11.1) would touch.
    """
    return Path(_get_data_dir(data_dir)) / "runs"


@dataclass(frozen=True)
class _IndexStore:
    """One derived-index store whose epochs ``testerkit data index`` manages."""

    name: str  # folder under the data dir, and the label in output
    count_table: str  # table counted for the ROWS column

    def directory(self, data_dir: str | None) -> Path:
        return Path(_get_data_dir(data_dir)) / self.name

    def current_fp12(self) -> str:
        """12-char prefix of the fingerprint that store's daemon currently serves."""
        if self.name == "runs":
            from testerkit.data._runs_duckdb_daemon import _projection_fingerprint
        else:
            from testerkit.data._duckdb_daemon import _projection_fingerprint
        return _projection_fingerprint()[:12]

    def force_restart(self, store_dir: Path) -> None:
        """Stop that store's daemon (releases the lock on its current epoch file)."""
        from testerkit.data.duckdb_manager import DuckDBDaemonManager
        from testerkit.data.runs_duckdb_manager import RunsDuckDBManager

        mgr_cls = RunsDuckDBManager if self.name == "runs" else DuckDBDaemonManager
        mgr_cls(store_dir).force_restart()


_RUNS_STORE = _IndexStore("runs", "runs_materialized")
_EVENTS_STORE = _IndexStore("events", "events")
_INDEX_STORES = (_RUNS_STORE, _EVENTS_STORE)


def _store_epoch_files(store: _IndexStore, data_dir: str | None) -> list[Path]:
    """The ``_index.<fp12>.duckdb`` files of *store* (empty when its folder is absent)."""
    d = store.directory(data_dir)
    return sorted(d.glob("_index.*.duckdb")) if d.is_dir() else []


def _refusal_notice(runs_dir: Path) -> list[str]:
    """The notice lines for the runs the index refused (one per reason), as ``testerkit runs``
    prints them; empty when none were refused."""
    from testerkit.analysis.runs_query import RunsQuery
    from testerkit.data.data_dir import display_data_dir

    with RunsQuery(_data_dir=runs_dir.parent) as q:
        return q.refused_files().notice_lines(display_data_dir(runs_dir.parent))


def _flight_client_for_runs(runs_dir: Path, label: str) -> FlightQueryClient:
    """Acquire the runs daemon (spawning it if idle) and return a Flight SQL
    client bound to it, with reacquire-on-failure wired up."""
    from testerkit.data import runs_duckdb_manager
    from testerkit.data._flight_query import FlightQueryClient

    return FlightQueryClient(
        runs_duckdb_manager.acquire(runs_dir),
        "runs",
        reacquire=lambda: runs_duckdb_manager.acquire(runs_dir),
        label=label,
    )


def _format_bytes(n: int) -> str:
    """Human-readable byte count (B/KB/MB/GB) for ``testerkit data index`` output.

    No repo-wide byte-size helper is reusable here without pulling in
    ``testerkit.ui`` (NiceGUI) as a CLI-time import (``format_file_size`` in
    ``testerkit.ui.shared.components``) — this is a small local equivalent,
    same thresholds/precision.
    """
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    if n < 1024 * 1024 * 1024:
        return f"{n / (1024 * 1024):.1f} MB"
    return f"{n / (1024 * 1024 * 1024):.2f} GB"


def _flight_client_for_events(events_dir: Path, label: str) -> FlightQueryClient:
    """Acquire the events daemon (spawning it if idle) and return a Flight SQL client."""
    from testerkit.data import duckdb_manager
    from testerkit.data._flight_query import FlightQueryClient

    return FlightQueryClient(
        duckdb_manager.acquire(events_dir),
        "events",
        reacquire=lambda: duckdb_manager.acquire(events_dir),
        label=label,
    )


def _humanize_ago(iso_ts: str | None) -> str:
    """Render an ISO-8601 UTC timestamp as a short relative string.

    E.g. "2m ago", "6 days ago". No existing relative-"ago" humanizer was
    found in the repo (``event_timeline._relative_time`` renders T+Ns
    run-relative offsets, a different job) — this is a small local one.
    Returns "unknown" for a missing/unparseable timestamp.
    """
    if not iso_ts:
        return "unknown"
    try:
        dt = datetime.fromisoformat(iso_ts)
    except ValueError:
        return "unknown"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    seconds = max((datetime.now(UTC) - dt).total_seconds(), 0.0)
    if seconds < 60:
        return "just now"
    minutes = seconds / 60
    if minutes < 60:
        return f"{int(minutes)}m ago"
    hours = minutes / 60
    if hours < 24:
        return f"{int(hours)}h ago"
    days = hours / 24
    if days < 30:
        n = int(days)
        return f"{n} day{'s' if n != 1 else ''} ago"
    months = days / 30
    if months < 12:
        n = int(months)
        return f"{n} month{'s' if n != 1 else ''} ago"
    years = int(days / 365)
    return f"{years} year{'s' if years != 1 else ''} ago"


# Below this, older epochs aren't worth a nudge — a rebuild costs ~1 ms/row
# and a small store's whole index is tens of MB, so reclaiming it is noise. The
# hint only speaks up once there's real disk to reclaim (large / lab-scale store).
_HINT_MIN_BYTES = 1024**3  # 1 GiB


def old_epoch_hint(data_dir: str | None = None, *, min_bytes: int = _HINT_MIN_BYTES) -> str | None:
    """One-line reminder that **older (non-current-fingerprint)** index epochs (runs and
    events) are on disk and worth reclaiming, or ``None`` when there's nothing worth mentioning.

    Deliberately identifies epochs by *fingerprint* (not the current code's), not
    by ledger *last-access* — it's a cheap post-upgrade nudge, so it may include an
    older version's epoch that's still occasionally used. That's fine: it only
    *suggests* ``testerkit data index prune``, which is the ledger-aware actor that
    actually keeps recently-seen epochs and removes only the truly dormant.

    Gated on *size* (``min_bytes``, default 1 GiB): older epochs are inert files
    (their daemon is dead — no RAM/CPU) and rebuild cheaply at small scale, so tens
    of MB isn't worth a nudge; the hint fires only once the total crosses the gate.

    Best-effort and cheap — a ``glob`` + ``stat`` only, never opens the daemon or a
    DuckDB file — and swallows every error, because a housekeeping hint (called
    after ``testerkit setup``) must never break setup. Non-destructive.
    """
    try:
        others = [
            p
            for store in _INDEX_STORES
            for p in _store_epoch_files(store, data_dir)
            if _fp12_from_index_path(p) != store.current_fp12()
        ]
        if not others:
            return None
        total = sum(_epoch_size_bytes(p) for p in others)
        if total < min_bytes:
            return None
        return (
            f"{len(others)} older index epoch(s) present ({_format_bytes(total)}). "
            "Reclaim unused ones: testerkit data index prune"
        )
    except Exception:  # noqa: BLE001 — best-effort hint, never break the caller
        return None


def _read_epoch_meta_readonly(
    path: Path, count_table: str = "runs_materialized"
) -> tuple[dict[str, str], int | None] | None:
    """Try a direct read-only open of an epoch file for provenance + row count.

    Returns ``None`` when DuckDB can't open it — the only expected case is
    the CURRENT epoch, whose daemon holds an exclusive lock on the file
    while running (see derived-index-versioning.md). The caller falls back
    to the daemon's Flight SQL surface for that case.
    """
    import duckdb

    from testerkit.data._runs_duckdb_daemon import _read_index_meta

    try:
        conn = duckdb.connect(str(path), read_only=True)
    except duckdb.Error:
        return None
    try:
        meta = _read_index_meta(conn)
        try:
            row = conn.execute(f"SELECT count(*) FROM {count_table}").fetchone()
            n_runs = int(row[0]) if row is not None else None
        except duckdb.Error:
            n_runs = None
        return meta, n_runs
    finally:
        conn.close()


def _read_epoch_meta_via_daemon(
    store: _IndexStore, store_dir: Path
) -> tuple[dict[str, str], int | None]:
    """Read the CURRENT epoch's provenance + row count via the running daemon's
    Flight SQL surface — the only path available while its exclusive file lock
    is held.

    Side effect: **spawns the store's daemon if it isn't already running** (via
    ``acquire``) — so ``testerkit data index list`` can wake an idle daemon. That
    also drops the lock and lets a direct read-only open succeed next time;
    querying through Flight here works either way.
    """
    if store.name == "runs":
        client = _flight_client_for_runs(store_dir, "testerkit data index")
    else:
        client = _flight_client_for_events(store_dir, "testerkit data index")
    meta_rows = client.query("SELECT key, value FROM _index_meta")
    meta = {str(r["key"]): str(r["value"]) for r in meta_rows}
    count_rows = client.query(f"SELECT count(*) AS n FROM {store.count_table}")
    n_runs = int(count_rows[0]["n"]) if count_rows else None
    return meta, n_runs


@data.group("index")
def data_index() -> None:
    """Derived-index (DuckDB) epoch lifecycle tooling, for runs and events.

    The runs and events derived indexes are content-addressed,
    always-rebuildable caches over durable files (see
    derived-index-versioning.md). These commands build/warm them, list their
    epochs by human identity, drop one, or prune stale ones. Nothing is ever
    removed automatically.
    """


@dataclass
class _EpochRow:
    """One rendered row for ``testerkit data index list`` — display-only, never persisted."""

    store: str
    current: bool
    fp12: str
    schema: str
    built_by: str
    seen_by: str
    rows: str
    size_bytes: int
    last_seen_iso: str | None


def _epoch_row_sort_key(row: _EpochRow) -> datetime:
    iso = row.last_seen_iso
    if not iso:
        return datetime.min.replace(tzinfo=UTC)
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return datetime.min.replace(tzinfo=UTC)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@data_index.command("list")
@click.option("--data-dir", default=None, help="Results directory")
def data_index_list(data_dir: str | None) -> None:
    """List every runs- and events-index epoch by fingerprint, versions, rows, size, last seen."""
    from testerkit.data._daemon_lifecycle import _installed_version
    from testerkit.data._index_epoch import read_epochs_ledger

    store_files = [(store, _store_epoch_files(store, data_dir)) for store in _INDEX_STORES]
    if not any(files for _store, files in store_files):
        click.echo(
            "No index epochs yet — run `testerkit data index build` or any query to create one."
        )
        return

    rows: list[_EpochRow] = []
    for store, epoch_files in store_files:
        store_dir = store.directory(data_dir)
        current_fp12 = store.current_fp12()
        ledger = read_epochs_ledger(store_dir) if epoch_files else {}
        for path in epoch_files:
            fp12 = _fp12_from_index_path(path)
            is_current = fp12 == current_fp12
            result = _read_epoch_meta_readonly(path, store.count_table)
            if result is None:
                result = _read_epoch_meta_via_daemon(store, store_dir) if is_current else ({}, None)
            meta, n_rows = result
            ledger_entry = ledger.get(fp12, {})
            seen_by = ledger_entry.get("seen_by") or (
                [meta["testerkit_version"]] if meta.get("testerkit_version") else []
            )
            rows.append(
                _EpochRow(
                    store=store.name,
                    current=is_current,
                    fp12=fp12,
                    schema=meta.get("schema_version", "?"),
                    built_by=meta.get("testerkit_version", "?"),
                    seen_by=", ".join(seen_by) if seen_by else "?",
                    rows=f"{n_rows:,}" if n_rows is not None else "?",
                    size_bytes=_epoch_size_bytes(path),
                    last_seen_iso=ledger_entry.get("last_seen"),
                )
            )

    rows.sort(key=_epoch_row_sort_key, reverse=True)

    headers = [
        "",
        "STORE",
        "FINGERPRINT",
        "SCHEMA",
        "BUILT BY",
        "SEEN BY",
        "ROWS",
        "SIZE",
        "LAST SEEN",
    ]
    table_rows = [
        [
            "*" if r.current else " ",
            r.store,
            r.fp12,
            r.schema,
            r.built_by,
            r.seen_by,
            r.rows,
            _format_bytes(r.size_bytes),
            _humanize_ago(r.last_seen_iso),
        ]
        for r in rows
    ]
    widths = [
        max(len(headers[i]), *(len(row[i]) for row in table_rows)) for i in range(len(headers))
    ]
    click.echo("  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)).rstrip())
    for row in table_rows:
        click.echo("  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip())

    total_size = sum(r.size_bytes for r in rows)
    current_text = f"current = {_RUNS_STORE.current_fp12()} ({_installed_version()})"
    if any(r.store == _EVENTS_STORE.name for r in rows):
        current_text += f" · events current = {_EVENTS_STORE.current_fp12()}"
    click.echo(
        f"\n{len(rows)} index file{'s' if len(rows) != 1 else ''} · "
        f"{_format_bytes(total_size)} total · {current_text}"
    )


_BUILD_WARM_TIMEOUT_S = 120.0  # hard ceiling for a huge corpus still making progress


def _ingest_counts(client: FlightQueryClient) -> tuple[int, int]:
    """``(reconciled, ok)`` from the daemon's ``_ingested`` ledger.

    ``reconciled`` = files in a TERMINAL state (``ok`` OR ``quarantined`` — an
    incompatible-schema file that never becomes ``ok``); ``ok`` = successfully
    indexed. Warmth waits on *reconciled* so a quarantined file can't make an
    ``ok >= disk_count`` gate unreachable (the false-120s-spin bug).
    """
    rows = client.query(
        "SELECT count(*) AS reconciled, count(*) FILTER (WHERE status = 'ok') AS ok FROM _ingested"
    )
    if not rows:
        return 0, 0
    return int(rows[0]["reconciled"]), int(rows[0]["ok"])


def _poll_until_warm(
    client: FlightQueryClient,
    disk_count: int,
    *,
    timeout_s: float = _BUILD_WARM_TIMEOUT_S,
    stall_s: float = 15.0,
    poll_interval_s: float = 0.5,
) -> tuple[int, int, bool]:
    """Poll ``_ingested`` until warm, stalled, or timed out. Returns
    ``(reconciled, ingested_ok, timed_out)``.

    Exits when: reconciled >= ``disk_count`` (fully warm); OR no new file
    reconciles for ``stall_s`` (settled — the remaining files aren't ingestable
    by this version, e.g. a parquet from a NEWER testerkit version is *deferred*
    with no ``_ingested`` row, which would otherwise spin to the ceiling); OR
    ``timeout_s`` (still-progressing huge corpus). A false early stall-stop is
    harmless — the daemon keeps ingesting in the background, so the index still
    completes; the caller just reports progress so far.
    """
    now = time.monotonic()
    deadline = now + timeout_s
    last_progress = now
    reconciled, ingested_ok = _ingest_counts(client)
    timed_out = False
    while reconciled < disk_count:
        now = time.monotonic()
        if now >= deadline:
            timed_out = True
            break
        if now - last_progress >= stall_s:
            break  # settled — remaining files aren't ingestable by this version
        time.sleep(poll_interval_s)
        prev = reconciled
        reconciled, ingested_ok = _ingest_counts(client)
        if reconciled > prev:
            last_progress = time.monotonic()
    return reconciled, ingested_ok, timed_out


def _start_events_daemon(events_dir: Path) -> bool:
    """Start the events daemon (its index builds in the background); False when the
    events folder doesn't exist yet (nothing to index)."""
    from testerkit.data import duckdb_manager

    if not events_dir.is_dir():
        return False
    duckdb_manager.acquire(events_dir)
    return True


@data_index.command("build")
@click.option("--data-dir", default=None, help="Results directory")
@click.option(
    "--rebuild",
    is_flag=True,
    help="Discard the current epoch first, so it rebuilds fresh from parquet.",
)
@click.option(
    "--background",
    is_flag=True,
    help="Start the daemon and return immediately; don't block until warm.",
)
def data_index_build(data_dir: str | None, rebuild: bool, background: bool) -> None:
    """Eagerly build/warm the CURRENT runs-index epoch (blocks until warm), then
    start the events daemon so its index builds in the background.

    Idempotent: an already-warm index reports near-instant with 0 new files
    ingested. Copy-seed birth (a cheap rescan-free path) is not built yet
    (#53 P2) — this always warms via a full rescan from parquet.
    """
    from testerkit.data import runs_duckdb_manager
    from testerkit.data._runs_duckdb_daemon import (
        _current_provenance,
        _index_file_name,
        _projection_fingerprint,
    )
    from testerkit.data.runs_duckdb_manager import RunsDuckDBManager

    runs_dir = _resolve_runs_dir(data_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)

    fingerprint = _projection_fingerprint()
    fp12 = fingerprint[:12]
    index_path = runs_dir / _index_file_name(fingerprint)

    if rebuild:
        RunsDuckDBManager(runs_dir).force_restart()
        _unlink_epoch_file(index_path)
        click.echo(f"Discarded current runs epoch {fp12} for a full rebuild (--rebuild).")
    events_dir = _EVENTS_STORE.directory(data_dir)
    if rebuild and events_dir.is_dir():
        _EVENTS_STORE.force_restart(events_dir)
        events_fp12 = _EVENTS_STORE.current_fp12()
        _unlink_epoch_file(events_dir / f"_index.{events_fp12}.duckdb")
        click.echo(f"Discarded current events epoch {events_fp12} for a full rebuild (--rebuild).")

    disk_count = sum(1 for p in runs_dir.rglob("*.parquet") if not p.name.endswith(".tmp.parquet"))

    started = time.monotonic()
    if background:
        runs_duckdb_manager.acquire(runs_dir)  # start the daemon; don't wait for warm
        _start_events_daemon(events_dir)
        click.echo("Index build started in the background (daemon warming).")
        return

    client = _flight_client_for_runs(runs_dir, "testerkit data index build")
    initial_reconciled, initial_ok = _ingest_counts(client)
    already_warm = initial_reconciled >= disk_count
    reconciled, ingested_ok, timed_out = _poll_until_warm(client, disk_count)

    elapsed = time.monotonic() - started
    _testerkit_version, schema_version, _fp = _current_provenance()
    quarantined = max(reconciled - ingested_ok, 0)
    unreconciled = max(disk_count - reconciled, 0)
    verb = "Rebuilt" if rebuild else "Built"
    click.echo(
        f"{verb} runs index from {disk_count} parquet file{'s' if disk_count != 1 else ''} "
        f"in {elapsed:.1f}s (fp {fp12}, schema {schema_version})."
    )
    if already_warm and not rebuild:
        click.echo("Already warm — 0 new files ingested.")
    else:
        new_files = max(ingested_ok - initial_ok, 0)
        click.echo(f"{new_files} new file(s) indexed this run.")
    if quarantined or (unreconciled and not timed_out):
        # The same one-sentence-per-reason notice `testerkit runs` prints.
        fallback = [f"{quarantined or unreconciled} file(s) not indexed."]
        for line in _refusal_notice(runs_dir) or fallback:
            click.echo(line)
    if timed_out:
        click.echo(
            f"Warning: did not finish warming within {_BUILD_WARM_TIMEOUT_S:.0f}s "
            f"({reconciled}/{disk_count} parquet files reconciled so far) — "
            "the daemon continues warming in the background."
        )
    if _start_events_daemon(events_dir):
        click.echo(
            f"Events index: daemon started (fp {_EVENTS_STORE.current_fp12()}); "
            "it ingests event files in the background."
        )


@data_index.command("rm")
@click.argument("fingerprint")
@click.option("--data-dir", default=None, help="Results directory")
@click.option(
    "--force",
    is_flag=True,
    help="Also remove the CURRENT epoch (restarts its daemon first to release the lock).",
)
def data_index_rm(fingerprint: str, data_dir: str | None, force: bool) -> None:
    """Delete one runs- or events-index epoch file by fingerprint prefix."""
    from testerkit.data._index_epoch import remove_epochs_ledger_entries

    matches = [
        (store, p)
        for store in _INDEX_STORES
        for p in _store_epoch_files(store, data_dir)
        if _fp12_from_index_path(p).startswith(fingerprint)
    ]
    if not matches:
        raise click.ClickException(
            f"No index epoch matches fingerprint prefix '{fingerprint}'. "
            "Run `testerkit data index list` to see what's available."
        )
    if len(matches) > 1:
        names = ", ".join(f"{store.name}/{_fp12_from_index_path(p)}" for store, p in matches)
        raise click.ClickException(
            f"Fingerprint prefix '{fingerprint}' is ambiguous — matches "
            f"{len(matches)} epochs: {names}. Use a longer prefix."
        )

    store, path = matches[0]
    store_dir = store.directory(data_dir)
    fp12 = _fp12_from_index_path(path)
    is_current = fp12 == store.current_fp12()

    if is_current and not force:
        raise click.ClickException(
            f"Refusing to remove {store.name}/{fp12} — it's the CURRENT epoch (the active "
            "daemon serves it). Pass --force to remove it anyway (its daemon "
            "is restarted first), or use `testerkit data index build --rebuild` instead."
        )
    if is_current and force:
        store.force_restart(store_dir)

    _unlink_epoch_file(path)
    remove_epochs_ledger_entries(store_dir, {fp12})
    click.echo(f"Removed index epoch {store.name}/{fp12} ({path.name}).")


_DEFAULT_PRUNE_OLDER_THAN = "30d"
_DEFAULT_PRUNE_KEEP_LAST = 3


@data_index.command("prune")
@click.option("--data-dir", default=None, help="Results directory")
@click.option(
    "--keep-last",
    default=_DEFAULT_PRUNE_KEEP_LAST,
    show_default=True,
    help="Always keep at least this many most-recently-seen epochs.",
)
@click.option(
    "--older-than",
    default=_DEFAULT_PRUNE_OLDER_THAN,
    show_default=True,
    help="Never remove an epoch last seen more recently than this (e.g. 30d).",
)
@click.option("--dry-run", is_flag=True, help="Show what would be removed; delete nothing.")
def data_index_prune(data_dir: str | None, keep_last: int, older_than: str, dry_run: bool) -> None:
    """Remove stale runs- and events-index epochs by last-access (never the current epoch).

    Removal is never a data-loss risk: a removed epoch simply rebuilds from
    the durable files if that version runs again (the derived index is a pure
    cache). ``--keep-last`` and the current epoch apply per store. Mirrors
    ``testerkit data prune`` (durable data) — same verb, index layer.
    """
    from testerkit.data._index_epoch import read_epochs_ledger, remove_epochs_ledger_entries
    from testerkit.data.retention import parse_duration

    store_files = [(store, _store_epoch_files(store, data_dir)) for store in _INDEX_STORES]
    if not any(files for _store, files in store_files):
        click.echo("No index epochs to prune.")
        return

    try:
        cutoff_delta = parse_duration(older_than)
    except ValueError as e:
        raise click.BadParameter(str(e), param_hint="'--older-than'") from e

    cutoff_dt = datetime.now(UTC) - cutoff_delta
    keep_lines: list[str] = []
    to_reap: list[tuple[_IndexStore, str, Path]] = []

    for store, epoch_files in store_files:
        if not epoch_files:
            continue
        current_fp12 = store.current_fp12()
        ledger = read_epochs_ledger(store.directory(data_dir))

        entries: list[tuple[str, Path, datetime | None]] = []
        for path in epoch_files:
            fp12 = _fp12_from_index_path(path)
            last_seen_iso = ledger.get(fp12, {}).get("last_seen")
            last_seen_dt = None
            if last_seen_iso:
                try:
                    last_seen_dt = datetime.fromisoformat(last_seen_iso)
                    if last_seen_dt.tzinfo is None:
                        last_seen_dt = last_seen_dt.replace(tzinfo=UTC)
                except ValueError:
                    last_seen_dt = None
            entries.append((fp12, path, last_seen_dt))

        known_sorted = sorted(
            (e for e in entries if e[2] is not None),
            key=lambda e: e[2] or datetime.min.replace(tzinfo=UTC),
            reverse=True,
        )

        keep_reason: dict[str, str] = {current_fp12: "current epoch"}
        for fp12, _path, _ts in known_sorted[:keep_last]:
            keep_reason.setdefault(fp12, f"within --keep-last {keep_last}")
        for fp12, _path, ts in known_sorted:
            if ts is not None and ts >= cutoff_dt:
                keep_reason.setdefault(fp12, f"last seen within --older-than {older_than}")
        for fp12, _path, ts in entries:
            if ts is None:
                keep_reason.setdefault(fp12, "unknown age (no ledger entry) — never remove unknown")

        for fp12, path, _ts in entries:
            if fp12 in keep_reason:
                keep_lines.append(f"  {store.name}/{fp12}  ({keep_reason[fp12]})")
            else:
                to_reap.append((store, fp12, path))

    if keep_lines:
        click.echo("Keeping:")
        for line in keep_lines:
            click.echo(line)
    if not to_reap:
        click.echo("\nNothing to prune.")
        return

    reap_size = sum(_epoch_size_bytes(path) for _store, _fp12, path in to_reap)
    click.echo(
        f"\n{'Would reclaim' if dry_run else 'Reclaiming'} {_format_bytes(reap_size)} "
        f"across {len(to_reap)} epoch(s) — each rebuilds from the durable files if that "
        "version runs again:"
    )
    for store, fp12, path in to_reap:
        click.echo(f"  {store.name}/{fp12}  ({path.name})")

    if dry_run:
        click.echo("\n[dry-run] Nothing deleted.")
        return

    for _store, _fp12, path in to_reap:
        _unlink_epoch_file(path)
    for store in {st.name: st for st, _f, _p in to_reap}.values():
        remove_epochs_ledger_entries(
            store.directory(data_dir), {f for st, f, _p in to_reap if st is store}
        )
    click.echo(f"\nRemoved {len(to_reap)} epoch(s), reclaiming {_format_bytes(reap_size)}.")


def _merge_data_dir(src: Path, dst: Path) -> int:
    """Copy src's store subdirs into dst, skipping collisions. Returns files copied.

    Identities are unique (uuid4 sessions, ts+serial run files) so a plain union is
    safe; an already-present file is skipped, making re-runs idempotent.
    """
    import shutil

    copied = 0
    for sub in ("runs", "events", "channels", "files"):
        s = src / sub
        if not s.is_dir():
            continue
        for item in s.rglob("*"):
            if not item.is_file():
                continue
            d = dst / item.relative_to(src)
            if d.exists():
                continue
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, d)
            copied += 1
    return copied


@data.command("import")
@click.argument("source", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--data-dir", default=None, help="Destination results dir (default: configured).")
def data_import(source: Path, data_dir: str | None) -> None:
    """Merge another ``data_dir`` into this one; the store daemons rebuild from the files.

    Copies SOURCE's runs / events / channels / files into the destination store
    (skipping collisions — identities are unique), then restarts the store daemons
    so they rebuild their warm indexes from the merged files. Use after copying a
    ``data_dir`` from another machine, or merging two stores: the data files are the
    source of truth, so the daemons reconcile by rebuilding — but their state files
    (pids/ports from the other machine) are stale and must be cleared.
    """
    from testerkit.data.channels.flight_manager import FlightDaemonManager
    from testerkit.data.duckdb_manager import DuckDBDaemonManager
    from testerkit.data.files.catalog_manager import FilesCatalogManager
    from testerkit.data.runs_duckdb_manager import RunsDuckDBManager

    src = source.resolve()
    dst = Path(_get_data_dir(data_dir)).resolve()
    if src == dst:
        raise click.ClickException(f"Source and destination are the same: {src}")

    copied = _merge_data_dir(src, dst)
    click.echo(f"Merged {copied} file(s) from {src} into {dst}.")

    # Restart the store daemons: clear their now-stale state files + rebuild from
    # the merged data on next access (events/runs also drop the persisted index).
    for sub, mgr_cls in [
        ("events", DuckDBDaemonManager),
        ("runs", RunsDuckDBManager),
        ("channels", FlightDaemonManager),
        ("files", FilesCatalogManager),
    ]:
        d = dst / sub
        if d.exists():
            mgr_cls(d).force_restart()
            # Glob covers every store's index files — a legacy single-file
            # ``_index.duckdb`` and the content-addressed epoch files
            # ``_index.<fp>.duckdb`` (runs + events, #53/#64) — force-drop every
            # epoch so the daemon rebuilds fresh.
            for idx in d.glob("_index*.duckdb"):
                _unlink_epoch_file(idx)
    click.echo("Store daemons restarted; warm indexes rebuild on next access.")
