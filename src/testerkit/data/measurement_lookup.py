"""Finding and resolving a measurement identity in the catalog (docs/48 2026-12-13, MCP
measurement surface, decisions 1-2).

Pure logic over :class:`MeasurementCombinationsCatalogRow` rows (no store, no DuckDB), so the
local Query API, the local HTTP routes, the MCP tools, the CLI and a cloud twin that reads its
own catalog all filter and resolve the same way.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from pydantic import BaseModel, ConfigDict

from testerkit.data.read_models import MeasurementCombinationsCatalogRow, MeasurementIdentity

# The most candidates an ambiguity or not-found error lists; a longer list is cut and says so.
IDENTITY_CANDIDATE_LIMIT = 10

# Bounds on the agent-facing find list (docs/48 2026-12-13): a page is this many identities by
# default, at most the maximum; a larger ``limit`` is clamped down, visibly (the answer carries
# the effective ``limit``).
FIND_PAGE_DEFAULT = 50
FIND_PAGE_MAX = 100

# The identity fields a caller can add to narrow an ambiguous name, in the order to ask for them.
_NARROWING_FIELDS = ("step_path", "characteristic", "uut_pin")


def filter_identities(
    rows: Iterable[MeasurementCombinationsCatalogRow],
    *,
    measurement_name: str | None = None,
    step_path: str | None = None,
    name_contains: str | None = None,
) -> list[MeasurementCombinationsCatalogRow]:
    """The rows matching every filter given (AND). ``measurement_name`` and ``step_path`` match
    exactly; ``name_contains`` is a case-insensitive substring of the step path or the
    measurement name."""
    needle = name_contains.casefold() if name_contains is not None else None
    kept = []
    for row in rows:
        if measurement_name is not None and row.measurement_name != measurement_name:
            continue
        if step_path is not None and row.step_path != step_path:
            continue
        if needle is not None and not any(
            needle in (value or "").casefold() for value in (row.step_path, row.measurement_name)
        ):
            continue
        kept.append(row)
    return kept


class MeasurementLookup(BaseModel):
    """What names one measurement: its name, and the fields that tell same-named ones apart.
    A field left out means any (it does not narrow); ``""`` means "has none" (a measurement
    recorded with no such value). ``uut_part_number`` and ``station_hostname`` narrow to
    identities seen there."""

    model_config = ConfigDict(extra="forbid")

    measurement_name: str
    step_path: str | None = None
    characteristic: str | None = None
    uut_pin: str | None = None
    uut_part_number: str | None = None
    station_hostname: str | None = None


def _lookup_matches(recorded: str | None, wanted: str | None) -> bool:
    """Whether a recorded value meets a lookup field: left out (``None``) is any, ``""`` is
    "has none" (a recorded ``""`` is stored as null, so the two never differ), else equal."""
    if wanted is None:
        return True
    if wanted == "":
        return recorded is None
    return recorded == wanted


def _distinct_identities(
    rows: Iterable[MeasurementCombinationsCatalogRow],
) -> list[MeasurementIdentity]:
    """The identities the rows hold, once each, in row order (rows with no step or name are
    not an identity and are left out)."""
    seen: dict[tuple[str, str, str | None, str | None], MeasurementIdentity] = {}
    for row in rows:
        if row.step_path is None or row.measurement_name is None:
            continue
        key = (row.step_path, row.measurement_name, row.characteristic, row.uut_pin)
        if key not in seen:
            seen[key] = MeasurementIdentity(
                step_path=row.step_path,
                measurement_name=row.measurement_name,
                characteristic=row.characteristic,
                uut_pin=row.uut_pin,
            )
    return list(seen.values())


def identity_label(identity: MeasurementIdentity) -> str:
    """One identity as a line: ``v_out (step tests/a.py::test_rail, pin OUT1)``."""
    parts = [f"step {identity.step_path}"]
    if identity.characteristic is not None:
        parts.append(f"characteristic {identity.characteristic}")
    if identity.uut_pin is not None:
        parts.append(f"pin {identity.uut_pin}")
    return f"{identity.measurement_name} ({', '.join(parts)})"


class IdentityResolutionError(ValueError):
    """A lookup that did not name exactly one measurement. ``candidates`` is at most
    :data:`IDENTITY_CANDIDATE_LIMIT` identities out of ``total``."""

    def __init__(self, message: str, candidates: Sequence[MeasurementIdentity], total: int):
        super().__init__(message)
        self.candidates = list(candidates)
        self.total = total


class IdentityAmbiguous(IdentityResolutionError):
    """The lookup matches several measurements. ``fields_to_add`` are the lookup fields that
    would tell them apart."""

    def __init__(
        self, message: str, candidates: Sequence[MeasurementIdentity], total: int, fields: list[str]
    ):
        super().__init__(message, candidates, total)
        self.fields_to_add = fields


class IdentityNotFound(IdentityResolutionError):
    """The lookup matches no measurement. ``candidates`` are measurements whose name or step
    contains the looked-up name (case-insensitive), possibly none."""


def _list_candidates(identities: Sequence[MeasurementIdentity]) -> str:
    shown = identities[:IDENTITY_CANDIDATE_LIMIT]
    text = "; ".join(identity_label(i) for i in shown)
    more = len(identities) - len(shown)
    return text + (f"; and {more} more" if more > 0 else "")


def resolve_identity(
    rows: Sequence[MeasurementCombinationsCatalogRow], lookup: MeasurementLookup
) -> MeasurementIdentity:
    """The one measurement identity ``lookup`` names, from the catalog ``rows``.

    ``measurement_name`` matches exactly, then ``step_path``, ``characteristic``, ``uut_pin``,
    ``uut_part_number`` and ``station_hostname`` each narrow when given. Raises
    :class:`IdentityAmbiguous` (listing the candidates and the field to add) when several
    measurements match, and :class:`IdentityNotFound` when none does; it never picks one."""
    narrowed = [
        row
        for row in filter_identities(
            rows, measurement_name=lookup.measurement_name, step_path=lookup.step_path
        )
        if all(
            _lookup_matches(getattr(row, field), wanted)
            for field, wanted in (
                ("characteristic", lookup.characteristic),
                ("uut_pin", lookup.uut_pin),
                ("uut_part_number", lookup.uut_part_number),
                ("station_hostname", lookup.station_hostname),
            )
        )
    ]
    identities = _distinct_identities(narrowed)
    if len(identities) == 1:
        return identities[0]
    if not identities:
        near = _distinct_identities(filter_identities(rows, name_contains=lookup.measurement_name))
        hint = f" Similar: {_list_candidates(near)}." if near else ""
        raise IdentityNotFound(
            f"no measurement {lookup.measurement_name!r} matches the lookup.{hint}",
            near[:IDENTITY_CANDIDATE_LIMIT],
            len(near),
        )
    fields = [
        field
        for field in _NARROWING_FIELDS
        if getattr(lookup, field) is None
        and len({getattr(identity, field) for identity in identities}) > 1
    ]
    add = f" Add {' or '.join(fields)}." if fields else ""
    raise IdentityAmbiguous(
        f"{lookup.measurement_name!r} matches {len(identities)} measurements: "
        f"{_list_candidates(identities)}.{add}",
        identities[:IDENTITY_CANDIDATE_LIMIT],
        len(identities),
        fields,
    )


class MeasurementIdentitiesPage(BaseModel):
    """One bounded page of identities: ``limit`` is the effective page size (a larger request
    is clamped to :data:`FIND_PAGE_MAX`), ``total`` all that match, ``next_cursor`` (an opaque
    token to pass back as ``cursor``) and ``hint`` (how to narrow down), both only when more
    remain."""

    model_config = ConfigDict(extra="forbid")

    data: list[MeasurementCombinationsCatalogRow]
    total: int
    limit: int
    next_cursor: str | None = None
    hint: str | None = None


def narrow_hint(shown: int, total: int, next_page: str, narrow_with: str) -> str:
    """The sentence an over-long page ends with: what was shown, how to narrow, how to page
    (`next_page` says what to pass, e.g. ``cursor=next_cursor``)."""
    return (
        f"Showing {shown} of {total}. Narrow down with {narrow_with}, "
        f"or read the next page with {next_page}."
    )
