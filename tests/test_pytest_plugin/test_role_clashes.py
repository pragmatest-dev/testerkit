"""One instrument name in both ``conftest.py`` and the station is refused (docs issue 57)."""

from __future__ import annotations

from pathlib import Path

import pytest

from testerkit.cli.validate import validate_project
from testerkit.execution.role_clashes import station_save_warnings
from tests.test_execution.inner_run import run_pytest

pytest_plugins = ["pytester"]

_FILES = {
    "pytest.ini": (
        "[pytest]\naddopts = -p no:testerkit -p testerkit.pytest_plugin\n"
        "asyncio_default_fixture_loop_scope = function\n"
    ),
    "testerkit.yaml": "name: demo\n",
    "stations/bench.yaml": (
        "instruments:\n  dmm:\n    type: dmm\n    mock: true\n"
        "  psu:\n    type: psu\n    mock: true\n"
        "  eload:\n    type: electronic_load\n    mock: true\n"
    ),
    # A wrapper with its own name is the supported way; ``helpers`` holds an imported one.
    "conftest.py": (
        "import pytest\nfrom helpers import psu\n\n"
        "@pytest.fixture\ndef dmm():\n    return object()\n\n"
        "@pytest.fixture\ndef powered_eload(eload):\n    return eload\n"
    ),
    "helpers.py": "import pytest\n\n@pytest.fixture\ndef psu():\n    return object()\n",
    "test_x.py": "def test_x(powered_eload):\n    pass\n",
}


def _write(root: Path) -> None:
    for name, text in _FILES.items():
        (root / name).parent.mkdir(exist_ok=True)
        (root / name).write_text(text)


def test_listing_the_tests_refuses_a_name_both_define(pytester: pytest.Pytester) -> None:
    _write(pytester.path)
    result = run_pytest(pytester, "--collect-only", "--station=bench")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    text = "\n".join([*result.outlines, *result.errlines])
    assert "`dmm` is a fixture in" in text
    assert "`psu` is a fixture in" in text  # imported into conftest.py
    assert "`eload` is a fixture" not in text


def test_the_refusal_reaches_the_user_under_xdist(pytester: pytest.Pytester) -> None:
    _write(pytester.path)
    result = run_pytest(pytester, "-n", "2", "--station=bench")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    text = "\n".join([*result.outlines, *result.errlines])
    assert text.count("`dmm` is a fixture in") == 1


def test_validate_and_a_station_save_report_it(tmp_path: Path) -> None:
    _write(tmp_path)
    report = validate_project(tmp_path)
    errors = [e for result in report.files for e in result.errors]
    assert report.failed == 1
    assert "`dmm` is a fixture in" in "".join(errors)
    assert "delete `dmm` from conftest.py" in "".join(errors)
    [warning] = station_save_warnings("bench", tmp_path)
    assert "`dmm` is a fixture in" in warning
