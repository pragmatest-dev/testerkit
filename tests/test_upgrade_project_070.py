"""A project of 0.7.0, changed as docs/deployment/upgrades.md says, passes (#295).

``tests/fixtures/project_070`` is the ``07-profiles`` example as 0.7.0 shipped it. Each change
below is one the guide asks for.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from testerkit.cli import main
from testerkit.data.data_dir import resolve_data_dir

_PROJECT_070 = Path(__file__).parent / "fixtures" / "project_070"
_DATA_DIR = resolve_data_dir()  # the repository's: read before a test changes folder

_POLICIES = """\
  production:
    require_uut_serial_number: true
    require_fixture_serial_number: true
    require_calibration: true
    require_characteristics: true
    require_limits: true
    require_inputs: false
  characterization:
    require_inputs: false
"""


def _change(path: Path, old: str, new: str, *, count: int = 1) -> None:
    text = path.read_text()
    assert text.count(old) == count, f"{path.name}: {old!r}"
    path.write_text(text.replace(old, new))


def _upgrade(project: Path) -> None:
    config = project / "testerkit.yaml"
    # Not part of the guide: this suite keeps its runs in the repository's data folder.
    _change(config, "data_dir: data", f"data_dir: {_DATA_DIR}")
    # Retired settings: `require:` is one yes/no setting per policy, and a phase that a
    # profile names is listed.
    text = config.read_text()
    config.write_text(text[: text.index("  production:\n    require:")] + _POLICIES)
    # Part files: a band's `value` that was a target is `nominal`.
    _change(project / "parts" / "buck_3v3.yaml", "- value: ", "- nominal: ", count=3)
    # Same file, different behaviour: a limit no longer adds its pins to a test's loop.
    test = project / "tests" / "test_rail.py"
    head, idle = test.read_text().split("class TestIdle:")
    first, second = idle.split("def test_no_load_voltage")
    loop = "context.connections:"
    first = first.replace(loop, 'context.connections.for_characteristic("idle_current"):')
    second = second.replace(loop, 'context.connections.for_characteristic("rail_3v3"):')
    test.write_text(f"{head}class TestIdle:{first}def test_no_load_voltage{second}")


@pytest.mark.parametrize("profile", ["development", "characterization", "production"])
def test_a_project_of_0_7_0_passes_after_the_changes_of_the_guide(
    pytester: pytest.Pytester, profile: str
) -> None:
    project = pytester.path
    shutil.copytree(_PROJECT_070, project, dirs_exist_ok=True)
    _upgrade(project)

    checked = CliRunner().invoke(main, ["validate"])
    assert checked.exit_code == 0, checked.output

    # Same file, different behaviour: on mocks, a run of another phase is started as
    # `development`.
    ran = pytester.runpytest(
        "-p", "no:cacheprovider", f"--test-profile={profile}", "--test-phase=development"
    )
    assert ran.ret == 0, str(ran.stdout)
