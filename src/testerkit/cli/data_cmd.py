"""Data retention and management commands."""

from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import click

from testerkit.cli._common import _get_data_dir, argument
from testerkit.cli.root import main
from testerkit.data._catalog_keys import CONTENT_FOLDER
from testerkit.data._index_epoch import all_run_files
from testerkit.data.data_dir import (
    channels_folder,
    events_folder,
    files_folder,
    global_data_dir,
    runs_folder,
)
from testerkit.data.retention import (
    KEPT_EVENTS_BEING_WRITTEN,
    KEPT_HALF_WRITTEN,
    is_forward_record,
    request_full_forward_check,
)

if TYPE_CHECKING:
    from testerkit.data._flight_query import FlightQueryClient


@main.group()
def data():
    """Data retention and management."""
    pass


_FOLDERS = {
    "runs": runs_folder,
    "events": events_folder,
    "channels": channels_folder,
    "files": files_folder,
}


@dataclass(frozen=True)
class _IndexStore:
    """One derived-index store whose epochs ``testerkit data index`` manages."""

    name: str  # folder under the data dir, and the label in output
    count_table: str  # table counted for the ROWS column
    ingests: str  # what its daemon reads in the background, for the build message
    sql_prefix: str = ""  # verb prefix that store's daemon wants in front of a SQL statement

    def directory(self, data_dir: str | None) -> Path:
        return _FOLDERS[self.name](Path(_get_data_dir(data_dir)))

    def current_fp12(self, data_dir: str | None) -> str:
        """12-char prefix of the fingerprint that store's daemon currently serves."""
        if self.name == "runs":
            from testerkit.data._runs_duckdb_daemon import _projection_fingerprint
        elif self.name == "events":
            from testerkit.data._duckdb_daemon import _projection_fingerprint
        elif self.name == "channels":
            from testerkit.data.channels.index import _projection_fingerprint
        else:
            from testerkit.data.files.catalog import index_fingerprint

            return index_fingerprint(self.directory(data_dir))[:12]
        return _projection_fingerprint()[:12]

    def force_restart(self, store_dir: Path) -> None:
        """Stop that store's daemon (releases the lock on its current epoch file)."""
        from testerkit.data._services import service_managers

        service_managers()[self.name](store_dir).force_restart()

    def _acquire(self) -> Callable[[Path], str]:
        """That store's ``acquire``: spawn its daemon if idle and return its location."""
        from testerkit.data import duckdb_manager, runs_duckdb_manager
        from testerkit.data.channels import flight_manager
        from testerkit.data.files import catalog_manager

        return {
            "runs": runs_duckdb_manager.acquire,
            "events": duckdb_manager.acquire,
            "channels": flight_manager.acquire,
            "files": catalog_manager.acquire,
        }[self.name]

    def start_daemon(self, store_dir: Path) -> bool:
        """Start that store's daemon (its index builds in the background); ``False`` when the
        store's folder doesn't exist yet (nothing to index)."""
        # Stored files can be kept outside the data folder, so their folder says nothing.
        if self.name != "files" and not store_dir.is_dir():
            return False
        self._acquire()(store_dir)
        return True

    def flight_client(self, store_dir: Path, label: str) -> FlightQueryClient:
        """Acquire that store's daemon (spawning it if idle) and return a Flight SQL client."""
        from testerkit.data._flight_query import FlightQueryClient

        acquire = self._acquire()
        return FlightQueryClient(
            acquire(store_dir),
            self.name,
            reacquire=lambda: acquire(store_dir),
            label=label,
        )


_RUNS_STORE = _IndexStore("runs", "runs_materialized", "run files")
_EVENTS_STORE = _IndexStore("events", "events", "event files")
_CHANNELS_STORE = _IndexStore(
    "channels", "channel_index", "channel segments", sql_prefix="__sql__:"
)
_FILES_STORE = _IndexStore("files", "file_catalog", "stored files")
_INDEX_STORES = (_RUNS_STORE, _EVENTS_STORE, _CHANNELS_STORE, _FILES_STORE)
_ALL = "all"
_STORE_CHOICES = [*(store.name for store in _INDEX_STORES), _ALL]


def _selected_stores(choices: tuple[str, ...]) -> tuple[_IndexStore, ...]:
    """The stores the ``--store`` choices name (``all`` = the four). No choice means all four,
    for the commands where ``--store`` is optional."""
    if not choices or _ALL in choices:
        return _INDEX_STORES
    return tuple(s for s in _INDEX_STORES if s.name in choices)


def _store_option(
    *, required: bool, what: str
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """The ``--store`` option every ``testerkit data`` command that acts on stores shares."""
    return click.option(
        "--store",
        "stores",
        type=click.Choice(_STORE_CHOICES),
        multiple=True,
        required=required,
        help=f"{what}: runs, events, channels, files or all (repeatable)."
        + ("" if required else " Default: all four."),
    )


@data.command("prune")
@click.option("--older-than", required=True, help="Retention period (e.g. 30d, 90d)")
@_store_option(required=True, what="Data to prune")
@click.option("--data-dir", default=None, help="Results directory")
@click.option("--dry-run", is_flag=True, help="Show what would be deleted")
@click.option(
    "--ext",
    "exts",
    multiple=True,
    help="Only prune files with these extensions (tiered retention, e.g. --ext tdms). Files only.",
)
@click.option(
    "--refused",
    is_flag=True,
    help="Delete the runs this version can't show (the ones `testerkit runs --refused` lists) "
    "that are older than the period, and no other run. With `--store runs` only.",
)
def data_prune(
    older_than: str,
    stores: tuple[str, ...],
    data_dir: str | None,
    dry_run: bool,
    exts: tuple[str, ...],
    refused: bool,
) -> None:
    """Delete date-partitioned data older than the specified period. Deleting can't be undone.

    ``--store`` is required and names what to prune; ``all`` covers every store.

    Channels and files prune reference-aware (data a run references is kept);
    ``--ext`` further limits file pruning to specific types. Pruning events also
    drops those sessions from the event index and rebuilds the index file. An event date folder
    is kept, on any bench, unless every event in it is known to have reached the server: one
    holding events that ``testerkit forward`` has not sent, events the server rejected, or a
    file that cannot be read to its end. The count and the reason are printed.

    Runs are pruned from both run folders and leave the runs index. A bench that never
    uploads prunes runs by age. A bench that uploads keeps every run older than the cutoff
    unless it is known to have reached the server, and prints what it kept and why. That rule
    holds for every run, also one saved with TesterKitClient: once uploaded, it is deleted. A
    run that this version can't show (older or newer format, damaged, not listed) is kept and
    counted;
    ``--refused`` deletes those runs instead, and no other. If any
    run file cannot be read, files and channels pruning delete nothing and name that run,
    because the data it uses is unknown.

    A bench that uploads also keeps files and channels that ``testerkit forward`` has not sent,
    and a channel file that cannot be read to its end, and prints how many and why.
    """
    from testerkit.data._flight_errors import FlightPermanentError
    from testerkit.data._run_refusals import (
        LIST_REFUSED_COMMAND,
        REASON_WORDS,
        TRY_AGAIN_COMMAND,
    )
    from testerkit.data.retention import KEPT_RUN_NOT_SAVED, PruneNotes, prune_all

    named = data_dir
    data_dir_path = Path(_get_data_dir(data_dir))

    types = tuple(dict.fromkeys(s.name for t in stores for s in _selected_stores((t,))))
    if refused and set(stores) != {"runs"}:
        raise click.UsageError("--refused applies to runs only: use --store runs.")
    ext_filter = frozenset(e.lower().lstrip(".") for e in exts) or None
    notes = PruneNotes()
    try:
        result = prune_all(
            data_dir_path,
            older_than,
            data_types=types,
            dry_run=dry_run,
            exts=ext_filter,
            notes=notes,
            refused=refused,
        )
    except FlightPermanentError as e:
        raise click.ClickException(str(e)) from None
    except ValueError as e:
        raise click.BadParameter(str(e), param_hint="'--older-than'") from e
    except PermissionError as e:
        raise click.ClickException(str(e).replace("\n", ". ")) from None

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
    for reason, kept in notes.kept_runs.items():
        click.echo(f"Kept {len(kept)} run(s) older than {older_than}: {reason}.")
    for refusal, kept in notes.refused_runs.items():
        click.echo(
            f"Kept {len(kept)} {'run' if len(kept) == 1 else 'runs'} older than {older_than} "
            f"that this version can't show ({REASON_WORDS[refusal]})."
        )
    if notes.refused_runs:
        folder = f" --data-dir {_quote_path(Path(named))}" if named else ""
        click.echo(f"To see them: {LIST_REFUSED_COMMAND}{folder}")
        click.echo(
            "To delete them: testerkit data prune --store runs "
            f"--older-than {older_than} --refused{folder}"
        )
    for reason, folders in notes.kept_event_folders.items():
        click.echo(f"Kept {len(folders)} event folder(s) older than {older_than}: {reason}.")
        for path in folders:
            name = f"{path.parent.name}/{path.name}" if path.suffix else f"{path.name}/"
            click.echo(f"  {name}")
    for what, by_reason in (("file", notes.kept_files), ("channel file", notes.kept_channels)):
        for reason, paths in by_reason.items():
            click.echo(f"Kept {len(paths)} {what}(s) older than {older_than}: {reason}.")
    kept_for = {*notes.kept_event_folders, *notes.kept_files, *notes.kept_channels}
    if KEPT_RUN_NOT_SAVED in kept_for:
        folder = f" --data-dir {_quote_path(Path(named))}" if named else ""
        click.echo(f"To see the runs that could not be saved: {LIST_REFUSED_COMMAND}{folder}")
        click.echo(f"To try to save them: {TRY_AGAIN_COMMAND}{folder}")
    if notes.unreadable_runs:
        click.echo(
            f"Files and channels were not pruned: {len(notes.unreadable_runs)} run file(s) "
            "cannot be read, so the data they use is unknown:"
        )
        for run_file in notes.unreadable_runs:
            click.echo(f"  {run_file}")


# Starter sentinels (what ``testerkit init`` writes: bench station ``starter``, part
# ``example_part``, fixture ``example_fixture``; SMOKE001 is the release smoke
# serial) — runs whose part / station / serial / fixture
# matches any of these are scaffold/example runs, skipped by default.
# The user can opt them in with --include-starter.
_STARTER_PART_IDS = {"example_part"}
_STARTER_STATION_IDS = {"starter"}
_STARTER_FIXTURE_IDS = {"example_fixture"}
_STARTER_UUT_SERIALS = {"SMOKE001"}


def _is_starter_parquet(parquet_path: Path) -> bool:
    """Return True if the parquet's first row matches any starter sentinel.

    Reads only the columns needed; one parquet = one run = small file.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    cols = ["part_definition", "station_definition", "uut_serial_number", "fixture_definition"]
    try:
        t = pq.read_table(parquet_path, columns=cols)
    except (FileNotFoundError, OSError, KeyError, pa.ArrowException):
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


@dataclass
class _RunRefs:
    """What one run pins in the other stores: channel ``(channel_id, session8)`` pairs,
    ``file://`` keys, and the sessions (8-char prefix) whose events belong to it."""

    channels: set[tuple[str, str]]
    files: set[str]
    sessions: set[str]


def _run_refs(parquet_path: Path) -> _RunRefs:
    """Everything a run parquet references: its channel slices, files, and event sessions
    (its own session plus the session of each file / channel it points at)."""
    import pyarrow.parquet as pq

    from testerkit.data.backends.parquet import extract_refs

    channel_refs, files = extract_refs(parquet_path)
    channels = {(cid, sid[:8]) for cid, sid in channel_refs}
    sessions = {sid for _cid, sid in channels}
    for key in files:
        parts = key.split("/")  # file://{date}/{session}/{filename}
        if len(parts) >= 3:  # a file kept once is _content/{filename}
            sessions.add(parts[1][:8])
    try:
        own = pq.read_table(parquet_path, columns=["session_id"])
        if own.num_rows:
            sessions.add(str(own["session_id"][0].as_py())[:8])
    except (OSError, KeyError, ValueError):
        pass
    return _RunRefs(channels, files, sessions)


def _same_file(a: Path, b: Path) -> bool:
    """Whether two files hold the same bytes (the sizes first, then the hashes)."""
    if a.stat().st_size != b.stat().st_size:
        return False

    def digest(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                h.update(block)
        return h.hexdigest()

    return digest(a) == digest(b)


def _copy_into(src: Path, dst: Path) -> str:
    """Copy *src* to *dst* without ever leaving a half-written *dst*.

    Returns ``copied``; ``present`` when *dst* already holds the same bytes; ``differs`` when
    *dst* exists with other bytes (left alone: it may be a copy an earlier run did not finish
    under its own name, or a different file). The copy goes to a temporary name beside *dst* and
    is renamed into place, so an interrupted copy leaves only the temporary file.
    """
    if dst.exists():
        return "present" if _same_file(src, dst) else "differs"
    dst.parent.mkdir(parents=True, exist_ok=True)
    # A name near the longest a file system takes is shortened for the temporary one.
    stem = f".{dst.name}".encode()[: 255 - len(".partial")].decode(errors="ignore")
    partial = dst.with_name(f"{stem}.partial")
    shutil.copy2(src, partial)
    os.replace(partial, dst)
    return "copied"


def _quote_path(path: Path, *, windows: bool | None = None) -> str:
    """*path* quoted for the user's shell, for a hint they may paste."""
    text = str(path)
    if windows if windows is not None else os.name == "nt":
        return f'"{text}"'
    return shlex.quote(text)


@dataclass
class _DataCopy:
    """One non-run file promote carries: its store, source and destination."""

    store: str
    src: Path
    dst: Path


def _plan_data_copy(
    src_data: Path,
    dst_data: Path,
    skipped: list[_RunRefs],
    kept: list[_RunRefs],
    *,
    already: list[Path] | None = None,
    differing: list[Path] | None = None,
    writing: list[str] | None = None,
) -> list[_DataCopy]:
    """The channel segments, files (with their ``.meta.json`` sidecars) and event files
    promote carries: everything except data referenced ONLY by *skipped* runs.

    Data no run references is carried. Data referenced by a skipped run AND by a kept run
    is carried. A destination that already holds the same bytes is left out (re-running is
    idempotent) and added to *already*; one that holds other bytes is left out and added to
    *differing*. A channel or event file that may still be written is left out, its reason
    added to *writing*.
    """
    from testerkit.data._append_file import append_file_may_be_written
    from testerkit.data._events_prune import session_id_of
    from testerkit.data.channels.models import SEGMENT_STEM_RE
    from testerkit.data.event_log import event_file_may_be_written

    skip_channels = {c for r in skipped for c in r.channels} - {c for r in kept for c in r.channels}
    skip_files = {f for r in skipped for f in r.files} - {f for r in kept for f in r.files}
    # A file kept once per project may be used by any run, also by a prompt no run file names.
    skip_files = {f for f in skip_files if not f.startswith(f"{CONTENT_FOLDER}/")}
    skip_sessions = {x for r in skipped for x in r.sessions} - {x for r in kept for x in r.sessions}

    def _dated(store: str, pattern: str) -> list[Path]:
        return sorted(p for p in (src_data / store).glob(pattern) if p.is_file())

    plan: list[_DataCopy] = []

    def _add(store: str, src: Path) -> None:
        dst = dst_data / src.relative_to(src_data)
        if not dst.exists():
            plan.append(_DataCopy(store, src, dst))
        elif _same_file(src, dst):
            if already is not None:
                already.append(dst)
        elif differing is not None:
            differing.append(dst)

    for seg in _dated("channels", "*/*.arrow"):
        m = SEGMENT_STEM_RE.match(seg.stem)
        if m and (m["name"], m["session"]) in skip_channels:
            continue
        if append_file_may_be_written(seg):
            if writing is not None:
                writing.append(KEPT_HALF_WRITTEN)
            continue
        _add("channels", seg)
    for ev in _dated("events", "*/*.arrow"):
        sid = session_id_of(ev)
        if sid is not None and sid[:8] in skip_sessions:
            continue
        if event_file_may_be_written(ev):
            if writing is not None:
                writing.append(KEPT_EVENTS_BEING_WRITTEN)
            continue
        _add("events", ev)
    files_root = files_folder(src_data)
    for f in _dated("files", "*/**/*"):
        key = f.relative_to(files_root).as_posix().removesuffix(".meta.json")
        if key in skip_files:
            continue
        _add("files", f)
    return plan


def _echo_left_behind(count: int, folder: Path) -> None:
    """Say which runs promote left in *folder* and how to bring them in later."""
    click.echo(
        f"{count} run(s) this version cannot read stay in {folder}, with the data only they use."
    )
    click.echo(
        "Once a TesterKit version can read them, "
        f"`testerkit data import {_quote_path(folder)}` brings them in, "
        "along with the starter runs, because it copies the whole folder."
    )


@data.command("promote")
@click.option(
    "--include-starter",
    is_flag=True,
    help="Also promote runs that match starter sentinels "
    "(example_part / starter / SMOKE001 / etc.). "
    "Default skips these as throwaway learning runs.",
)
@click.option("--dry-run", is_flag=True, help="Show what would be promoted; write nothing.")
def data_promote(include_starter: bool, dry_run: bool) -> None:
    """Copy a starter project's local data (runs, events, channels, files) to the global store.

    Starter projects ship with ``data_dir: data`` in testerkit.yaml so
    learning runs (mock instruments, example_part, starter, etc.)
    don't pollute the platformdirs global store shared across projects
    on this machine. When you're ready to share data across projects,
    `testerkit data promote` copies the project's data in all four stores
    (runs, events, channels, files) into the global store, then removes the
    ``data_dir`` override from your testerkit.yaml. Runs saved by pytest and by
    the Python client are both carried. Starter runs are skipped, and so is any
    channel, file or event data referenced only by them; data no run references
    is carried.

    A run this version cannot read (an older or newer format, or a damaged
    file) stays in the project folder with the data only it uses; promote
    prints how many and why. The global store's next ``testerkit forward`` pass
    checks every date folder and sends what its upload lists do not hold.
    Promote copies and never deletes. It runs once:
    afterwards ``data_dir`` is gone from testerkit.yaml and the project already
    uses the global store. To bring the starter runs or the unreadable runs in
    later, run ``testerkit data import <folder>``, which copies the whole
    folder.
    """
    from testerkit.connect import _find_project_config
    from testerkit.data._run_refusals import REASON_WORDS, RefusalReason, unreadable_run
    from testerkit.data.backends.parquet import RunFileUnreadable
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

    src_runs = runs_folder(src_data)
    parquets = sorted(all_run_files(src_runs))

    to_copy: list[tuple[Path, Path]] = []
    skipped_starter = 0
    skipped_collision = 0
    differing: list[Path] = []  # destinations that exist with other bytes: never overwritten
    left_behind: list[tuple[Path, str, str]] = []  # (run file, reason, detail)
    skipped_refs: list[_RunRefs] = []  # runs left behind: the data only they use stays
    kept_refs: list[_RunRefs] = []  # every other run: its data is not skipped

    for src in parquets:
        unreadable = unreadable_run(src)
        try:
            refs = _run_refs(src)
        except RunFileUnreadable as exc:
            # Nothing can be said about what a damaged run uses, so nothing is held back for it.
            refs = _RunRefs(set(), set(), set())
            unreadable = unreadable or (RefusalReason.DAMAGED_FILE, exc.reason)
        if unreadable is not None:
            left_behind.append((src, REASON_WORDS[unreadable[0]], unreadable[1]))
            skipped_refs.append(refs)
            continue
        is_starter = _is_starter_parquet(src)
        if is_starter and not include_starter:
            skipped_starter += 1
            skipped_refs.append(refs)
            continue
        kept_refs.append(refs)
        # The same place under the destination's runs folder.
        dst = runs_folder(dst_data) / src.relative_to(src_runs)
        if dst.exists():
            if _same_file(src, dst):
                skipped_collision += 1
            else:
                differing.append(dst)
            continue
        to_copy.append((src, dst))

    data_already: list[Path] = []
    writing: list[str] = []
    data_copies = _plan_data_copy(
        src_data,
        dst_data,
        skipped_refs,
        kept_refs,
        already=data_already,
        differing=differing,
        writing=writing,
    )
    data_counts = {
        store: sum(
            1 for c in data_copies if c.store == store and not c.src.name.endswith(".meta.json")
        )
        for store in ("events", "channels", "files")
    }

    click.echo(f"Source:      {src_data}")
    click.echo(f"Destination: {dst_data}")
    click.echo("")
    click.echo(f"Found {len(parquets)} run parquets total.")
    if skipped_starter:
        flag_hint = "" if include_starter else " (use --include-starter to include)"
        click.echo(f"  {skipped_starter} starter / example run(s) — skipped{flag_hint}")
    if skipped_collision:
        click.echo(f"  {skipped_collision} already in global store — skipped (idempotent)")
    if differing:
        click.echo(
            f"  {len(differing)} file(s) already in the global store differ from the project's "
            "copy; they are not overwritten:"
        )
        for dst in differing[:10]:
            click.echo(f"    {dst}")
    for src, reason, detail in left_behind:
        click.echo(f"  {src.name}: left behind — {reason}: {detail}")
    if left_behind:
        by_reason = Counter(reason for _src, reason, _detail in left_behind)
        reasons = ", ".join(f"{n} {reason}" for reason, n in by_reason.items())
        click.echo(
            f"  {len(left_behind)} run(s) left behind, this version cannot read them: {reasons}"
        )
    click.echo(f"  {len(to_copy)} to promote")
    click.echo(
        f"  {data_counts['events']} event file(s), {data_counts['channels']} channel "
        f"segment(s), {data_counts['files']} stored file(s) to carry"
    )
    for why, count in Counter(writing).items():
        click.echo(f"  {count} file(s) stay in {src_data}: {why}")

    if dry_run:
        click.echo("\n[dry-run] No files copied. testerkit.yaml unchanged.")
        return

    already_copied = bool(skipped_collision or data_already)
    if not to_copy and not data_copies and not already_copied:
        click.echo("\nNothing to promote. testerkit.yaml unchanged.")
        if left_behind:
            _echo_left_behind(len(left_behind), src_data)
        return

    # Copy the run parquets, then every other store's data. Each is independent —
    # failures don't roll back, but a file already there is skipped, so re-running is safe.
    try:
        for src, dst in to_copy:
            _copy_into(src, dst)
        for item in data_copies:
            _copy_into(item.src, item.dst)
    finally:
        # The global store gained files in folders its forwarder may have passed, also when the
        # copy stopped part-way: its next pass checks every date folder.
        request_full_forward_check(dst_data)
    if to_copy or data_copies:
        click.echo(
            f"\nCopied {len(to_copy)} run parquet(s) + {data_counts['events']} event file(s) "
            f"+ {data_counts['channels']} channel segment(s) + {data_counts['files']} "
            f"stored file(s) to {dst_data}/"
        )
    else:
        click.echo(
            "\nEverything is already in the global store (an earlier promote copied it); "
            "finishing the switch."
        )

    # The global store gained files in folders its indexes have already passed, so each index
    # is dropped and rebuilds from the files on next access, as `data import` does.
    _drop_indexes(dst_data, _INDEX_STORES)

    # Update testerkit.yaml — drop the data_dir override so future runs
    # and queries from this project use the global store. The store
    # preserves formatting + comments.
    testerkit_yaml = project_root / "testerkit.yaml"
    removed_override = remove_project_key(testerkit_yaml, "data_dir")
    if removed_override:
        try:
            display_path = testerkit_yaml.relative_to(Path.cwd())
        except ValueError:
            display_path = testerkit_yaml
        click.echo(f"Updated {display_path}: removed `data_dir` override.")

    click.echo("")
    if removed_override:
        click.echo(
            "Future runs and `testerkit runs` queries from this project now use the global store."
        )
    else:
        click.echo(
            f"{testerkit_yaml} still sets `data_dir`; remove that line to use the global store."
        )
    click.echo(
        "The global store now holds the promoted runs and the events, channels and "
        "files carried with them, so they resolve there."
    )
    click.echo("The global store's indexes rebuild from these files on next access.")
    if left_behind:
        _echo_left_behind(len(left_behind), src_data)
    elif differing:
        click.echo(
            f"Keep {src_data}: {len(differing)} file(s) in the global store differ from its copy."
        )
    else:
        has_starter = skipped_starter and not include_starter
        what = "the starter runs (and data only they reference)" if has_starter else "its copy"
        click.echo(
            f"The project's local folder {src_data} still holds {what}; "
            "delete it yourself once you've verified the global store."
        )


def _drop_indexes(root: Path, stores: tuple[_IndexStore, ...]) -> None:
    """Stop each store's daemon under *root* and delete its index files, so the daemon
    rebuilds from the files on next access."""
    for store in stores:
        store_dir = root / store.name
        if not store_dir.exists():
            continue
        store.force_restart(store_dir)
        # Glob covers every store's index files — a legacy single-file ``_index.duckdb`` and
        # the content-addressed epoch files ``_index.<fp>.duckdb`` (#53/#64): every epoch goes.
        for idx in store_dir.glob("_index*.duckdb"):
            _unlink_epoch_file(idx)


@data.command("reindex")
@_store_option(required=False, what="Indexes to rebuild")
@click.option("--data-dir", default=None, help="Results directory")
def data_reindex(stores: tuple[str, ...], data_dir: str | None) -> None:
    """Kill the index services and rebuild on next access (all four unless --store names some).

    Use this when the index is out of date (e.g. after upgrading testerkit).
    """
    results = Path(_get_data_dir(data_dir))
    _drop_indexes(results, _selected_stores(stores))

    click.echo("Index services stopped. Index will rebuild on next query.")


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
    return runs_folder(Path(_get_data_dir(data_dir)))


def _store_file_counts(data_dir: str | None) -> dict[str, tuple[int, str]]:
    """``{store: (count, unit)}`` of the durable files each store's index is built from."""
    root = Path(_get_data_dir(data_dir))
    runs = all_run_files(runs_folder(root))
    files = [
        p
        for p in (files_folder(root)).glob("*/**/*")
        if p.is_file() and not p.name.endswith(".meta.json")
    ]
    return {
        "runs": (len(runs), "parquet file"),
        "events": (len(list((events_folder(root)).glob("*/*.arrow"))), "event file"),
        "channels": (len(list((channels_folder(root)).glob("*/*.arrow"))), "channel segment"),
        "files": (len(files), "stored file"),
    }


def _rebuild_store_missing_message(data_dir: str | None) -> str:
    """The error for ``build --rebuild`` without ``--store``: each choice with its file count."""
    counts = _store_file_counts(data_dir)
    lines = ["--rebuild needs --store to say which index to discard and rebuild:"]
    for name, (n, unit) in counts.items():
        lines.append(f"  --store {name:<8} rebuilds from {n} {unit}{'s' if n != 1 else ''}")
    total = sum(n for n, _unit in counts.values())
    lines.append(f"  --store {_ALL:<8} all four ({total} files)")
    return "\n".join(lines)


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
    """One-line reminder that **older (non-current-fingerprint)** index epochs (all four
    stores) are on disk and worth reclaiming, or ``None`` when there's nothing worth mentioning.

    Deliberately identifies epochs by *fingerprint* (not the current code's), not
    by ledger *last-access* — it's a cheap post-upgrade nudge, so it may include an
    older version's epoch that's still occasionally used. That's fine: it only
    *suggests* ``testerkit data index clean``, which is the ledger-aware actor that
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
            if _fp12_from_index_path(p) != store.current_fp12(data_dir)
        ]
        if not others:
            return None
        total = sum(_epoch_size_bytes(p) for p in others)
        if total < min_bytes:
            return None
        return (
            f"{len(others)} older index epoch(s) present ({_format_bytes(total)}). "
            "Reclaim unused ones: testerkit data index clean"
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
    client = store.flight_client(store_dir, "testerkit data index")
    meta_rows = client.query(f"{store.sql_prefix}SELECT key, value FROM _index_meta")
    meta = {str(r["key"]): str(r["value"]) for r in meta_rows}
    count_rows = client.query(f"{store.sql_prefix}SELECT count(*) AS n FROM {store.count_table}")
    n_runs = int(count_rows[0]["n"]) if count_rows else None
    return meta, n_runs


@data.group("index")
def data_index() -> None:
    """Derived-index (DuckDB) epoch lifecycle tooling, for runs, events, channels and files.

    The four stores' derived indexes are content-addressed,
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
@_store_option(required=False, what="Stores to list")
@click.option("--data-dir", default=None, help="Results directory")
def data_index_list(stores: tuple[str, ...], data_dir: str | None) -> None:
    """List every index epoch (all four stores unless --store names some): fingerprint,
    versions, rows, size, last seen."""
    from testerkit.data._daemon_lifecycle import _installed_version
    from testerkit.data._index_epoch import read_epochs_ledger

    store_files = [
        (store, _store_epoch_files(store, data_dir)) for store in _selected_stores(stores)
    ]
    if not any(files for _store, files in store_files):
        click.echo(
            "No index epochs yet — run `testerkit data index build` or any query to create one."
        )
        return

    rows: list[_EpochRow] = []
    for store, epoch_files in store_files:
        store_dir = store.directory(data_dir)
        current_fp12 = store.current_fp12(data_dir)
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
    chosen = [store for store, _files in store_files]
    current_parts = (
        [f"current = {_RUNS_STORE.current_fp12(data_dir)} ({_installed_version()})"]
        if _RUNS_STORE in chosen
        else []
    )
    current_parts += [
        f"{store.name} current = {store.current_fp12(data_dir)}"
        for store in chosen
        if store is not _RUNS_STORE and any(r.store == store.name for r in rows)
    ]
    current_text = " · ".join(current_parts)
    click.echo(
        f"\n{len(rows)} index file{'s' if len(rows) != 1 else ''} · "
        f"{_format_bytes(total_size)} total" + (f" · {current_text}" if current_text else "")
    )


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


@data_index.command("build")
@_store_option(required=False, what="Indexes to build (required with --rebuild)")
@click.option("--data-dir", default=None, help="Results directory")
@click.option(
    "--rebuild",
    is_flag=True,
    help="Discard the current epoch of each --store first, so it rebuilds fresh from the files.",
)
@click.option(
    "--background",
    is_flag=True,
    help="Start the services and return immediately; don't block until the runs index is warm.",
)
def data_index_build(
    stores: tuple[str, ...], data_dir: str | None, rebuild: bool, background: bool
) -> None:
    """Eagerly build the CURRENT index epoch of every store (or those named by --store).

    The runs index builds first and the command blocks until it is warm: the runs service reads
    every date folder, so a run file copied into an older one is indexed too. The events,
    channels and files services start and build their indexes in the background.

    ``--rebuild`` discards the current index of each store first and needs ``--store`` to say
    which (runs, events, channels, files or all).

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

    if rebuild and not stores:
        raise click.UsageError(_rebuild_store_missing_message(data_dir))
    selected = _selected_stores(stores)
    build_runs = _RUNS_STORE in selected
    discard_runs = rebuild and build_runs
    others = [store for store in selected if store is not _RUNS_STORE]

    runs_dir = _resolve_runs_dir(data_dir)
    fingerprint = _projection_fingerprint()
    fp12 = fingerprint[:12]
    if build_runs:
        runs_dir.mkdir(parents=True, exist_ok=True)
        if discard_runs:
            RunsDuckDBManager(runs_dir).force_restart()
            _unlink_epoch_file(runs_dir / _index_file_name(fingerprint))
            click.echo(f"Discarded current runs epoch {fp12} for a full rebuild (--rebuild).")
    if rebuild:
        for store in others:
            store_dir = store.directory(data_dir)
            if not store_dir.is_dir():
                continue
            store.force_restart(store_dir)
            store_fp12 = store.current_fp12(data_dir)
            _unlink_epoch_file(store_dir / f"_index.{store_fp12}.duckdb")
            click.echo(
                f"Discarded current {store.name} epoch {store_fp12} for a full rebuild (--rebuild)."
            )

    def start_others() -> None:
        for store in others:
            if store.start_daemon(store.directory(data_dir)):
                click.echo(
                    f"{store.name.capitalize()} index: "
                    f"service started (fp {store.current_fp12(data_dir)}); "
                    f"it ingests {store.ingests} in the background."
                )

    if background:
        if build_runs:
            runs_duckdb_manager.acquire(runs_dir)  # start the daemon; don't wait for warm
            click.echo("Index build started in the background (service warming).")
        start_others()
        return
    if build_runs:
        _build_runs_index(runs_dir, fp12, discard_runs, _current_provenance()[1])
    start_others()


def _build_runs_index(runs_dir: Path, fp12: str, discard_runs: bool, schema_version: str) -> None:
    """Warm the current runs index and report what it built (blocks until warm)."""
    from pyarrow import flight

    from testerkit.data import runs_duckdb_manager
    from testerkit.data._flight_query import _get_pooled_client
    from testerkit.data._runs_prune import RUNS_SCAN_ACTION
    from testerkit.data.index_wait import SCREEN, read_status, using, wait_until_built
    from testerkit.data.runs_duckdb_manager import RunsDuckDBManager

    disk_count = len(all_run_files(runs_dir))
    started = time.monotonic()
    client = _flight_client_for_runs(runs_dir, "testerkit data index build")
    with using(SCREEN):  # what is read by now, without waiting: the new files count from here
        initial_reconciled, initial_ok = _ingest_counts(client)
    already_warm = initial_reconciled >= disk_count
    # Shows how far a new index is.
    wait_until_built(lambda: read_status(client.get_client()), "runs")

    # The service reads every date folder, so a run copied into an older one is indexed too,
    # and answers when it is done: however long the history, there is nothing to guess.
    def scan_every_folder() -> None:
        location = runs_duckdb_manager.acquire(runs_dir)
        list(_get_pooled_client(location).do_action(flight.Action(RUNS_SCAN_ACTION, b"")))

    try:
        scan_every_folder()
    except flight.FlightServerError as exc:
        if RUNS_SCAN_ACTION not in str(exc):
            raise
        # A service started by an older TesterKit does not know the request: replace it.
        RunsDuckDBManager(runs_dir).force_restart()
        scan_every_folder()
    reconciled, ingested_ok = _ingest_counts(client)

    elapsed = time.monotonic() - started
    quarantined = max(reconciled - ingested_ok, 0)
    unreconciled = max(disk_count - reconciled, 0)
    verb = "Rebuilt" if discard_runs else "Built"
    click.echo(
        f"{verb} runs index from {disk_count} parquet file{'s' if disk_count != 1 else ''} "
        f"in {elapsed:.1f}s (fp {fp12}, schema {schema_version})."
    )
    if already_warm and not discard_runs:
        click.echo("Already warm — 0 new files ingested.")
    else:
        new_files = max(ingested_ok - initial_ok, 0)
        click.echo(f"{new_files} new file(s) indexed this run.")
    if quarantined or unreconciled:
        # The same one-sentence-per-reason notice `testerkit runs` prints.
        fallback = [f"{quarantined or unreconciled} file(s) not indexed."]
        for line in _refusal_notice(runs_dir) or fallback:
            click.echo(line)


@data_index.command("rm")
@argument(
    "fingerprint",
    help=(
        "Fingerprint of the index to delete, or its beginning, as `testerkit data "
        "index list` shows it."
    ),
)
@click.option("--data-dir", default=None, help="Results directory")
@click.option(
    "--force",
    is_flag=True,
    help="Also remove the CURRENT epoch (restarts its service first to release the lock).",
)
def data_index_rm(fingerprint: str, data_dir: str | None, force: bool) -> None:
    """Delete one index epoch file (any of the four stores) by fingerprint prefix."""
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
    is_current = fp12 == store.current_fp12(data_dir)

    if is_current and not force:
        raise click.ClickException(
            f"Refusing to remove {store.name}/{fp12} — it's the CURRENT epoch (the active "
            "service serves it). Pass --force to remove it anyway (its service "
            "is restarted first), or use "
            f"`testerkit data index build --rebuild --store {store.name}` instead."
        )
    if is_current and force:
        store.force_restart(store_dir)

    _unlink_epoch_file(path)
    remove_epochs_ledger_entries(store_dir, {fp12})
    click.echo(f"Removed index epoch {store.name}/{fp12} ({path.name}).")


_DEFAULT_PRUNE_OLDER_THAN = "30d"
_DEFAULT_PRUNE_KEEP_LAST = 3


@data_index.command(
    "prune",
    hidden=True,
    add_help_option=False,
    context_settings={"ignore_unknown_options": True},
)
@click.argument("_args", nargs=-1, type=click.UNPROCESSED)
def data_index_prune_renamed(_args: tuple[str, ...]) -> None:
    """The old name of ``data index clean``: ``prune`` means only deleting data."""
    raise click.UsageError(
        "'testerkit data index prune' is now 'testerkit data index clean'. "
        "('testerkit data prune' deletes data.)"
    )


@data_index.command("clean")
@_store_option(required=False, what="Stores whose stale epochs to remove")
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
def data_index_clean(
    stores: tuple[str, ...], data_dir: str | None, keep_last: int, older_than: str, dry_run: bool
) -> None:
    """Remove stale index epochs by last-access (never the current epoch), in all four stores
    unless --store names some.

    Removal is never a data-loss risk: a removed epoch simply rebuilds from
    the durable files if that version runs again (the derived index is a pure
    cache). ``--keep-last`` and the current epoch apply per store.
    """
    from testerkit.data._index_epoch import read_epochs_ledger, remove_epochs_ledger_entries
    from testerkit.data.retention import parse_duration

    store_files = [
        (store, _store_epoch_files(store, data_dir)) for store in _selected_stores(stores)
    ]
    if not any(files for _store, files in store_files):
        click.echo("No index epochs to remove.")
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
        current_fp12 = store.current_fp12(data_dir)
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
        click.echo("\nNothing to remove.")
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


def _merge_data_dir(src: Path, dst: Path, differing: list[Path] | None = None) -> int:
    """Copy src's store subdirs into dst, skipping collisions. Returns files copied.

    Identities are unique (uuid4 sessions, ts+serial run files) so a plain union is
    safe; a file already there with the same bytes is skipped, making re-runs idempotent.
    One with other bytes is left alone and added to *differing*. The source's uploader records
    (sent lists, watermarks, set-aside log, lock and temp files) are not copied: they describe
    the source bench's uploads, not the destination's.
    """
    copied = 0
    for folder in _FOLDERS.values():
        s = folder(src)
        if not s.is_dir():
            continue
        for item in s.rglob("*"):
            if not item.is_file() or is_forward_record(item):
                continue
            d = dst / item.relative_to(src)
            outcome = _copy_into(item, d)
            if outcome == "copied":
                copied += 1
            elif outcome == "differs" and differing is not None:
                differing.append(d)
    return copied


@data.command("import")
@argument(
    "source",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    help="Data folder whose runs, events, channels and files are copied.",
)
@click.option("--data-dir", default=None, help="Destination results dir (default: configured).")
def data_import(source: Path, data_dir: str | None) -> None:
    """Merge another ``data_dir`` into this one; the store services rebuild from the files.

    Copies SOURCE's runs / events / channels / files into the destination store
    (skipping collisions — identities are unique), then restarts the store services
    so they rebuild their warm indexes from the merged files. The source's uploader records are
    not copied, and the destination's next ``testerkit forward`` pass checks every date folder,
    sending what its own lists do not hold. Use after copying a
    ``data_dir`` from another machine, or merging two stores: the data files are the
    source of truth, so the services reconcile by rebuilding — but their state files
    (pids/ports from the other machine) are stale and must be cleared.
    """
    src = source.resolve()
    dst = Path(_get_data_dir(data_dir)).resolve()
    if src == dst:
        raise click.ClickException(f"Source and destination are the same: {src}")

    differing: list[Path] = []
    try:
        copied = _merge_data_dir(src, dst, differing)
    finally:
        # The destination gained files in folders its forwarder may have passed, also when the
        # copy stopped part-way: its next pass checks every date folder.
        request_full_forward_check(dst)
    click.echo(f"Merged {copied} file(s) from {src} into {dst}.")
    if differing:
        click.echo(
            f"{len(differing)} file(s) already in {dst} differ from the source's copy and were "
            "not overwritten:"
        )
        for path in differing[:10]:
            click.echo(f"  {path}")

    # Restart the store daemons: clear their now-stale state files + rebuild from
    # the merged data on next access (every store drops its persisted index).
    _drop_indexes(dst, _INDEX_STORES)
    click.echo("Store services restarted; warm indexes rebuild on next access.")
