"""The one rule for naming a run: its whole id, or any start of it that only one run has (Y234)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any
from uuid import UUID

from testerkit.data._index_epoch import SCAN_WATERMARK_KEY
from testerkit.data._sql_helpers import sql_escape


class AmbiguousRunIdError(ValueError):
    """A short run id that several runs start with. Nothing is picked for the caller."""

    def __init__(self, given: str, examples: list[str]) -> None:
        super().__init__(
            f"Run id '{given}' is ambiguous: more than one run starts with it, such as "
            f"{' and '.join(examples)}. Give more characters."
        )


def short_run_id(run_id: object) -> str:
    """A run id as lists and pages show it: ``3f9a1c2b-4d5e``, its first 12 characters and their
    dash. It can be given back wherever a run id is taken."""
    return str(run_id or "")[:13]


def _wait_until_built(query: Callable[[str], list[dict[str, Any]]]) -> None:
    """A new index reads the run files one by one. A short id could name one run now and several
    once they are all read, so it is not looked up before then."""
    while not query(f"SELECT 1 FROM _index_meta WHERE key = '{SCAN_WATERMARK_KEY}'"):
        time.sleep(0.25)


def resolve_run_id(given: str, query: Callable[[str], list[dict[str, Any]]]) -> str | None:
    """The id of the run *given* names, or ``None`` when a short id names none.

    A whole id is returned as it is, without a query: the caller's own lookup finds the run or
    does not. *query* runs SQL against the runs index. Raises :class:`AmbiguousRunIdError` when
    several runs start with a short id."""
    if not given:
        return None
    literal = f"'{sql_escape(given)}'"
    try:
        whole = str(UUID(given))
    except ValueError:
        pass
    else:
        # Written another way (upper case, no dashes): the id as given, if a run was stored so.
        if whole != given and query(f"SELECT 1 FROM runs WHERE run_id = {literal} LIMIT 1"):
            return given
        return whole
    _wait_until_built(query)
    # An exact id sorts before every longer one that starts with it.
    rows = query(
        f"SELECT DISTINCT run_id FROM runs WHERE starts_with(run_id, {literal}) "
        "ORDER BY run_id LIMIT 2"
    )
    found = [str(row["run_id"]) for row in rows]
    if len(found) > 1 and found[0] != given:
        raise AmbiguousRunIdError(given, found)
    return found[0] if found else None


def in_run(given: str, query: Callable[[str], list[dict[str, Any]]]) -> str:
    """The SQL condition for the rows of the one run *given* names; no row matches it when there
    is none. Raises as :func:`resolve_run_id` does."""
    return f"run_id = '{sql_escape(resolve_run_id(given, query) or given)}'"
