"""``require_characteristics``: with a part in use, every measurement names a
``characteristic``, checked at the end of each step."""

from __future__ import annotations

import textwrap
import uuid

import pytest

from testerkit.config_errors import ConfigError
from testerkit.execution.harness import TestHarness
from testerkit.models.test_config import Limit
from testerkit.parts.context import PartContext
from testerkit.store import load_part
from tests.test_execution.inner_run import Recorded, run_pytest
from tests.test_execution.test_sequence_run import INI, read_back

pytest_plugins = ["pytester"]

_PART = textwrap.dedent(
    """
    name: Buck
    characteristics:
      v_rail:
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

_TEST = textwrap.dedent(
    """
    def test_rail(measure):
        measure("v_rail", 3.3)
        measure("scratch", 1.0)
    """
)


def _project(pytester: pytest.Pytester, *, required: bool, with_part: bool = True) -> None:
    pytester.makeini(INI)
    yaml = "name: demo\n"
    if required:
        yaml += "phases:\n  development:\n    require_characteristics: true\n"
    (pytester.path / "testerkit.yaml").write_text(yaml)
    if with_part:
        (pytester.path / "parts").mkdir()
        (pytester.path / "parts" / "buck.yaml").write_text(_PART)
    (pytester.path / "test_rail.py").write_text(_TEST)


def _run(pytester: pytest.Pytester):
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, "-v", f"--uut-serial-number={serial}", "--mock-instruments")
    return result, read_back(serial, want=1)


def test_required_fails_the_test_naming_measurement_requirement_and_line(
    pytester: pytest.Pytester,
) -> None:
    _project(pytester, required=True)
    result, (run, steps) = _run(pytester)
    result.assert_outcomes(failed=1)
    text = "\n".join(result.outlines)
    assert "policy 'require_characteristics' (testerkit.yaml:4)" in text
    assert "'scratch' names no characteristic" in text
    assert steps[0].outcome == "failed"
    assert "scratch" in (steps[0].message or "")


def test_required_passes_when_every_measurement_is_linked(pytester: pytest.Pytester) -> None:
    _project(pytester, required=True)
    (pytester.path / "test_rail.py").write_text(
        'def test_rail(measure):\n    measure("v_rail", 3.3)\n'
    )
    result, _ = _run(pytester)
    result.assert_outcomes(passed=1)


def test_not_required_is_not_checked(pytester: pytest.Pytester) -> None:
    _project(pytester, required=False)
    result, _ = _run(pytester)
    result.assert_outcomes(passed=1)


def test_no_part_in_use_does_not_start(pytester: pytest.Pytester) -> None:
    """A rule nobody could check is not met (phases design rule 5)."""
    _project(pytester, required=True, with_part=False)
    result = run_pytest(pytester)
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "no part is selected, so it cannot be checked" in "\n".join(result.errlines)


def test_the_strict_traceability_flag_is_gone(pytester: pytest.Pytester) -> None:
    _project(pytester, required=False)
    result = run_pytest(pytester, "--strict-traceability")
    assert result.ret != 0
    assert "unrecognized arguments: --strict-traceability" in "\n".join(result.errlines)


_FIXTURE = textwrap.dedent(
    """
    name: Bench
    parts: [buck]
    connections:
      vout:
        uut_pin: TP_VOUT
        instrument_role: dmm
        instrument_channel: "1"
    """
)

#: Each way a test names the characteristic of a reading that is not named after it.
_NAMED = {
    "verify": """
        def test_rail(verify):
            verify("a", 3.3, limit={"low": 3, "high": 4, "unit": "V"}, characteristic="v_rail")
    """,
    "measure": """
        def test_rail(measure):
            measure("a", 3.3, characteristic="v_rail")
    """,
    "marker_measure": """
        import pytest

        @pytest.mark.testerkit_characteristics(["v_rail"])
        def test_rail(measure):
            measure("a", 3.3)
    """,
    "marker_verify": """
        import pytest

        @pytest.mark.testerkit_characteristics(["v_rail"])
        def test_rail(verify):
            verify("a", 3.3, limit={"low": 3, "high": 4, "unit": "V"})
    """,
    "loop": """
        def test_rail(context, measure):
            import pytest

            for _ in context.connections.for_characteristic("v_rail"):
                measure("a", 3.3)

        test_rail = __import__("pytest").mark.testerkit_characteristics(["v_rail"])(test_rail)
    """,
}


def _named_run(pytester: pytest.Pytester, body: str, *plugins: Recorded):
    _project(pytester, required=True)
    (pytester.path / "fixtures").mkdir()
    (pytester.path / "fixtures" / "bench.yaml").write_text(_FIXTURE)
    (pytester.path / "test_rail.py").write_text(textwrap.dedent(body))
    serial = uuid.uuid4().hex
    result = run_pytest(
        pytester,
        "-v",
        f"--uut-serial-number={serial}",
        "--mock-instruments",
        "--fixture-definition=bench",
        plugins=list(plugins),
    )
    return result


@pytest.mark.parametrize("way", list(_NAMED))
def test_a_characteristic_the_test_names_is_saved_and_meets_it(
    pytester: pytest.Pytester, way: str
) -> None:
    recorded = Recorded()
    _named_run(pytester, _NAMED[way], recorded).assert_outcomes(passed=1)
    steps = recorded._run.steps
    rows = [
        m for s in steps for m in [*s.measurements, *(m for v in s.vectors for m in v.measurements)]
    ]
    assert [(m.name, m.characteristic) for m in rows] == [("a", "v_rail")]


@pytest.mark.parametrize(
    "call",
    [
        'measure("a", 3.3, characteristic="v_rial")',
        'measure("a", 3.3, limit={"low": 3, "high": 4, "unit": "V", "characteristic": "v_rial"})',
    ],
)
def test_a_characteristic_the_part_lacks_is_an_error(pytester: pytest.Pytester, call: str) -> None:
    result = _named_run(pytester, f"def test_rail(measure):\n    {call}\n")
    result.assert_outcomes(failed=1)
    out = "\n".join(result.outlines)
    assert "characteristic 'v_rial' is not on part" in out and "did you mean 'v_rail'?" in out


def test_the_harness_saves_the_characteristic_as_pytest_does(pytester: pytest.Pytester) -> None:
    _project(pytester, required=False)
    harness = TestHarness(part_context=PartContext(load_part(pytester.path / "parts/buck.yaml")))
    limit = {"low": 3, "high": 4, "unit": "V", "characteristic": "v_rial"}
    with harness.run_vector(harness.vectors[0]):
        assert harness.measure("v_rail", 3.3).characteristic == "v_rail"
        with pytest.raises(ConfigError, match="did you mean 'v_rail'"):
            harness.measure("a", 3.3, limit=Limit(**limit))
