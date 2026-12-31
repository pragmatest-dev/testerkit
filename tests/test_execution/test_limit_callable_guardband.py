"""``callable:`` limits and a limit's own ``guardband_pct`` apply on every path (F-17, Y81, Y82).

The pytest ``verify`` path and ``TestHarness`` share one resolver, so each rule
is checked on both.
"""

from __future__ import annotations

import textwrap
import uuid
from pathlib import Path

import pytest

from testerkit.execution.harness import TestHarness
from testerkit.execution.sidecar import resolve_limit_config
from testerkit.execution.vectors import Vector
from testerkit.models.enums import Comparator
from testerkit.models.test_config import MeasurementLimitConfig
from testerkit.parts.context import PartContext

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)

_PART = textwrap.dedent(
    """
    name: Widget
    revision: A
    part_number: PN-1
    characteristics:
      v_rail:
        function: dc_voltage
        direction: output
        unit: V
        pin: TP_VOUT
        bands:
          - nominal: 3.0
            accuracy: {pct_reading: 10}
    pins:
      TP_VOUT:
        designator: TP1
        net: VOUT_3V3
    """
)

_CALLABLE_TEST = textwrap.dedent(
    """
    import pytest
    from testerkit.models.test_config import Limit

    def limit_fn(ctx):
        return Limit(low=1.0, high=3.0, unit="V")

    @pytest.mark.testerkit_limits(m={"callable": "test_seq.limit_fn"})
    def test_marker(verify):
        verify("m", VALUE)
    """
)


def _serial() -> str:
    return f"--uut-serial-number=s-{uuid.uuid4().hex[:8]}"


@pytest.mark.parametrize(("value", "passed"), [(2.0, True), (3.5, False)])
def test_callable_limit_from_a_marker_judges_verify(
    pytester: pytest.Pytester, value: float, passed: bool
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_CALLABLE_TEST.replace("VALUE", str(value)))
    result = pytester.runpytest("-p", "no:cacheprovider", _serial())
    result.assert_outcomes(**({"passed": 1} if passed else {"failed": 1}))


@pytest.mark.parametrize(("value", "passed"), [(2.0, True), (3.5, False)])
def test_callable_limit_from_a_profile_judges_verify(
    pytester: pytest.Pytester, value: float, passed: bool
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            f"""
            from testerkit.models.test_config import Limit

            def limit_fn(ctx):
                return Limit(low=1.0, high=3.0, unit="V")

            def test_m(verify):
                verify("m", {value})
            """
        )
    )
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(
        "steps:\n  test_m:\n    limits:\n      m: {callable: test_seq.limit_fn}\n"
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "--test-profile=p", _serial())
    result.assert_outcomes(**({"passed": 1} if passed else {"failed": 1}))


@pytest.mark.parametrize(("value", "passed"), [(2.0, True), (1.2, False), (2.8, False)])
def test_limit_guardband_tightens_the_window(
    pytester: pytest.Pytester, value: float, passed: bool
) -> None:
    # {low: 1, high: 3} at 50% guardband = 1.5 .. 2.5
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            f"""
            import pytest

            @pytest.mark.testerkit_limits(m={{"low": 1, "high": 3, "guardband_pct": 50}})
            def test_m(verify):
                verify("m", {value})
            """
        )
    )
    result = pytester.runpytest("-p", "no:cacheprovider", _serial())
    result.assert_outcomes(**({"passed": 1} if passed else {"failed": 1}))


def test_profile_guardband_replaces_the_marker_limit_whole(pytester: pytest.Pytester) -> None:
    # Y79: a profile's named limit replaces the marker's whole, guardband included.
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_limits(m={"low": 1, "high": 3, "guardband_pct": 50})
            def test_m(verify):
                verify("m", 1.2)
            """
        )
    )
    (pytester.path / "testerkit.yaml").write_text("name: demo\n")
    (pytester.path / "profiles").mkdir()
    (pytester.path / "profiles" / "p.yaml").write_text(
        "steps:\n  test_m:\n    limits:\n      m: {low: 1, high: 3}\n"
    )
    result = pytester.runpytest("-p", "no:cacheprovider", "--test-profile=p", _serial())
    result.assert_outcomes(passed=1)


def test_guardband_option_is_gone(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq="def test_m(verify):\n    verify('m', 1, low=0, high=2)\n")
    result = pytester.runpytest("-p", "no:cacheprovider", "--guardband=10")
    assert result.ret != 0
    assert "unrecognized arguments: --guardband" in result.stderr.str()


@pytest.fixture
def part_context(tmp_path: Path) -> PartContext:
    path = tmp_path / "widget.yaml"
    path.write_text(_PART)
    return PartContext.from_file(path)


def test_characteristic_guardband_is_the_limits_own(part_context: PartContext) -> None:
    # spec 3.0 +/- 10% = 2.7 .. 3.3; 50% guardband = 2.85 .. 3.15
    plain = resolve_limit_config(
        MeasurementLimitConfig(characteristic="v_rail"), spec_ctx=part_context, params={}
    )
    tight = resolve_limit_config(
        MeasurementLimitConfig(characteristic="v_rail", guardband_pct=50),
        spec_ctx=part_context,
        params={},
    )
    assert plain is not None and tight is not None
    assert (plain.low, plain.high) == pytest.approx((2.7, 3.3))
    assert (tight.low, tight.high) == pytest.approx((2.85, 3.15))


def test_tolerance_guardband_is_the_limits_own(part_context: PartContext) -> None:
    # 3.0 +/- 10% = 2.7 .. 3.3; 50% guardband = 2.85 .. 3.15
    limit = resolve_limit_config(
        MeasurementLimitConfig(characteristic="v_rail", tolerance_pct=10, guardband_pct=50),
        spec_ctx=part_context,
        params={},
    )
    assert limit is not None
    assert (limit.low, limit.high) == pytest.approx((2.85, 3.15))


@pytest.mark.parametrize(
    ("entry", "low", "high"),
    [
        # characteristic alone: the matching edge of the spec window (L3c-16, Y164)
        ({"characteristic": "v_rail", "comparator": "LE"}, None, 3.3),
        ({"characteristic": "v_rail", "comparator": "GE"}, 2.7, None),
        # tolerance: the matching edge of nominal +/- tolerance
        ({"characteristic": "v_rail", "tolerance_pct": 10, "comparator": "LE"}, None, 3.3),
        ({"characteristic": "v_rail", "tolerance_pct": 10, "comparator": "GE"}, 2.7, None),
        ({"characteristic": "v_rail", "tolerance_abs": 0.5, "comparator": "LT"}, None, 3.5),
    ],
)
def test_one_sided_comparator_takes_its_bound_from_the_spec(
    part_context: PartContext, entry: dict[str, object], low: float | None, high: float | None
) -> None:
    cfg = MeasurementLimitConfig.model_validate(entry)
    limit = resolve_limit_config(cfg, spec_ctx=part_context, params={})
    assert limit is not None
    assert limit.comparator == cfg.comparator
    assert (limit.low, limit.high) == (
        pytest.approx(low) if low is not None else None,
        pytest.approx(high) if high is not None else None,
    )


def test_one_sided_guardband_tightens_the_open_side_bound(part_context: PartContext) -> None:
    cfg = MeasurementLimitConfig(
        characteristic="v_rail", tolerance_pct=10, comparator=Comparator.LE, guardband_pct=10
    )
    limit = resolve_limit_config(cfg, spec_ctx=part_context, params={})
    assert limit is not None
    assert limit.high == pytest.approx(3.3 - 0.33)


def test_harness_shares_the_resolver_guardband() -> None:
    harness = TestHarness(
        limits={"m": MeasurementLimitConfig(low=1, high=3, guardband_pct=50, unit="V")}
    )
    limit = harness._resolve_limit("m")
    assert limit is not None
    assert (limit.low, limit.high) == (1.5, 2.5)


def test_harness_shares_the_resolver_callable() -> None:
    # A callable limit tightened by its own guardband: the harness applies exactly what
    # the pytest path applies.
    harness = TestHarness(
        limits={
            "m": MeasurementLimitConfig(callable="Limit(low=1, high=3, unit='V')", guardband_pct=50)
        }
    )
    limit = harness._resolve_limit("m")
    assert limit is not None
    assert (limit.low, limit.high) == (1.5, 2.5)


def test_harness_band_row_has_the_unit_beside_bands() -> None:
    cfg = MeasurementLimitConfig.model_validate(
        {
            "nominal": 5,
            "tolerance_pct": 2,
            "unit": "V",
            "bands": [
                {"when": {"temperature": {"low": 60, "high": 85}}, "nominal": 4, "tolerance_pct": 2}
            ],
        }
    )
    harness = TestHarness(limits={"m": cfg})
    harness._current_vector = Vector(temperature=70, _index=0)
    limit = harness._resolve_limit("m")
    assert limit is not None
    assert limit.unit == "V"
    assert (limit.low, limit.high) == pytest.approx((3.92, 4.08))
