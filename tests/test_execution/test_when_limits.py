"""Condition-indexed limit bands — ``when:`` matching at measurement time.

Covers the ``bands:`` shape: each measurement value is a dict whose
top-level fields are defaults; an optional ``bands:`` list holds
``{when: ..., <override fields>}`` entries that override the defaults
when their ``when:`` clause matches the active vector params (mirroring
``SpecBand.when``). Bands are covered subsets, not an ordered list: the
innermost band holding the values applies. No band holds them → the
entry's own top-level bounds; none → the step is ERRORED.
"""

from __future__ import annotations

import textwrap

import pytest
from pydantic import ValidationError

from testerkit.models.sequence import SequenceLimit
from testerkit.models.test_config import MeasurementLimitConfig
from tests.test_execution.test_sequence_run import write_default_profile

pytest_plugins = ["pytester"]


_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)


def _write_limits_profile(pytester: pytest.Pytester, limits: str) -> None:
    """The default profile: *limits* (a ``limits:`` block) on the ``test_rail`` step."""
    write_default_profile(
        pytester,
        "steps:\n  test_rail:\n" + textwrap.indent(textwrap.dedent(limits), "    "),
    )


def test_single_band_empty_when_always_matches(pytester: pytest.Pytester) -> None:
    """A single band with ``when: {}`` (or omitted) matches any params."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(verify):
                verify("v_rail", 3.30)
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail:
                  unit: V
                  bands:
                    - {when: {}, low: 3.2, high: 3.4}
"""
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)


def test_multi_band_selects_matching_by_parametrize(pytester: pytest.Pytester) -> None:
    """Multi-band list — the band matching the active parametrize row applies."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.parametrize("input_voltage", [5.0, 3.3])
            def test_rail(verify, input_voltage):
                # Under input_voltage=5.0: band1 applies (low=3.2 high=3.4) → 3.30 passes.
                # Under input_voltage=3.3: band2 applies (low=3.1 high=3.5) → 3.30 passes.
                verify("v_rail", 3.30)
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail:
                  unit: V
                  bands:
                    - {when: {input_voltage: 5.0}, low: 3.2, high: 3.4}
                    - {when: {input_voltage: 3.3}, low: 3.1, high: 3.5}
"""
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=2)


def test_multi_band_bounds_differ_per_row(pytester: pytest.Pytester) -> None:
    """Distinct bands impose distinct bounds — one row passes, the other fails."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.parametrize("input_voltage", [5.0, 3.3])
            def test_rail(verify, input_voltage):
                # Reading 3.30 fits the 5.0 band (3.2–3.4) but not
                # the 3.3 band (3.35–3.40).
                verify("v_rail", 3.30)
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail:
                  bands:
                    - {when: {input_voltage: 5.0}, low: 3.2, high: 3.4}
                    - {when: {input_voltage: 3.3}, low: 3.35, high: 3.40}
"""
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1, failed=1)


def test_multi_band_two_keys_anded(pytester: pytest.Pytester) -> None:
    """``when:`` keys are ANDed — both must match for the band to apply."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.parametrize("input_voltage,load", [(5.0, 0.1), (5.0, 0.8)])
            def test_rail(verify, input_voltage, load):
                # input_voltage=5.0,load=0.1 → band1 (3.2–3.4): 3.30 passes.
                # input_voltage=5.0,load=0.8 → band2 (2.9–3.1): 3.30 fails.
                verify("v_rail", 3.30)
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail:
                  bands:
                    - {when: {input_voltage: 5.0, load: 0.1}, low: 3.2, high: 3.4}
                    - {when: {input_voltage: 5.0, load: 0.8}, low: 2.9, high: 3.1}
"""
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1, failed=1)


def test_no_band_matches_falls_back_to_siblings(pytester: pytest.Pytester) -> None:
    """No band matches active params → sibling values act as catch-all.

    The siblings to ``bands:`` *are* the catch-all by design of
    :class:`MeasurementLimitConfig`. With ``low/high`` set at the
    parent level, the measurement resolves against those when no
    band matches. (input_voltage=12.0 misses both declared bands → catch-all
    3.0–3.6 applies → 3.30 passes.)
    """
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.parametrize("input_voltage", [12.0])
            def test_rail(verify, input_voltage):
                verify("v_rail", 3.30)
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail:
                  low: 3.0
                  high: 3.6
                  unit: V
                  bands:
                    - {when: {input_voltage: 5.0}, low: 3.2, high: 3.4}
                    - {when: {input_voltage: 3.3}, low: 3.1, high: 3.5}
"""
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)


def test_no_band_matches_no_siblings_errors_via_verify(pytester: pytest.Pytester) -> None:
    """No band matches AND no top-level bounds → the step is ERRORED, never "no limit"."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.parametrize("input_voltage", [12.0])
            def test_rail(verify, input_voltage):
                verify("v_rail", 99.0)  # no band matches input_voltage=12.0
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail:
                  bands:
                    - {when: {input_voltage: 5.0}, low: 3.2, high: 3.4}
                    - {when: {input_voltage: 3.3}, low: 3.1, high: 3.5}
"""
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*measurement 'v_rail': no limit band holds input_voltage=12*"])


def test_no_band_matches_measure_errors(pytester: pytest.Pytester) -> None:
    """A value in a gap is an error on the record-only path too (Y23)."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.parametrize("input_voltage", [12.0])
            def test_rail(measure, input_voltage):
                measure("v_rail", 99.0)
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail:
                  bands:
                    - {when: {input_voltage: 5.0}, low: 3.2, high: 3.4}
                    - {when: {input_voltage: 3.3}, low: 3.1, high: 3.5}
"""
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*measurement 'v_rail': no limit band holds input_voltage=12*"])


def test_scalar_dict_shape_still_resolves(pytester: pytest.Pytester) -> None:
    """A flat ``limits.<name>: {low, high}`` mapping (not a list) still works."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(verify):
                verify("v_rail", 3.30)
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail: {low: 3.2, high: 3.4, unit: V}
            """
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)


def test_band_with_tolerance_pct_and_characteristic(pytester: pytest.Pytester) -> None:
    """Band using ``tolerance_pct`` against a part characteristic.

    The characteristic provides the nominal (3.3 V); the band applies
    ±2% at input_voltage=5.0, ±5% at input_voltage=3.3. With the reading
    3.30 equal to the nominal, both rows pass.
    """
    pytester.makeini(_INI)
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini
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
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.parametrize("input_voltage", [5.0, 3.3])
            def test_rail(verify, input_voltage):
                verify("v_rail", 3.30)
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail:
                  bands:
                    - {when: {input_voltage: 5.0}, characteristic: rail_3v3, tolerance_pct: 2}
                    - {when: {input_voltage: 3.3}, characteristic: rail_3v3, tolerance_pct: 5}
"""
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=2)


def test_characteristic_with_no_band_for_the_values_errors(pytester: pytest.Pytester) -> None:
    """A part characteristic's bands that do not hold the vector: ERRORED, not "no limit"."""
    pytester.makeini(_INI)
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "mini.yaml").write_text(
        textwrap.dedent(
            """
            name: Mini
            characteristics:
              rail_3v3:
                function: dc_voltage
                direction: output
                unit: V
                pin: TP_VOUT
                bands:
                  - when: {temperature: {low: 0, high: 50}}
                    nominal: 3.3
            pins:
              TP_VOUT:
                designator: TP1
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.parametrize("temperature", [85])
            def test_rail(verify, temperature):
                verify("v_rail", 3.30)
            """
        )
    )
    _write_limits_profile(
        pytester,
        textwrap.dedent(
            """
            limits:
                v_rail:
                  characteristic: rail_3v3
                  tolerance_pct: 2
            """
        ),
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*characteristic 'rail_3v3' of part *has no spec band at *"])


def test_a_band_with_only_a_tolerance_under_an_entry_with_a_characteristic_is_refused() -> None:
    """The band takes nothing from beside `bands:` (Y347), so it would be read as a tolerance of
    the step's characteristic, which can be another than the entry says."""
    entry = {
        "characteristic": "rail_3v3",
        "bands": [{"when": {"vin": 5.0}, "tolerance_pct": 2}],
    }
    with pytest.raises(ValidationError, match="name the characteristic in the band"):
        MeasurementLimitConfig.model_validate(entry)
    entry["bands"] = [{"when": {"vin": 5.0}, "characteristic": "rail_3v3", "tolerance_pct": 2}]
    MeasurementLimitConfig.model_validate(entry)
    entry = {"characteristic": {"param": "rail"}, "bands": [{"tolerance_pct": 2}]}
    with pytest.raises(ValidationError, match=r"`characteristic: \{param: rail\}`"):
        SequenceLimit.model_validate(
            entry | {"bands": [{"when": {"vin": 5.0}, "tolerance_pct": 2}]}
        )
