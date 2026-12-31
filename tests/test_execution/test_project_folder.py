"""One project folder (Y284): the nearest ``testerkit.yaml`` at or above the current one."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit import connect, copies
from testerkit.api.runner import served_project_root
from testerkit.cli import station as station_cli
from testerkit.cli.validate import validate
from testerkit.data.data_dir import resolve_data_dir
from testerkit.execution import _git
from testerkit.instruments.pool import declared_identity
from testerkit.matching.service import recommend_from_catalog
from testerkit.mcp.tools import get_project_root
from testerkit.models.instrument import InstrumentRecord
from testerkit.models.names_and_units import PROJECT_FOLDER_ENV
from testerkit.store import copy_instrument_template
from testerkit.ui.shared.services import definition_file, walk_test_files
from tests.test_execution.inner_run import INI, run_pytest

_DRIVER = """
class Supply:
    def __init__(self, resource_name=None, **kwargs):
        raise AssertionError("a real driver was opened")
"""

_STATION = (
    "name: Bench\n"
    "instruments:\n"
    "  psu: {type: psu, driver: folder_drivers.Supply, resource_name: SUPPLY-ADDRESS}\n"
)


def _write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(copies.socket, "gethostname", lambda: "this-host")
    root = pytester.path
    _write(root, "pytest.ini", INI + "pythonpath = .\ntestpaths = tests\n")
    _write(root, "testerkit.yaml", "name: demo\n")
    (root / "tests").mkdir()
    return root


def _run(pytester: pytest.Pytester, folder: Path, test: str, *args: str) -> pytest.RunResult:
    _write(pytester.path, "tests/test_folder.py", test)
    with pytest.MonkeyPatch.context() as at:
        at.chdir(folder)
        return run_pytest(pytester, "-p", "no:cacheprovider", *args)


@pytest.mark.parametrize("folder", [".", "tests"])
def test_mocks_in_testerkit_yaml_hold_from_every_folder(project, pytester, folder):
    _write(project, "testerkit.yaml", "name: demo\nmock_instruments: true\n")
    _write(project, "stations/bench.yaml", _STATION)
    _write(project, "folder_drivers.py", _DRIVER)

    result = _run(pytester, project / folder, "def test_rail(psu):\n    psu.set_voltage(12)\n")

    result.assert_outcomes(passed=1)


@pytest.mark.parametrize(
    ("folder", "args"),
    [(".", ()), ("tests", ()), ("tests", ("--test-profile", "tight"))],
    ids=["project folder", "subfolder", "subfolder by name"],
)
def test_the_default_profiles_limit_holds_from_every_folder(project, pytester, folder, args):
    _write(project, "testerkit.yaml", "name: demo\ndefault_profile: tight\n")
    _write(
        project,
        "profiles/tight.yaml",
        "steps:\n  test_rail:\n    limits:\n      rail: {low: 3.2, high: 3.4}\n",
    )

    result = _run(
        pytester,
        project / folder,
        "def test_rail(verify):\n    verify('rail', 3.9)\n",
        *args,
    )

    result.assert_outcomes(failed=1)


def test_a_thread_of_a_run_reads_the_runs_project(project, pytester):
    test = f"""
import os
import threading
from testerkit.store import load_project_config

def test_names():
    seen = []
    os.chdir({str(project.parent)!r})
    thread = threading.Thread(target=lambda: seen.append(load_project_config().name))
    thread.start()
    thread.join()
    os.chdir({str(project / "tests")!r})
    assert seen == ["demo"]
    assert os.environ[{PROJECT_FOLDER_ENV!r}] == {str(project)!r}
"""
    result = _run(pytester, project / "tests", test)

    result.assert_outcomes(passed=1)
    assert PROJECT_FOLDER_ENV not in os.environ


def test_the_nearest_of_two_nested_projects_wins(project, pytester):
    inner = project / "inner"
    _write(inner, "testerkit.yaml", "name: inner\n")
    _write(inner, "pytest.ini", INI)
    _write(
        inner,
        "test_name.py",
        "from testerkit.store import load_project_config\n"
        "def test_name():\n    assert load_project_config().name == 'inner'\n",
    )

    with pytest.MonkeyPatch.context() as at:
        at.chdir(inner)
        result = run_pytest(pytester, "-p", "no:cacheprovider")

    result.assert_outcomes(passed=1)


def test_a_start_folder_and_a_root_folder_in_two_projects_stop_the_run(project, pytester):
    inner = project / "inner"
    _write(inner, "testerkit.yaml", "name: inner\n")

    with pytest.MonkeyPatch.context() as env:
        env.setenv(PROJECT_FOLDER_ENV, "before")
        result = _run(pytester, inner, "def test_never():\n    pass\n", str(project / "tests"))
        assert os.environ[PROJECT_FOLDER_ENV] == "before"

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    result.stderr.fnmatch_lines([f"ERROR: Two projects*{inner}*{project}*"])


def test_a_conftest_reads_this_runs_project_not_the_one_it_inherited(
    project, pytester, monkeypatch
):
    outer = project / "outer"
    _write(outer, "testerkit.yaml", "name: outer\n")
    _write(
        project,
        "conftest.py",
        "from testerkit.store import load_project_config\n"
        "assert load_project_config().name == 'demo'\n",
    )
    monkeypatch.setenv(PROJECT_FOLDER_ENV, str(outer))

    result = _run(pytester, project, "def test_ok():\n    pass\n")

    result.assert_outcomes(passed=1)
    assert os.environ[PROJECT_FOLDER_ENV] == str(outer)


def test_a_plugin_loaded_by_a_conftest_finds_the_project_too(project, pytester, monkeypatch):
    """pytest then never calls the plugin's hook that runs before the conftests."""
    outer = project / "outer"
    _write(outer, "testerkit.yaml", "name: outer\n")
    _write(project, "conftest.py", "pytest_plugins = ['testerkit.pytest_plugin']\n")
    _write(project, "pytest.ini", "[pytest]\nenable_assertion_pass_hook = true\n")
    monkeypatch.setenv(PROJECT_FOLDER_ENV, str(outer))
    monkeypatch.setenv("PYTEST_DISABLE_PLUGIN_AUTOLOAD", "1")
    test = (
        "from testerkit.store import load_project_config\n"
        "def test_name():\n"
        "    assert load_project_config().name == 'demo'\n"
    )

    result = _run(pytester, project, test)

    result.assert_outcomes(passed=1)
    assert os.environ[PROJECT_FOLDER_ENV] == str(outer)


@pytest.mark.parametrize("flag", ["station", "fixture"])
def test_a_run_with_no_project_refuses_a_projects_file(project, pytester, flag):
    """From a parent folder, the project's mock setting would not apply to its station."""
    (project / "testerkit.yaml").unlink()
    hardware = project / "hardware"
    _write(hardware, "testerkit.yaml", "name: hardware\nmock_instruments: true\n")
    _write(hardware, "stations/bench.yaml", _STATION)
    _write(hardware, "fixtures/jig.yaml", "name: Jig\n")
    _write(project, "folder_drivers.py", _DRIVER)
    name = "bench" if flag == "station" else "jig"

    result = _run(
        pytester,
        project,
        "def test_never(psu):\n    pass\n",
        f"--{flag}-definition=hardware/{flag}s/{name}.yaml",
    )

    assert result.ret != pytest.ExitCode.OK
    result.stderr.fnmatch_lines([f"*belongs to the project {hardware}, and this run has no*"])
    result.stderr.fnmatch_lines([f"*start pytest in {hardware}*"])


def test_a_link_into_another_project_is_refused(project, pytester):
    other = project / "other"
    _write(other, "testerkit.yaml", "name: other\n")
    _write(other, "stations/theirs.yaml", "name: Theirs\n")
    (project / "stations").mkdir()
    (project / "stations" / "link.yaml").symlink_to(other / "stations" / "theirs.yaml")

    result = _run(
        pytester,
        project,
        "def test_never():\n    pass\n",
        "--station-definition=stations/link.yaml",
    )

    assert result.ret != pytest.ExitCode.OK
    result.stderr.fnmatch_lines([f"*belongs to the project {other}*"])


def test_the_commit_check_reads_the_projects_repository(project, pytester, monkeypatch):
    """A root folder below the project can be a repository of its own (a submodule), which
    would not see a changed station."""
    (project / "pytest.ini").unlink()
    _write(project, "tests/pytest.ini", INI)
    asked = []
    monkeypatch.setattr(_git, "commit_problems", lambda cwd=None, files=(): asked.append(cwd) or [])

    result = _run(pytester, project / "tests", "def test_ok():\n    pass\n")

    result.assert_outcomes(passed=1)
    assert set(asked) == {project}


class _Header:
    """Keep where the results would go and end the run before anything starts a service."""

    folder: Path

    @pytest.hookimpl(trylast=True)
    def pytest_configure(self, config: pytest.Config) -> None:
        self.folder = resolve_data_dir(config.getoption("--data-dir")).resolve()
        pytest.exit("read", returncode=0)


@pytest.mark.parametrize(
    ("args", "folder"),
    [((), "data"), (("--data-dir=out",), "tests/out")],
    ids=["testerkit.yaml", "typed"],
)
def test_the_data_folder_from_a_subfolder(project, pytester, args, folder):
    _write(project, "testerkit.yaml", "name: demo\ndata_dir: data\n")
    header = _Header()

    with pytest.MonkeyPatch.context() as at:
        at.chdir(project / "tests")
        run_pytest(pytester, "-p", "no:cacheprovider", *args, plugins=[header])

    assert header.folder == project / folder


def test_a_start_below_the_project_folder_collects_a_part_of_the_profile(project, pytester):
    _write(project, "testerkit.yaml", "name: demo\ndefault_profile: tight\n")
    _write(
        project,
        "profiles/tight.yaml",
        "steps:\n  test_elsewhere:\n    limits:\n      rail: {low: 3.2, high: 3.4}\n",
    )
    _write(project, "tests/test_elsewhere.py", "def test_elsewhere():\n    pass\n")
    _write(project, "tests/deep/test_deep.py", "def test_deep():\n    pass\n")

    with pytest.MonkeyPatch.context() as at:
        at.chdir(project / "tests" / "deep")
        result = run_pytest(pytester, "-p", "no:cacheprovider")

    result.assert_outcomes(passed=1)


def test_without_a_testerkit_yaml_nothing_changes(project, pytester):
    (project / "testerkit.yaml").unlink()
    test = f"""
import os

def test_folder(pytestconfig):
    assert {PROJECT_FOLDER_ENV!r} not in os.environ
"""
    result = _run(pytester, project / "tests", test)

    result.assert_outcomes(passed=1)


@pytest.mark.parametrize("flag", ["station", "fixture"])
def test_a_file_of_another_project_is_refused(project, pytester, flag):
    other = project / "other"
    _write(other, "testerkit.yaml", "name: other\n")
    _write(project, "stations/bench.yaml", "name: Bench\n")
    _write(other, f"{flag}s/theirs.yaml", "name: Theirs\n")

    result = _run(
        pytester,
        project,
        "def test_never():\n    pass\n",
        f"--{flag}-definition={other / f'{flag}s' / 'theirs.yaml'}",
    )

    assert result.ret != pytest.ExitCode.OK
    result.stderr.fnmatch_lines([f"*belongs to the project {other}*"])


# Outside a run.


@pytest.fixture
def subfolder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The current folder is ``tests/`` of a project with a second bench for this computer."""
    monkeypatch.setattr(copies.socket, "gethostname", lambda: "this-host")
    _write(tmp_path, "testerkit.yaml", "name: demo\n")
    _write(
        tmp_path,
        "stations/bench.yaml",
        "name: Bench\ninstruments:\n  dmm: {type: dmm, resource_name: DMM-ONE}\n",
    )
    _write(
        tmp_path,
        "assets/bench_02.yaml",
        "station: bench\nserial_number: '02'\nhostname: this-host\n"
        "instruments:\n  dmm: {resource_name: DMM-TWO}\n",
    )
    (tmp_path / "tests").mkdir()
    monkeypatch.chdir(tmp_path / "tests")
    return tmp_path


@pytest.mark.parametrize("name", [None, "bench"])
def test_connect_from_a_subfolder_uses_the_projects_bench(subfolder, name):
    config = connect(name).config

    assert config.instruments["dmm"].resource_name == "DMM-TWO"


def test_station_check_from_a_subfolder_finds_the_station(subfolder, monkeypatch):
    monkeypatch.setattr(station_cli, "check_roles", lambda _: [])

    result = CliRunner().invoke(station_cli.station, ["check", "bench"])

    assert result.exit_code == 0, result.output


def test_validate_from_a_subfolder_checks_the_project_and_typed_paths(subfolder):
    whole = CliRunner().invoke(validate, [])
    typed = CliRunner().invoke(validate, ["../stations/bench.yaml"])

    assert "bench.yaml passed" in whole.output, whole.output
    assert "1 passed" in typed.output, typed.output


def test_the_model_check_reads_the_definition_from_a_subfolder(subfolder):
    definition = "manufacturer: Acme\nname: DMM\ntype: dmm\nmodel: DMM-9\n"
    _write(subfolder, "instruments/acme_dmm.yaml", definition)
    record = InstrumentRecord(role="dmm", resource_name="GPIB::1", definition="acme_dmm")

    assert declared_identity(record).model == "DMM-9"


def test_pages_name_and_list_the_projects_files_from_a_subfolder(subfolder):
    _write(subfolder, "tests/test_rail.py", "def test_rail():\n    pass\n")

    assert served_project_root() == subfolder
    assert definition_file("stations", "bench") == "stations/bench.yaml"
    assert [module.path for module in walk_test_files()] == ["tests/test_rail.py"]


def test_an_mcp_call_that_names_a_subfolder_uses_its_project(subfolder):
    assert get_project_root(".") == subfolder
    assert get_project_root(str(subfolder / "tests")) == subfolder
    assert get_project_root(str(subfolder / "typo")) == subfolder / "typo"


def test_recommendations_read_the_named_project_inside_a_run(subfolder, tmp_path, monkeypatch):
    other = tmp_path / "other"
    _write(other, "testerkit.yaml", "name: other\n")
    copy_instrument_template("generic_dmm", "their_dmm", project_root=other)
    monkeypatch.setenv(PROJECT_FOLDER_ENV, str(subfolder))

    found = recommend_from_catalog([{"function": "dc_voltage", "direction": "input"}], other)

    assert "their_dmm" in str(found["recommendations"])
