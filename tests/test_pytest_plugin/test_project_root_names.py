"""pytest reads the project's ``dimensions:`` / ``units:`` from its own project root (L2-10a).

The names and units come from the project pytest runs in (its rootdir), not from the
directory pytest was started in.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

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
    name: Fan board
    part_number: FAN-1
    characteristics:
      speed:
        function: frequency
        direction: output
        unit: rpm
        pin: SPEED
        bands:
          - value: 3000
    pins:
      SPEED:
        designator: J1.1
        type: signal
    """
)

_TEST = textwrap.dedent(
    """
    from testerkit.models.capability import SpecBand, band_matches

    def test_part_and_bands(part):
        assert part.characteristics["speed"].unit == "rpm"
        band = SpecBand.model_validate({"when": {"ripple": {"low": 1, "high": 5, "unit": "V"}}})
        # `ripple` has the standard unit mV, so 1 V .. 5 V reads as 1000 .. 5000 mV.
        assert band_matches(band, {"ripple": 2000})
    """
)


def _project(pytester: pytest.Pytester) -> Path:
    pytester.makeini(_INI)
    (pytester.path / "testerkit.yaml").write_text(
        "name: p\ndimensions:\n  ripple: {unit: mV}\nunits:\n  rpm: {quantity: frequency}\n"
    )
    (pytester.path / "parts").mkdir()
    (pytester.path / "parts" / "fan.yaml").write_text(_PART)
    (pytester.path / "tests").mkdir()
    (pytester.path / "tests" / "test_a.py").write_text(_TEST)
    return pytester.path


def test_pytest_started_in_a_subfolder_reads_the_project_names(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _project(pytester)
    monkeypatch.chdir(root / "tests")
    result = pytester.runpytest("-p", "no:cacheprovider", "test_a.py")
    result.assert_outcomes(passed=1)


def test_pytest_started_outside_the_project_reads_the_project_names(
    pytester: pytest.Pytester,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = _project(pytester)
    monkeypatch.chdir(tmp_path_factory.mktemp("elsewhere"))
    result = pytester.runpytest(
        "-p", "no:cacheprovider", "--rootdir", str(root), str(root / "tests" / "test_a.py")
    )
    result.assert_outcomes(passed=1)
