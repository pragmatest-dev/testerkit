"""The identity filters and the resolver (docs/48 2026-12-13, MCP measurement surface,
decisions 1-2): pure logic over catalog rows, no data store."""

from __future__ import annotations

import pytest

from testerkit.data.measurement_lookup import (
    IDENTITY_CANDIDATE_LIMIT,
    IdentityAmbiguous,
    IdentityNotFound,
    MeasurementLookup,
    filter_identities,
    resolve_identity,
)
from testerkit.data.read_models import MeasurementCombinationsCatalogRow as Row


def _row(step: str, name: str, pin: str | None = None, part: str = "P1", station: str = "S1"):
    return Row(
        step_path=step,
        measurement_name=name,
        uut_pin=pin,
        uut_part_number=part,
        station_hostname=station,
    )


ROWS = [
    _row("tests/a.py::test_rail", "v_out", "OUT1"),
    _row("tests/a.py::test_rail", "v_out", "OUT2"),
    _row("tests/b.py::test_load", "V_Out"),
    _row("tests/b.py::test_load", "i_load", part="P2", station="S2"),
]


def test_exact_name_and_step_filters() -> None:
    assert len(filter_identities(ROWS, measurement_name="v_out")) == 2
    assert len(filter_identities(ROWS, step_path="tests/b.py::test_load")) == 2
    both = filter_identities(ROWS, measurement_name="v_out", step_path="tests/a.py::test_rail")
    assert len(both) == 2
    assert filter_identities(ROWS, measurement_name="V_OUT") == []  # exact, not case-folded


def test_name_contains_is_case_insensitive_over_step_and_name() -> None:
    assert len(filter_identities(ROWS, name_contains="V_OUT")) == 3
    assert len(filter_identities(ROWS, name_contains="TEST_LOAD")) == 2  # step path
    assert filter_identities(ROWS, name_contains="nothing") == []


def test_filters_combine_with_and() -> None:
    got = filter_identities(ROWS, name_contains="load", measurement_name="i_load")
    assert [r.measurement_name for r in got] == ["i_load"]
    assert filter_identities(ROWS, name_contains="rail", measurement_name="i_load") == []


def test_no_filter_keeps_every_row() -> None:
    assert filter_identities(ROWS) == ROWS


def test_resolver_returns_the_one_identity() -> None:
    identity = resolve_identity(ROWS, MeasurementLookup(measurement_name="i_load"))
    assert identity.step_path == "tests/b.py::test_load"
    assert identity.characteristic is None


def test_resolver_narrows_with_the_added_field() -> None:
    lookup = MeasurementLookup(measurement_name="v_out", uut_pin="OUT2")
    assert resolve_identity(ROWS, lookup).uut_pin == "OUT2"


def test_resolver_narrows_by_part_and_station() -> None:
    rows = [_row("s", "m", part="P1"), _row("s", "m", pin="X", part="P2")]
    lookup = MeasurementLookup(measurement_name="m", uut_part_number="P2")
    assert resolve_identity(rows, lookup).uut_pin == "X"


def test_ambiguous_lists_candidates_and_the_field_to_add() -> None:
    with pytest.raises(IdentityAmbiguous) as caught:
        resolve_identity(ROWS, MeasurementLookup(measurement_name="v_out"))
    error = caught.value
    assert len(error.candidates) == 2
    assert error.fields_to_add == ["uut_pin"]
    assert "OUT1" in str(error) and "OUT2" in str(error) and "uut_pin" in str(error)


def test_ambiguous_across_steps_names_step_path() -> None:
    rows = [_row("a", "m"), _row("b", "m")]
    with pytest.raises(IdentityAmbiguous) as caught:
        resolve_identity(rows, MeasurementLookup(measurement_name="m"))
    assert caught.value.fields_to_add == ["step_path"]


def test_one_identity_on_several_parts_is_not_ambiguous() -> None:
    rows = [_row("s", "m", part="P1"), _row("s", "m", part="P2")]
    assert resolve_identity(rows, MeasurementLookup(measurement_name="m")).step_path == "s"


def test_not_found_lists_near_names() -> None:
    with pytest.raises(IdentityNotFound) as caught:
        resolve_identity(ROWS, MeasurementLookup(measurement_name="v_o"))
    assert {c.measurement_name for c in caught.value.candidates} == {"v_out", "V_Out"}
    with pytest.raises(IdentityNotFound) as none:
        resolve_identity(ROWS, MeasurementLookup(measurement_name="zzz"))
    assert none.value.candidates == []


def test_candidate_lists_are_capped() -> None:
    rows = [_row(f"s{i}", "m") for i in range(IDENTITY_CANDIDATE_LIMIT + 5)]
    with pytest.raises(IdentityAmbiguous) as caught:
        resolve_identity(rows, MeasurementLookup(measurement_name="m"))
    assert len(caught.value.candidates) == IDENTITY_CANDIDATE_LIMIT
    assert caught.value.total == IDENTITY_CANDIDATE_LIMIT + 5


def test_omitted_is_any_and_empty_text_is_has_none() -> None:
    rows = [*ROWS, _row("tests/a.py::test_rail", "v_out", None)]
    any_pin = resolve_identity(
        [rows[2]], MeasurementLookup(measurement_name="V_Out")
    )  # omitted pin: no narrowing
    assert any_pin.uut_pin is None
    with pytest.raises(IdentityAmbiguous):
        resolve_identity(rows, MeasurementLookup(measurement_name="v_out"))  # pins OUT1, OUT2, none
    none = resolve_identity(rows, MeasurementLookup(measurement_name="v_out", uut_pin=""))
    assert none.uut_pin is None
    named = resolve_identity(rows, MeasurementLookup(measurement_name="v_out", uut_pin="OUT2"))
    assert named.uut_pin == "OUT2"
    with pytest.raises(IdentityNotFound):
        resolve_identity(ROWS, MeasurementLookup(measurement_name="i_load", characteristic="x"))


def test_empty_text_has_none_for_part_and_station_too() -> None:
    rows = [_row("s", "m", part="P1"), Row(step_path="s", measurement_name="m")]
    got = resolve_identity(rows, MeasurementLookup(measurement_name="m", uut_part_number=""))
    assert got.measurement_name == "m"
    with pytest.raises(IdentityNotFound):
        resolve_identity(
            [_row("s", "m", part="P1")], MeasurementLookup(measurement_name="m", uut_part_number="")
        )


def test_recorded_empty_identity_text_is_stored_as_none() -> None:
    """``""`` is normalised to null on write, so ``""`` in a query can only mean "has none"."""
    from uuid import uuid4

    from testerkit.data.events import MeasurementRecorded, Observation, RunStarted

    session_id, run_id = uuid4(), uuid4()
    recorded = MeasurementRecorded(
        session_id=session_id,
        run_id=run_id,
        step_name="s",
        step_index=0,
        step_path="s",
        measurement_name="m",
        value=1.0,
        characteristic="",
        uut_pin="",
    )
    assert recorded.characteristic is None and recorded.uut_pin is None
    kept = recorded.model_copy(update={}).model_validate(
        {**recorded.model_dump(), "characteristic": "C1", "uut_pin": "P1"}
    )
    assert (kept.characteristic, kept.uut_pin) == ("C1", "P1")
    obs = Observation(session_id=session_id, run_id=run_id, name="n", value=1, uut_pin="")
    assert obs.uut_pin is None
    started = RunStarted(
        session_id=session_id, run_id=run_id, uut_part_number="", station_hostname=""
    )
    assert started.uut_part_number is None and started.station_hostname is None
