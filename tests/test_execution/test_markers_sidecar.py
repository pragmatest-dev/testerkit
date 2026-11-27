"""End-to-end coverage of the sidecar marker-scope shape.

File-level / class-level / per-test scopes, marker merging across
scopes, stacked parametrize cross-product, and collection-time errors
for obviously-wrong sidecars.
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


def test_stacked_parametrize_cross_products(pytester: pytest.Pytester) -> None:
    """Two ``parametrize:`` runner.markers entries with distinct argnames cross-product."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(vin, load, context):
                pass
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              test_rail:
                runner:
                  markers:
                    - parametrize: ["vin", [3.3, 5.0]]
                    - parametrize: ["load", [0.1, 0.8]]
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=4)


def test_overlapping_argnames_is_an_error(pytester: pytest.Pytester) -> None:
    """Two ``parametrize:`` entries sharing an argname fail at collection."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_rail(vin, context):
                pass
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              test_rail:
                runner:
                  markers:
                    - parametrize: ["vin", [3.3, 5.0]]
                    - parametrize: ["vin", [6.0, 7.0]]
            """
        )
    )
    result = pytester.runpytest("-v")
    assert result.ret != 0


def test_file_level_markers_apply_to_every_test(pytester: pytest.Pytester) -> None:
    """A file-root ``config.limits`` applies to every test in the module."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_one(verify):
                verify("v_rail", 3.30)

            def test_two(verify):
                verify("v_rail", 3.30)
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            limits:
              v_rail: {low: 3.2, high: 3.4, unit: V}
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=2)


def test_per_test_marker_tightens_file_level(pytester: pytest.Pytester) -> None:
    """Per-test ``limits`` for the same name overrides file-level."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_loose(verify):
                # File band (3.0–3.6) accepts 3.50.
                verify("v_rail", 3.50)

            def test_tight(verify):
                # Per-test band (3.2–3.4) rejects 3.50 → FAIL.
                verify("v_rail", 3.50)
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            limits:
              v_rail: {low: 3.0, high: 3.6, unit: V}
            tests:
              test_tight:
                limits:
                  v_rail: {low: 3.2, high: 3.4, unit: V}
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1, failed=1)


def test_class_scoped_markers_apply_to_every_method(pytester: pytest.Pytester) -> None:
    """``tests.TestX.config`` applies to every method of TestX."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            class TestRails:
                def test_a(self, verify):
                    verify("v_rail", 3.30)

                def test_b(self, verify):
                    verify("v_rail", 3.30)
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              TestRails:
                limits:
                  v_rail: {low: 3.2, high: 3.4, unit: V}
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=2)


def test_qualified_test_entry_tightens_class_level(pytester: pytest.Pytester) -> None:
    """``tests.TestRails.tests.test_strict`` overrides the class-level band."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            class TestRails:
                def test_loose(self, verify):
                    verify("v_rail", 3.50)

                def test_strict(self, verify):
                    verify("v_rail", 3.50)
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              TestRails:
                limits:
                  v_rail: {low: 3.0, high: 3.6, unit: V}
                tests:
                  test_strict:
                    limits:
                      v_rail: {low: 3.2, high: 3.4, unit: V}
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=1, failed=1)


def test_per_test_mock_tightens_file_level(pytester: pytest.Pytester) -> None:
    """Per-test ``mocks`` for the same target overrides file-level."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            class FakeDmm:
                def read(self):
                    return 0.0

            @pytest.fixture
            def dmm():
                return FakeDmm()

            def test_file_level(dmm):
                # File-level mock returns 1.1.
                assert dmm.read() == 1.1

            def test_per_test(dmm):
                # Per-test mock overrides file-level; returns 2.2.
                assert dmm.read() == 2.2
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            mocks:
              - {target: "dmm.read", return_value: 1.1}
            tests:
              test_per_test:
                mocks:
                  - {target: "dmm.read", return_value: 2.2}
"""
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=2)


def test_testerkit_mocks_forwards_side_effect(pytester: pytest.Pytester) -> None:
    """``side_effect`` and other ``unittest.mock.patch.object`` kwargs forward verbatim."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            class FakeDmm:
                def read(self):
                    return 0.0

            @pytest.fixture
            def dmm():
                return FakeDmm()

            def test_side_effect_iterable(dmm):
                # side_effect as iterable yields values per call (one-shot).
                assert dmm.read() == 1.0
                assert dmm.read() == 2.0
                assert dmm.read() == 3.0

            def test_return_value_list_is_returned_as_list(dmm):
                # return_value is verbatim — a list returns as a list.
                assert dmm.read() == [1.0, 2.0, 3.0]
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              test_side_effect_iterable:
                mocks:
                  - {target: "dmm.read", side_effect: [1.0, 2.0, 3.0]}
              test_return_value_list_is_returned_as_list:
                mocks:
                  - {target: "dmm.read", return_value: [1.0, 2.0, 3.0]}
"""
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=2)


def test_range_expander_in_parametrize_argvalues(pytester: pytest.Pytester) -> None:
    """``{linear: {...}}`` in argvalues expands to a plain list."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_sweep(vin, context):
                pass
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              test_sweep:
                runner:
                  markers:
                    - parametrize: ["vin", {linear: {start: 4.5, stop: 5.5, count: 11}}]
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=11)


def test_testerkit_retry_translates_to_flaky(pytester: pytest.Pytester) -> None:
    """``retry`` translates to pytest-rerunfailures' ``flaky`` marker."""
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            COUNTER = {"n": 0}

            def test_eventually_passes():
                COUNTER["n"] += 1
                # Fails first two attempts, passes on the third (max_retries=2 → 3 total).
                assert COUNTER["n"] >= 3, f"execution {COUNTER['n']}"
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              test_eventually_passes:
                retry: {max_retries: 2}
            """
        )
    )
    result = pytester.runpytest("-v")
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


def test_testerkit_retry_rejects_unknown_kwargs(pytester: pytest.Pytester) -> None:
    """Unknown kwargs are caught by Pydantic at YAML load.

    ``RetryConfig.model_config = extra="forbid"`` rejects ``mystery_kwarg``
    when the sidecar parses, before any test runs. The error surfaces
    as a sidecar-load failure on the first test in the module that
    references the bad sidecar.
    """
    pytester.makeini(_INI)
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            def test_x(): pass
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              test_x:
                retry: {max_retries: 2, mystery_kwarg: 1}
            """
        )
    )
    result = pytester.runpytest("-v")
    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "mystery_kwarg" in combined


def test_config_single_valued_mark_beats_decorator(pytester: pytest.Pytester) -> None:
    """A config ``timeout`` mark is the closest mark; the decorator's loses."""
    pytester.makeini(_INI + "markers =\n    timeout(seconds): per-test timeout\n")
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.timeout(5)
            def test_t(request):
                assert request.node.get_closest_marker("timeout").args == (60,)
            """
        )
    )
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              test_t:
                runner:
                  markers:
                    - timeout: 60
            """
        )
    )
    result = pytester.runpytest("-v", "--strict-markers")
    result.assert_outcomes(passed=1)


_USEFIXTURES_TEST = textwrap.dedent(
    """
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
)


def test_decorator_usefixtures_alone_runs_its_fixture(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_USEFIXTURES_TEST)
    result = pytester.runpytest("-v", "--strict-markers")
    result.assert_outcomes(passed=1)


def test_config_usefixtures_is_a_load_error(pytester: pytest.Pytester) -> None:
    pytester.makeini(_INI)
    pytester.makepyfile(test_seq=_USEFIXTURES_TEST)
    (pytester.path / "test_seq.yaml").write_text(
        textwrap.dedent(
            """
            tests:
              test_t:
                runner:
                  markers:
                    - usefixtures: [from_config]
            """
        )
    )
    result = pytester.runpytest("-v", "--strict-markers")
    assert result.ret != 0
    assert "`usefixtures` can't be added from config" in (result.stdout.str() + result.stderr.str())
