"""``testerkit_params`` without a sequence: on a function, a class and a module, and its values
saved as inputs."""

from __future__ import annotations

import textwrap
import uuid

import pytest

from testerkit.analysis.steps_query import StepsQuery
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_run import INI, read_back

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import pytest

    pytestmark = pytest.mark.testerkit_params(channel=1)

    def test_module(verify, channel):
        assert channel == 1
        verify("v", 3.3, limit={"high": 5})

    @pytest.mark.testerkit_params(channel=2)
    def test_own(verify, channel=0):
        assert channel == 2
        verify("v", 3.3, limit={"high": 5})

    class TestBase:
        pytestmark = pytest.mark.testerkit_params(channel=3)

        def test_class(self, verify, channel):
            assert channel == 3 or type(self).__name__ == "TestSub" and channel == 4
            verify("v", 3.3, limit={"high": 5})

        @pytest.mark.testerkit_params(channel=5)
        def test_method(self, verify, channel):
            assert channel == 5
            verify("v", 3.3, limit={"high": 5})

    class TestSub(TestBase):
        pytestmark = pytest.mark.testerkit_params(channel=4)

    @pytest.mark.testerkit_sweeps([{"channel": [7, 8]}])
    def test_swept(verify, channel):
        assert channel in (7, 8)
        verify("v", 3.3, limit={"high": 5})

    @pytest.mark.parametrize("channel", [9])
    def test_parametrized(verify, channel):
        assert channel == 9
        verify("v", 3.3, limit={"high": 5})
    """
)


def test_the_values_reach_the_test_and_are_saved_as_inputs(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(test_marked=TESTS)
    serial = uuid.uuid4().hex
    result = run_pytest(pytester, f"--uut-serial-number={serial}", "-p", "no:randomly")
    result.assert_outcomes(passed=9)
    run, _ = read_back(serial, want=9)
    assert run.run_id is not None
    with StepsQuery() as sq:
        vectors = sq.list_vectors_for_run(run.run_id)
    saved = sorted((v.step_path, v.inputs.get("channel")) for v in vectors)
    assert saved == [
        ("TestBase/test_class", 3),
        ("TestBase/test_method", 5),
        ("TestSub/test_class", 4),
        ("TestSub/test_method", 5),
        ("test_module", 1),
        ("test_own", 2),
        ("test_parametrized", 9),
        ("test_swept", 7),
        ("test_swept", 8),
    ]


def test_a_class_value_for_an_argument_a_test_lacks_is_refused(pytester: pytest.Pytester) -> None:
    pytester.makeini(INI)
    pytester.makepyfile(
        test_lacking="""
        import pytest

        @pytest.mark.testerkit_params(channel=1)
        class TestRails:
            def test_none(self):
                pass
        """
    )
    result = run_pytest(pytester)
    assert "`test_none` has no argument `channel`" in result.stdout.str() + result.stderr.str()
    assert result.ret != 0
