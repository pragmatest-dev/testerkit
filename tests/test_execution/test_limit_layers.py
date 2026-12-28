"""Limits across file layers, bands with one end and the units of a part, without a test process."""

from __future__ import annotations

import inspect
from collections.abc import Iterator
from contextlib import nullcontext
from functools import partial
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from testerkit.config_errors import ConfigError
from testerkit.data.models import Outcome
from testerkit.execution._state import (
    get_active_profile,
    get_current_run_scope,
    pushed_active_characteristic,
    set_active_limits,
    set_active_part_context,
    set_active_profile,
    set_active_vector_params,
    set_current_run_scope,
)
from testerkit.execution.connections import Connection
from testerkit.execution.harness import TestHarness
from testerkit.execution.profile_steps import apply_profile_steps
from testerkit.execution.run_scope import RunScope
from testerkit.execution.sequence import CodeLayers, effective_step, stated_fields
from testerkit.execution.sidecar import (
    check_limit_names,
    resolve_limit_config,
    unjudging_band_note,
)
from testerkit.execution.vectors import expand_vectors
from testerkit.execution.verify import _perform_measure, _perform_verify
from testerkit.models.part import PartDefinition
from testerkit.models.project import ProfileConfig
from testerkit.models.sequence import CodeStep, SequenceConfig
from testerkit.models.test_config import FixtureConnection, Limit, MeasurementLimitConfig
from testerkit.parts.context import PartContext
from testerkit.pytest_plugin import autouse, hooks
from testerkit.ui.pages.sequences.limits import _from_part


def _part(**characteristics: dict) -> PartDefinition:
    return PartDefinition.model_validate(
        {"id": "demo", "name": "Demo", "characteristics": characteristics}
    )


def _char(of_unit: str | None, /, **band: Any) -> dict:
    char = {"function": "dc_voltage", "direction": "output", "net": "n", "bands": [band]}
    return char | ({"unit": of_unit} if of_unit else {})


RAIL = _char("V", nominal=3.3, low=3.2, high=3.4)
T = {"t": 85}


def _resolve(entry: dict, part: PartDefinition | None, **params: Any) -> Limit | None:
    context = PartContext(part) if part else None
    cfg = MeasurementLimitConfig.model_validate(entry)
    return resolve_limit_config(cfg, spec_ctx=context, params=params)


# --- two units across the layers of files (Y306) ---


class _Item:
    """What the limit fixture and the sequence's markers need of a test item."""

    nodeid = "test_a.py::test_v"

    def __init__(self) -> None:
        self.own_markers: list[pytest.Mark] = []
        self.stash = pytest.Stash()

    def add_marker(self, marker: pytest.MarkDecorator) -> None:
        self.own_markers.append(marker.mark)

    def listchain(self) -> list[_Item]:
        return [self]

    def iter_markers(self, name: str | None = None) -> list[pytest.Mark]:
        return [m for m in reversed(self.own_markers) if name in (None, m.name)]

    def get_closest_marker(self, name: str) -> pytest.Mark | None:
        return next(iter(self.iter_markers(name)), None)


def _push(item: Any) -> Any:
    """The limit fixture, run for `item`; close it to take the limits back."""
    fixture = inspect.unwrap(autouse._testerkit_push_limits)(SimpleNamespace(node=item), None)
    next(fixture)
    return fixture


@pytest.fixture
def scope() -> Iterator[RunScope]:
    """A run to record into, without a test process."""
    run = RunScope(uut_serial=f"SN-{uuid4()}", station_definition=None)
    before = get_current_run_scope()
    set_current_run_scope(run)
    run.start_step("step")
    try:
        yield run
    finally:
        run.end_step()
        set_current_run_scope(before)
        set_active_part_context(None)
        set_active_vector_params({})


def _step_item(top: dict, step: dict, profile: dict | None = None, code: dict | None = None) -> Any:
    """The item of a sequence step, with the layers of its files applied."""
    sequence = SequenceConfig.model_validate(
        {"id": "s", "limits": top, "steps": [{"name": "a", "test": "test_a.py::test_v", **step}]}
    )
    if profile is not None:
        entry = ProfileConfig.model_validate({"sequence": "s", "steps": {"a": profile}})
        sequence = apply_profile_steps(sequence, entry)
    laid = sequence.all_steps[0]
    assert isinstance(laid, CodeStep)
    item: Any = _Item()
    layers = CodeLayers()
    if code:
        item.add_marker(pytest.mark.testerkit_limits(**code))
        layers.limits = {n: MeasurementLimitConfig.model_validate(v) for n, v in code.items()}
    effective = effective_step(sequence, laid, layers)
    hooks._apply_step_config(item, effective, stated_fields(sequence, laid))
    return item


def _two_units(item: Any, value: float | None = 1.0) -> bool:
    """Whether a bare `verify("v", ...)` under the item's limits stops at two units."""
    fixture = _push(item)
    try:
        _perform_verify("v", value)
    except ConfigError as error:
        assert "state the units" in str(error)
        return True
    finally:
        fixture.close()
    return False


MA, UA = {"high": 50, "unit": "mA"}, {"high": 10, "unit": "uA"}


@pytest.mark.parametrize(
    ("layers", "two"),
    [
        (({"v": MA}, {"limits": {"v": UA}}), True),
        (({}, {"limits": {"v": MA}}, {"limits": {"v": UA}}), True),
        (({"v": MA}, {}, {"limits": {"v": UA}}), True),
        (({"v": MA}, {"limits": {"v": None}}), False),
        (({}, {"limits": {"v": MA}}, {"limits": {"v": None}}), False),
        (({"v": None}, {"limits": {"v": UA}}, None, {"v": MA}), False),
    ],
)
def test_the_units_of_every_file_layer_are_stated(
    scope: RunScope, layers: tuple, two: bool
) -> None:
    assert _two_units(_step_item(*layers)) is two


NAMED, MV = {"characteristic": "rail"}, {"high": 3400, "unit": "mV"}


@pytest.mark.parametrize(
    "layers",
    [
        ({"v": NAMED}, {"limits": {"v": MV}}),
        ({}, {"limits": {"v": NAMED}}, {"limits": {"v": MV}}),
        ({}, {"limits": {"v": MV}}, None, {"v": NAMED}),
    ],
)
def test_a_characteristic_that_a_replaced_layer_names_counts(
    scope: RunScope, layers: tuple
) -> None:
    set_active_part_context(PartContext(_part(rail=RAIL)))
    assert _two_units(_step_item(*layers), 3.5)


def test_two_profile_keys_for_one_test_both_state_their_unit(
    scope: RunScope, request: pytest.FixtureRequest
) -> None:
    # A plain test of its own, so the profile is applied to it and not to this one.
    item: Any = pytest.Function.from_parent(
        request.node.parent, name="test_probe", callobj=lambda: None
    )
    profile = ProfileConfig.model_validate(
        {"steps": {"test_probe": {"limits": {"v": MA}}, item.nodeid: {"limits": {"v": UA}}}}
    )
    before = get_active_profile()
    set_active_profile(profile)
    try:
        hooks._apply_cascade_to_items([item])
        assert _two_units(item)
    finally:
        set_active_profile(before)


def test_no_reading_under_two_units_says_there_is_none(scope: RunScope) -> None:
    fixture = _push(_step_item({"v": MA}, {"limits": {"v": UA}}))
    try:
        with pytest.raises(Exception) as raised:
            _perform_verify("v", None)
    finally:
        fixture.close()
    assert "got no value" in str(raised.value) and "unit=" not in str(raised.value)


# --- the same cases through verify, measure and TestHarness.measure ---

PART = {"rail": _char("V", nominal=3.3, low=3.267, high=3.333), "ripple": _char("mV", high=50)}


def _called(context: Any) -> Limit:
    return Limit(high=50, unit="mV")


CALLED = f"{__name__}._called"
# name, the layers from the weakest, the bare reading, whether two units stop it
CASES = {
    "mV limit beside a part in V": ("rail", [{"high": 50, "unit": "mV"}], 3.3, True),
    "entry in mV, band in V": (
        "v",
        [{"high": 50, "unit": "mV", "bands": [{"when": {"t": 85}, "high": 0.08, "unit": "V"}]}],
        0.06,
        True,
    ),
    "A under a characteristic in V": (
        "v",
        [{"characteristic": "rail", "high": 3.5, "unit": "A"}],
        3.4,
        True,
    ),
    "tolerance in mV on a part in V": (
        "v",
        [{"characteristic": "rail", "tolerance_abs": 50, "unit": "mV"}],
        3.31,
        True,
    ),
    "a replaced layer names the characteristic": ("v", [NAMED, MV], 3.5, True),
    "a replaced layer states another unit": (
        "v",
        [{"high": 5, "unit": "mA"}, {"high": 5000, "unit": "uA"}],
        3,
        True,
    ),
    "a callable returns mV beside a part in V": ("rail", [{"callable": CALLED}], 3.31, True),
    "a callable under a named characteristic": ("v", [NAMED, {"callable": CALLED}], 3.5, True),
    "a callable in mV beside a band in V": (
        "v",
        [{"callable": CALLED, "bands": [{"when": {"t": 25}, "high": 0.08, "unit": "V"}]}],
        0.06,
        True,
    ),
    "the test names a characteristic in V": ("v", [{"high": 3400, "unit": "mV"}], 3.5, True),
    "another quantity in such a test": ("i", [{"high": 500, "unit": "mA"}], 100, False),
    "the name of another characteristic": ("ripple", [{"high": 50, "unit": "mV"}], 30, False),
    "several named, the reading says none": ("v", [{"high": 3400, "unit": "mV"}], 3.5, False),
    "only another limit names the characteristic": (
        "v_ripple",
        [{"high": 50, "unit": "mV"}],
        12,
        False,
    ),
    "one unit, the part's": ("v", [NAMED], 3.3, False),
    "one unit, the same in both": ("ripple", [{"high": 50, "unit": "mV"}], 30, False),
}


# The characteristics that a case's test names in its marker.
TEST_CHARS = {
    "the test names a characteristic in V": ["rail"],
    "another quantity in such a test": ["rail"],
    "the name of another characteristic": ["rail"],
    "several named, the reading says none": ["rail", "ripple"],
}


# The limit of another measurement that a case's test states beside it.
OTHER_LIMITS = {
    "only another limit names the characteristic": {"rail": {"characteristic": "rail"}},
}
# Where the second unit is that of the characteristic the test checks, the error says so.
CHECKS_RAIL = (
    "the limit of 'v' is in mV, the test checks 'rail', which is in V, and the reading states "
    "no unit"
)
SAID = {"the test names a characteristic in V": CHECKS_RAIL}


def _by_fixture(
    verb: Any, name: str, layers: list, value: float, chars: list[str], other: dict | None = None
) -> None:
    item: Any = _Item()
    if other:
        item.add_marker(pytest.mark.testerkit_limits(**other))
    if chars:
        item.add_marker(pytest.mark.testerkit_characteristics(chars))
    for layer in layers:
        item.add_marker(pytest.mark.testerkit_limits(**{name: layer}))
    set_active_part_context(PartContext(_part(**PART)))
    set_active_vector_params(T | {"t": 85})
    fixture = _push(item)
    try:
        verb(name, value)
    finally:
        fixture.close()


def _by_harness(
    name: str, layers: list, value: float, chars: list[str], other: dict | None = None
) -> None:
    limits = (other or {}) | {name: layers[0]}
    harness = TestHarness(
        limits={k: MeasurementLimitConfig.model_validate(v) for k, v in limits.items()},
        part_context=PartContext(_part(**PART)),
    )
    [vector] = expand_vectors([T | ({"_limits": {name: layers[1]}} if layers[1:] else {})])
    harness._current_vector = vector
    # A test of one characteristic is at it throughout; of several, only inside a loop.
    with pushed_active_characteristic(chars[0] if len(chars) == 1 else None):
        harness.measure(name, value)


@pytest.mark.parametrize("path", ["verify", "measure", "harness"])
@pytest.mark.parametrize("case", CASES)
def test_the_three_paths_agree_on_two_units(scope: RunScope, case: str, path: str) -> None:
    name, layers, value, two = CASES[case]
    verbs = {"verify": _perform_verify, "measure": _perform_measure}
    chars, other = TEST_CHARS.get(case, []), OTHER_LIMITS.get(case)
    said = SAID.get(case, "state the units")
    with pytest.raises(ConfigError, match=said) if two else nullcontext():
        if path == "harness":
            _by_harness(name, layers, value, chars, other)
        else:
            _by_fixture(verbs[path], name, layers, value, chars, other)


@pytest.mark.parametrize("path", ["verify", "measure"])
def test_the_call_names_the_characteristic_of_a_reading(scope: RunScope, path: str) -> None:
    verb = {"verify": _perform_verify, "measure": _perform_measure}[path]
    named = partial(verb, characteristic="rail")
    with pytest.raises(ConfigError, match=CHECKS_RAIL):
        _by_fixture(named, "v", [{"high": 3400, "unit": "mV"}], 3.3, [])


def test_a_reading_at_another_connection_does_not_take_the_unit_of_the_loop(
    scope: RunScope,
) -> None:
    """In a loop over ``rail`` (V), a call with ``connection=`` reads elsewhere."""
    elsewhere = Connection(
        FixtureConnection(name="fan", instrument_role="dmm", uut_pin="TP_FAN"), lambda *_: None
    )
    layers = [{"high": 3400, "unit": "mV"}]
    with pushed_active_characteristic("rail"):
        with pytest.raises(ConfigError, match=CHECKS_RAIL):
            _by_fixture(_perform_verify, "v", layers, 3.3, [])
        _by_fixture(partial(_perform_verify, connection=elsewhere), "w", layers, 3.3, [])


@pytest.mark.parametrize("path", ["verify", "measure"])
@pytest.mark.parametrize(
    ("place", "refused"), [({"net": "n"}, True), ({"uut_pin": "TP_FAN"}, False)]
)
def test_the_unit_of_the_tests_characteristic_holds_at_its_own_connection(
    scope: RunScope, path: str, place: dict[str, Any], refused: bool
) -> None:
    """9.9 is volts at the rail, so it can't pass as 9.9 mV when the call names that place."""
    verb = {"verify": _perform_verify, "measure": _perform_measure}[path]
    there = Connection(FixtureConnection(name="there", instrument_role="dmm", **place))
    with pytest.raises(ConfigError, match=CHECKS_RAIL) if refused else nullcontext():
        _by_fixture(
            partial(verb, connection=there), "v", [{"high": 3400, "unit": "mV"}], 9.9, ["rail"]
        )


# --- a band that names its own characteristic (Y307) ---


def test_a_band_takes_the_missing_end_from_the_characteristic_it_names() -> None:
    other = _char("V", nominal=5, low=4.8, high=5.2)
    part = _part(rail=RAIL, other=other)
    for named, low in (("rail", 3.2), ("other", 4.8)):
        entry = {
            "characteristic": "rail",
            "bands": [{"when": T, "high": 6, "characteristic": named}],
        }
        limit = _resolve(entry, part, **T)
        assert limit is not None and (limit.low, limit.high) == (low, 6)


def test_with_no_part_a_band_with_one_end_gives_no_limit_and_says_why() -> None:
    entry = {"characteristic": "rail", "bands": [{"when": T, "high": 3.5}]}
    assert _resolve(entry, None, **T) is None
    set_active_part_context(None)
    set_active_limits({"v": MeasurementLimitConfig.model_validate(entry)})
    set_active_vector_params(T)
    try:
        assert "no part is loaded" in unjudging_band_note("v")
    finally:
        set_active_limits({})
        set_active_vector_params({})


def test_with_a_part_that_states_no_ends_the_band_keeps_its_own() -> None:
    part = _part(rail=_char("V", nominal=3.3))
    limit = _resolve({"characteristic": "rail", "bands": [{"when": T, "high": 3.5}]}, part, **T)
    assert limit is not None and (limit.low, limit.high) == (None, 3.5)


# --- the unit of a limit under a characteristic (Y306) ---


@pytest.mark.parametrize(
    "entry",
    [
        {"characteristic": "ripple", "bands": [{"when": T, "high": 80}]},
        {"characteristic": "ripple", "low": 0, "high": 80},
        {"characteristic": "ripple", "high": 80, "comparator": "LE"},
        {"characteristic": "ripple", "nominal": 40, "tolerance_pct": 100},
    ],
)
def test_an_entry_with_a_characteristic_and_no_unit_takes_its_unit(entry: dict) -> None:
    part = _part(ripple=_char("mV", nominal=40, low=0, high=50))
    limit = _resolve(entry, part, **T)
    assert limit is not None and limit.unit == "mV"


@pytest.mark.parametrize(
    "band",
    [
        {"high": 50, "unit": "mV"},
        {"nominal": 40, "accuracy": {"absolute": 10, "unit": "mV"}},
    ],
)
def test_a_band_of_a_characteristic_without_a_unit_keeps_its_own(band: dict) -> None:
    part = _part(ripple=_char(None, **band))
    for entry in ({"characteristic": "ripple"}, {"characteristic": "ripple", "guardband_abs": 1}):
        limit = _resolve(entry, part)
        assert limit is not None and limit.unit == "mV", entry


def test_a_tolerance_around_a_band_of_a_characteristic_without_a_unit() -> None:
    part = _part(ripple=_char(None, nominal=40, unit="mV"))
    limit = _resolve({"characteristic": "ripple", "tolerance_pct": 10}, part)
    assert limit is not None and (limit.low, limit.high, limit.unit) == (36, 44, "mV")


# --- TestHarness.measure ---


@pytest.mark.parametrize(
    ("value", "unit", "limit"),
    [
        (4, "A", Limit(high=5, unit="V")),
        (9, None, Limit(nominal=3.3)),
    ],
)
def test_the_harness_refuses_a_limit_that_cannot_judge(value, unit, limit) -> None:
    with pytest.raises(ConfigError):
        TestHarness().measure("v", value, unit=unit, limit=limit)


def test_the_harness_converts_a_limit_to_the_unit_of_the_reading() -> None:
    reading = TestHarness().measure("v", 0.06, unit="V", limit=Limit(high=50, unit="mV"))
    assert (reading.outcome, reading.limit_high) == (Outcome.FAILED, 0.05)


# --- the sequence editor ---


def test_the_editor_writes_a_part_limit_in_the_unit_of_its_numbers() -> None:
    sequence = SimpleNamespace(project=SimpleNamespace(parts=[_part(rail=RAIL)]))
    entry = MeasurementLimitConfig(characteristic="rail", tolerance_abs=50, unit="mV")
    found = _from_part(sequence, entry, "rail")  # type: ignore[arg-type]
    assert (found["low"], found["raw_unit"]) == ("3.25", "V")


# --- refused when the file loads ---


@pytest.mark.parametrize(
    "entry",
    [
        {"low": 3.2, "high": 3.4, "bands": [{"when": T, "tolerance_pct": 1}]},
        {"low": 3.2, "bands": [{"when": T, "tolerance_abs": 0.1}]},
        {"callable": "limits.rail", "bands": [{"when": T, "tolerance_pct": 1}]},
    ],
)
def test_a_tolerance_band_with_nothing_to_apply_to_is_refused(entry: dict) -> None:
    with pytest.raises(ValueError, match="no `nominal`"):
        MeasurementLimitConfig.model_validate(entry)


def test_a_bare_tolerance_is_an_error_with_no_part_too() -> None:
    with pytest.raises(ConfigError, match="no `nominal`"):
        _resolve({"tolerance_pct": 1}, None)


def test_a_unit_beside_a_characteristic_and_a_percentage_is_refused() -> None:
    with pytest.raises(ValueError, match="no effect"):
        MeasurementLimitConfig.model_validate(
            {"characteristic": "rail", "tolerance_pct": 1, "unit": "mV"}
        )


def test_a_band_unit_that_does_not_meet_the_part_is_found_before_a_run() -> None:
    cfg = MeasurementLimitConfig.model_validate(
        {"characteristic": "rail", "bands": [{"when": T, "high": 3.5, "unit": "A"}]}
    )
    with pytest.raises(ConfigError, match="do not convert"):
        check_limit_names("v", cfg, _part(rail=RAIL), T)


def test_a_guardband_is_taken_off_in_decimals() -> None:
    limit = _resolve({"high": 3.3, "guardband_abs": 0.1, "comparator": "LE"}, None)
    assert limit is not None and limit.high == 3.2


def test_a_unit_that_the_part_cannot_meet_is_found_beside_both_ends() -> None:
    cfg = MeasurementLimitConfig.model_validate(
        {"characteristic": "rail", "low": 3, "high": 3.6, "unit": "A"}
    )
    with pytest.raises(ConfigError, match="do not convert"):
        check_limit_names("v", cfg, _part(rail=RAIL), {})
