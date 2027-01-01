"""Integration tests for the three-layer spec → limit → traceability path.

Exercises ``profile.tests.<method>.characteristic`` / ``connections``
markers, ``MeasurementLimitConfig`` policy resolution, and the
``_active_connection_var`` → row traceability wiring.
"""

from __future__ import annotations

import textwrap
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any, cast

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution._state import (
    get_active_characteristic,
    get_active_connection,
    get_active_part_context,
    set_active_part_context,
)
from testerkit.execution.connections import ConnectionIterator
from testerkit.models.enums import MeasurementFunction
from testerkit.models.test_config import FixtureConnection
from tests.test_execution.test_sequence_run import write_default_profile

pytest_plugins = ["pytester"]


_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)


def _write_part(pytester: pytest.Pytester) -> None:
    """Minimal part YAML with one single-pin and one multi-pin char."""
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini Part
            revision: A
            characteristics:
              rail_3v3:
                function: dc_voltage
                direction: output
                unit: V
                pin: TP_VOUT
                bands:
                  - nominal: 3.3
              dropout:
                function: dc_voltage
                direction: output
                unit: V
                pins: [TP_VIN, TP_VOUT]
                bands:
                  - nominal: 1.1
            pins:
              TP_VIN:
                designator: TP1
                net: VIN_5V
              TP_VOUT:
                designator: TP2
                net: VOUT_3V3
            """
        )
    )


def _write_fixture(pytester: pytest.Pytester) -> None:
    """Minimal fixture wiring both pins to a DMM on distinct channels."""
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini Fixture
            parts: [mini]
            connections:
              vin_measure:
                uut_pin: TP_VIN
                net: VIN_5V
                instrument_role: dmm
                instrument_channel: '1'
                instrument_terminal: hi
              vout_measure:
                uut_pin: TP_VOUT
                net: VOUT_3V3
                instrument_role: dmm
                instrument_channel: '2'
                instrument_terminal: hi
            """
        )
    )


def test_simple_path_absolute_limits_no_part(pytester: pytest.Pytester) -> None:
    """Profile with only absolute ``low``/``high`` — no part, no fixture.

    Limit stamps on the row; ``uut_pin`` / ``fixture_connection`` /
    ``spec_ref`` stay null. Demonstrates the "Layer 1 + Layer 2 only"
    simple path from the plan.
    """
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(verify, context):
                verify("v_rail", 3.31)
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rail:
                limits:
                  v_rail: {low: 3.2, high: 3.4, unit: V}
            """
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)


def test_connections_marker_iterates_and_stamps_pin(pytester: pytest.Pytester) -> None:
    """``tests.<method>.connections: [name]`` → ``ctx.connections`` iterates and stamps."""
    pytester.makeini(_INI)
    _write_part(pytester)
    _write_fixture(pytester)

    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(verify, context):
                seen = []
                for conn in context.connections:
                    from testerkit.execution._state import get_active_connection
                    seen.append(get_active_connection().name)
                    verify("v_rail", 3.30)
                assert seen == ["vout_measure"]
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rail:
                connections: [vout_measure]
                limits:
                  v_rail: {low: 3.2, high: 3.4, unit: V}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_a_characteristic_name_gives_no_pin(pytester: pytest.Pytester) -> None:
    """Y295: a reading's pin and instrument come from its connection, never from its name."""
    pytester.makeini(_INI)
    _write_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            FIELDS = ("uut_pin", "fixture_connection", "instrument_role", "instrument_channel")

            def test_outside_a_loop(measure, context):
                row = measure("rail_3v3", 3.3)
                assert row.characteristic == "rail_3v3"
                assert [getattr(row, f) for f in FIELDS] == [None] * 4

            def test_naming_the_connection(measure, context):
                row = measure("rail_3v3", 3.3, connection=context.connections["vout_measure"])
                assert [getattr(row, f) for f in FIELDS] == ["TP_VOUT", "vout_measure", "dmm", "2"]
            """
        )
    )

    result = pytester.runpytest("--fixture-definition=mini")

    result.assert_outcomes(passed=2)


def test_characteristic_spec_derives_tolerance_limit(pytester: pytest.Pytester) -> None:
    """Test-level ``characteristic`` + per-label ``tolerance_pct`` → derived limit."""
    pytester.makeini(_INI)
    _write_part(pytester)
    _write_fixture(pytester)

    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(verify, context, limits):
                for _ in context.connections:
                    assert 3.234 <= limits['v_rail'].low <= 3.234 + 1e-9
                    assert 3.366 - 1e-9 <= limits['v_rail'].high <= 3.366
                    assert limits['v_rail'].characteristic == 'rail_3v3'
                    verify("v_rail", 3.30)
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rail:
                characteristics: [rail_3v3]
                limits:
                  v_rail: {tolerance_pct: 2}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_multi_pin_characteristic_iterates_all_connections(pytester: pytest.Pytester) -> None:
    """Multi-pin char → ``ctx.connections`` yields N connections, distinct pins stamped."""
    pytester.makeini(_INI)
    _write_part(pytester)
    _write_fixture(pytester)

    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_dropout(verify, context):
                from testerkit.execution._state import get_active_connection
                seen = []
                for _ in context.connections:
                    seen.append(get_active_connection().uut_pin)
                    verify("v_drop", 1.1)
                assert sorted(seen) == ["TP_VIN", "TP_VOUT"]
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_dropout:
                characteristics: [dropout]
                limits:
                  v_drop: {tolerance_abs: 0.1}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_unused_listed_connections_warn(pytester: pytest.Pytester) -> None:
    """A listed connection the test never uses → a warning, the outcome unchanged."""
    pytester.makeini(_INI)
    _write_part(pytester)
    _write_fixture(pytester)

    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(verify):
                pass  # connections declared but never used
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rail:
                connections: [vout_measure]
                limits:
                  v_rail: {low: 3.2, high: 3.4, unit: V}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines(
        ["*The step lists connections: [[]vout_measure], but the test used none*"]
    )


def test_no_markers_ctx_connections_is_empty(pytester: pytest.Pytester) -> None:
    """Without spec/connections markers, there is nothing to visit; asking how many is an error."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest
            from testerkit.config_errors import ConfigError

            def test_rail(context, verify):
                with pytest.raises(ConfigError):
                    len(context.connections)
                verify("v_rail", 3.30)
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rail:
                limits:
                  v_rail: {low: 3.2, high: 3.4, unit: V}
            """
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)


# ---------------------------------------------------------------------------
# Multi-characteristic relax (cardinality > 1)
# ---------------------------------------------------------------------------


def _write_two_char_part(pytester: pytest.Pytester) -> None:
    """Part with two single-pin chars (rail_3v3 + idle_current)."""
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini Part
            revision: A
            characteristics:
              rail_3v3:
                function: dc_voltage
                direction: output
                unit: V
                pin: TP_VOUT
                bands:
                  - nominal: 3.3
              idle_current:
                function: dc_current
                direction: input
                unit: A
                pin: TP_VIN
                bands:
                  - nominal: 0.05
            pins:
              TP_VIN:
                designator: TP1
                net: VIN_5V
              TP_VOUT:
                designator: TP2
                net: VOUT_3V3
            """
        )
    )


def test_multi_char_marker_iterates_union(pytester: pytest.Pytester) -> None:
    """``testerkit_characteristics: [a, b]`` → ``ctx.connections`` iterates the union."""
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rails(context, verify):
                seen = [conn.uut_pin for conn in context.connections]
                assert seen == ["TP_VOUT", "TP_VIN"]   # marker order
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rails:
                characteristics: [rail_3v3, idle_current]
                limits:
                  v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
                  i_idle: {characteristic: idle_current, tolerance_pct: 20}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_multi_char_default_iterator_stamps_per_connection_char(
    pytester: pytest.Pytester,
) -> None:
    """Default iteration stamps the right ``characteristic`` per row."""
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rails(context, verify):
                seen = []
                for conn in context.connections:
                    if conn.uut_pin == "TP_VOUT":
                        m = verify("v_rail", 3.30)
                    else:
                        m = verify("i_idle", 0.05)
                    seen.append((m.name, m.characteristic))
                assert seen == [("v_rail", "rail_3v3"), ("i_idle", "idle_current")]
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rails:
                characteristics: [rail_3v3, idle_current]
                limits:
                  v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
                  i_idle: {characteristic: idle_current, tolerance_pct: 20}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_for_characteristic_narrows_and_pushes_active_char(
    pytester: pytest.Pytester,
) -> None:
    """``for_characteristic(id)`` yields only that char's connections + stamps id."""
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rails(context, verify):
                for conn in context.connections.for_characteristic("rail_3v3"):
                    assert conn.uut_pin == "TP_VOUT"
                    m = verify("v_rail", 3.30)
                    assert m.characteristic == "rail_3v3"
                for conn in context.connections.for_characteristic("idle_current"):
                    assert conn.uut_pin == "TP_VIN"
                    m = verify("i_idle", 0.05)
                    assert m.characteristic == "idle_current"
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rails:
                characteristics: [rail_3v3, idle_current]
                limits:
                  v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
                  i_idle: {characteristic: idle_current, tolerance_pct: 20}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_verify_explicit_characteristic_override(
    pytester: pytest.Pytester,
) -> None:
    """``verify(..., characteristic=<id>)`` stamps that char regardless of ContextVar."""
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rails(context, verify):
                # Iterate rail_3v3 connections, but explicitly stamp idle_current
                # on one verify to prove the kwarg overrides the ContextVar.
                for conn in context.connections.for_characteristic("rail_3v3"):
                    m = verify("i_idle", 0.05, characteristic="idle_current")
                    assert m.characteristic == "idle_current"
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rails:
                characteristics: [rail_3v3, idle_current]
                limits:
                  v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
                  i_idle: {characteristic: idle_current, tolerance_pct: 20}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_ctx_limits_for_characteristic_filter(pytester: pytest.Pytester) -> None:
    """``ctx.limits.for_characteristic(id)`` returns only that char's labelled limits."""
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rails(context, verify):
                rail_only = context.limits.for_characteristic("rail_3v3")
                assert set(rail_only.keys()) == {"v_rail"}
                idle_only = context.limits.for_characteristic("idle_current")
                assert set(idle_only.keys()) == {"i_idle"}
                # Default for_characteristic on full ctx.connections to keep the
                # consume-or-fail check happy.
                for _ in context.connections:
                    pass
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rails:
                characteristics: [rail_3v3, idle_current]
                limits:
                  v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
                  i_idle: {characteristic: idle_current, tolerance_pct: 20}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_per_function_matching_routes_to_correct_connection(
    pytester: pytest.Pytester,
) -> None:
    """Two connections on the same pin (DC + AC) → resolver picks by ``(pin, function)``."""
    pytester.makeini(_INI)
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini Part
            revision: A
            characteristics:
              rail_3v3:
                function: dc_voltage
                direction: output
                unit: V
                pin: TP_VOUT
                bands:
                  - nominal: 3.3
              rail_3v3_ripple:
                function: ac_voltage
                direction: output
                unit: V
                pin: TP_VOUT
                bands:
                  - nominal: 0.05
            pins:
              TP_VOUT:
                designator: TP1
                net: VOUT_3V3
            """
        )
    )
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini Fixture
            parts: [mini]
            connections:
              vout_dc:
                uut_pin: TP_VOUT
                instrument_role: dmm
                instrument_channel: '1'
                function: dc_voltage
              vout_ac:
                uut_pin: TP_VOUT
                instrument_role: scope
                instrument_channel: '1'
                function: ac_voltage
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(context, verify):
                # rail_3v3 (function=dc_voltage) → vout_dc on dmm
                dc_conns = list(context.connections.for_characteristic("rail_3v3"))
                assert [c.name for c in dc_conns] == ["vout_dc"]
                assert dc_conns[0].instrument_role == "dmm"
                # rail_3v3_ripple (function=ac_voltage) → vout_ac on scope
                ac_conns = list(context.connections.for_characteristic("rail_3v3_ripple"))
                assert [c.name for c in ac_conns] == ["vout_ac"]
                assert ac_conns[0].instrument_role == "scope"
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rail:
                characteristics: [rail_3v3, rail_3v3_ripple]
                limits:
                  v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
                  ripple: {characteristic: rail_3v3_ripple, tolerance_pct: 20}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_function_unset_connection_is_fallback(
    pytester: pytest.Pytester,
) -> None:
    """A connection without ``function:`` is the fallback when no functioned alternative exists."""
    pytester.makeini(_INI)
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini Part
            revision: A
            characteristics:
              rail_3v3:
                function: dc_voltage
                direction: output
                unit: V
                pin: TP_VOUT
                bands:
                  - nominal: 3.3
            pins:
              TP_VOUT:
                designator: TP1
                net: VOUT_3V3
            """
        )
    )
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini Fixture
            parts: [mini]
            connections:
              vout_legacy:
                uut_pin: TP_VOUT
                instrument_role: dmm
                instrument_channel: '1'
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(context, verify):
                conns = list(context.connections)
                # Function-unset connection is the fallback when there's
                # no function-specific alternative for the char.
                assert [c.name for c in conns] == ["vout_legacy"]
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_rail:
                characteristics: [rail_3v3]
                limits:
                  v_rail: {characteristic: rail_3v3, tolerance_pct: 2}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1)


def test_raising_inner_characteristic_loop_does_not_leak_into_next_test(
    pytester: pytest.Pytester,
) -> None:
    """A ``for_characteristic`` loop body that raises resets its active characteristic.

    Two characteristics are in scope so there is no single-char ambient
    default to mask the leak. Test B's own marker limit must resolve, not
    the spec limit of the characteristic test A left active.
    """
    pytester.makeini(_INI)
    _write_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest
            from testerkit.execution._state import get_active_characteristic

            @pytest.mark.testerkit_characteristics(["rail_3v3", "dropout"])
            @pytest.mark.testerkit_limits(**{"rail_3v3.voltage": {"tolerance_pct": 2.0}})
            def test_a_raises(context, verify):
                for char_id in context.characteristics:
                    for conn in context.connections.for_characteristic(char_id):
                        raise RuntimeError("boom")

            @pytest.mark.testerkit_limits(output_voltage={"low": 3.2, "high": 3.4, "unit": "V"})
            def test_b_own_limit(verify):
                assert get_active_characteristic() is None
                verify("output_voltage", 3.31)
            """
        )
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1, failed=1)


def test_a_check_is_not_taken_at_another_characteristics_pin(pytester: pytest.Pytester) -> None:
    """Limits on two characteristics: the plain loop stops, ``for_characteristic`` does not.

    One run holds every case. Nothing warns before a loop is at a wrong pin: what a test does
    with its connections is known only then (#365).
    """
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest
            from testerkit.config_errors import ConfigError

            pytestmark = [
                pytest.mark.testerkit_characteristics(["rail_3v3", "idle_current"]),
                pytest.mark.testerkit_limits(
                    v_rail={"characteristic": "rail_3v3", "tolerance_pct": 2},
                    i_idle={"characteristic": "idle_current", "tolerance_pct": 20},
                ),
            ]

            @pytest.mark.parametrize("verb", ["verify", "measure"])
            def test_plain_loop(context, request, verb):
                check = request.getfixturevalue(verb)
                taken, refused = [], []
                for conn in context.connections:
                    try:
                        check("i_idle", 0.05)
                        taken.append(conn.uut_pin)
                    except ConfigError as exc:
                        assert "is on pin TP_VIN" in str(exc)
                        assert "'vout_measure', on TP_VOUT, is the active one" in str(exc)
                        refused.append(conn.uut_pin)
                assert (taken, refused) == (["TP_VIN"], ["TP_VOUT"])

            def test_own_pins(context, verify):
                for conn in context.connections.for_characteristic("idle_current"):
                    assert verify("i_idle", 0.05).uut_pin == "TP_VIN"

            def test_by_name(context, verify):
                context.connections["vout_measure"]
                verify("v_rail", 3.3)

            def test_break_in_nested_loops(context, verify):
                for _ in context.connections.for_characteristic("rail_3v3"):
                    for _ in context.connections.for_characteristic("idle_current"):
                        break

            def test_after_it_no_pin_is_active(context, verify, measure):
                assert measure("volts", 5.0).uut_pin is None
                for _ in context.connections:
                    break

            def test_explicit_limit_only_labels(context, verify):
                for conn in context.connections:
                    verify("seen", 1.0, limit={"low": 0, "characteristic": "idle_current"})
            """
        )
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=7)
    assert "a loop over" not in str(result.stdout)


def test_a_pin_two_characteristics_share_is_visited_for_each(pytester: pytest.Pytester) -> None:
    """Output voltage and dropout on one pin and connection: the dropout check once never ran,
    so a dead part passed. A loop with nothing to visit is an error for the same reason."""
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    part = pytester.path / "parts" / "mini.yaml"
    more = """characteristics:
  dropout: {function: dc_voltage, direction: output, unit: V, pin: TP_VOUT,
            bands: [{nominal: 0.18}]}
  noise: {function: dc_voltage, direction: output, unit: V, net: VOUT_3V3,
          bands: [{nominal: 0.05}]}
"""
    part.write_text(part.read_text().replace("characteristics:\n", more))
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            pytestmark = [
                pytest.mark.testerkit_characteristics(
                    ["rail_3v3", "dropout", "idle_current", "noise"]
                ),
                pytest.mark.testerkit_limits(
                    v_rail={"characteristic": "rail_3v3", "tolerance_pct": 2},
                    dropout={"characteristic": "dropout", "tolerance_pct": 10},
                    noise={"characteristic": "noise", "tolerance_pct": 10},
                ),
            ]

            def test_shared(context, verify):
                for conn in context.connections.for_characteristic("rail_3v3"):
                    verify("v_rail", 3.31)
                for conn in context.connections.for_characteristic("dropout"):
                    verify("dropout", 2.5)

            def test_own_net(context, verify):
                for conn in context.connections:
                    if conn.uut_pin == "TP_VOUT":
                        verify("noise", 0.05)

            def test_nothing_to_visit(context, verify):
                for conn in context.connections.for_characteristic("typo"):
                    verify("v_rail", 3.31)
            """
        )
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=1, failed=2)
    text = str(result.stdout)
    result.stdout.fnmatch_lines(["*test_shared FAILED*", "E *dropout*2.5*"])
    assert "characteristic 'typo' is not on part 'mini'" in text


def test_every_loop_visits_every_connection() -> None:
    """A second loop once visited nothing, so its checks were skipped (#176)."""
    vin, vout = (FixtureConnection(name=n, instrument_role="dmm") for n in ("vin", "vout"))
    connections = ConnectionIterator([vin, vout], {"vin": ["rail"], "vout": ["rail"]})
    saved = connections.for_characteristic("rail")

    for loop in (connections, saved):
        for _ in range(2):
            assert [c.name for c in loop] == ["vin", "vout"]
            assert get_active_connection() is None

    for _ in saved:
        break
    assert get_active_connection() is None
    assert [c.name for c in saved] == ["vin", "vout"]

    seen = []
    for outer in connections:
        for inner in connections:
            seen.append((outer.name, inner.name))
        assert get_active_connection() == outer.definition
        for _ in saved:
            break
        assert get_active_connection() == outer.definition
    assert seen == [(a, b) for a in ("vin", "vout") for b in ("vin", "vout")]
    assert get_active_connection() is None
    assert get_active_characteristic() is None


def test_a_limit_only_judges(pytester: pytest.Pytester) -> None:
    """A limit that names a characteristic adds no pins to a loop, and takes no instrument
    (Y393): not from the module or a class, not from a profile."""
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest
            from testerkit.pytest_plugin.reservation import item_take

            pytestmark = pytest.mark.testerkit_limits(
                rail_3v3={"tolerance_pct": 2},
                idle_current={"tolerance_pct": 20},
            )

            def test_lists_nothing(context, request, verify):
                assert context.characteristics == ()
                with pytest.raises(Exception, match="no connection to visit"):
                    len(context.connections)
                assert not item_take(request.node).roles
                assert verify("rail_3v3", 3.3).characteristic == "rail_3v3"

            @pytest.mark.testerkit_characteristics("rail_3v3")
            def test_one_of_two_listed(context):
                assert [c.uut_pin for c in context.connections] == ["TP_VOUT"]

            class TestClass:
                pytestmark = pytest.mark.testerkit_limits(i_idle={
                    "characteristic": "idle_current", "tolerance_pct": 20})

                @pytest.mark.testerkit_characteristics("rail_3v3")
                def test_same_from_a_class(self, context):
                    assert [c.uut_pin for c in context.connections] == ["TP_VOUT"]

            def test_from_a_profile(context):
                assert [c.uut_pin for c in context.connections] == ["TP_VOUT"]

            def test_for_characteristic_without_a_list(context, verify):
                for conn in context.connections.for_characteristic("idle_current"):
                    assert conn.uut_pin == "TP_VIN"
                    assert verify("idle_current", 0.05).characteristic == "idle_current"
                for conn in context.connections.for_characteristic("rail_3v3"):
                    assert conn.uut_pin == "TP_VOUT"

            def test_unknown_characteristic(context):
                context.connections.for_characteristic("rail_3v")
            """
        )
    )
    write_default_profile(
        pytester,
        textwrap.dedent(
            """
            steps:
              test_from_a_profile:
                characteristics: [rail_3v3]
                limits:
                  rail_3v3: null
                  idle_current: {low: 0, high: 1, unit: A}
                  v_other: {characteristic: idle_current, tolerance_pct: 20}
            """
        ),
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=5, failed=1)
    result.stdout.fnmatch_lines(["*'rail_3v' is not on part*", "*idle_current, rail_3v3*"])


def test_a_tolerance_takes_its_own_name_and_never_a_siblings(pytester: pytest.Pytester) -> None:
    """``name: {tolerance_pct: 2}`` under a characteristic's name is about that characteristic.
    Under another name it takes the one the step lists or the loop names, else it is an error."""
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            pytestmark = pytest.mark.testerkit_limits(
                rail_3v3={"tolerance_pct": 2},
                v_other={"tolerance_pct": 2},
            )

            @pytest.mark.testerkit_characteristics("idle_current")
            def test_own_name_beats_the_list(verify):
                row = verify("rail_3v3", 3.3)
                assert (row.characteristic, row.limit_nominal) == ("rail_3v3", 3.3)

            @pytest.mark.testerkit_characteristics("rail_3v3")
            def test_the_listed_one(verify):
                assert verify("v_other", 3.3).characteristic == "rail_3v3"

            def test_the_loops_one(context, verify):
                for _ in context.connections.for_characteristic("rail_3v3"):
                    assert verify("v_other", 3.3).characteristic == "rail_3v3"

            @pytest.mark.testerkit_limits(
                v_linked={"characteristic": "rail_3v3", "tolerance_pct": 2})
            def test_not_a_siblings(verify):
                verify("v_other", 3.3)
            """
        )
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(passed=3, failed=1)
    result.stdout.fnmatch_lines(["*states a tolerance but no `nominal`*"])


def test_a_loop_in_a_step_that_lists_nothing_says_what_to_add(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    _write_two_char_part(pytester)
    _write_fixture(pytester)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_limits(rail_3v3={"tolerance_pct": 2})
            def test_one_named(context):
                for _ in context.connections:
                    pass

            @pytest.mark.testerkit_limits(v_in={"characteristic": "idle_current", "low": 0,
                                                "high": 1, "unit": "A"})
            def test_named_beside_numbers(context):
                for _ in context.connections:
                    pass

            def test_none_named(context):
                for _ in context.connections:
                    pass
            """
        )
    )
    result = pytester.runpytest("-v", "--fixture-definition=fixtures/mini.yaml")
    result.assert_outcomes(failed=3)
    text = str(result.stdout)
    assert "characteristics: [rail_3v3]" in text
    assert 'for_characteristic("rail_3v3")' in text
    assert "characteristics: [idle_current]" in text
    assert "characteristics: [<name>]" in text and "idle_current, rail_3v3" in text


@pytest.mark.parametrize("no_fixture_for", [(), ("rail_3v3",)], ids=["nothing", "no fixture"])
@pytest.mark.parametrize(
    "ask",
    [iter, len, bool, lambda c: c.keys(), lambda c: c.values()],
    ids=["loop", "len", "if", "keys", "values"],
)
def test_every_way_to_take_all_connections_is_an_error_where_a_loop_is(
    ask: Callable[[ConnectionIterator], object], no_fixture_for: tuple[str, ...]
) -> None:
    """Else a test that takes them all checks nothing, and passes (Y233)."""
    connections = ConnectionIterator([], no_fixture_for=no_fixture_for)
    with pytest.raises(ConfigError):
        ask(connections)


@pytest.mark.parametrize(
    ("listed", "visited"),
    [(["vin_volt", "vin_amp"], ["vin_amp"]), (["vin_volt"], [])],
    ids=["both meters", "voltmeter only"],
)
def test_for_characteristic_skips_a_listed_instrument_of_another_function(
    listed: list[str], visited: list[str]
) -> None:
    """A current is not read with the voltmeter that is at the same pin; none left is an
    error that names both (Y404)."""
    current = SimpleNamespace(resolved_pins=["TP_VIN"], function=MeasurementFunction.DC_CURRENT)
    part = SimpleNamespace(characteristics={"idle_current": current})
    functions = {
        "vin_volt": MeasurementFunction.DC_VOLTAGE,
        "vin_amp": MeasurementFunction.DC_CURRENT,
    }
    connections = [
        FixtureConnection(
            name=name, instrument_role=name, uut_pin="TP_VIN", function=functions[name]
        )
        for name in listed
    ]
    before = get_active_part_context()
    set_active_part_context(cast(Any, SimpleNamespace(part=part)))
    try:
        iterator = ConnectionIterator(connections, listed_connections=True)
        if visited:
            assert [c.name for c in iterator.for_characteristic("idle_current")] == visited
        else:
            said = "vin_volt measures dc_voltage, idle_current is dc_current"
            with pytest.raises(ConfigError, match=said):
                iterator.for_characteristic("idle_current")
    finally:
        set_active_part_context(before)
