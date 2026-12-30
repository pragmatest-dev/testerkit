"""The runs-index fingerprint covers how index VALUES are computed (decision 166).

* Changing any ingest SQL template, or ``DERIVATION_VERSION``, changes the fingerprint.
* Golden corpus: a fixed set of run files is ingested and every materialized table plus the
  ledger is dumped canonically and hashed. The hash is recorded with the fingerprint in
  ``golden/derivation/expected.json``. Rows that change while the fingerprint does not mean a
  change to ingest that the fingerprint cannot see: bump ``DERIVATION_VERSION``.

Regenerate the record after an intended change: ``TESTERKIT_UPDATE_GOLDEN=1 pytest <this file>``.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from testerkit.data import _runs_duckdb_daemon as daemon

_CORPUS = Path(__file__).parent / "golden" / "derivation"
_EXPECTED = _CORPUS / "expected.json"

# Ledger columns that vary run to run (file times, attempt clocks); the rest are values.
_VOLATILE_LEDGER = {"mtime", "last_attempted_at", "next_retry_at", "size"}


@pytest.fixture
def conn() -> Iterator[duckdb.DuckDBPyConnection]:
    c = duckdb.connect(":memory:")
    c.execute("SET TimeZone='UTC'")
    daemon._ensure_schema(c)
    daemon._create_inflight_tables(c)
    daemon._create_views(c)
    yield c
    c.close()


# ── The fingerprint covers the ingest SQL ────────────────────────────────────


def test_the_ingest_templates_cover_every_materialized_table() -> None:
    inserted = {sql.split()[2] for sql in daemon._ingest_sql_templates()}
    assert inserted == {
        "runs_materialized",
        "steps_materialized",
        "vectors_materialized",
        "measurement_stats_materialized",
        "measurements_materialized",
        "inputs_materialized",
        "outputs_materialized",
        "instruments_materialized",
        "measurement_io_schema_materialized",
        "measurement_refs_materialized",
    }


def test_the_templates_hold_no_file_path() -> None:
    assert all(str(_CORPUS) not in sql for sql in daemon._ingest_sql_templates())


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("_WORST_STEP_OUTCOME_EXPR", "WHEN 'aborted' THEN 7", "WHEN 'aborted' THEN 8"),
        ("_DURATION_S_EXPR", "END, 6", "END, 5"),
    ],
)
def test_changing_a_shared_value_expression_changes_the_fingerprint(
    monkeypatch: pytest.MonkeyPatch, name: str, old: str, new: str
) -> None:
    before = daemon._projection_fingerprint()
    value = getattr(daemon, name)
    assert old in value
    monkeypatch.setattr(daemon, name, value.replace(old, old.replace(" ", "\n    ")))
    # re-indenting the SQL is not a change
    assert daemon._projection_fingerprint() == before
    monkeypatch.setattr(daemon, name, value.replace(old, new))
    assert daemon._projection_fingerprint() != before


def test_changing_a_template_builder_changes_the_fingerprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = daemon._projection_fingerprint()
    original = daemon._measurement_unnest_insert
    monkeypatch.setattr(
        daemon,
        "_measurement_unnest_insert",
        lambda src, *, file_path_expr: original(src, file_path_expr=file_path_expr).replace(
            "COALESCE(v.step_retry, 0)", "COALESCE(v.step_retry, 1)"
        ),
    )
    assert daemon._projection_fingerprint() != before


def test_changing_the_instrument_template_changes_the_fingerprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = daemon._projection_fingerprint()
    original = daemon._instrument_unnest_insert
    monkeypatch.setattr(
        daemon,
        "_instrument_unnest_insert",
        lambda src, *, file_path_expr: original(src, file_path_expr=file_path_expr).replace(
            "i.mocked", "NOT i.mocked"
        ),
    )
    assert daemon._projection_fingerprint() != before


def test_bumping_derivation_version_changes_the_fingerprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = daemon._projection_fingerprint()
    monkeypatch.setattr(daemon, "DERIVATION_VERSION", daemon.DERIVATION_VERSION + 1)
    assert daemon._projection_fingerprint() != before


# ── Golden corpus ────────────────────────────────────────────────────────────


def _corpus_files() -> list[Path]:
    return sorted(_CORPUS.rglob("*.parquet"))


def _render(value: object) -> str:
    """One cell as stable text. Timestamps are rendered as UTC ISO-8601 (instant and
    microseconds, explicit +00:00) rather than ``repr``: the Python client's repr of a
    timestamptz changed between DuckDB versions (``tzinfo=<UTC>`` in 1.5, a
    ``zoneinfo.ZoneInfo`` in 2.0), which moved the hash without any value changing."""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(UTC)
        else:
            value = value.replace(tzinfo=UTC)
        return repr(value.isoformat(timespec="microseconds"))
    return repr(value)


def _canonical_dump(conn: duckdb.DuckDBPyConnection) -> str:
    """Every materialized table and the ledger as sorted, stable text (corpus paths made
    relative, volatile ledger columns left out)."""
    tables = [
        row[0]
        for row in conn.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = 'main' AND table_type = 'BASE TABLE' "
            "AND (table_name LIKE '%\\_materialized' ESCAPE '\\' OR table_name = '_ingested') "
            "ORDER BY table_name"
        ).fetchall()
    ]
    lines: list[str] = []
    for table in tables:
        cur = conn.execute(f"SELECT * FROM {table}")
        cols = [d[0] for d in cur.description]
        keep = [
            i for i, c in enumerate(cols) if not (table == "_ingested" and c in _VOLATILE_LEDGER)
        ]
        rows = sorted(
            "|".join(_render(row[i]) for i in keep).replace(str(_CORPUS), "<corpus>")
            for row in cur.fetchall()
        )
        lines.append(f"## {table} ({', '.join(cols[i] for i in keep)}) rows={len(rows)}")
        lines.extend(rows)
    return "\n".join(lines)


def _ingest_corpus(conn: duckdb.DuckDBPyConnection) -> None:
    paths = _corpus_files()
    assert len(paths) == 3
    batch = [(str(p), p.stat().st_mtime, p.stat().st_size, p.stat()) for p in paths]
    daemon._ingest_file_batch(conn, batch, collect_run_ids=False)


def test_golden_corpus_rows_match_the_recorded_hash(conn: duckdb.DuckDBPyConnection) -> None:
    _ingest_corpus(conn)
    dump = _canonical_dump(conn)
    assert "status" in dump and dump.count("'ok'") == 3, "the corpus did not ingest cleanly"
    actual = {
        "fingerprint": daemon._projection_fingerprint(),
        "tables_sha256": hashlib.sha256(dump.encode()).hexdigest(),
    }
    if os.environ.get("TESTERKIT_UPDATE_GOLDEN") == "1":
        _EXPECTED.write_text(json.dumps(actual, indent=2) + "\n")
    expected = json.loads(_EXPECTED.read_text())
    rows_changed = actual["tables_sha256"] != expected["tables_sha256"]
    fp_changed = actual["fingerprint"] != expected["fingerprint"]
    update = "If the change is intended, re-record with TESTERKIT_UPDATE_GOLDEN=1."
    if rows_changed and not fp_changed:
        pytest.fail(
            "Index rows changed but the fingerprint didn't: existing indexes would silently "
            f"keep the old values. Bump DERIVATION_VERSION in _runs_duckdb_daemon.py. {update}"
        )
    if rows_changed:
        pytest.fail(f"Index rows and the fingerprint both changed (as they should). {update}")
    if fp_changed:
        pytest.fail(f"The fingerprint changed but the rows did not. {update}")


@pytest.mark.skip(reason="pending: copy-seed (seeding a new index from an old one) is not built")
def test_a_copy_seeded_index_equals_a_fresh_build() -> None:
    """Pending decision 166's equivalence test: seed an index from the previous one, then
    compare its canonical dump with a fresh build of the same files."""
