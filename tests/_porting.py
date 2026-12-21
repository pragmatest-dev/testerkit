"""The ported tests that fail until the setup/cleanup code lands (one list, shrinking per step).

Each is expected to fail now; ``strict`` makes one that passes early an error, so the list is
emptied as the code arrives and the file is deleted with the last entry.
"""

from __future__ import annotations

import pytest

PORTED_XFAIL = (
    "tests/test_execution/test_sequence_calls.py::TestStopInsideACall::test_a_step_of_another_file_runs_after_the_ended_call",
    "tests/test_execution/test_sequence_cleanup.py::test_a_cleanup_action_runs_after_a_stop_and_is_done",
    "tests/test_execution/test_sequence_cleanup.py::test_a_crash_that_cuts_cleanup_short_reads_aborted",
    "tests/test_execution/test_sequence_cleanup.py::test_call_in_cleanup_after_a_stop",
    "tests/test_execution/test_sequence_cleanup.py::test_call_in_setup_fails",
    "tests/test_execution/test_sequence_cleanup.py::test_called_sequence_stops",
    "tests/test_execution/test_sequence_cleanup.py::test_called_sequence_stops_its_caller",
    "tests/test_execution/test_sequence_cleanup.py::test_cleanup_step_fails[-x]",
    "tests/test_execution/test_sequence_cleanup.py::test_main_step_fails_stop",
    "tests/test_execution/test_sequence_cleanup.py::test_maxfail[--maxfail=2]",
    "tests/test_execution/test_sequence_cleanup.py::test_maxfail[-x]",
    "tests/test_execution/test_sequence_cleanup.py::test_operator_stop[False]",
    "tests/test_execution/test_sequence_cleanup.py::test_operator_stop[True]",
    "tests/test_execution/test_sequence_cleanup.py::test_operator_stop_at_a_prompt_in_cleanup",
    "tests/test_execution/test_sequence_cleanup.py::test_operator_stop_at_a_prompt_step",
    "tests/test_execution/test_sequence_cleanup.py::test_rerun_in_cleanup_after_a_stop",
    "tests/test_execution/test_sequence_cleanup.py::test_reruns_run_out_then_stop",
    "tests/test_execution/test_sequence_cleanup.py::test_sequence_sweep_stopped_in_its_first_pass",
    "tests/test_execution/test_sequence_cleanup.py::test_setup_step_fails",
    "tests/test_execution/test_sequence_cleanup.py::test_setup_steps_fixture_fails",
    "tests/test_execution/test_sequence_cleanup.py::test_the_last_cleanup_step_breaking_in_its_teardown_counts",
    "tests/test_execution/test_sequence_cleanup.py::test_x_when_setup_fails",
)


def mark_ported(items: list[pytest.Item]) -> None:
    for item in items:
        if item.nodeid in PORTED_XFAIL:
            item.add_marker(
                pytest.mark.xfail(
                    strict=True,
                    reason="ported test: the code comes in a later step",
                )
            )
