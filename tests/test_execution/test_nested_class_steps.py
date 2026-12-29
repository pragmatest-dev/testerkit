"""A class inside a test class is a step of the outer one (#320)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from tests.test_execution.inner_run import run_file
from tests.test_execution.test_class_step_containers import _read_steps, _write_test

pytest_plugins = ["pytester"]


def test_nested_class_is_saved_under_the_outer_one(pytester: pytest.Pytester) -> None:
    session_id = str(uuid4())
    test_file = pytester.path / "test_nested.py"
    _write_test(
        test_file,
        """\
        import pytest

        @pytest.mark.testerkit_sweeps([{"vin": [1, 2]}])
        class TestA:
            def test_one(self, vin):
                assert True

            class TestInner:
                def test_in(self, vin):
                    assert vin == 1

        class TestB:
            class TestInner:
                def test_in(self):
                    assert True
        """,
    )
    result = run_file(pytester, test_file, session_id=session_id)
    result.assert_outcomes(passed=4, failed=1)

    rows = [r for r in _read_steps(session_id) if r.vector_index is None]
    outcomes: dict[str, list[str]] = {}
    for row in rows:
        assert row.step_path is not None
        outcomes.setdefault(row.step_path, []).append(str(row.outcome))
    # TestA is one step with a vector per value; what runs inside it has a row for each.
    assert outcomes == {
        "TestA": ["failed"],
        "TestA/test_one": ["passed", "passed"],
        "TestA/TestInner": ["passed", "failed"],
        "TestA/TestInner/test_in": ["passed", "failed"],
        "TestB": ["passed"],
        "TestB/TestInner": ["passed"],
        "TestB/TestInner/test_in": ["passed"],
    }
