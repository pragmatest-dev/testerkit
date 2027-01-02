"""Python takes the names of the saved data (Y278): an old name errors and gives the new one."""

from __future__ import annotations

import pytest

from testerkit.analysis.measurement_facets import (
    ParetoRow,
    PpkRow,
    RetestRow,
    TimeLossRow,
    TrendRow,
    YieldRow,
)
from testerkit.client import RunBuilder, TesterKitClient
from testerkit.config_errors import ConfigError
from testerkit.data.models import UUT, RunSummary, TestRun
from testerkit.models.instrument import InstrumentInfo
from testerkit.queries import MeasurementsQuery, RunsQuery, StepsQuery

_FILTERS = {
    "phase": "test_phase",
    "part": "uut_part_number",
    "station": "station_hostname",
    "lot": "uut_lot_number",
    "profile": "profile_id",
    "sequence": "sequence_id",
}

_METHODS = [
    *[(RunsQuery, name) for name in ("list_recent", "pareto", "count")],
    (StepsQuery, "pareto"),
    *[
        (MeasurementsQuery, name)
        for name in (
            "development_hidden",
            "only_development_in_view",
            "yield_summary",
            "yield_overall",
            "yield_by_sequence",
            "pareto",
            "ppk",
            "trend",
            "retest",
            "time_loss",
        )
    ],
]


@pytest.mark.parametrize(("cls", "method"), _METHODS)
@pytest.mark.parametrize(("old", "new"), _FILTERS.items())
def test_an_old_filter_names_the_new_one(cls: type, method: str, old: str, new: str) -> None:
    with pytest.raises(TypeError, match=f"no longer takes '{old}'; use '{new}'"):
        getattr(cls, method)(None, **{old: "x"})


@pytest.mark.parametrize("method", ["measurement_identities", "station_day_label"])
@pytest.mark.parametrize(
    ("old", "new"), [("part", "uut_part_number"), ("station", "station_hostname")]
)
def test_the_catalog_reads_name_the_new_filter(method: str, old: str, new: str) -> None:
    with pytest.raises(TypeError, match=f"no longer takes '{old}'; use '{new}'"):
        getattr(MeasurementsQuery, method)(None, **{old: "x"})


def test_an_old_serial_filter_names_the_new_one() -> None:
    with pytest.raises(TypeError, match="no longer takes 'serial'; use 'uut_serial_number'"):
        RunsQuery.list_recent(None, serial="x")  # type: ignore[call-arg, arg-type]


def test_the_field_of_a_run_row_works_as_the_filter() -> None:
    asked: list[str] = []
    query = RunsQuery.__new__(RunsQuery)  # no service: only the SQL is wanted
    query._query_dicts = lambda sql: asked.append(sql) or []  # type: ignore[method-assign, func-returns-value]
    fields = (
        "test_phase",
        "uut_part_number",
        "station_hostname",
        "uut_lot_number",
        "profile_id",
        "sequence_id",
        "uut_serial_number",
    )

    query.list_recent(**{name: f"a-{name}" for name in fields})  # pyright: ignore[reportArgumentType]

    for name in fields:
        assert f"'a-{name}'" in asked[0]


@pytest.mark.parametrize(
    ("old", "new"), [("uut_serial", "uut_serial_number"), ("operator", "operator_id")]
)
def test_the_results_client_names_the_new_keyword(old: str, new: str) -> None:
    with pytest.raises(TypeError, match=f"no longer takes '{old}'; use '{new}'"):
        TesterKitClient.start_run(None, **{old: "x"})  # type: ignore[arg-type]
    with pytest.raises(TypeError, match=f"no longer takes '{old}'; use '{new}'"):
        RunBuilder.__init__(None, **{old: "x"})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("model", "old", "new"),
    [
        (UUT, "serial", "uut_serial_number"),
        (UUT, "part_number", "uut_part_number"),
        (UUT, "revision", "uut_revision"),
        (UUT, "lot_number", "uut_lot_number"),
        (TestRun, "id", "run_id"),
        (TestRun, "profile", "profile_id"),
        (RunSummary, "test_run_id", "run_id"),
        (RunSummary, "operator", "operator_id"),
        (InstrumentInfo, "serial", "serial_number"),
    ],
)
def test_an_old_field_names_the_new_one(model: type, old: str, new: str) -> None:
    with pytest.raises((ConfigError, ValueError), match=f"has no '{old}'; it is now '{new}'"):
        model(**{old: "x"})


_ROWS = [
    (YieldRow, ("part", "station", "phase", "sequence")),
    (TrendRow, ("part", "station", "phase", "sequence")),
    (RetestRow, ("part", "station", "phase")),
    (TimeLossRow, ("part", "station", "phase")),
    (ParetoRow, ("part", "station")),
    (PpkRow, ("part", "station")),
    (UUT, ("serial", "part_number", "revision", "lot_number")),
    (RunSummary, ("test_run_id", "operator")),
    (TestRun, ("id", "profile")),
]


@pytest.mark.parametrize(("cls", "old"), [(cls, old) for cls, names in _ROWS for old in names])
def test_reading_an_old_name_names_the_new_one(cls: type, old: str) -> None:
    new = {**_FILTERS, **cls.renamed_fields}[old]  # type: ignore[attr-defined]
    with pytest.raises(AttributeError, match=f"has no '{old}'; it is now '{new}'"):
        getattr(cls.model_construct(), old)  # type: ignore[attr-defined]


@pytest.mark.parametrize("cls", [cls for cls, _ in _ROWS[:6]])
def test_a_metric_row_has_the_names_it_is_filtered_by(cls: type) -> None:
    fields = cls.model_fields  # type: ignore[attr-defined]
    assert {"uut_part_number", "station_hostname"} <= set(fields)
    assert not {"part", "station", "phase", "sequence"} & set(fields)
