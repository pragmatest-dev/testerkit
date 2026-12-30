"""A measurement named after a part characteristic is judged by it, on every path (L2-10a).

With no limit entry of its own, ``verify("vout", v)`` falls back to the part
characteristic of that name at the active vector's values. The pytest path and
``TestHarness`` share that one fallback: a band gap is an error on both.
"""

from __future__ import annotations

import textwrap
import uuid
from pathlib import Path

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution._state import set_active_part_context
from testerkit.execution.harness import TestHarness
from testerkit.execution.vectors import Vector
from testerkit.parts.context import PartContext

pytest_plugins = ["pytester"]


@pytest.fixture(autouse=True)
def _no_part_left_behind():
    """The in-process sessions publish their part as the active one; leave none behind for the
    tests that run after this file in the same worker."""
    yield
    set_active_part_context(None)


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
    part_number: PN-FALLBACK
    characteristics:
      vout:
        function: dc_voltage
        direction: output
        unit: V
        pin: TP_VOUT
        bands:
          - when: {temperature: {low: 0, high: 50}}
            nominal: 3.3
            accuracy: {pct_reading: 10}
    pins:
      TP_VOUT:
        designator: TP1
        net: VOUT
    """
)


def _run(pytester: pytest.Pytester, temperature: int, value: float) -> pytest.RunResult:
    pytester.makeini(_INI)
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "widget.yaml").write_text(_PART)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            f"""
            import pytest

            @pytest.mark.parametrize("temperature", [{temperature}])
            def test_m(verify, temperature):
                verify("vout", {value})
            """
        )
    )
    return pytester.runpytest(
        "-p", "no:cacheprovider", f"--uut-serial-number=s-{uuid.uuid4().hex[:8]}"
    )


def test_a_swept_test_resolves_the_characteristic_at_its_vector(pytester: pytest.Pytester) -> None:
    result = _run(pytester, temperature=25, value=3.3)
    result.assert_outcomes(passed=1)


def test_a_swept_test_outside_every_band_names_the_values(pytester: pytest.Pytester) -> None:
    result = _run(pytester, temperature=150, value=3.3)
    result.assert_outcomes(failed=1)
    result.stdout.fnmatch_lines(["*temperature*150*"])


@pytest.fixture
def part_context(tmp_path: Path) -> PartContext:
    path = tmp_path / "widget.yaml"
    path.write_text(_PART)
    return PartContext.from_file(path)


def _harness_at(part_context: PartContext, temperature: int) -> TestHarness:
    harness = TestHarness(part_context=part_context)
    harness._current_vector = Vector(temperature=temperature, _index=0)
    return harness


def test_harness_resolves_the_characteristic_at_its_vector(part_context: PartContext) -> None:
    limit = _harness_at(part_context, 25)._resolve_limit("vout")
    assert limit is not None
    assert limit.characteristic == "vout"


def test_harness_band_gap_is_an_error_like_pytest(part_context: PartContext) -> None:
    with pytest.raises(ConfigError, match="temperature"):
        _harness_at(part_context, 150)._resolve_limit("vout")


def test_band_gap_error_reads_as_yaml_and_names_part_and_characteristic(
    part_context: PartContext,
) -> None:
    with pytest.raises(ConfigError) as info:
        _harness_at(part_context, 150)._resolve_limit("vout")
    text = str(info.value)
    assert "'vout'" in text
    assert "'widget'" in text
    assert "temperature=150" in text
    assert "{temperature: {low: 0, high: 50}}" in text
    assert "RangeSpec" not in text
    assert "Comparator" not in text


def test_harness_name_that_is_no_characteristic_stays_unchecked(part_context: PartContext) -> None:
    assert _harness_at(part_context, 25)._resolve_limit("not_a_characteristic") is None


def test_the_warning_says_the_band_judges_nothing(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    (pytester.path / "parts").mkdir()
    part = _PART.replace("        accuracy: {pct_reading: 10}\n", "")
    (pytester.path / "parts" / "widget.yaml").write_text(part)
    pytester.makepyfile(
        test_seq="import pytest\n\n"
        "@pytest.mark.parametrize('temperature', [25])\n"
        "def test_m(verify, temperature):\n"
        "    verify('vout', 3.3)\n"
    )
    serial = f"--uut-serial-number=s-{uuid.uuid4().hex[:8]}"
    result = pytester.runpytest("-p", "no:cacheprovider", "-W", "default", serial)
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines(["*states only `nominal`, which judges nothing*"])
