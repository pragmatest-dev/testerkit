"""Variants of a fixture's params in a ``vectors`` loop are not retries (#327)."""

from __future__ import annotations

from uuid import uuid4

import pytest

from testerkit.analysis.steps_query import StepsQuery
from tests.test_execution.inner_run import run_file
from tests.test_execution.test_class_step_containers import _wait_for_run, _write_test

pytest_plugins = ["pytester"]


def test_variants_get_vectors_of_their_own_and_a_retry_counts(pytester: pytest.Pytester) -> None:
    session_id = str(uuid4())
    test_file = pytester.path / "test_variants.py"
    _write_test(
        test_file,
        """\
        import pytest

        attempts = []

        @pytest.fixture(params=["a", "b"])
        def supply(request):
            return request.param

        def pytest_generate_tests(metafunc):
            metafunc.parametrize("board", [1, 2])

        @pytest.mark.testerkit_retry(max_retries=1)
        @pytest.mark.testerkit_sweeps([{"load": [0.1, 0.5]}])
        def test_rail(vectors, supply, board, measure):
            attempts.append(supply)
            for v in vectors:
                measure("v_rail", v["load"])
            assert not (supply == "b" and board == 2 and attempts.count("b") == 2)
        """,
    )
    result = run_file(pytester, test_file, session_id=session_id)
    assert result.ret == 0, result.stdout.str()

    with StepsQuery() as query:
        vectors = query.list_vectors_for_run(_wait_for_run(session_id), include_incomplete=True)
    seen = sorted((r.vector_index, r.vector_retry) for r in vectors)
    # Four items of two loads each, and the last one ran a second time.
    assert seen == sorted([*((i, 0) for i in range(8)), (6, 1), (7, 1)])


def test_a_skipped_value_keeps_its_number_in_each_variant(pytester: pytest.Pytester) -> None:
    session_id = str(uuid4())
    test_file = pytester.path / "test_left_out.py"
    _write_test(
        test_file,
        """\
        import pytest

        @pytest.fixture(params=["a", "b"])
        def supply(request):
            return request.param

        @pytest.mark.parametrize("load", [0.1, pytest.param(0.3, marks=pytest.mark.skip), 0.5])
        def test_rail(vectors, supply, measure):
            for v in vectors:
                measure("v_rail", v["load"])
        """,
    )
    result = run_file(pytester, test_file, session_id=session_id)
    assert result.ret == 0, result.stdout.str()

    with StepsQuery() as query:
        vectors = query.list_vectors_for_run(_wait_for_run(session_id), include_incomplete=True)
    seen = sorted(
        (r.vector_index, r.vector_retry, r.inputs["supply"], r.inputs["load"], r.outcome)
        for r in vectors
    )
    # No vector outside the loop: two variants of three loads, the middle one left out.
    assert seen == [
        (i, 0, "ab"[i // 3], [0.1, 0.3, 0.5][i % 3], "skipped" if i % 3 == 1 else "done")
        for i in range(6)
    ]


def test_a_reading_outside_the_loop_keeps_the_variants_conditions(
    pytester: pytest.Pytester,
) -> None:
    session_id = str(uuid4())
    test_file = pytester.path / "test_outside.py"
    _write_test(
        test_file,
        """\
        import pytest

        @pytest.fixture(params=["a", "b"])
        def supply(request):
            return request.param

        @pytest.mark.testerkit_sweeps([{"load": [0.1, 0.5]}])
        def test_rail(vectors, supply, measure):
            measure("idle", 1.0)
            for v in vectors:
                pass
        """,
    )
    result = run_file(pytester, test_file, session_id=session_id)
    assert result.ret == 0, result.stdout.str()

    with StepsQuery() as query:
        vectors = query.list_vectors_for_run(_wait_for_run(session_id), include_incomplete=True)
    seen = sorted((r.vector_index, r.vector_retry, r.inputs.get("supply")) for r in vectors)
    assert seen == [(i, 0, "a" if i < 3 else "b") for i in range(6)]
