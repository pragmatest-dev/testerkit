"""Marker-scope config on a one-step sequence, and the retired sidecar file.

Sequence-level and step-level scopes, merging across them, sweep layers
(cross product), step ``mocks`` / ``retry`` / ``marks``, load-time errors,
and the error for a leftover ``test_<module>.yaml`` sidecar beside a test.
"""

from __future__ import annotations

import textwrap

import pytest

from tests.test_execution.profile_support import write_default_profile

pytest_plugins = ["pytester"]


_INI = textwrap.dedent(
    """
    [pytest]
    addopts = -p no:testerkit -p testerkit.pytest_plugin
    asyncio_default_fixture_loop_scope = function
    """
)


def _project(
    pytester: pytest.Pytester,
    test_src: str,
    sequence: str,
    ini: str = _INI,
    conftest: str = "",
) -> None:
    """Write ``test_seq.py`` and ``sequences/seq.yaml`` (steps name ``test_seq.py::<fn>``)."""
    pytester.makeini(ini)
    if conftest:
        pytester.makeconftest(textwrap.dedent(conftest))
    pytester.makepyfile(test_seq=textwrap.dedent(test_src))
    (pytester.path / "sequences").mkdir()
    (pytester.path / "sequences" / "seq.yaml").write_text(textwrap.dedent(sequence))


def _run(pytester: pytest.Pytester, *extra: str) -> pytest.RunResult:
    return pytester.runpytest_subprocess("--sequence", "seq", "-v", *extra)


def test_two_sweep_layers_cross_product(pytester: pytest.Pytester) -> None:
    """Two ``sweeps:`` layers with distinct names cross-product."""
    _project(
        pytester,
        """
        def test_rail(vin, load, context):
            pass
        """,
        """
        steps:
          - name: rail
            test: test_seq.py::test_rail
            sweeps:
              - vin: [3.3, 5.0]
              - load: [0.1, 0.8]
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=4)


def test_sequence_level_limits_apply_to_every_step(pytester: pytest.Pytester) -> None:
    """A sequence-level ``limits:`` applies to every step."""
    _project(
        pytester,
        """
        def test_one(verify):
            verify("v_rail", 3.30)

        def test_two(verify):
            verify("v_rail", 3.30)
        """,
        """
        limits:
          v_rail: {low: 3.2, high: 3.4, unit: V}
        steps:
          - {name: one, test: "test_seq.py::test_one"}
          - {name: two, test: "test_seq.py::test_two"}
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=2)


def test_step_limit_tightens_sequence_level(pytester: pytest.Pytester) -> None:
    """A step's ``limits`` for the same name overrides the sequence level."""
    _project(
        pytester,
        """
        def test_loose(verify):
            # Sequence band (3.0-3.6) accepts 3.50.
            verify("v_rail", 3.50)

        def test_tight(verify):
            # Step band (3.2-3.4) rejects 3.50 -> FAIL.
            verify("v_rail", 3.50)
        """,
        """
        limits:
          v_rail: {low: 3.0, high: 3.6, unit: V}
        steps:
          - {name: loose, test: "test_seq.py::test_loose"}
          - name: tight
            test: test_seq.py::test_tight
            limits:
              v_rail: {low: 3.2, high: 3.4, unit: V}
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=1, failed=1)


# Steps see fixtures from conftest.py, not from the test module.
_MOCK_CONFTEST = """
    import pytest

    class FakeDmm:
        def read(self):
            return 0.0

    @pytest.fixture
    def dmm():
        return FakeDmm()
"""


def test_step_mock_overrides_sequence_level(pytester: pytest.Pytester) -> None:
    """A step's ``mocks`` for the same target overrides the sequence level."""
    _project(
        pytester,
        """
        def test_sequence_level(dmm):
            assert dmm.read() == 1.1

        def test_step_level(dmm):
            assert dmm.read() == 2.2
        """,
        """
        mocks:
          - {target: "dmm.read", return_value: 1.1}
        steps:
          - {name: sequence_level, test: "test_seq.py::test_sequence_level"}
          - name: step_level
            test: test_seq.py::test_step_level
            mocks:
              - {target: "dmm.read", return_value: 2.2}
        """,
        conftest=_MOCK_CONFTEST,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=2)


def test_step_mocks_forward_side_effect(pytester: pytest.Pytester) -> None:
    """``side_effect`` and other ``unittest.mock.patch.object`` kwargs forward verbatim."""
    _project(
        pytester,
        """
        def test_side_effect_iterable(dmm):
            # side_effect as iterable yields values per call (one-shot).
            assert dmm.read() == 1.0
            assert dmm.read() == 2.0
            assert dmm.read() == 3.0

        def test_return_value_list_is_returned_as_list(dmm):
            # return_value is verbatim: a list returns as a list.
            assert dmm.read() == [1.0, 2.0, 3.0]
        """,
        """
        steps:
          - name: side_effect
            test: test_seq.py::test_side_effect_iterable
            mocks:
              - {target: "dmm.read", side_effect: [1.0, 2.0, 3.0]}
          - name: return_list
            test: test_seq.py::test_return_value_list_is_returned_as_list
            mocks:
              - {target: "dmm.read", return_value: [1.0, 2.0, 3.0]}
        """,
        conftest=_MOCK_CONFTEST,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=2)


def test_linear_generator_in_a_sweep(pytester: pytest.Pytester) -> None:
    """``{linear: {...}}`` in a sweep expands to a plain list of vectors."""
    _project(
        pytester,
        """
        def test_sweep(vin, context):
            pass
        """,
        """
        steps:
          - name: sweep
            test: test_seq.py::test_sweep
            sweeps:
              - vin: {linear: {start: 4.5, stop: 5.5, count: 11}}
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=11)


def test_step_retry_translates_to_flaky(pytester: pytest.Pytester) -> None:
    """A step's ``retry`` translates to pytest-rerunfailures' ``flaky`` marker."""
    _project(
        pytester,
        """
        COUNTER = {"n": 0}

        def test_eventually_passes():
            COUNTER["n"] += 1
            # Fails first two attempts, passes on the third (max_retries=2 -> 3 total).
            assert COUNTER["n"] >= 3, f"execution {COUNTER['n']}"
        """,
        """
        steps:
          - name: eventually_passes
            test: test_seq.py::test_eventually_passes
            retry: {max_retries: 2}
        """,
    )
    result = _run(pytester)
    result.assert_outcomes(passed=1)
    # pytest-rerunfailures reports rerun count in summary line.
    result.stdout.fnmatch_lines(["*2 rerun*"])


def test_testerkit_retry_inline_decorator(pytester: pytest.Pytester) -> None:
    """``@pytest.mark.testerkit_retry`` inline routes through the same translator."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            COUNTER = {"n": 0}

            @pytest.mark.testerkit_retry(max_retries=1)
            def test_passes_on_second():
                COUNTER["n"] += 1
                assert COUNTER["n"] >= 2
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1)
    result.stdout.fnmatch_lines(["*1 rerun*"])


def test_retry_rejects_unknown_kwargs(pytester: pytest.Pytester) -> None:
    """Unknown kwargs are caught by Pydantic when the sequence loads.

    ``RetryConfig.model_config = extra="forbid"`` rejects ``mystery_kwarg``
    before any test runs.
    """
    _project(
        pytester,
        """
        def test_x(): pass
        """,
        """
        steps:
          - name: x
            test: test_seq.py::test_x
            retry: {max_retries: 2, mystery_kwarg: 1}
        """,
    )
    result = _run(pytester)
    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "mystery_kwarg" in combined


def test_step_mark_beats_decorator(pytester: pytest.Pytester) -> None:
    """A step's ``timeout`` mark is the closest mark; the decorator's loses."""
    _project(
        pytester,
        """
        import pytest

        @pytest.mark.timeout(5)
        def test_t(request):
            assert request.node.get_closest_marker("timeout").args == (60,)
        """,
        """
        steps:
          - name: t
            test: test_seq.py::test_t
            marks:
              - timeout: 60
        """,
        _INI + "markers =\n    timeout(seconds): per-test timeout\n",
    )
    result = _run(pytester, "--strict-markers")
    result.assert_outcomes(passed=1)


_USEFIXTURES_TEST = """
    import pytest

    ran = []

    @pytest.fixture
    def from_decorator():
        ran.append("from_decorator")

    @pytest.fixture
    def from_config():
        ran.append("from_config")

    @pytest.mark.usefixtures("from_decorator")
    def test_t():
        assert ran == ["from_decorator"]
"""


def test_decorator_usefixtures_alone_runs_its_fixture(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=textwrap.dedent(_USEFIXTURES_TEST))
    result = pytester.runpytest("-v", "--strict-markers")
    result.assert_outcomes(passed=1)


def test_a_sidecar_file_beside_a_test_module_is_an_error(pytester: pytest.Pytester) -> None:
    """A leftover ``test_seq.yaml`` is named in an error, not silently ignored."""
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq="def test_t():\n    pass\n")
    (pytester.path / "test_seq.yaml").write_text("tests:\n  test_t:\n    retry: {max_retries: 1}\n")
    result = pytester.runpytest("-v")
    assert result.ret != 0
    text = result.stdout.str() + result.stderr.str()
    assert "test_seq.yaml" in text
    assert "sidecar is no longer read" in text
    assert "sequences/<id>.yaml" in text


def test_test_data_beside_a_test_module_is_not_a_sidecar(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq="def test_t():\n    pass\n")
    (pytester.path / "test_seq.yaml").write_text("cases:\n  - {input: 1, expected: 2}\n")
    pytester.runpytest("-v").assert_outcomes(passed=1)


def test_a_profile_with_two_parametrize_entries_on_one_name_is_an_error(
    pytester: pytest.Pytester,
) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq="def test_rail(vin, context):\n    pass\n")
    write_default_profile(
        pytester,
        """
        tests:
          test_rail:
            runner:
              markers:
                - parametrize: ["vin", [3.3, 5.0]]
                - parametrize: ["vin", [6.0, 7.0]]
        """,
    )
    assert pytester.runpytest("-v").ret != 0
