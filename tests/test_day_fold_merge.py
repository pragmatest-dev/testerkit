"""D28 P1b — the combined day-fold MERGE builder.

One constant-false MERGE per tick folds a list of distinct (org, day) pairs into the day table.
The BigQuery text is checked as text (stand-alone `day IN`, `org_id IN` and exact pairs, one
shared scope text used three times); its meaning is checked by running the same scope and the
DuckDB-dialect fold (the statement's USING query) in DuckDB: a delete of the scope, then an
insert of the fold, which is what the MERGE does in one statement. Pure DuckDB, no daemon.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import duckdb
import pyarrow as pa
import pytest

from testerkit.data import read_models
from tests.test_read_models import _ARROW_TYPES, _Meas, _summary

_COLUMNS = ("org_id", *(name for name, _ in read_models.MEASUREMENTS_DAY_SUMMARY_COLUMNS))
_D1, _D2, _D3 = date(2026, 9, 24), date(2026, 9, 25), date(2026, 9, 26)


def _merge(pairs: list[tuple[str, date]], **kw: Any) -> str:
    return read_models.measurements_day_summary_merge_bigquery(
        day_table=kw.pop("day_table", "proj.ds.day_table__ab12cd34"),
        new_rows_sql=kw.pop("new_rows_sql", "SELECT * FROM `proj.ds.run_summary__ab12cd34`"),
        pairs=pairs,
    )


# -- the BigQuery text ---------------------------------------------------------------------


def test_merge_is_constant_false_with_one_shared_scope_used_three_times() -> None:
    pairs = [("org_a", _D2), ("org_b", _D1), ("org_b", _D3)]
    sql = _merge(pairs)
    assert sql.lstrip().startswith("MERGE `proj.ds.day_table__ab12cd34` AS T")
    assert "ON FALSE" in sql
    assert "THEN DELETE" in sql and "WHEN NOT MATCHED THEN INSERT" in sql
    scope = read_models._day_fold_scope(pairs)
    # Stand-alone partition filter, org list on the first cluster column, then the exact pairs.
    assert scope.startswith("day IN (DATE '2026-09-24', DATE '2026-09-25', DATE '2026-09-26')")
    assert "AND org_id IN ('org_a', 'org_b')" in scope
    assert (
        "((org_id = 'org_a' AND day = DATE '2026-09-25')"
        " OR (org_id = 'org_b' AND day = DATE '2026-09-24')"
        " OR (org_id = 'org_b' AND day = DATE '2026-09-26'))"
    ) in scope
    # The same text: the existing-rows branch and the staged branch (which carries the org
    # scope too), and, qualified by the target alias, the delete predicate.
    assert sql.count(scope) == 2
    assert (
        f"WHEN NOT MATCHED BY SOURCE AND {read_models._day_fold_scope(pairs, 'T.')} THEN DELETE"
        in sql
    )
    staged_branch = sql.split("FROM (SELECT * FROM `proj.ds.run_summary__ab12cd34`) AS new_rows")[1]
    assert staged_branch.lstrip().startswith(f"WHERE {scope}")
    assert "`rows`" not in sql and " rows" not in sql


def test_merge_is_independent_of_the_order_of_the_pairs() -> None:
    a = [("org_a", _D2), ("org_b", _D1)]
    assert _merge(a) == _merge(list(reversed(a)))


def test_merge_refuses_an_empty_or_duplicate_pair_list() -> None:
    with pytest.raises(ValueError, match="at least one"):
        _merge([])
    with pytest.raises(ValueError, match="duplicate"):
        _merge([("org_a", _D1), ("org_a", _D1)])


def test_merge_escapes_org_and_rejects_a_bad_table_name() -> None:
    sql = read_models.measurements_day_summary_merge_bigquery(
        day_table="p.d.t", new_rows_sql="SELECT 1", pairs=[("o'rg\\x", _D3)]
    )
    assert "org_id = 'o\\'rg\\\\x'" in sql
    with pytest.raises(ValueError, match="day_table"):
        read_models.measurements_day_summary_merge_bigquery(
            day_table="p.d.t` ; DROP TABLE x --", new_rows_sql="SELECT 1", pairs=[("acme", _D3)]
        )


def test_merge_at_the_pair_cap_with_uuid_org_ids_fits_the_query_text_limit() -> None:
    orgs = [str(uuid4()) for _ in range(500)]
    days = [date(2026, 9, 20 + i) for i in range(5)]
    pairs = [(org, day) for org in orgs for day in days]
    assert len(pairs) == 2_500
    assert len(_merge(pairs).encode()) < 1_000_000  # BigQuery: 1 MB unresolved query text


# -- the meaning, run in DuckDB -------------------------------------------------------------


def _staged(tmp_path: Path, spec: list[tuple[str, date, float]]) -> pa.Table:
    """Per-run summary rows, one run per (org, day, value), each tagged with its org."""
    rows: list[dict[str, Any]] = []
    for org, day, value in spec:
        started = datetime(day.year, day.month, day.day, 12, tzinfo=UTC)
        (row,) = _summary(tmp_path, [_Meas(value=value, inputs={"vin": 5.0})], started=started)
        rows.append({"org_id": org, **row.model_dump()})
    columns = (("org_id", "STRING"), *read_models.MEASUREMENTS_RUN_SUMMARY_COLUMNS)
    schema = pa.schema([(name, _ARROW_TYPES[kind]) for name, kind in columns])
    return pa.Table.from_pylist(rows, schema=schema)


def _day_rows(con: duckdb.DuckDBPyConnection, where: str = "TRUE") -> list[dict[str, Any]]:
    cursor = con.execute(f"SELECT * FROM day_table WHERE {where} ORDER BY org_id, day, n, mean")
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def _seed(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    """A day table that already holds org_a/org_b/org_c on days 1-3 (one run each, value 10)."""
    con = duckdb.connect()
    con.execute("SET TimeZone='America/Denver'")
    seed = [(o, d, 10.0) for o in ("org_a", "org_b", "org_c") for d in (_D1, _D2, _D3)]
    con.register("seed_rows", _staged(tmp_path, seed))
    folded = read_models._fold_select(
        "(SELECT * FROM seed_rows)", ("org_id", *read_models._DAY_KEY), "duckdb"
    )
    con.execute(f"CREATE TABLE day_table AS SELECT {', '.join(_COLUMNS)} FROM ({folded})")
    return con


def _apply(con: duckdb.DuckDBPyConnection, pairs: list[tuple[str, date]], staged: pa.Table) -> None:
    """The MERGE's effect: delete the scope from the day table and insert the fold of its
    existing rows in scope and the staged rows in scope."""
    con.register("staged_rows", staged)
    folded = read_models._day_fold_select(
        day_table="day_table",
        new_rows_sql="SELECT * FROM staged_rows",
        pairs=pairs,
        dialect="duckdb",
    )
    con.execute(f"CREATE TEMP TABLE folded AS SELECT {', '.join(_COLUMNS)} FROM ({folded})")
    con.execute(f"DELETE FROM day_table WHERE {read_models._day_fold_scope(pairs)}")
    con.execute(f"INSERT INTO day_table SELECT {', '.join(_COLUMNS)} FROM folded")


def _per_pair_recompute(
    con: duckdb.DuckDBPyConnection,
    before: list[dict[str, Any]],
    pair: tuple[str, date],
    staged: pa.Table,
) -> list[dict[str, Any]]:
    """The expected rows of one org-day: its rows before, folded with its staged rows."""
    org, day = pair
    scratch = duckdb.connect()
    try:
        scratch.register("staged_rows", staged)
        columns = (("org_id", "STRING"), *read_models.MEASUREMENTS_DAY_SUMMARY_COLUMNS)
        schema = pa.schema([(name, _ARROW_TYPES[kind]) for name, kind in columns])
        existing = pa.Table.from_pylist(
            [r for r in before if (r["org_id"], r["day"]) == (org, day)], schema=schema
        )
        scratch.register("existing_rows", existing)
        cols = ", ".join(_COLUMNS)
        union = (
            f"(SELECT {cols} FROM existing_rows UNION ALL SELECT {cols} FROM staged_rows "
            f"WHERE org_id = '{org}' AND day = DATE '{day.isoformat()}')"
        )
        folded = read_models._fold_select(union, ("org_id", *read_models._DAY_KEY), "duckdb")
        cursor = scratch.execute(f"SELECT {cols} FROM ({folded}) ORDER BY org_id, day, n, mean")
        names = [d[0] for d in cursor.description]
        return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
    finally:
        scratch.close()


def _assert_rows_equal(got: list[dict[str, Any]], want: list[dict[str, Any]]) -> None:
    assert len(got) == len(want)
    for g, w in zip(got, want, strict=True):
        for key, value in w.items():
            if isinstance(value, float):
                assert g[key] == pytest.approx(value, rel=1e-12, abs=1e-12), key
            else:
                assert g[key] == value, key


def test_multi_pair_merge_equals_per_pair_recompute_and_leaves_the_rest_untouched(
    tmp_path: Path,
) -> None:
    con = _seed(tmp_path)
    before = _day_rows(con)
    pairs = [("org_a", _D2), ("org_b", _D1), ("org_b", _D3)]
    staged = _staged(
        tmp_path,
        [
            ("org_a", _D2, 20.0),
            ("org_a", _D2, 30.0),
            ("org_b", _D1, 40.0),
            ("org_b", _D3, 50.0),
            # Not in the pair list: the same org on a day not paired with it, the same day
            # for an org not paired with it (the cross product), and an org not in the list.
            ("org_a", _D1, 99.0),
            ("org_b", _D2, 99.0),
            ("org_c", _D2, 99.0),
            ("org_z", _D2, 99.0),
        ],
    )
    _apply(con, pairs, staged)
    after = _day_rows(con)

    for pair in pairs:
        _assert_rows_equal(
            _day_rows(con, f"org_id = '{pair[0]}' AND day = DATE '{pair[1].isoformat()}'"),
            _per_pair_recompute(con, before, pair, staged),
        )
    # Every org-day outside the list is exactly as before (staged rows for them are ignored,
    # and org_z, absent from the table, did not appear).
    untouched = lambda rows: [r for r in rows if (r["org_id"], r["day"]) not in set(pairs)]  # noqa: E731
    assert untouched(after) == untouched(before)
    assert "org_z" not in {r["org_id"] for r in after}
    # And it folded: org_a/_D2 holds the old run (10) plus 20 and 30.
    (cell,) = _day_rows(con, "org_id = 'org_a' AND day = DATE '2026-09-25'")
    assert (cell["n"], cell["mean"], cell["vmin"], cell["vmax"]) == (3, 20.0, 10.0, 30.0)


def test_a_one_pair_list_is_the_old_single_org_day_fold(tmp_path: Path) -> None:
    """The one builder with a list of one does what the single-pair builder did: replace one
    org-day with fold(its existing rows ∪ its new rows), and nothing else."""
    con = _seed(tmp_path)
    before = _day_rows(con)
    staged = _staged(tmp_path, [("org_b", _D2, 70.0), ("org_b", _D3, 99.0), ("org_a", _D2, 99.0)])
    _apply(con, [("org_b", _D2)], staged)
    after = _day_rows(con)
    _assert_rows_equal(
        _day_rows(con, "org_id = 'org_b' AND day = DATE '2026-09-25'"),
        _per_pair_recompute(con, before, ("org_b", _D2), staged),
    )
    assert [r for r in after if (r["org_id"], r["day"]) != ("org_b", _D2)] == [
        r for r in before if (r["org_id"], r["day"]) != ("org_b", _D2)
    ]
    # The text of a one-pair list carries exactly the old statement's conjuncts.
    scope = read_models._day_fold_scope([("org_b", _D2)])
    assert "org_id = 'org_b' AND day = DATE '2026-09-25'" in scope
