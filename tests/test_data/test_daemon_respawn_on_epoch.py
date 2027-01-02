"""A daemon whose identity predates the schema epoch bump is replaced.

Pure reuse-decision checks: each manager is constructed and asked
``_can_reuse`` with the identity a daemon started before the bump left in its
state file. No daemon is spawned.
"""

from __future__ import annotations

import json
import logging
import os
import warnings
from pathlib import Path

import psutil
import pytest

from testerkit.data import _duckdb_daemon, _runs_duckdb_daemon, schema_versions
from testerkit.data._daemon_lifecycle import DaemonManager, _installed_version
from testerkit.data.backends.parquet import _build_parquet_metadata
from testerkit.data.channels.flight_manager import FlightDaemonManager
from testerkit.data.duckdb_manager import DuckDBDaemonManager
from testerkit.data.files.catalog_manager import FilesCatalogManager
from testerkit.data.runs_duckdb_manager import RunsDuckDBManager
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore


@pytest.mark.parametrize(
    ("manager_cls", "stores"),
    [
        (RunsDuckDBManager, [SchemaStore.RUNS]),
        (DuckDBDaemonManager, [SchemaStore.EVENT_CATALOG]),
        (DuckDBDaemonManager, [SchemaStore.EVENTS_ENVELOPE]),
    ],
)
def test_fingerprint_managers_replace_a_daemon_from_another_epoch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    manager_cls: type[DaemonManager],
    stores: list[SchemaStore],
) -> None:
    # Runs and events key reuse on a projection fingerprint that folds in the schema
    # whitelist of each store they read. A daemon started under another stamp must be
    # replaced: change the stamp the fingerprint is computed from and the identity the
    # daemon left behind no longer matches.
    manager = manager_cls(tmp_path)
    before = manager._daemon_identity()
    assert manager._can_reuse(before) is True
    for store in stores:
        monkeypatch.setitem(schema_versions.KNOWN_SCHEMA_VERSIONS, store, frozenset({"0.1"}))
    assert manager._can_reuse(before) is False


def test_events_fingerprint_forks_on_the_catalog_and_envelope_stamps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current = _duckdb_daemon._projection_fingerprint()
    monkeypatch.setitem(
        schema_versions.KNOWN_SCHEMA_VERSIONS, SchemaStore.EVENT_CATALOG, frozenset({"0.1"})
    )
    after_catalog = _duckdb_daemon._projection_fingerprint()
    assert after_catalog != current
    monkeypatch.setitem(
        schema_versions.KNOWN_SCHEMA_VERSIONS, SchemaStore.EVENTS_ENVELOPE, frozenset({"0.1"})
    )
    assert _duckdb_daemon._projection_fingerprint() not in (current, after_catalog)


@pytest.mark.parametrize(
    ("manager_cls", "store"),
    [
        (FlightDaemonManager, SchemaStore.CHANNELS),
        (FilesCatalogManager, SchemaStore.FILES),
    ],
)
def test_version_ratchet_managers_replace_a_pre_bump_daemon(
    tmp_path: Path, manager_cls: type[DaemonManager], store: SchemaStore
) -> None:
    manager = manager_cls(tmp_path)
    current = manager._daemon_identity()
    assert current["schema_version"] == CURRENT_SCHEMA_VERSION[store]
    assert manager._can_reuse(current) is True

    # Same testerkit version, stamp from the previous epoch: replaced.
    assert manager._can_reuse({**current, "schema_version": "0.1"}) is False
    # A daemon started before the stamp was part of the identity: replaced.
    assert manager._can_reuse({"testerkit_version": _installed_version()}) is False
    # The version ratchet still applies: an older daemon on the right stamp is replaced.
    assert manager._can_reuse({**current, "testerkit_version": "0.0.1"}) is False


def test_a_fresh_run_is_stamped_with_the_current_epoch() -> None:
    assert _build_parquet_metadata()[b"schema_version"] == b"0.3"


def test_runs_fingerprint_forks_on_the_schema_stamp(monkeypatch: pytest.MonkeyPatch) -> None:
    # The derived index file is named by this fingerprint, so a stamp change
    # opens a new index file and leaves the old one alone.
    current = _runs_duckdb_daemon._projection_fingerprint()
    monkeypatch.setitem(schema_versions.KNOWN_SCHEMA_VERSIONS, SchemaStore.RUNS, frozenset({"0.1"}))
    assert _runs_duckdb_daemon._projection_fingerprint() != current


def test_replacing_an_incompatible_daemon_is_logged_not_warned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # After an upgrade the running daemon is from the old version. Replacing it is expected,
    # so it is a log line: a warning becomes an error under ``filterwarnings = error`` and
    # would stop the run before its first test. No daemon is spawned.
    manager = RunsDuckDBManager(tmp_path)
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / manager._state_name).write_text(json.dumps({"pid": os.getpid(), "refs": []}))
    killed: list[int] = []
    monkeypatch.setattr(manager, "_can_reuse", lambda _state: False)
    monkeypatch.setattr(manager, "_kill_daemon", lambda service: killed.append(service.pid))
    command = ["testerkit.data._runs_duckdb_daemon", str(tmp_path)]
    monkeypatch.setattr(psutil.Process, "cmdline", lambda self: command)
    monkeypatch.setattr(manager, "_spawn", lambda: None)
    monkeypatch.setattr(manager, "_read_pid", lambda: 4242)
    monkeypatch.setattr(manager, "_post_spawn_state", lambda: {})
    monkeypatch.setattr(manager, "_register_cleanup", lambda: None)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with caplog.at_level(logging.WARNING, logger="testerkit.data._daemon_lifecycle"):
            manager.acquire()
    assert killed == [os.getpid()]
    assert "Restarting RunsDuckDBManager service" in caplog.text


def test_a_channels_daemon_that_does_not_read_our_queries_is_replaced(tmp_path: Path) -> None:
    # Two checkouts of one version and schema: the older daemon ignores `sample_count`.
    manager = FlightDaemonManager(tmp_path)
    current = manager._daemon_identity()
    before = {k: v for k, v in current.items() if k != "query_format"}
    assert manager._can_reuse(before) is False
    # A daemon that reads more is shared.
    assert manager._can_reuse({**current, "query_format": current["query_format"] + 1}) is True
