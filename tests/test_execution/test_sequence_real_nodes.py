"""A sequence step runs under the nodes pytest itself collects for its test's file.

pytest collects the files the steps name, so every ``conftest.py`` on the way to a file, the
module and the class register their fixtures the way they do in a plain run; the step's item
keeps the sequence's node id. These hold on every pytest version TesterKit supports.

Pytester subprocess runs write to the project data dir;
runs are found by a unique ``--uut-serial-number``.
"""

from __future__ import annotations

import re
import textwrap

import pytest

from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_roles import ARGS, STATION
from tests.test_execution.test_sequence_run import run_sequence, write_project
from tests.test_execution.test_sequence_sweeps import DEFAULTS

pytest_plugins = ["pytester"]

LIMITS = """
limits:
  v_rail: {low: 3.0, high: 3.6, unit: V}
"""


def _write(pytester: pytest.Pytester, path: str, text: str) -> None:
    file = pytester.path / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(textwrap.dedent(text))


def test_fixtures_of_every_conftest_down_to_a_subfolder_reach_the_step(
    pytester: pytest.Pytester,
) -> None:
    """The project's, a folder's and a subfolder's ``conftest.py`` all reach the step, a
    fixture in the subfolder overrides the folder's, and a fixture may request one above it."""
    write_project(
        pytester,
        f"""
{LIMITS}
steps:
  - {{name: deep, test: "tests/power/rails/test_rail.py::test_rail"}}
  - {{name: beside, test: "tests/power/test_top.py::test_top"}}
""",
    )
    pytester.makeconftest(
        """
        import pytest

        @pytest.fixture
        def from_project():
            return 3.0
        """
    )
    _write(
        pytester,
        "tests/power/conftest.py",
        """
        import pytest

        @pytest.fixture
        def offset(from_project):
            return from_project + 0.1

        @pytest.fixture
        def where():
            return "power"
        """,
    )
    _write(
        pytester,
        "tests/power/rails/conftest.py",
        """
        import pytest

        @pytest.fixture
        def where():
            return "rails"

        @pytest.fixture
        def rail_voltage(offset):
            return offset + 0.2
        """,
    )
    _write(
        pytester,
        "tests/power/rails/test_rail.py",
        """
        def test_rail(context, verify, rail_voltage, where):
            assert where == "rails"
            verify("v_rail", rail_voltage)
        """,
    )
    _write(
        pytester,
        "tests/power/test_top.py",
        """
        def test_top(context, verify, offset, where):
            assert where == "power"
            verify("v_rail", offset)
        """,
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=2)
    assert [r.outcome for r in rows] == ["passed", "passed"]
    result.stdout.fnmatch_lines(
        ["sequences/buck.yaml::deep PASSED*", "sequences/buck.yaml::beside PASSED*"]
    )


def test_a_test_file_holds_no_tests_of_its_own_in_a_sequence_run(
    pytester: pytest.Pytester,
) -> None:
    """The other tests and classes of a step's file are not collected, and a file that no
    step names is not imported."""
    write_project(
        pytester,
        f"""
{LIMITS}
steps:
  - {{name: rail, test: "tests/test_rail.py::check_rail"}}
""",
        test_src=textwrap.dedent(
            """
            def check_rail(context, verify):
                verify("v_rail", 3.3)

            def test_unrelated():
                raise AssertionError("not a step")

            class TestUnrelated:
                def test_it(self):
                    raise AssertionError("not a step")
            """
        ),
    )
    _write(pytester, "tests/test_never.py", "raise RuntimeError('imported')\n")
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=1)
    result.assert_outcomes(passed=1)
    assert [r.step_name for r in rows] == ["rail"]


def test_a_swept_step_has_one_id_and_one_progress_line_per_vector(
    pytester: pytest.Pytester,
) -> None:
    """Each vector is its own item ``sequences/x.yaml::step[k=v]``, reported once, and the
    progress percentage reaches 100."""
    write_project(
        pytester,
        f"""
{LIMITS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: [3.1, 3.3, 3.5]
  - name: last
    test: tests/test_rail.py::test_rail
    params: {{vin: 3.2}}
""",
        test_src=textwrap.dedent(
            """
            def test_rail(context, verify, vin):
                verify("v_rail", vin)
            """
        ),
    )
    result, _, rows = run_sequence(pytester, "--sequence", "buck", want=2)
    result.assert_outcomes(passed=4)
    assert [r.step_name for r in rows] == ["rail", "last"]
    lines = [line for line in result.outlines if line.startswith("sequences/buck.yaml::")]
    assert [re.sub(r"\s+", " ", line) for line in lines] == [
        "sequences/buck.yaml::rail[vin=3.1] PASSED [ 25%]",
        "sequences/buck.yaml::rail[vin=3.3] PASSED [ 50%]",
        "sequences/buck.yaml::rail[vin=3.5] PASSED [ 75%]",
        "sequences/buck.yaml::last PASSED [100%]",
    ]
    result.stdout.fnmatch_lines(["collecting ... collected 4 items"])

    quiet = run_pytest(pytester, "--sequence", "buck", "--collect-only", "-q")
    assert [line for line in quiet.outlines if "::" in line] == [
        "sequences/buck.yaml::rail[vin=3.1]",
        "sequences/buck.yaml::rail[vin=3.3]",
        "sequences/buck.yaml::rail[vin=3.5]",
        "sequences/buck.yaml::last",
    ]
    plain = run_pytest(pytester, "--sequence", "buck")
    plain.stdout.fnmatch_lines(["sequences/buck.yaml ....*[[]100%[]]"])


def test_one_vector_of_a_swept_step_is_selected_by_its_id_part(
    pytester: pytest.Pytester,
) -> None:
    write_project(
        pytester,
        f"""
{LIMITS}
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    sweeps:
      - vin: [3.1, 3.3]
""",
        test_src=textwrap.dedent(
            """
            def test_rail(context, verify, vin):
                verify("v_rail", vin)
            """
        ),
    )
    result = run_pytest(pytester, "--sequence", "buck", "-v", "-k", "3.3")
    result.assert_outcomes(passed=1, deselected=1)
    result.stdout.fnmatch_lines(["sequences/buck.yaml::rail[[]vin=3.3[]] PASSED*"])


ROLE_STATION_ARGS = ARGS


def _role_project(pytester: pytest.Pytester, sequence: str, test_src: str) -> None:
    write_project(pytester, sequence, test_src=textwrap.dedent(test_src))
    (pytester.path / "stations").mkdir()
    (pytester.path / "stations" / "bench.yaml").write_text(STATION)


def test_a_re_pointed_role_reaches_the_test_and_a_subfolder_conftest_fixture(
    pytester: pytest.Pytester,
) -> None:
    """One step re-points ``dmm``: its test, and a fixture of a subfolder ``conftest.py`` that
    requests ``dmm``, get the target; the steps around it keep the station's own ``dmm``."""
    _role_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: before
    test: tests/meters/test_meter.py::test_meter
  - name: re_pointed
    test: tests/meters/test_meter.py::test_meter
    roles: {{dmm: dmm_b}}
    params: {{expected: dmm_b}}
  - name: after
    test: tests/meters/test_meter.py::test_meter
""",
        "def test_rail(): pass\n",
    )
    _write(
        pytester,
        "tests/meters/conftest.py",
        """
        import pytest

        @pytest.fixture
        def settled(dmm):
            return dmm
        """,
    )
    _write(
        pytester,
        "tests/meters/test_meter.py",
        """
        def test_meter(context, verify, instruments, dmm, settled, expected="dmm"):
            assert dmm is instruments[expected]
            assert settled is instruments[expected]
            verify("v_rail", 3.3)
            verify("v_aux", 1.5)
        """,
    )
    result, _, rows = run_sequence(pytester, *ROLE_STATION_ARGS, want=3)
    result.assert_outcomes(passed=3)
    assert [r.outcome for r in rows] == ["passed", "passed", "passed"]
    result.stdout.fnmatch_lines(["sequences/buck.yaml::re_pointed PASSED*"])


def test_a_re_pointed_role_reaches_a_class_method_step_and_its_class_fixture(
    pytester: pytest.Pytester,
) -> None:
    _role_project(
        pytester,
        f"""
{DEFAULTS}
steps:
  - name: own
    test: tests/test_rail.py::Meter::read
  - name: other
    test: tests/test_rail.py::Meter::read
    roles: {{dmm: dmm_b}}
    params: {{expected: dmm_b}}
""",
        """
        import pytest

        class Meter:
            @pytest.fixture
            def settled(self, dmm):
                return dmm

            def read(self, context, verify, instruments, dmm, settled, expected="dmm"):
                assert dmm is instruments[expected]
                assert settled is instruments[expected]
                verify("v_rail", 3.3)
                verify("v_aux", 1.5)
        """,
    )
    result, _, rows = run_sequence(pytester, *ROLE_STATION_ARGS, want=2)
    result.assert_outcomes(passed=2)
    assert [r.step_name for r in rows] == ["own", "other"]
    result.stdout.fnmatch_lines(
        ["sequences/buck.yaml::own PASSED*", "sequences/buck.yaml::other PASSED*"]
    )
