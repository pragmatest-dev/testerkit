"""Buena Vista session that answers TesterKit tables from the daemons.

Imported only by ``testerkit grafana serve`` (needs the ``grafana`` extra).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import duckdb
import pyarrow as pa
from buenavista.backends.duckdb import (  # pyright: ignore[reportMissingImports]
    DuckDBConnection,
    DuckDBQueryResult,
    DuckDBSession,
)
from buenavista.core import QueryResult  # pyright: ignore[reportMissingImports]

if TYPE_CHECKING:
    from testerkit.grafana.server import DaemonQueries


class DaemonSession(DuckDBSession):
    """A statement naming a TesterKit table goes to that store's service; every
    other statement (``SET``, ``BEGIN``, catalog lookups) runs on a private empty
    DuckDB connection, which keeps the session behaving like a PostgreSQL one."""

    def __init__(self, cursor: duckdb.DuckDBPyConnection, queries: DaemonQueries) -> None:
        super().__init__(cursor)
        self._queries = queries

    def execute_sql(self, sql: str, params=None) -> QueryResult:  # type: ignore[no-untyped-def]
        table = self._queries.query(sql)
        if table is None:
            return super().execute_sql(sql, params)
        reader = pa.RecordBatchReader.from_batches(table.schema, table.to_batches())
        return DuckDBQueryResult(reader, "")


class DaemonConnection(DuckDBConnection):
    def __init__(self, queries: DaemonQueries) -> None:
        super().__init__(duckdb.connect())
        self._queries = queries

    def new_session(self) -> DaemonSession:
        cursor = self.db.cursor()
        cursor.execute("SET search_path='main'")
        return DaemonSession(cursor, self._queries)
