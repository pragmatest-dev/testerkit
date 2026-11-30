"""A sequence step and the test's own code markers (Y79).

A step that states a field replaces the test's marker for that field whole; a step that
states none uses the marker the test carries.
"""

from __future__ import annotations

import textwrap

import pytest

pytest_plugins = ["pytester"]

_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)

_CONFTEST = """
    import pytest

    class FakeDmm:
        def read(self):
            return 0.0

        def other(self):
            return 0.0

    @pytest.fixture
    def dmm():
        return FakeDmm()
"""


def _project(pytester: pytest.Pytester, test_src: str, sequence: str, conftest: str = "") -> None:
    pytester.makeini(_INI)
    if conftest:
        pytester.makeconftest(textwrap.dedent(conftest))
    pytester.makepyfile(test_seq=textwrap.dedent(test_src))
    (pytester.path / "sequences").mkdir()
    (pytester.path / "sequences" / "seq.yaml").write_text(textwrap.dedent(sequence))


def _run(pytester: pytest.Pytester) -> pytest.RunResult:
    return pytester.runpytest_subprocess("--sequence", "seq", "-v")


def test_a_step_with_no_sweeps_uses_the_tests_own_sweeps_marker(
    pytester: pytest.Pytester,
) -> None:
    _project(
        pytester,
        """
        import pytest

        @pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5]}])
        def test_rail(vin, context):
            assert vin in (3.3, 5.0, 5.5)
        """,
        """
        steps:
          - {name: rail, test: "test_seq.py::test_rail"}
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=3)
    result.stdout.fnmatch_lines(
        ["*rail[[]vin=3.3[]]*", "*rail[[]vin=5.0[]]*", "*rail[[]vin=5.5[]]*"]
    )


def test_a_step_that_states_sweeps_replaces_the_markers_whole(
    pytester: pytest.Pytester,
) -> None:
    """The code's ``vin`` sweep is gone: the test takes only the step's ``load``."""
    _project(
        pytester,
        """
        import pytest

        @pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5]}])
        def test_rail(load, context):
            assert load in (0.1, 0.8)
        """,
        """
        steps:
          - name: rail
            test: test_seq.py::test_rail
            sweeps:
              - load: [0.1, 0.8]
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=2)


def test_a_sequence_level_loop_and_a_code_sweep_cross(pytester: pytest.Pytester) -> None:
    """A code sweep is the step's own layer, inside the sequence's loop."""
    _project(
        pytester,
        """
        import pytest

        @pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0]}])
        def test_rail(vin, temp, context):
            pass
        """,
        """
        params: {temp: 25}
        sweeps:
          - temp: [25, 85]
        steps:
          - name: rail
            test: test_seq.py::test_rail
            params:
              temp: {param: temp}
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=4)


def test_code_mocks_apply_unless_the_step_states_mocks(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        """
        import pytest

        @pytest.mark.testerkit_mocks([{"target": "dmm.read", "return_value": 1.1}])
        def test_code_mock(dmm):
            assert dmm.read() == 1.1

        @pytest.mark.testerkit_mocks([{"target": "dmm.read", "return_value": 1.1}])
        def test_replaced(dmm):
            # The step's own mocks replace the code's whole: dmm.read is not mocked.
            assert dmm.read() == 0.0
            assert dmm.other() == 2.2
        """,
        """
        steps:
          - {name: code_mock, test: "test_seq.py::test_code_mock"}
          - name: replaced
            test: test_seq.py::test_replaced
            mocks:
              - {target: "dmm.other", return_value: 2.2}
        """,
        conftest=_CONFTEST,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=2)


def test_code_retry_applies_unless_the_step_states_retry(pytester: pytest.Pytester) -> None:
    _project(
        pytester,
        """
        import pytest

        FIRST = {"n": 0}
        SECOND = {"n": 0}

        @pytest.mark.testerkit_retry(max_retries=1)
        def test_code_retry():
            FIRST["n"] += 1
            assert FIRST["n"] >= 2

        @pytest.mark.testerkit_retry(max_retries=1)
        def test_replaced():
            SECOND["n"] += 1
            assert SECOND["n"] >= 3
        """,
        """
        steps:
          - {name: code_retry, test: "test_seq.py::test_code_retry"}
          - name: replaced
            test: test_seq.py::test_replaced
            retry: {max_retries: 2}
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=2)
    result.stdout.fnmatch_lines(["*3 rerun*"])
