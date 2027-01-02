"""Repo-wide test conventions enforced as tests.

These exist to keep new tests from quietly bringing back patterns we
took out — specifically the per-test daemon-spawning pattern that
exhausted WSL's pids cgroup. Tests here grep the test tree and fail
when offending patterns reappear, with a pointer to the canonical
replacement.

If you're hitting one of these on a new test you wrote: read the
explanation in the failure message, switch to ``resolve_data_dir()``,
and add the new test file to the allowlist below ONLY if you have a
genuinely good reason (rare).
"""

from __future__ import annotations

import ast
import os
import re
import sys
import textwrap
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.conftest import _end_the_run_when_a_worker_dies

_TESTS_DIR = Path(__file__).parent
_REPO_ROOT = _TESTS_DIR.parent

# Files that legitimately need their own data_dir-shaped path
# (writing parquets to disk, testing the writer itself, etc.) but
# DO NOT spawn daemons. ``ParquetBackend(data_dir=tmp_path)`` is
# fine for writing: ``save_test_run`` only writes the files and starts no
# daemon. Tests that LEGITIMATELY need a daemon should use the canonical
# singleton via ``resolve_data_dir()``.
_DAEMON_SPAWNERS = (
    re.compile(r"\bRunStore\(_data_dir\s*=\s*tmp_path"),
    re.compile(r"\bEventStore\(_data_dir\s*=\s*tmp_path"),
    re.compile(r"\bChannelStore\(\s*tmp_path[^,]*,.*serve\s*=\s*True"),
    re.compile(r"\bStationConnection\([^)]*data_dir\s*=\s*tmp_path"),
    re.compile(r"\bTestRunner\([^)]*data_dir\s*=\s*(tmp_path|pytester\.path)"),
    re.compile(r"--data-dir\s*=\s*\{?[^}]*tmp_path"),
    re.compile(r"--data-dir\s*=\s*\{?[^}]*pytester\.path"),
)

_PLATFORMDIRS_HARDCODE = re.compile(r"platformdirs\.user_data_dir\(\s*['\"]testerkit['\"]\s*\)")


def _is_doc_line(line: str) -> bool:
    """Heuristic: skip lines that are clearly docstring / comment text.

    Catches RST/markdown-style code references (anything containing
    a double-backtick) and ``#``-prefixed comments. Doesn't try to
    parse multi-line strings perfectly — we just don't want a
    docstring example to fail the lint.
    """
    stripped = line.strip()
    if stripped.startswith("#"):
        return True
    # Markdown-style code reference inside a docstring: surrounded by
    # double-backticks. We can't be perfect; this catches the common
    # case of a doc paragraph mentioning the name.
    return "``" in line


def _iter_test_files() -> list[Path]:
    """All ``test_*.py`` files in the test tree, excluding this file."""
    return [p for p in _TESTS_DIR.rglob("test_*.py") if p.resolve() != Path(__file__).resolve()]


def test_no_tmp_path_daemon_spawners():
    """No test passes ``tmp_path`` to a constructor that spawns a daemon.

    Daemons are keyed on ``data_dir``. A fresh ``tmp_path`` per test
    means a fresh daemon per test — each one ~100 gRPC threads. The
    full suite hits WSL's pids cgroup at ~30 such tests.

    Use the canonical singleton instead:

        from testerkit.data.data_dir import resolve_data_dir
        canonical = resolve_data_dir()
        store = RunStore()                  # no _data_dir → canonical
        backend = ParquetBackend(data_dir=canonical)

    Per-test isolation by ``run_id`` (uuid4), ``session_id``, or a
    unique ``uut_serial`` / ``part_id`` filter — not by directory.
    """
    offenders: list[tuple[Path, int, str]] = []
    for path in _iter_test_files():
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if _is_doc_line(line):
                continue
            for pattern in _DAEMON_SPAWNERS:
                if pattern.search(line):
                    offenders.append((path.relative_to(_REPO_ROOT), lineno, line.strip()))
                    break
    if offenders:
        msg = "\n".join(f"  {p}:{n}  {line}" for p, n, line in offenders)
        pytest.fail(
            "Tests must not pass ``tmp_path`` to daemon-spawning "
            "constructors. Use ``resolve_data_dir()`` and isolate "
            "by ``run_id`` / ``session_id`` / unique filter values:\n"
            f"{msg}\n\n"
            "Why: every unique ``data_dir`` spawns its own daemon "
            "(~100 gRPC threads). The full suite hits WSL's pids cgroup "
            "and starts SIGKILL'ing daemons mid-write."
        )


def test_the_daemon_spawner_patterns_flag_a_test_runner_on_a_scratch_dir():
    """``TestRunner(data_dir=tmp_path ...)`` runs in a scratch project, so it is flagged."""
    flagged = 'runner = TestRunner(data_dir=tmp_path / "data")'
    clean = "runner = TestRunner(data_dir=resolve_data_dir())"
    assert any(p.search(flagged) for p in _DAEMON_SPAWNERS)
    assert not any(p.search(clean) for p in _DAEMON_SPAWNERS)


def test_no_hardcoded_platformdirs_paths():
    """Test code must not bypass project ``testerkit.yaml`` via hardcoded platformdirs.

    Resolution should ALWAYS go through ``resolve_data_dir()`` so
    the repo's project-local ``testerkit.yaml`` (``data_dir: data``)
    takes effect. Hardcoding ``platformdirs.user_data_dir("testerkit")``
    forces tests onto the operator's global hardware-data store.
    """
    offenders: list[tuple[Path, int, str]] = []
    for path in _iter_test_files():
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if _is_doc_line(line):
                continue
            if _PLATFORMDIRS_HARDCODE.search(line):
                offenders.append((path.relative_to(_REPO_ROOT), lineno, line.strip()))
    if offenders:
        msg = "\n".join(f"  {p}:{n}  {line}" for p, n, line in offenders)
        pytest.fail(
            "Tests must use ``resolve_data_dir()`` instead of "
            'hardcoded ``platformdirs.user_data_dir("testerkit")``:\n'
            f"{msg}"
        )


_RAW_YAML_IO = re.compile(r"yaml\.(safe_load|load\(|dump|safe_dump)|\bYAML\(")


def test_all_yaml_io_goes_through_store():
    """No module under ``src/testerkit`` reads or writes YAML except ``store.py``.

    Every read goes through ``store.read_yaml`` (strict: duplicate keys
    are an error) and every write through ``store.dump_yaml``.
    """
    store_path = (_REPO_ROOT / "src" / "testerkit" / "store.py").resolve()
    offenders: list[tuple[Path, int, str]] = []
    for path in sorted((_REPO_ROOT / "src" / "testerkit").rglob("*.py")):
        if path.resolve() == store_path:
            continue
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if _is_doc_line(line):
                continue
            if _RAW_YAML_IO.search(line):
                offenders.append((path.relative_to(_REPO_ROOT), lineno, line.strip()))
    if offenders:
        msg = "\n".join(f"  {p}:{n}  {line}" for p, n, line in offenders)
        pytest.fail("YAML must be read and written through testerkit.store:\n" + msg)


def test_query_clients_read_daemon_not_parquet():
    """Query clients read the daemon index — never re-read parquet.

    A client-side ``read_parquet`` (the old ``StepsQuery._enrich_io``)
    bypasses the daemon's warm index, races the materialize write, and
    breaks the backend swap (a remote backend has no local parquet
    path). Per-vector inputs/outputs live in the index as the ``inputs``/
    ``outputs`` tables; clients read them from the daemon, not the files.
    """
    offenders: list[tuple[Path, int, str]] = []
    for path in sorted((_REPO_ROOT / "src" / "testerkit" / "analysis").glob("*_query.py")):
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if _is_doc_line(line):
                continue
            if "read_parquet" in line:
                offenders.append((path.relative_to(_REPO_ROOT), lineno, line.strip()))
    if offenders:
        msg = "\n".join(f"  {p}:{n}  {line}" for p, n, line in offenders)
        pytest.fail(
            "Query clients must read the daemon index, not re-read parquet "
            "(req-2 / req-6, and the #228 projection drift):\n" + msg
        )


_CHANNELSTORE_ALLOWED = {
    # Producers (write their own segments + push) and the daemon
    # legitimately construct a ChannelStore. Everyone else queries
    # via the daemon.
    "src/testerkit/connect.py",
    "src/testerkit/pytest_plugin/hooks.py",
    "src/testerkit/data/channels/_flight_daemon.py",
    "src/testerkit/data/channels/store.py",
    # The benchmark's write/stream workloads are serve=True producers;
    # its channel QUERY workload reads through the daemon (ChannelClient),
    # never a globbing store. runner.py pre-warms the channels daemon the
    # same way (serve=True producer) before timing.
    "src/testerkit/benchmark/workloads.py",
    "src/testerkit/benchmark/concurrency.py",
    "src/testerkit/benchmark/runner.py",
}


def test_channel_reads_go_through_daemon_not_globbing_store():
    """Channel read paths query the daemon — never build a globbing store.

    An ephemeral ``ChannelStore(base, uuid4())`` re-globs every segment
    per call: a client-side disk re-index (req 2) that also can't reach a
    remote backend (req 6). Reads go through ``channel_query_client`` →
    the daemon's warm index. Only producers, the daemon, and batch
    materialize may construct a ChannelStore.
    """
    src = _REPO_ROOT / "src" / "testerkit"
    pattern = re.compile(r"\bChannelStore\(")
    offenders: list[tuple[str, int, str]] = []
    for path in src.rglob("*.py"):
        rel = path.relative_to(_REPO_ROOT).as_posix()
        if rel in _CHANNELSTORE_ALLOWED:
            continue
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if _is_doc_line(line):
                continue
            if pattern.search(line):
                offenders.append((rel, lineno, line.strip()))
    if offenders:
        msg = "\n".join(f"  {p}:{n}  {line}" for p, n, line in offenders)
        pytest.fail(
            "Channel reads must go through the daemon (``channel_query_client``), "
            "not a per-call globbing ChannelStore (req-2 / req-6):\n" + msg
        )


def test_no_channel_registry_file():
    """No ``_registry.json`` — the channel descriptor rides on each segment's
    Arrow schema metadata and is served by the daemon. A client-side registry
    file would be a disk re-index (req 2) the backend swap (req 6) can't reach.
    """
    src = _REPO_ROOT / "src" / "testerkit"
    offenders: list[tuple[str, int, str]] = []
    for path in src.rglob("*.py"):
        rel = path.relative_to(_REPO_ROOT).as_posix()
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if "_registry.json" in line:
                offenders.append((rel, lineno, line.strip()))
    if offenders:
        msg = "\n".join(f"  {p}:{n}  {line}" for p, n, line in offenders)
        pytest.fail(
            "The channel _registry.json file is gone — descriptors ride the "
            "segment Arrow schema metadata, served by the daemon:\n" + msg
        )


# Files-store source allowed to touch the on-disk blob layout directly: the
# backend (which IS the filesystem adapter) and the catalog daemon's index
# rebuild — a store reading its OWN data to build its OWN index, the one
# legitimate place (feedback_store_boundary_is_api_boundary). Everything else
# reads bytes through the BlobBackend, so the backend swap (req 6) holds.
_FILES_BLOB_GLOB_ALLOWED = {
    "src/testerkit/data/files/_backend.py",
}


def test_filestore_reads_dont_glob_the_blob_layout():
    """FileStore reads go through the BlobBackend / catalog — never a disk walk.

    A ``glob``/``rglob``/``OSFile`` over the blob layout is the three-hatted
    defect: it re-indexes disk per call (req 1), can't reach a remote backend
    (req 6), and reaches past the store's API into its physical layout
    (encapsulation). The ``file://{date}/{session}/{filename}`` URI carries the
    full backend key, so a point read is pure parsing; the only legitimate disk
    scan is the catalog daemon rebuilding its own index from sidecars.
    """
    files = _REPO_ROOT / "src" / "testerkit" / "data" / "files"
    pattern = re.compile(r"\.r?glob\(|\bOSFile\(")
    offenders: list[tuple[str, int, str]] = []
    for path in files.rglob("*.py"):
        rel = path.relative_to(_REPO_ROOT).as_posix()
        if rel in _FILES_BLOB_GLOB_ALLOWED:
            continue
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if _is_doc_line(line):
                continue
            if pattern.search(line):
                offenders.append((rel, lineno, line.strip()))
    if offenders:
        msg = "\n".join(f"  {p}:{n}  {line}" for p, n, line in offenders)
        pytest.fail(
            "FileStore reads must go through the BlobBackend / catalog, not a disk "
            "walk (req-1 / req-6 / store encapsulation). Only the backend and the "
            "catalog daemon's index rebuild may touch the blob layout:\n" + msg
        )


def test_inflight_schemas_carry_materialized_data_columns():
    """Inflight overlay must carry the columns a live run needs to render
    identically to a finalized one.

    ``vector_index`` is the axis that distinguishes the two step grains. Post
    full snowflake (0.3.1 phase 6) the swept points live in
    ``vectors_materialized`` (their own table); ``vector_index`` is its own
    column there and must stay on the inflight schema (which is dual-grain) —
    removing it from either is the #228 projection-drift bug, caught here
    against the real schema.

    ``inputs_map``/``outputs_map`` are NOT compared against the materialized
    tables any more: post projection-normalization (0.3.1), the materialized
    step/vector/measurement tables carry NO dynamic-value column at all, by
    design (identity + dynamic values live once, reconstructed at query time —
    see ``_create_views`` / ``run_store.get_measurements`` / ``StepsQuery``,
    which derive ``inputs_map``/``outputs_map`` from the ``inputs``/``outputs``
    tables instead of a stored column). This test still guards that the INFLIGHT
    overlay carries them — an accidental removal there would silently blank a
    live run's inputs/outputs, the equivalent live-vs-finalized drift today.
    """
    import duckdb

    from testerkit.data._accumulator_pool import (
        INFLIGHT_MEASUREMENTS_SCHEMA,
        INFLIGHT_STEPS_SCHEMA,
    )
    from testerkit.data._runs_duckdb_daemon import _ensure_schema

    conn = duckdb.connect(":memory:")
    _ensure_schema(conn)

    def mat_cols(table: str) -> set[str]:
        return {row[0] for row in conn.execute(f"DESCRIBE {table}").fetchall()}

    problems: list[str] = []
    if "vector_index" not in mat_cols("vectors_materialized"):
        problems.append("vectors_materialized (materialized) is missing 'vector_index'")
    if "vector_index" not in set(INFLIGHT_STEPS_SCHEMA.names):
        problems.append("INFLIGHT_STEPS_SCHEMA is missing 'vector_index' (#228 drift)")
    for schema_name, schema in (
        ("INFLIGHT_STEPS_SCHEMA", INFLIGHT_STEPS_SCHEMA),
        ("INFLIGHT_MEASUREMENTS_SCHEMA", INFLIGHT_MEASUREMENTS_SCHEMA),
    ):
        names = set(schema.names)
        for col in ("inputs_map", "outputs_map"):
            if col not in names:
                problems.append(
                    f"{schema_name} is missing {col!r} — a live run's inputs/outputs "
                    "would render blank"
                )
    if problems:
        pytest.fail(
            "Inflight overlay drifted from what a live run needs to render "
            "correctly:\n  " + "\n  ".join(problems)
        )


# What a column of the saved run data can describe. A column starts with one of these
# (docs/_internal/naming.md, Y66 and Y80).
_COLUMN_PREFIXES = (
    "record",
    "session",
    "run",
    "site",
    "step",
    "vector",
    "operator",
    "uut",
    "part",
    "station",
    "machine",
    "config",
    "fixture",
    "sequence",
    "profile",
    "project",
    "git",
    "python",
    "testerkit",
    "env",
)
_COLUMNS_WITHOUT_PREFIX = {
    "test_phase": "`phase` alone is already a measurement function (Y35)",
    "inputs": "a list; its entries hold the fields (Y52, Y53)",
    "outputs": "a list; its entries hold the fields (Y52, Y53)",
    "measurements": "a list; its entries hold the fields (Y52)",
    "instruments": "a list; its entries hold the fields (Y52)",
}


def _columns_that_break_the_prefix_rule(columns: list[str]) -> list[str]:
    prefixes = tuple(f"{prefix}_" for prefix in _COLUMN_PREFIXES)
    return [
        column
        for column in columns
        if not column.startswith(prefixes) and column not in _COLUMNS_WITHOUT_PREFIX
    ]


def test_saved_run_columns_start_with_the_thing_they_describe():
    """Every column of the saved run data follows the prefix rule (Y279)."""
    from testerkit.data.schemas import RUN_ROW_SCHEMA

    wrong = _columns_that_break_the_prefix_rule(RUN_ROW_SCHEMA.names)
    assert not wrong, (
        f"These columns of the saved run data don't start with the thing they describe: {wrong}. "
        "Rename them as docs/_internal/naming.md says. A new prefix or exception needs a "
        "decision by the owner."
    )
    gone = sorted(set(_COLUMNS_WITHOUT_PREFIX) - set(RUN_ROW_SCHEMA.names))
    assert not gone, f"Exceptions for columns that no longer exist: {gone}. Remove them."


def test_the_column_prefix_check_flags_a_wrong_column():
    columns = ["uut_serial_number", "test_phase", "serial_number", "phase", "test_station"]
    assert _columns_that_break_the_prefix_rule(columns) == [
        "serial_number",
        "phase",
        "test_station",
    ]


_SCAFFOLD_RUNNERS = re.compile(r"\binit_project\(|which\(\"testerkit\"\)")
_RUNS_TESTERKIT = re.compile(r"subprocess\.run|sys\.executable")


def test_scaffolding_tests_stop_their_daemons():
    """A test file that scaffolds a project and runs it must use the cleanup fixture.

    Scaffolds write ``data_dir: data``, so running ``pytest`` or a
    ``testerkit`` command inside one spawns store daemons that nothing
    else stops (they outlive the test and pile up against WSL's pids
    cgroup). Any file that scaffolds (``init_project(``, or drives the
    ``testerkit`` binary, whose ``init`` scaffolds) and also launches a
    subprocess must reference the ``stop_scratch_project_daemons``
    fixture from ``tests/conftest.py``.
    """
    offenders = [
        path.relative_to(_REPO_ROOT)
        for path in _iter_test_files()
        if (text := path.read_text())
        and _SCAFFOLD_RUNNERS.search(text)
        and _RUNS_TESTERKIT.search(text)
        and "stop_scratch_project_daemons" not in text
    ]
    if offenders:
        pytest.fail(
            "These test files scaffold a project and run it in a subprocess "
            "without the ``stop_scratch_project_daemons`` fixture "
            "(tests/conftest.py), so their daemons leak:\n" + "\n".join(f"  {p}" for p in offenders)
        )


_STORE_FOLDER_GLOBS = re.compile(r"\brglob\(|\.glob\(|\"\*\*\"")

# Tests that run against the shared data folder (tens of thousands of run
# files). They must locate their run's file through the index, never by
# walking the folder.
_SHARED_FOLDER_RUN_FILE_TESTS = (
    "test_execution/test_grain_reshape_e2e_acceptance.py",
    "test_execution/test_measurement_instrument_role.py",
    "test_execution/test_verify_cascade.py",
)


def test_shared_folder_tests_do_not_glob_run_files():
    """Tests on the shared data folder find their run file via the index.

    A glob (or ``read_parquet('**')``) over the shared ``runs/`` folder opens
    or stats every run file — at 40k+ files, polled, that exhausted memory.
    Ask the runs index for the run's ``file_path``
    (``tests/test_execution/run_file_support.py``) and read that one file.
    """
    offenders: list[tuple[Path, int, str]] = []
    for rel in _SHARED_FOLDER_RUN_FILE_TESTS:
        path = _TESTS_DIR / rel
        for lineno, line in enumerate(path.read_text().splitlines(), start=1):
            if _is_doc_line(line):
                continue
            if _STORE_FOLDER_GLOBS.search(line):
                offenders.append((path.relative_to(_REPO_ROOT), lineno, line.strip()))
    if offenders:
        msg = "\n".join(f"  {p}:{n}  {line}" for p, n, line in offenders)
        pytest.fail("Look the run file up in the index, do not glob the folder:\n" + msg)


_SUBSCRIPTION_BOUNDS = {"replay", "event_type", "instrument_role", "session_id", "run_id", "since"}


def test_ui_event_subscriptions_are_bounded():
    """Every UI event subscription filters or skips replay.

    ``on_event`` / ``ui_subscribe`` default to ``replay="matching"``: with no
    filter that replays the whole events table into the UI process. A UI call
    must pass ``replay=`` or at least one filter (event_type, instrument_role, session_id,
    run_id, since).
    """
    import ast

    offenders: list[str] = []
    for path in sorted((_REPO_ROOT / "src" / "testerkit" / "ui").rglob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
            if name not in {"ui_subscribe", "on_event"}:
                continue
            kwargs = {k.arg for k in node.keywords if k.arg}
            has_splat = any(k.arg is None for k in node.keywords)
            if not (kwargs & _SUBSCRIPTION_BOUNDS) and not has_splat:
                offenders.append(f"{path.relative_to(_REPO_ROOT)}:{node.lineno}  {name}(...)")
    if offenders:
        pytest.fail(
            "UI event subscriptions must pass replay= or a filter:\n  " + "\n  ".join(offenders)
        )


_EVENT_READ_BOUNDS = {
    "session_id",
    "run_id",
    "limit",
    "since",
    "run_id_prefix",
    "session_id_prefix",
    "until_event_number",
}


def test_clients_never_read_whole_event_tables():
    """UI, MCP and CLI event reads carry an id, a time floor or a limit.

    ``sessions()`` must pass ``limit`` or ``session_id``; ``events()`` must pass
    one of ``session_id`` / ``run_id`` / ``since`` / ``limit`` / an id prefix —
    an ``event_type`` filter alone still returns every event of that type ever.
    """
    import ast

    offenders: list[str] = []
    for sub in ("ui", "mcp", "cli"):
        for path in sorted((_REPO_ROOT / "src" / "testerkit" / sub).rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text())):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                    continue
                name = node.func.attr
                if name not in {"sessions", "events"}:
                    continue
                if not isinstance(node.func.value, ast.Name) or node.func.value.id not in {
                    "store",
                    "es",
                    "event_store",
                }:
                    continue
                kwargs = {k.arg for k in node.keywords if k.arg}
                allowed = {"limit", "session_id"} if name == "sessions" else _EVENT_READ_BOUNDS
                if not (kwargs & allowed):
                    offenders.append(f"{path.relative_to(_REPO_ROOT)}:{node.lineno}  {name}()")
    if offenders:
        pytest.fail("Unbounded event reads:\n  " + "\n  ".join(offenders))


# Modules that may list or read data files, and why.  Everything else asks the
# stores' daemons: the derived indexes are the only thing built from the files.
_FILE_ACCESS_ALLOWED: dict[str, str] = {
    # Index builders: they read the files and nothing else does.
    "data/_duckdb_daemon.py": "events index builder",
    "data/_runs_duckdb_daemon.py": "runs index builder",
    "data/channels/index.py": "channels index builder",
    "data/_index_epoch.py": "scan-watermark folder lookup for the builders",
    "data/_run_refusals.py": "runs index builder: one refused file, by path, for its identity",
    "data/_ipc_writer.py": "reads one WAL segment by path",
    # One known file, named by the caller or the index; never a listing.
    "data/backends/parquet.py": "reads one run file by path",
    "data/run_store.py": "reads one run file by path from the index",
    "data/read_models.py": "reads one run file by path",
    "data/event_log.py": "reads back this writer's own segment by path",
    "data/_append_file.py": "looks for a file's next number, by name",
    "data/_event_reader.py": "tails one session's event file by path",
    "data/schema_migrate.py": "reads one file by path",
    "sbom.py": "reads one run file by path",
    "pytest_plugin/run_records.py": "lists the machine lock directory's run records, not data",
    "data/_session_members.py": "lists the sessions' member lock files, not data",
    "editing.py": "stamps the project's config and code files; skips the data folder",
    "execution/role_clashes.py": "finds the project's conftest.py files; skips the data folder",
    "execution/test_source.py": "lists the installed source files that define fixtures, not data",
    "execution/dead_output.py": "lists this process's open file descriptors, not data",
    "pytest_plugin/helper_asserts.py": "walks the tests folders for helper files, not data",
    # Forwarder: reads the window of recent date folders (looked up by name from a
    # per-store watermark); the first pass, with no watermark, reconciles once.
    "replication.py": "forwarder readers over the date-folder window",
    # Explicit operator commands: run when asked, never on a query or ingest path.
    "cli/data_cmd.py": "operator commands (promote, migrate, status, rebuild)",
    "data/retention.py": "operator-run retention (off by default)",
    "data/_events_prune.py": "after a prune, lists the event files still at rest",
    "benchmark/runner.py": "benchmark storage footprint",
    # Not data folders: configuration, documentation, skills, dashboards, locks.
    "store.py": "YAML configuration folders",
    "utils/pending.py": "YAML configuration folders, with unsaved changes over them",
    "init.py": "project scaffolding",
    "execution/profile_steps.py": "test source files, read to match profile keys",
    "ui/pages/sequences/library.py": "test source files, listed for what a sequence can add",
    "cli/validate.py": "YAML sequences",
    "cli/docs_cmd.py": "shipped docs",
    "cli/setup_cmd.py": "shipped skills",
    "execution/sequence.py": "YAML sequences",
    "grafana/cli.py": "shipped dashboard JSON",
    "instruments/locks.py": "instrument lock files",
    "pytest_plugin/xdist_workers.py": "the controller's own temporary worker lock files",
    "mcp/tools.py": "project file browsing",
    "ui/custom.py": "the project's own ui/*.py pages",
    "ui/shared/services.py": "test source files",
}

_LISTING_CALLS = {"glob", "rglob", "iterdir", "listdir", "scandir"}
_PARQUET_READS = {"read_table", "ParquetFile", "read_metadata", "read_schema"}
_IPC_READS = {"open_stream", "open_file"}


_STORE_FOLDERS = frozenset({"runs", "events", "channels", "files"})
# Who may type a folder name, and why.
_FOLDER_NAME_ALLOWED = {
    "data/data_dir.py": "the helpers that name the folders",
    "data/_index_epoch.py": "the old folder runs/runs of TesterKit 0.7",
}


def _typed_folder_names(tree) -> list[int]:
    """The lines that build a path from a store folder name typed by hand: ``x / "runs"``,
    ``x.joinpath("runs")``, ``os.path.join(x, "runs")``, ``Path(x, "runs")``."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            parts = [node.left, node.right]
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if name not in {"joinpath", "join", "Path"}:
                continue
            if name == "join" and ast.unparse(func) != "os.path.join":
                continue
            parts = node.args
        else:
            continue
        if any(isinstance(p, ast.Constant) and p.value in _STORE_FOLDERS for p in parts):
            found.append(node.lineno)
    return found


def test_store_folder_names_are_typed_in_one_place():
    src = _REPO_ROOT / "src" / "testerkit"
    typed = [
        f"{path.relative_to(src).as_posix()}:{line}"
        for path in src.rglob("*.py")
        if path.relative_to(src).as_posix() not in _FOLDER_NAME_ALLOWED
        for line in _typed_folder_names(ast.parse(path.read_text()))
    ]
    assert not typed, (
        "Use runs_folder, events_folder, channels_folder or files_folder of "
        "testerkit.data.data_dir: " + ", ".join(typed)
    )


def test_the_folder_name_check_flags_each_way_of_building_a_path():
    source = 'a / "runs"\nb.joinpath("events")\nos.path.join(c, "files")\nPath(d, "channels")\n'
    assert _typed_folder_names(ast.parse(source)) == [1, 2, 3, 4]
    assert _typed_folder_names(ast.parse('rows["runs"]\n", ".join(["runs"])\n')) == []


def _file_access_calls(tree) -> list[tuple[int, str]]:
    """``(line, call)`` for every call that lists a folder or reads a data file."""
    import ast

    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", None)
        owner = (
            func.value.id
            if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
            else None
        )
        if name in _LISTING_CALLS or name in {"read_parquet", "read_ipc_batches"}:
            found.append((node.lineno, name))
        elif name == "walk" and owner == "os":
            found.append((node.lineno, "os.walk"))
        elif name in _PARQUET_READS and owner == "pq":
            found.append((node.lineno, f"pq.{name}"))
        elif name in _IPC_READS and owner == "ipc":
            found.append((node.lineno, f"ipc.{name}"))
    return found


def test_only_index_builders_list_or_read_data_files():
    """No module outside the allow-list globs a data folder or reads a data file.

    Files are the source of truth and the derived indexes are built from them;
    every other reader asks a daemon, so the cost of an operation does not grow
    with the history.  A module that needs to list or read files joins
    ``_FILE_ACCESS_ALLOWED`` with a reason -- a deliberate, reviewed step.
    """
    import ast

    src = _REPO_ROOT / "src" / "testerkit"
    offenders: list[str] = []
    for path in sorted(src.rglob("*.py")):
        rel = path.relative_to(src).as_posix()
        if rel in _FILE_ACCESS_ALLOWED:
            continue
        for line, call in _file_access_calls(ast.parse(path.read_text())):
            offenders.append(f"src/testerkit/{rel}:{line}  {call}")
    if offenders:
        pytest.fail(
            "These modules list or read data files; ask the store's daemon, or add the "
            "module to _FILE_ACCESS_ALLOWED with a reason:\n  " + "\n  ".join(offenders)
        )


def test_file_access_allow_list_has_no_stale_entries():
    """An allow-list entry that no longer lists or reads files is dead weight."""
    import ast

    src = _REPO_ROOT / "src" / "testerkit"
    stale = [
        rel
        for rel in _FILE_ACCESS_ALLOWED
        if not (src / rel).exists() or not _file_access_calls(ast.parse((src / rel).read_text()))
    ]
    assert not stale, f"stale allow-list entries: {stale}"


# Private pytest use that is still in ``src/``, kept by an owner decision (Y218 (196)):
# pytest has no documented way to do what it does, and each has a fallback for when the name
# is gone. ``(file, name)``; a name is a private attribute or an imported private module.
# Nothing joins this without the owner's decision.
_PYTEST_PRIVATE_ALLOWED = {
    ("pytest_plugin/pytest_internals.py", "_fixturemanager"): (
        "whether a fixture is defined for a node, and a fixture's scope and arguments, "
        "while collecting (the early errors of Y21 and Y156)"
    ),
    ("pytest_plugin/pytest_internals.py", "_setupstate"): (
        "keep the teardown of a fixture a rerun set up, when pytest-rerunfailures set the "
        "failed attempt's aside (the reservation a test takes before its fixtures set up, "
        "Y218 (200)); safe to lose: the merge then does nothing and that teardown can be missed"
    ),
    ("pytest_plugin/pytest_internals.py", "_pytest.skipping"): (
        "judge a skip or skipif mark on a value of a vectors loop as pytest does (Y350)"
    ),
    ("pytest_plugin/hooks.py", "_pytest.assertion"): (
        "recompile test files pytest cached before the assertion-pass hook was on"
    ),
    ("pytest_plugin/hooks.py", "_inicache"): (
        "turn `enable_assertion_pass_hook` on without a line in the project: pytest reads "
        "the setting while it imports this plugin, before the plugin can declare anything"
    ),
}

_PYTEST_PACKAGES = ("_pytest", "pluggy")
_NAME_CALLS = {"getattr", "setattr", "hasattr", "delattr"}


def _is_private(name: str) -> bool:
    return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))


def _names_bound(tree) -> set[str]:
    """Every name a module defines or assigns: functions, classes, variables, attributes."""
    import ast

    bound: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store):
            bound.add(node.attr)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            bound.add(node.id)
    return bound


def _pytest_private_names() -> set[str]:
    """Every private name the installed pytest and pluggy define."""
    import ast
    import importlib

    names: set[str] = set()
    for package in _PYTEST_PACKAGES:
        module_file = importlib.import_module(package).__file__
        assert module_file is not None
        for path in Path(module_file).parent.rglob("*.py"):
            names |= {
                name for name in _names_bound(ast.parse(path.read_text())) if _is_private(name)
            }
    return names


def _pytest_private_uses(tree, private_names: set[str]) -> list[tuple[int, str]]:
    """``(line, name)`` for every private pytest module imported and every private pytest
    name read or set on an object other than the module's own."""
    import ast

    own = _names_bound(tree)
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module or ""]
            if node.module in ("pytest", "pluggy"):
                found += [(line, a.name) for a in node.names if _is_private(a.name)]
        else:
            modules = []
        for module in modules:
            parts = module.split(".")
            if parts[0] in ("pytest", "pluggy", "_pytest") and any(map(_is_private, parts)):
                found.append((line, ".".join(parts[:2])))
        name = None
        if isinstance(node, ast.Attribute):
            name = node.attr
        elif (
            isinstance(node, ast.Call)
            and getattr(node.func, "id", None) in _NAME_CALLS
            and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant)
            and isinstance(node.args[1].value, str)
        ):
            name = node.args[1].value
        if name in private_names and name not in own:
            found.append((line, name))
    return found


def test_src_uses_no_private_pytest_names():
    """``src/`` imports no private pytest module and touches no private pytest attribute.

    pytest changes its private parts in any release (9.1 changed how fixtures are matched
    to nodes, 9.2 how a node's id is built), so TesterKit may rely only on what pytest's
    reference and how-to pages document. A private name is one that the installed pytest
    or pluggy defines with a leading underscore; a module's own names do not count.
    """
    import ast

    src = _REPO_ROOT / "src" / "testerkit"
    private_names = _pytest_private_names()
    offenders: list[str] = []
    for path in sorted(src.rglob("*.py")):
        rel = path.relative_to(src).as_posix()
        for line, name in _pytest_private_uses(ast.parse(path.read_text()), private_names):
            if (rel, name) not in _PYTEST_PRIVATE_ALLOWED:
                offenders.append(f"src/testerkit/{rel}:{line}  {name}")
    if offenders:
        pytest.fail(
            "These lines use a private part of pytest, which any pytest release may change. "
            "Use a hook or object from pytest's reference pages (if the name is this "
            "module's own and only shares a private pytest name, rename it):\n  "
            + "\n  ".join(offenders)
        )


def test_the_private_pytest_check_flags_each_kind_of_use():
    import ast

    source = textwrap.dedent(
        """
        import _pytest.fixtures
        from _pytest import nodes
        from pytest import _version
        from _pytest.assertion import rewrite

        class Mine:
            def __init__(self):
                self._own = 1

        def use(config, item, mine):
            config._inicache["x"] = True
            getattr(item, "_fixtureinfo")
            return mine._own, item.name
        """
    )
    found = _pytest_private_uses(ast.parse(source), {"_inicache", "_fixtureinfo", "_own"})
    assert sorted(name for _, name in found) == [
        "_fixtureinfo",
        "_inicache",
        "_pytest",
        "_pytest.assertion",
        "_pytest.fixtures",
        "_version",
    ]


def test_private_pytest_allow_list_has_no_stale_entries():
    import ast

    src = _REPO_ROOT / "src" / "testerkit"
    private_names = _pytest_private_names()
    stale = [
        (rel, name)
        for rel, name in _PYTEST_PRIVATE_ALLOWED
        if not (src / rel).exists()
        or name
        not in {
            n for _, n in _pytest_private_uses(ast.parse((src / rel).read_text()), private_names)
        }
    ]
    assert not stale, f"stale allow-list entries: {stale}"


# How many processes the suite's tests start, over every case. It only goes down: a process
# costs a second or more where a check inside a run that already exists costs almost nothing.
# Raised from 85 to 137 (owner, docs/48 2026-12-21, "B"): the stop tests of
# test_stop_waits_for_cleanup.py (Ctrl-C, SIGTERM, Ctrl-\\ and multi-site stops) need a real
# process each, because a stop ends its process; they start 52. 138: one launched xdist run that
# finishes, which no run already started covers. 136: the stop tests joined runs. 133: two pairs
# of server-compat hook runs became one each. It only goes down.
_PROCESS_STARTS = 133
_STARTERS = {"runpytest_subprocess", "Popen", "popen", "get_context"}


def _starts_process(call) -> bool:
    """*call* itself starts a process."""
    import ast

    func = call.func
    if isinstance(func, ast.Attribute):
        owner = func.value.id if isinstance(func.value, ast.Name) else ""
        return func.attr in _STARTERS or (owner == "subprocess" and func.attr != "CompletedProcess")
    return isinstance(func, ast.Name) and func.id in _STARTERS


def _cases(test) -> int:
    """How many times pytest runs *test*, as far as its ``parametrize`` lists are written out."""
    import ast

    cases = 1
    for mark in test.decorator_list:
        if (
            isinstance(mark, ast.Call)
            and isinstance(mark.func, ast.Attribute)
            and mark.func.attr == "parametrize"
            and len(mark.args) > 1
            and isinstance(mark.args[1], ast.List | ast.Tuple)
        ):
            cases *= len(mark.args[1].elts)
    return cases


def _is_shared_fixture(function) -> bool:
    """*function* is a fixture that runs once for a class, a file or the session."""
    import ast

    return any(
        isinstance(mark, ast.Call)
        and any(k.arg == "scope" and ast.unparse(k.value) != "'function'" for k in mark.keywords)
        for mark in function.decorator_list
    )


def _absolute(module: str, node) -> str:
    """The module an ``import from`` in *module* names, with its leading dots resolved."""
    if not node.level:
        return node.module or ""
    return ".".join([*module.split(".")[: -node.level], *filter(None, [node.module])])


def _process_starts(sources: dict[str, str]) -> dict[str, int]:
    """Processes started by each test file in *sources* (module name -> text).

    Counts the calls written in each test, in the helpers it calls and the fixtures it asks
    for, in its own file or imported from another test file, once per parametrized case.
    """
    import ast

    functions: dict[str, dict[str, ast.AST]] = {}
    imported: dict[str, dict[str, tuple[str, str]]] = {}
    # Parse only files that start a process or import from a test file; the rest start none.
    words = re.compile(r"subprocess|[Pp]open|get_context|from (tests)?\.")
    trees = {module: ast.parse(text) for module, text in sources.items() if words.search(text)}
    for module, tree in trees.items():
        functions[module] = {
            node.name: node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        }
        imported[module] = {
            alias.asname or alias.name: (source, alias.name)
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom)
            for source in [_absolute(module, node)]
            if source in trees
            for alias in node.names
        }
    known: dict[tuple[str, str], int] = {}
    shared: dict[tuple[str, str], int] = {}  # wider fixtures: counted once, not per test

    def starts(module: str, name: str) -> int:
        if name not in functions[module]:
            if name not in imported[module]:
                return 0
            module, name = imported[module][name]
            return starts(module, name)
        if (module, name) not in known:
            known[module, name] = 0  # a helper that calls itself counts once
            function: Any = functions[module][name]
            total = sum(starts(module, arg.arg) for arg in function.args.args)
            for node in ast.walk(function):
                if not isinstance(node, ast.Call):
                    continue
                if _starts_process(node):
                    total += 1
                elif isinstance(node.func, ast.Name):
                    total += starts(module, node.func.id)
                elif isinstance(node.func, ast.Attribute) and getattr(
                    node.func.value, "id", None
                ) in ("self", "cls"):
                    total += starts(module, node.func.attr)
            if _is_shared_fixture(function):
                shared[module, name], total = total, 0
            known[module, name] = total
        return known[module, name]

    per_test = {
        module: sum(
            starts(module, node.name) * _cases(node)
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name.startswith("test_")
        )
        for module, tree in trees.items()
    }
    for (module, _), count in shared.items():
        per_test[module] += count
    return per_test


def test_the_suite_starts_no_more_processes():
    """Adding tests must not add processes: they are what makes the suite slow."""
    starts = _process_starts(
        {
            ".".join(path.relative_to(_REPO_ROOT).with_suffix("").parts): path.read_text()
            for path in _TESTS_DIR.rglob("*.py")
            if "test_e2e" not in path.parts
        }
    )
    total = sum(starts.values())
    most = "\n".join(
        f"  {count:4} {module}"
        for module, count in sorted(starts.items(), key=lambda item: -item[1])[:10]
    )
    assert total <= _PROCESS_STARTS, (
        f"tests start {total} processes; the ceiling is {_PROCESS_STARTS}. Put the new cases in "
        "a run another test already starts, check them in this process, or remove another "
        f"process. Do not raise the ceiling. Files that start the most:\n{most}"
    )
    assert total == _PROCESS_STARTS, (
        f"tests now start {total} processes: lower _PROCESS_STARTS to {total} to keep the gain"
    )


def test_the_process_count_follows_helpers_imports_fixtures_and_cases():
    shared = "import subprocess\ndef run():\n    subprocess.run(['x'])\n"
    tests = textwrap.dedent(
        """
        from tests.shared import run as go
        import pytest

        def _twice(pytester):
            go()
            pytester.runpytest_subprocess()

        @pytest.fixture
        def server():
            return subprocess.Popen(["x"])

        @pytest.mark.parametrize("case", [1, 2, 3])
        def test_cases(case, pytester):
            _twice(pytester)

        @pytest.fixture(scope="module")
        def station():
            go()

        def test_fixture(server, station): ...

        def test_shared_fixture(station): ...

        def test_in_process(pytester):
            pytester.runpytest()
        """
    )
    assert _process_starts({"tests.shared": shared, "tests.test_x": tests}) == {
        "tests.shared": 0,
        "tests.test_x": 8,
    }


def _listening_sockets() -> int:
    """TCP sockets this process is listening on."""
    listening = {
        f"socket:[{fields[9]}]"
        for table in ("/proc/self/net/tcp", "/proc/self/net/tcp6")
        for fields in (line.split() for line in Path(table).read_text().splitlines()[1:])
        if fields[3] == "0A"
    }
    count = 0
    for fd in Path("/proc/self/fd").iterdir():
        try:
            count += os.readlink(fd) in listening
        except OSError:  # closed while listing (the fd that lists the folder)
            pass
    return count


@pytest.mark.skipif(sys.platform != "linux", reason="counts sockets through /proc")
def test_in_process_pytester_runs_leave_no_listening_socket(pytester: pytest.Pytester) -> None:
    """The suite's ``pytester`` runs in-process sessions without xdist (tests/conftest.py)."""
    pytester.makeini("[pytest]\nasyncio_default_fixture_loop_scope = function")
    pytester.makepyfile("def test_nothing(): pass")
    before = _listening_sockets()
    for _ in range(3):
        pytester.runpytest().assert_outcomes(passed=1)
    assert _listening_sockets() == before


# What answers a prompt, or bounds it: the calls, keywords and command words that show it.
_ANSWER_CALLS = {"type", "offer", "offer_answer", "answer_in_background"}
_PATCH_CALLS = {"delenv", "setenv", "pop"}


def _turns_ci_off(node: ast.AST) -> bool:
    """Whether *node* opts out of ``CI``: the fixture by name, or ``CI`` removed or set to
    anything but a constant that reads as on."""
    if isinstance(node, ast.arg):
        return node.arg == "prompts_may_wait"
    if isinstance(node, ast.Delete):
        return any(
            isinstance(t, ast.Subscript) and getattr(t.slice, "value", None) == "CI"
            for t in node.targets
        )
    if not isinstance(node, ast.Call):
        return False
    name = getattr(node.func, "attr", getattr(node.func, "id", None))
    words = [a.value if isinstance(a, ast.Constant) else None for a in node.args]
    if name == "usefixtures":
        return "prompts_may_wait" in words
    if name not in _PATCH_CALLS or words[:1] != ["CI"]:
        return False
    return name != "setenv" or words[1:2] not in (["true"], ["1"])


def _answers_or_bounds(node: ast.AST) -> bool:
    """Whether *node* answers a prompt (a handler, typed text, an offer through the event
    log, ``testerkit prompts answer``) or gives one a timeout."""
    if isinstance(node, ast.Constant):
        return isinstance(node.value, str) and (
            "timeout_seconds" in node.value or "answer_in_background(" in node.value
        )
    if isinstance(node, ast.List):
        words = [getattr(e, "value", None) for e in node.elts]
        return words[:2] == ["prompts", "answer"]
    if not isinstance(node, ast.Call):
        return False
    name = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
    if name == "prompts_tool":  # the MCP tool; "answer" is its answering action
        return any(getattr(a, "value", None) == "answer" for a in node.args)
    if name == "set_prompt_handler":
        return any(getattr(a, "value", a) is not None for a in node.args)
    if any(k.arg in ("input", "timeout_seconds") for k in node.keywords):
        return True
    if name == "write":  # typed into a pseudo-terminal
        return getattr(getattr(node.func, "value", None), "id", None) == "os"
    return name in _ANSWER_CALLS and (isinstance(node.func, ast.Attribute) or name != "type")


def _waits_without_answer(source: str) -> list[str]:
    """The tests in *source* that opt out of ``CI`` with nothing that answers or bounds the
    prompt. A test is read with its decorators, its class's, the module's ``pytestmark``, and
    every function, fixture, method and module value of the same file that it names."""
    tree = ast.parse(source)
    named: dict[str, list[ast.AST]] = {}
    marks: list[ast.AST] = []
    tests: list[tuple[str, ast.AST, list[ast.AST]]] = []

    def collect(body: list[ast.stmt], prefix: str, outer: list[ast.AST]) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                collect(node.body, f"{prefix}{node.name}.", outer + list(node.decorator_list))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                named.setdefault(node.name, []).append(node)
                if node.name.startswith("test_"):
                    tests.append((prefix + node.name, node, outer))
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        named.setdefault(target.id, []).append(node.value)
                        if target.id == "pytestmark":
                            marks.append(node.value)

    collect(tree.body, "", [])
    found: list[str] = []
    for name, test, outer in tests:
        todo, seen, opted_out, answered = [test, *outer, *marks], set(), False, False
        while todo:
            for node in ast.walk(todo.pop()):
                opted_out = opted_out or _turns_ci_off(node)
                answered = answered or _answers_or_bounds(node)
                used = (
                    node.arg
                    if isinstance(node, ast.arg)
                    else node.id
                    if isinstance(node, ast.Name)
                    else node.attr
                    if isinstance(node, ast.Attribute)
                    else None
                )
                if used in named and used not in seen:
                    seen.add(used)
                    todo += named[used]
        if opted_out and not answered:
            found.append(name)
    return found


def test_a_test_that_lets_a_prompt_wait_answers_it_or_bounds_it():
    """Every test runs under ``CI``, so a prompt nobody answers fails at once. One that turns
    ``CI`` off (``prompts_may_wait``) must answer the prompt or give it a timeout.

    The check reads the source, so it can miss a wait: it sees that an answer or a timeout is
    there, not that each prompt of the test gets one; it does not follow helpers or fixtures
    from another file; and it does not see ``CI`` left out of an environment built by hand, or
    removed by a name held in a variable. The per-test time limit (``tests/conftest.py``)
    ends what gets past it.
    """
    offenders = [
        f"{path.relative_to(_REPO_ROOT)}::{name}"
        for path in _iter_test_files()
        for name in _waits_without_answer(path.read_text())
    ]
    assert not offenders, (
        "these tests let a prompt wait with nothing to answer it; install a prompt handler, "
        "type an answer, offer one through the event log, or give the prompt a "
        "timeout_seconds:\n  " + "\n  ".join(offenders)
    )


def test_an_xdist_run_does_not_replace_a_dead_worker():
    """A replacement for a worker that died on the last test is never given work, and the run
    waits for ever holding the machine-wide lock (``tests/conftest.py``)."""

    def restarts(**options: Any) -> Any:
        config: Any = SimpleNamespace(option=SimpleNamespace(**options))
        _end_the_run_when_a_worker_dies(config)
        return getattr(config.option, "maxworkerrestart", "no xdist")

    assert restarts(numprocesses=4, maxworkerrestart=None) == "0"
    assert restarts(numprocesses=4, maxworkerrestart="2") == "2"  # asked for on the command line
    assert restarts(numprocesses=None, maxworkerrestart=None) is None
    assert restarts() == "no xdist"  # -p no:xdist


def test_the_waiting_check_flags_a_prompt_nobody_answers():
    source = textwrap.dedent(
        """
        import pytest

        def type_it(terminal):
            terminal.type("1\\n")

        @pytest.fixture
        def no_ci(monkeypatch):
            monkeypatch.delenv("CI")

        @pytest.mark.usefixtures("prompts_may_wait")
        def test_by_mark():
            ask(PromptConfig(message="Go?"))

        def test_by_argument(prompts_may_wait):
            ask(PromptConfig(message="Go?"))

        def test_by_fixture(no_ci):
            ask(PromptConfig(message="Go?"))

        def test_by_an_off_value(monkeypatch):
            monkeypatch.setenv("CI", "0")

        def test_a_cleared_handler_is_not_one(prompts_may_wait):
            set_prompt_handler(None)

        def test_typed(prompts_may_wait, terminal):
            type_it(terminal)

        def test_bounded(prompts_may_wait):
            ask(PromptConfig(message="Go?", timeout_seconds=1))

        def test_under_ci(monkeypatch):
            monkeypatch.setenv("CI", "true")
            ask(PromptConfig(message="Go?"))
        """
    )
    assert _waits_without_answer(source) == [
        "test_by_mark",
        "test_by_argument",
        "test_by_fixture",
        "test_by_an_off_value",
        "test_a_cleared_handler_is_not_one",
    ]
