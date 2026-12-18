"""Data retention utilities for date-partitioned result directories."""

from __future__ import annotations

import json
import re
import shutil
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from testerkit.data.channels.models import SEGMENT_STEM_RE

_DURATION_RE = re.compile(r"^(\d+)d$")

# The forwarder's durable cursor file (docs/36 P2, testerkit-server docs/06
# F10: "the forwarder must own a 'forwarded' ledger retention consults") —
# same path/shape `testerkit.cli.forward_cmd._load_cursor`/`_save_cursor`
# read/write (``{writer_key: last_forwarded_offset}``). Read directly here
# (not imported from `forward_cmd`, a CLI-layer module) to avoid a
# data-layer → cli-layer dependency; the coupling is the on-disk file
# format/path convention, the same loose coupling `read_segments` already
# has with the WAL files themselves.
_FORWARD_CURSOR_NAME = "_forward_cursor.json"


def parse_duration(s: str) -> timedelta:
    """Parse a duration string like '30d' into a timedelta.

    Only day-based durations are supported.

    Raises:
        ValueError: If the string doesn't match the expected format.
    """
    m = _DURATION_RE.match(s.strip())
    if not m:
        msg = f"Invalid duration '{s}'. Expected format: '<number>d' (e.g. '30d', '90d')"
        raise ValueError(msg)
    return timedelta(days=int(m.group(1)))


def _is_project_owned(path: Path) -> bool:
    """Return True if *path* is owned by the current project.

    A directory is project-owned if:
    1. It was explicitly set via ``data_dir`` in ``testerkit.yaml``, OR
    2. It is located under the project repo folder (CWD ancestors)

    Anything else (global default, arbitrary paths) is not owned.
    """
    resolved = path.resolve()

    from testerkit.connect import _find_project_config

    found = _find_project_config()
    if found:
        root, project = found
        if project.data_dir:
            explicit = (root / project.data_dir).resolve()
            try:
                resolved.relative_to(explicit)
                return True
            except ValueError:
                pass
        # Check if under the project repo folder
        try:
            resolved.relative_to(root.resolve())
            return True
        except ValueError:
            pass

    return False


def _load_forward_cursor(events_dir: Path) -> dict[str, int]:
    """The forwarder's ``{writer_key: last_forwarded_offset}`` cursor for
    ``events_dir``, or ``{}`` when missing/unreadable — which, combined with
    :func:`_date_dir_is_forwarded`'s conservative default, means "nothing
    forwarded yet" (never a false "safe to prune"). Mirrors
    ``forward_cmd._load_cursor``'s tolerant parsing (a malformed file is
    treated as empty, not raised) without importing that CLI-layer module."""
    path = events_dir / _FORWARD_CURSOR_NAME
    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    try:
        return {str(k): int(v) for k, v in raw.items()}
    except (TypeError, ValueError, AttributeError):
        return {}


def _date_dir_is_forwarded(date_dir: Path, cursor: dict[str, int]) -> bool:
    """True if every WAL segment under ``date_dir`` (an events date dir, one
    level under ``events_dir`` — the same ``events_dir/<date>/*.arrow``
    layout :func:`testerkit.replication.read_segments` reads) has been fully
    forwarded per ``cursor``.

    A segment that fails to parse (still being written — the same brief,
    tolerated race every WAL reader here accepts) is conservatively treated
    as NOT forwarded, never green-lighting a prune of data that might still
    be in flight. A date dir with no readable/complete/non-empty segments at
    all returns True (nothing there to lose).
    """
    from testerkit.data._ipc_writer import read_ipc_batches

    for seg in sorted(date_dir.glob("*.arrow")):
        table = read_ipc_batches(seg)
        if table is None or table.num_rows == 0:
            continue
        writer_keys = table.column("writer_key").to_pylist()
        offsets = table.column("event_offset").to_pylist()
        for wk, off in zip(writer_keys, offsets, strict=True):
            if off is None:
                continue
            if off > cursor.get(str(wk), -1):
                return False
    return True


def prune_date_dirs(
    base_dir: Path, cutoff: date, *, dry_run: bool = False, skip_unforwarded: bool = False
) -> list[Path]:
    """Delete date-named subdirectories older than *cutoff*.

    Only directories whose name is a valid ISO date (YYYY-MM-DD) and
    predates *cutoff* are removed. Non-date directories are left untouched.

    ``skip_unforwarded`` (docs/36 P2; testerkit-server docs/06 F10 —
    "retention prunes whole date dirs; a pruned, not-yet-forwarded segment is
    silent loss"): when True, *base_dir* is treated as an events dir and a
    date dir containing any WAL segment not yet past the forwarder's durable
    cursor (:func:`_load_forward_cursor`) is PINNED — left in place — even
    though it predates *cutoff*. A bench that has never run ``testerkit
    forward`` (no cursor file at all) pins every date dir, the safe default
    (nothing is ever known-forwarded, so nothing is ever silently lost) —
    retention then does nothing until forwarding starts, exactly like the
    channels/files reference-aware pruning already pins unreferenced-but-
    unproven data rather than guessing.

    Raises:
        PermissionError: If *base_dir* is not owned by the current project.

    Returns:
        List of directories that were (or would be) deleted.
    """
    if not _is_project_owned(base_dir):
        raise PermissionError(
            f"Refusing to prune: {base_dir}\n"
            "Only project-owned directories can be pruned (data_dir in testerkit.yaml "
            "or under the project repo folder)."
        )
    removed: list[Path] = []
    if not base_dir.is_dir():
        return removed
    cursor = _load_forward_cursor(base_dir) if skip_unforwarded else {}
    for child in sorted(base_dir.iterdir()):
        if not child.is_dir():
            continue
        try:
            dir_date = date.fromisoformat(child.name)
        except ValueError:
            continue
        if dir_date >= cutoff:
            continue
        if skip_unforwarded and not _date_dir_is_forwarded(child, cursor):
            continue  # pinned — not yet forwarded, F10's guard
        removed.append(child)
        if not dry_run:
            shutil.rmtree(child)
    return removed


def _referenced_pairs(data_dir: Path, session_shorts: set[str]) -> set[tuple[str, str]]:
    """``(channel_id, session_short)`` pairs any run references, via the runs index.

    Reference-aware retention asks the runs store *which channel slices are
    evidence* (the lakehouse VACUUM reachability query) rather than copying them
    out. No cross-store file read — the runs daemon answers from its index.
    """
    if not session_shorts or not (data_dir / "runs").is_dir():
        return set()
    from testerkit.data.run_store import RunStore

    store = RunStore(_data_dir=data_dir)
    try:
        refs = store.find_channel_refs(session_shorts)
    finally:
        store.close()
    return {(r["channel_id"], r["session_short"]) for r in refs}


def _prune_channels_ref_aware(data_dir: Path, cutoff: date, *, dry_run: bool) -> list[Path]:
    """Prune *unreferenced* channel segments older than *cutoff*; pin referenced ones.

    Reference-aware retention (the lakehouse VACUUM model): a channel slice a run
    references is evidence and is kept — its ``channel://`` ref stays valid, no
    copy. Unreferenced slices age out. Replaces the old copy-on-prune
    (``materialize_channel_refs``), which duplicated referenced data into FileStore.
    Returns the segment files removed (a now-empty date dir is removed too).
    """
    channels_dir = data_dir / "channels"
    if not _is_project_owned(channels_dir):
        raise PermissionError(
            f"Refusing to prune: {channels_dir}\n"
            "Only project-owned directories can be pruned (data_dir in testerkit.yaml "
            "or under the project repo folder)."
        )
    removed: list[Path] = []
    if not channels_dir.is_dir():
        return removed

    # Candidate segments in old date dirs, parsed to (channel_id, session_short).
    old: dict[Path, list[tuple[Path, str, str]]] = {}
    for child in sorted(channels_dir.iterdir()):
        if not child.is_dir():
            continue
        try:
            if date.fromisoformat(child.name) >= cutoff:
                continue
        except ValueError:
            continue
        segs: list[tuple[Path, str, str]] = []
        for seg in sorted(child.glob("*.arrow")):
            m = SEGMENT_STEM_RE.match(seg.stem)
            if m:
                segs.append((seg, m["name"], m["session"]))
        old[child] = segs

    if not old:
        return removed

    session_shorts = {sess for segs in old.values() for (_, _, sess) in segs}
    referenced = _referenced_pairs(data_dir, session_shorts)

    for date_dir, segs in old.items():
        for seg, cid, sess in segs:
            if (cid, sess) in referenced:
                continue  # pinned — a run references this slice (evidence)
            removed.append(seg)
            if not dry_run:
                seg.unlink(missing_ok=True)
        # Drop the date dir only if every segment was unreferenced + pruned.
        if not dry_run and date_dir.is_dir() and not any(date_dir.iterdir()):
            date_dir.rmdir()
    return removed


_SIDECAR_SUFFIX = ".meta.json"  # matches FileStore's per-blob sidecar


def _referenced_file_keys(data_dir: Path) -> set[str]:
    """``file://`` keys any run references — scanned from the run parquets.

    Files have no daemon ref index (``measurement_refs`` is channel-only), so
    retention reads the runs directly. It's a periodic maintenance op, off the
    hot path, so the O(runs) parquet scan is fine.
    """
    runs_root = data_dir / "runs" / "runs"
    if not runs_root.is_dir():
        return set()
    from testerkit.data.backends.parquet import extract_refs

    keys: set[str] = set()
    for pq_file in runs_root.glob("*/*.parquet"):
        _, files = extract_refs(pq_file)
        keys |= files
    return keys


def _prune_inline_leftovers(files_dir: Path, cutoff: date, *, dry_run: bool) -> list[Path]:
    """Prune launch-carried sequence/profile files older than *cutoff*.

    The launcher deletes them when the run ends; one that stopped mid-run left them behind.
    """
    removed: list[Path] = []
    for folder in sorted((files_dir / "_inline").glob("*")):
        if datetime.fromtimestamp(folder.stat().st_mtime, UTC).date() >= cutoff:
            continue
        removed += sorted(p for p in folder.rglob("*") if p.is_file())
        if not dry_run:
            shutil.rmtree(folder, ignore_errors=True)
    return removed


def _prune_files_ref_aware(
    data_dir: Path, cutoff: date, *, dry_run: bool, exts: frozenset[str] | None = None
) -> list[Path]:
    """Prune *unreferenced* files older than *cutoff*; pin referenced ones.

    Reference-aware retention for the files store (mirrors channels): a file a run
    references is evidence and is kept (its ``file://`` ref stays valid — no copy);
    unreferenced files (orphan streams, runless sessions) age out. The ``.meta.json``
    sidecar is removed with its blob. ``exts`` (lowercase, no dot) restricts pruning to
    those file types — tiered retention (e.g. age out ``tdms`` raw, keep ``png`` evidence).
    Returns the files removed.
    """
    files_dir = data_dir / "files"
    if not _is_project_owned(files_dir):
        raise PermissionError(
            f"Refusing to prune: {files_dir}\n"
            "Only project-owned directories can be pruned (data_dir in testerkit.yaml "
            "or under the project repo folder)."
        )
    removed: list[Path] = []
    if not files_dir.is_dir():
        return removed
    referenced = _referenced_file_keys(data_dir)
    if exts is None:
        removed += _prune_inline_leftovers(files_dir, cutoff, dry_run=dry_run)

    for date_dir in sorted(files_dir.iterdir()):
        if not date_dir.is_dir():
            continue
        try:
            if date.fromisoformat(date_dir.name) >= cutoff:
                continue
        except ValueError:
            continue
        for blob in sorted(date_dir.rglob("*")):
            if not blob.is_file() or blob.name.endswith(_SIDECAR_SUFFIX):
                continue
            if exts is not None and blob.suffix.lstrip(".").lower() not in exts:
                continue  # type filter — keep other file types (tiered retention)
            key = blob.relative_to(files_dir).as_posix()
            if key in referenced:
                continue  # pinned — a run references this file (evidence)
            removed.append(blob)
            if not dry_run:
                blob.unlink(missing_ok=True)
                blob.with_name(blob.name + _SIDECAR_SUFFIX).unlink(missing_ok=True)
        if not dry_run:  # clean up now-empty session + date dirs
            for sub in sorted(date_dir.glob("*"), reverse=True):
                if sub.is_dir() and not any(sub.iterdir()):
                    sub.rmdir()
            if date_dir.is_dir() and not any(date_dir.iterdir()):
                date_dir.rmdir()
    return removed


def prune_all(
    data_dir: Path,
    older_than: str,
    *,
    data_types: tuple[str, ...] = ("channels", "files", "events"),
    dry_run: bool = False,
    exts: frozenset[str] | None = None,
) -> dict[str, list[Path]]:
    """Prune date-partitioned data under *data_dir*, reference-aware for channels + files.

    Channels and files use reference-aware retention: a slice/file a run references
    is pinned (kept; its ``channel://``/``file://`` ref stays valid — no copy),
    unreferenced data ages out. Events prune whole date dirs older than the cutoff,
    EXCEPT a date dir holding any WAL segment the forwarder hasn't sent yet
    (``skip_unforwarded`` — docs/36 P2, testerkit-server docs/06 F10) — pinned
    until forwarded, never silently lost. Runs are never pruned here — they
    are the durable record.

    Args:
        data_dir: Root results directory.
        older_than: Duration string (e.g. '30d').
        data_types: Which subdirectories to prune.
        dry_run: If True, report but don't delete.

    Raises:
        PermissionError: If *data_dir* is not project-owned.

    Returns:
        Dict mapping subdirectory name to the list of pruned paths (segment files
        for channels; date dirs for others).
    """
    if not _is_project_owned(data_dir):
        raise PermissionError(
            f"Refusing to prune: {data_dir}\n"
            "Only project-owned directories can be pruned (data_dir in testerkit.yaml "
            "or under the project repo folder)."
        )
    # Cutoff in UTC to match the UTC-partitioned date dirs the stores write.
    cutoff = datetime.now(UTC).date() - parse_duration(older_than)
    result: dict[str, list[Path]] = {}
    for subdir in data_types:
        if subdir == "channels":
            result["channels"] = _prune_channels_ref_aware(data_dir, cutoff, dry_run=dry_run)
        elif subdir == "files":
            result["files"] = _prune_files_ref_aware(data_dir, cutoff, dry_run=dry_run, exts=exts)
        elif subdir == "events":
            result["events"] = prune_date_dirs(
                data_dir / subdir, cutoff, dry_run=dry_run, skip_unforwarded=True
            )
        else:
            result[subdir] = prune_date_dirs(data_dir / subdir, cutoff, dry_run=dry_run)
    return result
