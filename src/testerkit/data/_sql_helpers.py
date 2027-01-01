"""Shared SQL helpers for DuckDB query construction."""

from __future__ import annotations

from collections.abc import Callable

from testerkit.data.run_counts import counts_sql

_ESCAPE = "\\"
_WILDCARD_CHARS = frozenset({"*", "?"})


def older_than(time_column: str, key_column: str, time: str | None, key: str) -> str:
    """The rows that come after ``(time, key)`` in a list ordered
    ``time_column DESC NULLS LAST, key_column DESC``."""
    value = f"'{sql_escape(key)}'"
    if time is None:
        return f"({time_column} IS NULL AND {key_column} < {value})"
    at = f"'{sql_escape(time)}'"
    return (
        f"({time_column} < {at} OR ({time_column} = {at} AND {key_column} < {value}) "
        f"OR {time_column} IS NULL)"
    )


def sql_escape(value: str) -> str:
    """Escape single quotes in SQL string literals."""
    return value.replace("'", "''")


def json_kind_sql(column: str) -> str:
    """Whether *column*, a ``value_type``, names a value saved as JSON text in ``value_json``."""
    return f"({column} = 'dict' OR starts_with({column}, 'list'))"


# The fields of a saved input or output entry that hold its type and value. The query-time
# ``inputs_map`` / ``outputs_map`` carry them unchanged, so a reader decodes the saved value.
IO_VALUE_FIELDS: tuple[tuple[str, str], ...] = (
    ("value_type", "VARCHAR"),
    ("value_int", "BIGINT"),
    ("value_float", "DOUBLE"),
    ("value_bool", "BOOLEAN"),
    ("value_str", "VARCHAR"),
    ("value_datetime", "TIMESTAMPTZ"),
    ("value_json", "VARCHAR"),
)
IO_VALUE_TYPE = f"STRUCT({', '.join(f'{name} {kind}' for name, kind in IO_VALUE_FIELDS)})"
_IO_VALUE_PACK = f"struct_pack({', '.join(f'{name} := {name}' for name, _ in IO_VALUE_FIELDS)})"


def io_map_select(table: str, key_cols: str, map_col: str, where: str) -> str:
    """SELECT aggregating ``table`` (``inputs``/``outputs``) into one
    ``{map_col}`` MAP of name to saved entry (:data:`IO_VALUE_TYPE`) per ``key_cols`` group.

    A name repeated within one group keeps the LAST entry (highest ``ordinal``),
    the same last-wins rule the accumulator's IO dicts apply — so a producer
    whose records share a coarse grain (e.g. NULL ``step_path``) degrades to a
    deterministic map instead of failing the query with "Map keys must be unique".

    ``where`` names the runs the caller wants. Filtering only outside this SELECT would
    aggregate every stored row, a cost that grows with the station's history.
    """
    return f"""
        SELECT {key_cols}, MAP(list(name), list(val)) AS {map_col}
        FROM (
            SELECT {key_cols}, name, arg_max({_IO_VALUE_PACK}, ordinal) AS val
            FROM {table}
            WHERE {where}
            GROUP BY {key_cols}, name
        )
        GROUP BY {key_cols}
    """


def has_wildcard(value: str) -> bool:
    """True if `value` contains a `*` or `?` glob metacharacter."""
    return any(c in _WILDCARD_CHARS for c in value)


def glob_to_like_pattern(value: str) -> str:
    """Translate one `*`/`?` glob value into a backslash-escaped SQL LIKE
    pattern: `*` -> `%`, `?` -> `_`, and a literal `\\`, `%`, or `_` already
    present in `value` is prefixed with `\\` so it matches literally instead
    of acting as a LIKE metacharacter. Pair with ``ESCAPE '\\'`` (DuckDB) —
    or bind as a query parameter on a backend whose ``LIKE`` already treats
    `\\` as its escape character (e.g. BigQuery Standard SQL, which has no
    ``ESCAPE`` clause at all)."""
    out: list[str] = []
    for ch in value:
        if ch == _ESCAPE:
            out.append(_ESCAPE * 2)
        elif ch == "%":
            out.append(_ESCAPE + "%")
        elif ch == "_":
            out.append(_ESCAPE + "_")
        elif ch == "*":
            out.append("%")
        elif ch == "?":
            out.append("_")
        else:
            out.append(ch)
    return "".join(out)


def partition_exact_and_glob(values: list[str]) -> tuple[list[str], list[str]]:
    """Split non-empty filter values into `(exact_values, glob_values)` —
    `glob_values` still need `glob_to_like_pattern` applied by the caller
    before being bound or interpolated. Preserves each group's relative
    order."""
    exact = [v for v in values if v and not has_wildcard(v)]
    globs = [v for v in values if v and has_wildcard(v)]
    return exact, globs


# The group of the runs that have no sequence (plain pytest): the value rows carry and filters take.
NO_SEQUENCE = "(no sequence)"


def sequence_expr(column: str = "sequence_id") -> str:
    """The SQL expression of a run's sequence group over ``column``."""
    return f"COALESCE(NULLIF({column}, ''), '{NO_SEQUENCE}')"


def multi_filter_clauses(filters: dict[str, str | list[str] | None]) -> list[str]:
    """Build ``col = '…' / col IN (…)`` clauses from multi-value filters.

    Empty / ``None`` values contribute nothing. Used by query
    methods that take ``str | list[str] | None`` filters so a
    multi-select widget can drive an ``IN (…)`` clause directly.
    """
    out: list[str] = []
    for column, value in filters.items():
        if value is None or value == "":
            continue
        values = [value] if isinstance(value, str) else [v for v in value if v]
        if not values:
            continue
        if len(values) == 1:
            out.append(f"{column} = '{sql_escape(values[0])}'")
        else:
            quoted = ", ".join(f"'{sql_escape(v)}'" for v in values)
            out.append(f"{column} IN ({quoted})")
    return out


def whole_or_star_clauses(filters: dict[str, str | list[str] | None]) -> list[str]:
    """Clauses for a number or name that is looked up: each value matches the whole text, and
    ``*`` in a value stands for any characters. Several values of one column match any of them.
    Empty / ``None`` values contribute nothing."""
    out: list[str] = []
    for column, value in filters.items():
        values = [value] if isinstance(value, str) else list(value or [])
        matches = [_whole_or_star(column, v) for v in values if v]
        if matches:
            out.append(f"({' OR '.join(matches)})")
    return out


def _whole_or_star(column: str, value: str) -> str:
    if "*" not in value:
        return f"{column} = '{sql_escape(value)}'"
    literal = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"{column} LIKE '{sql_escape(literal.replace('*', '%'))}' ESCAPE '\\'"


def phase_clauses(
    column: str,
    phase: str | list[str] | None,
    *,
    other_phase_exists: Callable[[], bool],
    run_rehearsal_column: str = "run_rehearsal",
) -> list[str]:
    """The phase ``WHERE`` clauses of a run-level query, with the development rule.

    A given phase filters to it; ``"all"`` is no filter. With none given, ``development`` is
    hidden only when ``other_phase_exists()`` (the data in view, under the query's other
    filters, holds another phase); a view that holds only ``development`` shows it.
    Rehearsals are always left out.
    """
    always = [counts_sql(None, run_rehearsal_column)]
    values = [phase] if isinstance(phase, str) else list(phase or [])
    values = [v for v in values if v]
    if "all" in values:
        return always
    if values:
        return always + multi_filter_clauses({column: values})
    if other_phase_exists():
        return [counts_sql(f"COALESCE({column}, 'unknown')", run_rehearsal_column)]
    return always
