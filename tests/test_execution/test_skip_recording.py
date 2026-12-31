"""A test that pytest skips in its setup is saved as skipped, with the reason."""

from __future__ import annotations

import textwrap
import uuid

import pytest
from click.testing import CliRunner

from testerkit.analysis.runs_query import RunsQuery
from testerkit.analysis.steps_query import StepsQuery
from testerkit.cli.root import main
from tests.test_execution.inner_run import run_pytest
from tests.test_execution.test_sequence_on_fail import run_all_steps
from tests.test_execution.test_sequence_run import DEFAULTS, write_project

pytest_plugins = ["pytester"]

TESTS = textwrap.dedent(
    """
    import pytest

    @pytest.fixture
    def no_supply():
        pytest.skip("no supply fitted")

    @pytest.mark.skipif(True, reason="needs the 5 A supply")
    def test_skipif_first():
        pass

    def test_ok():
        pass

    @pytest.mark.skipif(True, reason="needs the load")
    def test_skipif():
        pass

    def test_fixture_skips(no_supply):
        pass

    @pytest.mark.skip(reason="not on this rev")
    def test_skip():
        pass

    @pytest.mark.parametrize(
        "rail", [3, pytest.param(5, marks=pytest.mark.skipif(True, reason="no 5 V rail"))]
    )
    def test_swept(rail):
        pass
    """
)


def test_every_way_of_skipping_is_saved_with_its_reason(pytester: pytest.Pytester) -> None:
    write_project(pytester, f"{DEFAULTS}\nsteps:\n  - {{name: a, test: t}}\n", test_src=TESTS)
    result, run_row, rows = run_all_steps(pytester, "tests/test_rail.py", want=6)
    result.assert_outcomes(passed=2, skipped=5)
    said = {row.step_name: (row.outcome, row.message) for row in rows}
    assert said["test_skipif_first"] == ("skipped", "needs the 5 A supply")
    assert said["test_skipif"] == ("skipped", "needs the load")
    assert said["test_fixture_skips"] == ("skipped", "no supply fitted")
    assert said["test_skip"] == ("skipped", "not on this rev")
    assert said["test_swept"][0] == "done"
    assert run_row.outcome == "done"


def test_a_skipif_step_of_a_sequence_is_saved_with_its_reason(pytester: pytest.Pytester) -> None:
    write_project(
        pytester,
        """
steps:
  - {name: load, test: "tests/test_rail.py::test_skipif"}
  - {name: ok, test: "tests/test_rail.py::test_ok"}
  - {name: after, test: "tests/test_rail.py::test_ok", requires: [load]}
""",
        test_src=TESTS,
    )
    _, _, rows = run_all_steps(pytester, "--sequence", "buck", want=3)
    said = {row.step_name: (row.outcome, row.message) for row in rows}
    assert said["load"] == ("skipped", "needs the load")
    assert said["ok"][0] == "done"
    assert said["after"][0] == "skipped"
    assert "load" in (said["after"][1] or "")


SWEPT = textwrap.dedent(
    """
    import pytest

    @pytest.fixture
    def fitted(rail):
        if rail in SKIPPED:
            pytest.skip(f"no {rail} V rail")

    @pytest.mark.parametrize("rail", [3, 5])
    def test_rail(rail, fitted):
        pass

    @pytest.mark.parametrize(
        "load", [1, pytest.param(2, marks=pytest.mark.skip(reason="no load 2"))]
    )
    def test_load(load):
        pass
    """
)


@pytest.mark.parametrize("skipped", [(5,), (3, 5)])
def test_each_skipped_vector_is_saved_with_its_reason(
    pytester: pytest.Pytester, skipped: tuple[int, ...]
) -> None:
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n  - {{name: a, test: t}}\n",
        test_src=f"SKIPPED = {skipped}\n" + SWEPT,
    )
    _, run_row, _ = run_all_steps(pytester, "tests/test_rail.py", want=2)
    assert run_row.run_id
    with StepsQuery() as sq:
        vectors = sq.list_vectors_for_run(run_row.run_id)
    said = {(v.step_name, *v.inputs.values()): v.outcome for v in vectors}
    assert said == {
        ("test_rail", 3): "skipped" if 3 in skipped else "done",
        ("test_rail", 5): "skipped",
        ("test_load", 1): "done",
        ("test_load", 2): "skipped",
    }
    reasons = {(v.step_name, *v.inputs.values()): v.message for v in vectors}
    assert all(reasons["test_rail", rail] == f"no {rail} V rail" for rail in skipped), reasons
    assert reasons["test_load", 2] == "no load 2"
    # A step's one line carries a skip reason only when the step itself is skipped.
    shown = CliRunner().invoke(main, ["show", run_row.run_id]).output
    assert "not started" not in shown, shown
    assert ("no 5 V rail" in shown) == (3 in skipped), shown
    assert "no load 2" not in shown, shown


@pytest.mark.parametrize(
    ("first", "outcome", "message"),
    [
        ("assert False, 'rail is bad'", "failed", "rail is bad"),
        ("raise RuntimeError('rail is dead')", "errored", "rail is dead"),
        ("assert True", "passed", None),
        ("pass", "done", None),
    ],
)
def test_a_skipped_vector_does_not_replace_why_the_step_ended(
    pytester: pytest.Pytester, first: str, outcome: str, message: str | None
) -> None:
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n  - {{name: a, test: t}}\n",
        test_src=textwrap.dedent(
            f"""
            import pytest

            @pytest.fixture
            def fitted(rail):
                if rail == 5:
                    pytest.skip("no 5 V")

            @pytest.mark.parametrize("rail", [3, 5])
            def test_rail(rail, fitted):
                {first}
            """
        ),
    )
    _, _, rows = run_all_steps(pytester, "tests/test_rail.py", want=1)
    [row] = rows
    assert row.outcome == outcome
    if message is None:
        assert not row.message, row.message
    else:
        assert message in (row.message or ""), row.message


@pytest.mark.parametrize("mark", ["skip(reason='no rig')", "skipif(True, reason='no rig')"])
def test_a_session_that_pytest_skips_whole_saves_no_run(
    pytester: pytest.Pytester, mark: str
) -> None:
    write_project(
        pytester,
        f"{DEFAULTS}\nsteps:\n  - {{name: a, test: t}}\n",
        test_src=f"import pytest\n\n@pytest.mark.{mark}\ndef test_a():\n    pass\n",
    )
    (pytester.path / "tests" / "test_ok.py").write_text("def test_ok():\n    pass\n")
    serial = uuid.uuid4().hex
    run_pytest(pytester, "tests/test_rail.py", f"--uut-serial-number={serial}").assert_outcomes(
        skipped=1
    )
    # A later run that is in the store marks the point by which the first would be too.
    run_all_steps(pytester, "tests/test_ok.py", want=1)
    with RunsQuery() as rq:
        assert rq.list_recent(limit=1, uut_serial_number=serial) == []
