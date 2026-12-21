"""A new runs index records ``derivation_fingerprint`` in ``_index_meta`` (decision 181).

The key hashes what decides the stored values (ingest SQL, ``DERIVATION_VERSION``, adapter keys,
schema whitelist) and not the table or view shape, so a later release can tell whether an old
index holds the values a new build would compute.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.data import _runs_duckdb_daemon as daemon


def _meta(index_path: Path) -> dict[str, str]:
    conn, _fresh = daemon._open_index(index_path)
    try:
        return daemon._read_index_meta(conn)
    finally:
        conn.close()


def test_new_index_records_derivation_fingerprint(tmp_path: Path) -> None:
    meta = _meta(tmp_path / "_index.test.duckdb")
    assert meta["derivation_fingerprint"] == daemon._derivation_fingerprint()
    assert len(meta["derivation_fingerprint"]) == 64
    assert meta["derivation_fingerprint"] != meta["projection_fingerprint"]


def test_derivation_fingerprint_follows_ingest_sql_and_version_not_shape(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = daemon._derivation_fingerprint()
    monkeypatch.setattr(daemon, "DERIVATION_VERSION", daemon.DERIVATION_VERSION + 1)
    assert daemon._derivation_fingerprint() != before
    monkeypatch.undo()
    original = daemon._instrument_unnest_insert
    monkeypatch.setattr(
        daemon,
        "_instrument_unnest_insert",
        lambda src, *, file_path_expr: original(src, file_path_expr=file_path_expr).replace(
            "i.mocked", "NOT i.mocked"
        ),
    )
    assert daemon._derivation_fingerprint() != before


def test_derivation_fingerprint_ignores_view_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    before = daemon._derivation_fingerprint()
    original = daemon._create_views

    def with_extra_view(conn):  # type: ignore[no-untyped-def]
        original(conn)
        conn.execute("CREATE OR REPLACE VIEW _extra_probe AS SELECT 1 AS x")

    monkeypatch.setattr(daemon, "_create_views", with_extra_view)
    assert daemon._projection_fingerprint() != daemon._derivation_fingerprint()
    assert daemon._derivation_fingerprint() == before
