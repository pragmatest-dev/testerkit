"""A limit entry that states its own bounds is never replaced by the test-wide characteristic.

One characteristic in a test's scope becomes the test-wide default, used only
by entries that state no ``low`` / ``high`` / ``nominal`` themselves (Y79, F-15).
"""

from __future__ import annotations

import textwrap
import uuid
from pathlib import Path

import pytest

from testerkit.execution.sidecar import resolve_limit_config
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
          - nominal: 3.3
      v_aux:
        function: dc_voltage
        direction: output
        unit: V
        pin: TP_AUX
        bands:
          - nominal: 5.0
    pins:
      TP_VOUT:
        designator: TP1
        net: VOUT_3V3
      TP_AUX:
        designator: TP2
        net: AUX_5V
    """
)


def _run(
    pytester: pytest.Pytester, limit: str, value: float, *, with_part: bool
) -> pytest.RunResult:
    pytester.makeini(_INI)
    if with_part:
        (pytester.path / "parts").mkdir()
        (pytester.path / "parts" / "widget.yaml").write_text(_PART)
        # Iterating a characteristic's connections needs a fixture, named on the command line.
        (pytester.path / "fixtures").mkdir()
        (pytester.path / "fixtures" / "bench.yaml").write_text(
            "parts: [widget]\nconnections:\n  v: {uut_pin: TP_VOUT, instrument_role: dmm}\n"
        )
    characteristics = '@pytest.mark.testerkit_characteristics("v_rail")' if with_part else ""
    # A characteristic's connections must be iterated, so the measurement sits in the loop.
    measure = f'verify("v_rail", {value})'
    body = (
        f"    for _ in context.connections:\n        {measure}" if with_part else f"    {measure}"
    )
    pytester.makepyfile(
        test_seq=(
            "import pytest, yaml\n\n"
            f"{characteristics}\n"
            f"@pytest.mark.testerkit_limits(v_rail=yaml.safe_load({limit!r}))\n"
            "def test_m(verify, context):\n"
            f"{body}\n"
        )
    )
    args = ["-p", "no:cacheprovider", f"--uut-serial-number=s-{uuid.uuid4().hex[:8]}"]
    if with_part:
        args.append("--fixture-definition=bench")
    return pytester.runpytest(*args)


@pytest.mark.parametrize("with_part", [False, True], ids=["no-part", "part"])
@pytest.mark.parametrize(("value", "passed"), [(3.35, True), (3.5, False)])
def test_explicit_bounds_judge_the_value(
    pytester: pytest.Pytester, with_part: bool, value: float, passed: bool
) -> None:
    # The part's v_rail nominal is 3.3; 3.35 passes only under the explicit 3.2-3.4 bounds.
    result = _run(pytester, "{low: 3.2, high: 3.4}", value, with_part=with_part)
    result.assert_outcomes(**({"passed": 1} if passed else {"failed": 1}))


@pytest.mark.parametrize(("value", "passed"), [(3.35, True), (3.4, False)])
def test_tolerance_entry_derives_from_test_wide_characteristic(
    pytester: pytest.Pytester, value: float, passed: bool
) -> None:
    # 3.3 +/- 2% = 3.234 .. 3.366
    result = _run(pytester, "{tolerance_pct: 2}", value, with_part=True)
    result.assert_outcomes(**({"passed": 1} if passed else {"failed": 1}))


@pytest.fixture
def part_context(tmp_path: Path) -> PartContext:
    path = tmp_path / "widget.yaml"
    path.write_text(_PART)
    return PartContext.from_file(path)


def test_entry_characteristic_wins_over_test_wide(part_context: PartContext) -> None:
    # The entry's own characteristic and nominal are the window's centre; neither the
    # spec's 5.0 nor the test-wide v_rail (3.3) is used.
    cfg = MeasurementLimitConfig(characteristic="v_aux", nominal=4.0, tolerance_abs=0.1)
    limit = resolve_limit_config(cfg, spec_ctx=part_context, params={}, test_char="v_rail")
    assert limit is not None
    assert limit.characteristic == "v_aux"
    assert (limit.low, limit.high) == pytest.approx((3.9, 4.1))


def test_explicit_bounds_ignore_test_wide(part_context: PartContext) -> None:
    cfg = MeasurementLimitConfig(low=3.2, high=3.4)
    limit = resolve_limit_config(cfg, spec_ctx=part_context, params={}, test_char="v_rail")
    assert limit is not None
    assert (limit.low, limit.high) == (3.2, 3.4)


def test_nominal_tolerance_needs_no_part_and_ignores_test_wide() -> None:
    cfg = MeasurementLimitConfig(nominal=3.3, tolerance_abs=0.1)
    limit = resolve_limit_config(cfg, spec_ctx=None, params={}, test_char="v_rail")
    assert limit is not None
    assert (limit.low, limit.high) == pytest.approx((3.2, 3.4))
