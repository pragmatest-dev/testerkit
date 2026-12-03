"""Tests for inline list-builders in :mod:`testerkit.expand`, the YAML range
expanders, and the list-of-dicts shape of ``@pytest.mark.testerkit_sweeps``."""

from __future__ import annotations

import textwrap

import pytest

from testerkit import arange, geomspace, linspace, logspace, repeat
from testerkit.store import expand_ranges
from tests.test_execution.test_sequence_run import write_default_profile

pytest_plugins = ["pytester"]


def test_linspace_matches_yaml_linear_count() -> None:
    inline = linspace(3.3, 5.5, 5)
    yaml_form = expand_ranges({"linear": {"start": 3.3, "stop": 5.5, "count": 5}})
    assert inline == pytest.approx(yaml_form)
    assert len(inline) == 5
    assert inline[0] == pytest.approx(3.3)
    assert inline[-1] == pytest.approx(5.5)


def test_arange_matches_yaml_linear_step_up_to_its_last_value() -> None:
    inline = arange(0.0, 1.0, 0.25)
    yaml_form = expand_ranges({"linear": {"start": 0.0, "stop": 0.75, "step": 0.25}})
    assert inline == yaml_form
    assert inline == [0.0, 0.25, 0.5, 0.75]


def test_logspace_matches_yaml_logarithmic() -> None:
    inline = logspace(1, 3, 3)
    yaml_form = expand_ranges({"logarithmic": {"start": 10, "stop": 1000, "count": 3}})
    assert inline == pytest.approx(yaml_form)


def test_geomspace_matches_yaml_logarithmic() -> None:
    inline = geomspace(1, 1000, 4)
    yaml_form = expand_ranges({"logarithmic": {"start": 1, "stop": 1000, "count": 4}})
    assert inline == pytest.approx(yaml_form)


def test_repeat_matches_yaml_expander() -> None:
    inline = repeat(5.0, 4)
    yaml_form = expand_ranges({"repeat": {"value": 5.0, "count": 4}})
    assert inline == yaml_form
    assert inline == [5.0, 5.0, 5.0, 5.0]


def test_yaml_zipped_axes_via_multi_key(pytester: pytest.Pytester) -> None:
    """YAML zip via multi-key sweep dict, each key using its own generator."""
    pytester.makeini(
        textwrap.dedent(
            """
            [pytest]
            addopts = -p no:testerkit -p testerkit.pytest_plugin
            asyncio_default_fixture_loop_scope = function
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            seen = []

            def test_pairs(vin, vout):
                seen.append((round(vin, 4), round(vout, 4)))

            def test_seen_after():
                # 5 zipped pairs from two linear generators.
                assert len(seen) == 5
                assert seen[0] == (3.3, 3.3)
                assert seen[-1] == (5.5, 3.32)
            """
        )
    )
    write_default_profile(
        pytester,
        """
        steps:
          test_pairs:
            sweeps:
              - vin: {linear: {start: 3.3, stop: 5.5, count: 5}}
                vout: {linear: {start: 3.30, stop: 3.32, count: 5}}
        """,
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=6)


def test_testerkit_sweeps_multi_key_zips(pytester: pytest.Pytester) -> None:
    """Multi-key dict in one sweep entry zips paired axes."""
    pytester.makeini(
        textwrap.dedent(
            """
            [pytest]
            addopts = -p no:testerkit -p testerkit.pytest_plugin
            asyncio_default_fixture_loop_scope = function
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            seen = []

            @pytest.mark.testerkit_sweeps([{"vin": [3, 4, 5], "vout": [5, 7, 9]}])
            def test_pairs(vin, vout):
                seen.append((vin, vout))

            def test_seen_after():
                assert seen == [(3, 5), (4, 7), (5, 9)]
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=4)


def test_testerkit_sweeps_zip_dim_mismatch_raises(pytester: pytest.Pytester) -> None:
    """Multi-key sweep dict with mismatched lengths raises at decoration time."""
    pytester.makeini(
        textwrap.dedent(
            """
            [pytest]
            addopts = -p no:testerkit -p testerkit.pytest_plugin
            asyncio_default_fixture_loop_scope = function
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_sweeps([{"vin": [3, 4], "vout": [5, 6, 7]}])
            def test_x(vin, vout): pass
            """
        )
    )
    result = pytester.runpytest("-v")
    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "equal lengths" in combined


def test_testerkit_sweeps_stacked_top_is_outer(pytester: pytest.Pytester) -> None:
    """Single-marker testerkit_sweeps: first list entry = outer (slow), last = inner (fast).

    Reads top-to-bottom in the list as outer-to-inner, matching a
    nested ``for`` loop. Stacking multiple ``@pytest.mark.testerkit_sweeps``
    decorators is rejected (tested separately) — multi-axis sweeps go
    in the single payload list.
    """
    pytester.makeini(
        textwrap.dedent(
            """
            [pytest]
            addopts = -p no:testerkit -p testerkit.pytest_plugin
            asyncio_default_fixture_loop_scope = function
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            seen = []

            @pytest.mark.testerkit_sweeps([
                {"temp": [25, 85]},   # outer (slowest)
                {"vin": [3, 5]},      # inner (fastest)
            ])
            def test_x(temp, vin):
                seen.append((temp, vin))

            def test_order_after():
                # Outer-to-inner reading: temp changes slowest, vin fastest.
                assert seen == [
                    (25, 3),
                    (25, 5),       # vin advanced (inner)
                    (85, 3),       # temp advanced (outer); vin reset
                    (85, 5),       # vin advanced
                ]
            """
        )
    )
    result = pytester.runpytest("-v")
    result.assert_outcomes(passed=5)


def test_stacked_testerkit_sweeps_decorators_rejected(pytester: pytest.Pytester) -> None:
    """Stacking two ``@pytest.mark.testerkit_sweeps`` decorators raises ``UsageError``.

    One marker per TesterKit type per function — multi-axis goes in the
    list payload of a single marker.
    """
    pytester.makeini(
        textwrap.dedent(
            """
            [pytest]
            addopts = -p no:testerkit -p testerkit.pytest_plugin
            asyncio_default_fixture_loop_scope = function
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_sweeps([{"temp": [25, 85]}])
            @pytest.mark.testerkit_sweeps([{"vin": [3, 5]}])
            def test_x(temp, vin): pass
            """
        )
    )
    result = pytester.runpytest("-v")
    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "stacked TesterKit markers not allowed" in combined


def test_testerkit_sweeps_rejects_kwargs_form(pytester: pytest.Pytester) -> None:
    """Old kwargs shape ``(vin=[...])`` raises — list-of-dicts is canonical."""
    pytester.makeini(
        textwrap.dedent(
            """
            [pytest]
            addopts = -p no:testerkit -p testerkit.pytest_plugin
            asyncio_default_fixture_loop_scope = function
            """
        )
    )
    pytester.makepyfile(
        test_seq=textwrap.dedent(
            """
            import pytest

            @pytest.mark.testerkit_sweeps(vin=[3, 4])
            def test_x(vin): pass
            """
        )
    )
    result = pytester.runpytest("-v")
    assert result.ret != 0
    combined = "\n".join(result.outlines + result.errlines)
    assert "does not accept keyword arguments" in combined
