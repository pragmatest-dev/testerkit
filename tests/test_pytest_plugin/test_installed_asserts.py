"""Only an assert in the project's own code makes a step judged (Y91, Y124, Y223).

pytest rewrites the asserts of every installed pytest plugin, TesterKit among them, so an assert
in a package would pass a unit that was only recorded. All the cases run in one inner session,
in this process; ``scripts/check-fresh-install.sh`` checks the built wheel.
"""

from pathlib import Path

import pytest

import testerkit.execution.run_scope
from testerkit.data.models import Outcome
from testerkit.pytest_plugin.hooks import _is_project_code
from tests.test_execution.inner_run import run_inner

pytest_plugins = ["pytester"]

_CONFTEST = """
    import sys
    from pathlib import Path

    import pytest

    sys.path.insert(0, str(Path(__file__).parent / "site-packages"))
    pytest.register_assert_rewrite("some_library", "bench_checks")
"""

_CHECK = """
def check(ok):
    assert ok
"""

_INNER = """
    import bench_checks
    import some_library

    def test_record(measure):
        measure("rail", 3.3)

    def test_verify_without_limit(verify):
        verify("rail", 3.3)

    def test_library_assert(measure):
        some_library.check(True)
        measure("rail", 3.3)

    def test_own_assert():
        assert True

    def test_helper_assert():
        bench_checks.check(True)

    def test_library_assert_fails():
        some_library.check(False)
"""


def test_only_the_projects_own_asserts_judge(pytester: pytest.Pytester) -> None:
    library = pytester.path / "site-packages"
    library.mkdir()
    (library / "some_library.py").write_text(_CHECK)
    (pytester.path / "bench_checks.py").write_text(_CHECK)
    pytester.makeconftest(_CONFTEST)

    result, recorded = run_inner(pytester, _INNER)

    result.assert_outcomes(passed=5, failed=1, warnings=1)
    assert dict(recorded.steps) == {
        "test_record": Outcome.DONE,
        "test_verify_without_limit": Outcome.DONE,
        "test_library_assert": Outcome.DONE,
        "test_own_assert": Outcome.PASSED,
        "test_helper_assert": Outcome.PASSED,
        "test_library_assert_fails": Outcome.FAILED,
    }


def test_testerkits_own_files_are_not_project_code() -> None:
    """A source checkout has TesterKit outside site-packages."""
    assert not _is_project_code(str(Path(testerkit.execution.run_scope.__file__)))


def test_a_linked_file_in_an_installed_package_is_not_project_code(tmp_path: Path) -> None:
    """Some installers link a package's files into site-packages from a cache."""
    cached = tmp_path / "checks.py"
    cached.touch()
    installed = tmp_path / "site-packages" / "checks.py"
    installed.parent.mkdir()
    installed.symlink_to(cached)
    assert not _is_project_code(str(installed))
    assert _is_project_code(str(cached))
