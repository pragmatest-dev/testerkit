"""A daemon whose identity predates the schema epoch bump is replaced.

Pure reuse-decision checks: each manager is constructed and asked
``_can_reuse`` with the identity a daemon started before the bump left in its
state file. No daemon is spawned.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.data import _runs_duckdb_daemon, schema_versions
from testerkit.data._daemon_lifecycle import DaemonManager, _installed_version
from testerkit.data.backends.parquet import _build_parquet_metadata
from testerkit.data.channels.flight_manager import FlightDaemonManager
from testerkit.data.duckdb_manager import DuckDBDaemonManager
from testerkit.data.files.catalog_manager import FilesCatalogManager
from testerkit.data.runs_duckdb_manager import RunsDuckDBManager
from testerkit.data.schema_versions import CURRENT_SCHEMA_VERSION, SchemaStore


def test_fingerprint_managers_replace_a_pre_bump_daemon(tmp_path: Path) -> None:
    # Runs and events key reuse on a projection fingerprint that folds in the
    # schema whitelist; a daemon from before the bump carries another fingerprint.
    for manager in (RunsDuckDBManager(tmp_path), DuckDBDaemonManager(tmp_path)):
        current = manager._daemon_identity()
        assert manager._can_reuse(current) is True
        assert manager._can_reuse({**current, "fingerprint": "pre-bump0000"}) is False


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
    assert _build_parquet_metadata()[b"schema_version"] == b"0.2"


def test_runs_fingerprint_forks_on_the_schema_stamp(monkeypatch: pytest.MonkeyPatch) -> None:
    # The derived index file is named by this fingerprint, so a stamp change
    # opens a new index file and leaves the old one alone.
    current = _runs_duckdb_daemon._projection_fingerprint()
    monkeypatch.setitem(schema_versions.KNOWN_SCHEMA_VERSIONS, SchemaStore.RUNS, frozenset({"0.1"}))
    assert _runs_duckdb_daemon._projection_fingerprint() != current
