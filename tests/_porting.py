"""The ported tests that fail until the setup/cleanup code lands (one list, shrinking per step).

Each is expected to fail now; ``strict`` makes one that passes early an error, so the list is
emptied as the code arrives and the file is deleted with the last entry.
"""

from __future__ import annotations

import pytest

PORTED_XFAIL = (
    "tests/test_api/test_runner_inline.py::TestInlineLimitCode::test_python_text_is_a_validation_error_naming_it[inline_sequence-body2-inline_sequence.setup.0.limits.v]",
    "tests/test_api/test_runner_inline.py::TestInlineLimitCode::test_python_text_is_a_validation_error_naming_it[inline_sequence-body3-inline_sequence.cleanup.0.limits.v]",
    "tests/test_api/test_runner_inline.py::TestInlineLimitCode::test_the_plugin_refuses_a_hand_set_variable_too[inline_sequence-body2-inline_sequence.setup.0.limits.v]",
    "tests/test_api/test_runner_inline.py::TestInlineLimitCode::test_the_plugin_refuses_a_hand_set_variable_too[inline_sequence-body3-inline_sequence.cleanup.0.limits.v]",
    "tests/test_api/test_runner_inline.py::TestInlineMarksRefused::test_a_marks_key_is_a_validation_error_naming_it[inline_sequence-body2-inline_sequence.setup.0.marks]",
    "tests/test_api/test_runner_inline.py::TestInlineMarksRefused::test_a_marks_key_is_a_validation_error_naming_it[inline_sequence-body3-inline_sequence.cleanup.0.marks]",
    "tests/test_api/test_runner_inline.py::TestInlineMarksRefused::test_the_plugin_refuses_a_hand_set_variable_too[inline_sequence-body2-inline_sequence.setup.0.marks]",
    "tests/test_api/test_runner_inline.py::TestInlineMarksRefused::test_the_plugin_refuses_a_hand_set_variable_too[inline_sequence-body3-inline_sequence.cleanup.0.marks]",
    "tests/test_config/test_sequence_lists.py::TestInlineBodies::test_a_call_in_setup_or_cleanup_is_refused",
    "tests/test_config/test_sequence_lists.py::TestInlineBodies::test_code_in_a_callable_limit_in_setup_or_cleanup_is_refused",
    "tests/test_config/test_sequence_lists.py::TestInlineBodies::test_marks_in_setup_or_cleanup_are_refused",
    "tests/test_config/test_sequence_lists.py::TestProfileOverrides::test_a_profile_overrides_a_setup_and_a_cleanup_step_by_name",
    "tests/test_config/test_sequence_lists.py::TestProfileOverrides::test_limits_on_an_action_entry_are_refused",
    "tests/test_config/test_sequence_lists.py::TestProfileOverrides::test_on_fail_stop_on_a_cleanup_entry_is_refused",
    "tests/test_config/test_sequence_lists.py::TestProfileOverrides::test_requires_on_a_cleanup_entry_is_refused",
    "tests/test_config/test_sequence_lists.py::TestSurfaces::test_the_listing_counts_every_list",
    "tests/test_data/test_ipc_writer_closed.py::test_a_closed_writer_never_reopens_its_file",
    "tests/test_data/test_ipc_writer_closed.py::test_rows_after_close_do_not_empty_the_file",
    "tests/test_execution/test_logger.py::TestFinalizeThatFails::test_a_run_whose_finalize_fails_ends_as_aborted_never_better",
    "tests/test_execution/test_sequence_actions.py::test_an_action_in_each_list_records_as_an_action_and_is_done",
    "tests/test_execution/test_sequence_actions.py::test_an_action_that_asserts_without_verify_warns_when_it_judges_once_per_step",
    "tests/test_execution/test_sequence_actions.py::test_an_action_that_takes_verify_warns_at_the_start_and_its_verdict_counts",
    "tests/test_execution/test_sequence_calls.py::TestStopInsideACall::test_a_step_of_another_file_runs_after_the_ended_call",
    "tests/test_execution/test_sequence_calls.py::TestStopInsideACall::test_it_ends_only_the_call_by_default",
    "tests/test_execution/test_sequence_calls.py::TestTheCallRuns::test_the_buck_and_temp_points_pair_runs_with_a_group_row",
    "tests/test_execution/test_sequence_calls.py::TestTierOrder::test_the_callees_own_limits_judge_its_steps",
)


# These three pass or fail with the order of the run (alone they fail, in the full suite they
# pass), so a strict xfail would be flaky; they are strict again when the code lands.
ORDER_DEPENDENT = (
    "tests/test_execution/test_sequence_calls.py::TestTheCallRuns::test_the_buck_and_temp_points_pair_runs_with_a_group_row",
    "tests/test_execution/test_sequence_calls.py::TestTierOrder::test_the_callees_own_limits_judge_its_steps",
    "tests/test_execution/test_sequence_calls.py::TestStopInsideACall::test_it_ends_only_the_call_by_default",
)


def mark_ported(items: list[pytest.Item]) -> None:
    for item in items:
        if item.nodeid in PORTED_XFAIL:
            item.add_marker(
                pytest.mark.xfail(
                    strict=item.nodeid not in ORDER_DEPENDENT,
                    reason="ported test: the code comes in a later step",
                )
            )
