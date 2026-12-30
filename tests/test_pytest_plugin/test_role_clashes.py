"""One instrument name in both ``conftest.py`` and the station is refused (docs issue 57)."""

from __future__ import annotations

import textwrap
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
    result = run_pytest(pytester, "--collect-only", "--station-definition=bench")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    text = "\n".join([*result.outlines, *result.errlines])
    assert "`dmm` is a fixture in" in text
    assert "`psu` is a fixture in" in text  # imported into conftest.py
    assert "`eload` is a fixture" not in text


def test_the_refusal_reaches_the_user_under_xdist(pytester: pytest.Pytester) -> None:
    _write(pytester.path)
    result = run_pytest(pytester, "-n", "2", "--station-definition=bench")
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


_STAND_INS = textwrap.dedent(
    """
    import pytest

    @pytest.fixture
    def dmm():
        return object()

    @pytest.fixture
    def psu(psu):
        return psu

    class TestRail:
        @pytest.fixture
        def eload(self, eload):
            return eload

        def test_rail(self, eload):
            pass

    def test_x(dmm, psu):
        pass
    """
)
_OWN_NAME = textwrap.dedent(
    """
    import pytest

    @pytest.fixture
    def my_dmm(dmm):
        return dmm

    def test_x(my_dmm):
        pass
    """
)


def _write_test_file(root: Path, body: str) -> None:
    _write(root)
    (root / "conftest.py").unlink()
    (root / "test_x.py").write_text(body)


def test_a_fixture_in_a_test_file_or_class_is_refused(pytester: pytest.Pytester) -> None:
    _write_test_file(pytester.path, _STAND_INS)
    result = run_pytest(pytester, "--collect-only", "--station-definition=bench")
    assert result.ret == pytest.ExitCode.USAGE_ERROR
    text = "\n".join([*result.outlines, *result.errlines])
    assert "`dmm` is a fixture in" in text
    assert "`def my_psu(psu):`" in text  # a wrapper too
    assert "(class TestRail)" in text
    assert "use mocks" in text


def test_validate_reads_test_files(tmp_path: Path) -> None:
    _write_test_file(tmp_path, _STAND_INS)
    report = validate_project(tmp_path)
    errors = "".join(e for result in report.files for e in result.errors)
    for role in ("dmm", "psu", "eload"):
        assert f"`{role}` is a fixture in" in errors
    assert "(class TestRail)" in errors


def test_a_wrapper_with_its_own_name_and_a_run_without_station(pytester: pytest.Pytester) -> None:
    _write_test_file(pytester.path, _OWN_NAME)
    assert (
        run_pytest(pytester, "--collect-only", "--station-definition=bench").ret
        == pytest.ExitCode.OK
    )
    (pytester.path / "stations" / "bench.yaml").unlink()
    (pytester.path / "test_x.py").write_text(_STAND_INS)
    assert run_pytest(pytester, "--collect-only").ret == pytest.ExitCode.OK


def test_validate_reads_the_projects_own_test_patterns(tmp_path: Path) -> None:
    _write(tmp_path)
    (tmp_path / "conftest.py").unlink()
    ini = tmp_path / "pytest.ini"
    ini.write_text(ini.read_text() + "python_files = check_*.py\npython_classes = Check\n")
    (tmp_path / "check_rail.py").write_text(
        "import pytest\n\nclass CheckRail:\n    @pytest.fixture\n    def dmm(self):\n"
        "        return 1\n\n    def test_rail(self, dmm):\n        pass\n"
    )
    report = validate_project(tmp_path)
    errors = "".join(e for result in report.files for e in result.errors)
    assert "(class CheckRail)" in errors


def test_a_wrapper_gets_the_role_the_step_points_it_at(pytester: pytest.Pytester) -> None:
    _write(pytester.path)
    (pytester.path / "conftest.py").unlink()
    (pytester.path / "stations" / "bench.yaml").write_text(
        "instruments:\n  dmm:\n    type: dmm\n    mock: true\n"
        "  other:\n    type: dmm\n    mock: true\n"
    )
    (pytester.path / "sequences").mkdir()
    (pytester.path / "sequences" / "s.yaml").write_text(
        "main:\n  - name: a\n    test: test_x.py::test_x\n    roles: {dmm: other}\n"
    )
    (pytester.path / "test_x.py").write_text(
        "import pytest\n\n@pytest.fixture\ndef my_dmm(dmm):\n    return dmm\n\n"
        "def test_x(my_dmm, instrument):\n    assert my_dmm is instrument('other')\n"
    )
    result = run_pytest(pytester, "--station-definition=bench", "--sequence=s")
    result.assert_outcomes(passed=1)


def test_validate_reads_settings_above_the_project_and_base_classes(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _write(project)
    (project / "conftest.py").unlink()
    (project / "pytest.ini").unlink()
    (tmp_path / "pytest.ini").write_text("[pytest]\npython_files = check_*.py\n")
    (project / "check_rail.py").write_text(
        "import pytest\n\nclass Bench:\n    @pytest.fixture\n    def dmm(self):\n"
        "        return 1\n\nclass TestRail(Bench):\n    def test_rail(self, dmm):\n"
        "        pass\n"
    )
    report = validate_project(project)
    errors = "".join(e for result in report.files for e in result.errors)
    assert "`dmm` is a fixture in" in errors
