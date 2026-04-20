"""Integration tests for the plugin's `ResolvedStep` wiring.

Uses `pytester` to run a pytest session end-to-end and assert on what
ends up stashed on items and what skip/parametrize behavior results.
"""

from __future__ import annotations

import textwrap

import pytest

pytest_plugins = ["pytester"]


# ---------------------------------------------------------------------------
# Bare pytest (no --sequence): every item gets a ResolvedStep
# ---------------------------------------------------------------------------


def test_bare_pytest_attaches_resolved_step_per_item(pytester: pytest.Pytester):
    pytester.makepyfile(
        textwrap.dedent(
            """
            from litmus.execution.plugin import RESOLVED_STEP_KEY

            def test_alpha(request):
                resolved = request.node.stash[RESOLVED_STEP_KEY]
                assert resolved is not None
                assert resolved.step_config is not None
                assert resolved.step_config.test.endswith("::test_alpha")

            def test_beta(request):
                resolved = request.node.stash[RESOLVED_STEP_KEY]
                assert resolved is not None
                assert resolved.step_config.test.endswith("::test_beta")
            """
        )
    )
    result = pytester.runpytest("-q")
    result.assert_outcomes(passed=2)


# ---------------------------------------------------------------------------
# --sequence: plan is stashed, items are ordered + attached
# ---------------------------------------------------------------------------


def _write_sequence_project(pytester: pytest.Pytester) -> None:
    """Create a minimal project with two tests and two sequences.

    `root` calls sub-sequence `warmup` (two tests) then a tail test.
    """
    pytester.makepyfile(
        test_work=textwrap.dedent(
            """
            from litmus.execution.plugin import RESOLVED_STEP_KEY

            def test_voltage(request):
                resolved = request.node.stash[RESOLVED_STEP_KEY]
                assert resolved.step_path.startswith("root/")

            def test_current(request):
                resolved = request.node.stash[RESOLVED_STEP_KEY]
                assert resolved.step_path.startswith("root/")

            def test_tail(request):
                resolved = request.node.stash[RESOLVED_STEP_KEY]
                assert resolved.step_path == "root/tail"
            """
        )
    )
    sequences = pytester.mkdir("sequences")
    (sequences / "warmup.yaml").write_text(
        textwrap.dedent(
            """
            id: warmup
            description: warmup sub-sequence
            steps:
              - id: v
                test: test_work.py::test_voltage
              - id: i
                test: test_work.py::test_current
            """
        )
    )
    (sequences / "root.yaml").write_text(
        textwrap.dedent(
            """
            id: root
            description: top-level sequence
            steps:
              - id: warm
                sequence: warmup
              - id: tail
                test: test_work.py::test_tail
            """
        )
    )


def test_sequence_attaches_and_orders_items(pytester: pytest.Pytester):
    _write_sequence_project(pytester)
    result = pytester.runpytest("-q", "--sequence=root")
    result.assert_outcomes(passed=3)


# ---------------------------------------------------------------------------
# Same test in two sub-sequence call-sites — split via __litmus_callsite__
# ---------------------------------------------------------------------------


def test_same_test_split_across_two_callsites(pytester: pytest.Pytester):
    pytester.makepyfile(
        test_work=textwrap.dedent(
            """
            from litmus.execution.plugin import RESOLVED_STEP_KEY

            _seen_paths = []

            def test_shared(request):
                resolved = request.node.stash[RESOLVED_STEP_KEY]
                _seen_paths.append(resolved.step_path)

            def test_final(request):
                # This assertion runs last because root puts it after both subs.
                assert sorted(_seen_paths) == [
                    "root/first/call", "root/second/call",
                ]
            """
        )
    )
    sequences = pytester.mkdir("sequences")
    (sequences / "sub.yaml").write_text(
        textwrap.dedent(
            """
            id: sub
            description: sub-sequence that references a shared test
            steps:
              - id: call
                test: test_work.py::test_shared
            """
        )
    )
    (sequences / "root.yaml").write_text(
        textwrap.dedent(
            """
            id: root
            description: calls `sub` twice, then a final test
            steps:
              - id: first
                sequence: sub
              - id: second
                sequence: sub
              - id: final
                test: test_work.py::test_final
            """
        )
    )
    result = pytester.runpytest("-q", "--sequence=root")
    result.assert_outcomes(passed=3)


# ---------------------------------------------------------------------------
# skip_on in sequence YAML actually skips (previously dead plumbing)
# ---------------------------------------------------------------------------


def test_skip_on_from_sequence_yaml_skips_dependent(pytester: pytest.Pytester):
    pytester.makepyfile(
        test_work=textwrap.dedent(
            """
            def test_a():
                assert False  # Force failure so skip_on kicks in

            def test_b():
                # Should be skipped because skip_on: [test_a]
                pass
            """
        )
    )
    sequences = pytester.mkdir("sequences")
    (sequences / "root.yaml").write_text(
        textwrap.dedent(
            """
            id: root
            description: tests skip_on cascade
            steps:
              - id: a
                test: test_work.py::test_a
              - id: b
                test: test_work.py::test_b
                skip_on: [a]
            """
        )
    )
    result = pytester.runpytest("-q", "--sequence=root")
    # a fails, b is skipped — not passed.
    result.assert_outcomes(failed=1, skipped=1)
