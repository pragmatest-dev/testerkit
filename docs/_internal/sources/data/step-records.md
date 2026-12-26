# data/step-records
Checked: 434a1310
Code:
- examples/04-sequence/sequences/flow.yaml
- examples/04-sequence/sequences/rail.yaml
- examples/04-sequence/tests/test_rail.py
- src/testerkit/data/schemas.py
- src/testerkit/data/models.py
- src/testerkit/data/events.py
- src/testerkit/data/backends/_event_accumulator.py
- src/testerkit/data/backends/_row_helpers.py
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/sequence.py
- src/testerkit/execution/verify.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/analysis/steps_query.py
- src/testerkit/ui/pages/results/detail.py
- src/testerkit/ui/shared/components.py
- src/testerkit/ui/shared/services.py
Decisions: Y138, Y149, Y76, Y210, Y176, Y148, Y193
Claims:
- "what the step was, when it ran and how it ended": src/testerkit/data/schemas.py, RUN_ROW_SCHEMA; src/testerkit/data/backends/_event_accumulator.py, _build_step_entry
- "the names of the calls around the step, then its own name", "has the class in its path": src/testerkit/pytest_plugin/hooks.py, _item_step_path
- `step_type` values: src/testerkit/data/models.py, TestStep; src/testerkit/pytest_plugin/hooks.py, _start_item_step, _build_collected_items
- "the file and function, the name of the called sequence, or the text of the prompt": src/testerkit/pytest_plugin/hooks.py, _item_row_target, _build_collected_items
- `step_section` values, empty without a sequence: src/testerkit/pytest_plugin/hooks.py, _item_section
- "Before the first step starts, TesterKit saves the plan": src/testerkit/pytest_plugin/__init__.py, StepsDiscovered emit; src/testerkit/data/events.py, StepsDiscovered
- "gets a record from the plan": src/testerkit/data/backends/_row_helpers.py, _append_not_started
- "could not give a verdict", default `stop`: src/testerkit/pytest_plugin/hooks.py, StepPolicy defaults, _SequenceStepGate._stop
- "no outcome", "Never Ran": src/testerkit/data/backends/_row_helpers.py, _append_not_started; src/testerkit/ui/shared/components.py, display_status
- "A step is skipped when": src/testerkit/pytest_plugin/hooks.py, _SequenceStepGate.settle_skip, _skipped_without_running
- "the vectors for 5.0 V and 5.5 V are saved too", "all its vectors are saved that way": src/testerkit/data/backends/_row_helpers.py, planned_vector_placeholders
- "You can read the records from Python": src/testerkit/analysis/steps_query.py, StepsQuery.list_for_run, list_vectors_for_run
- "ended the call and then the run": src/testerkit/pytest_plugin/hooks.py, _SequenceStepGate._stop, _stop_failed_calls
- Message table, "has no message, because the measurement holds the reading and the limit": src/testerkit/execution/verify.py, exception_message; src/testerkit/execution/sequence.py, unmet_requirement; src/testerkit/pytest_plugin/hooks.py, _stated_reason
- "code that is not meant to judge": src/testerkit/pytest_plugin/hooks.py, _warn_if_action_judged
- "failed, errored or did not run": src/testerkit/execution/sequence.py, unmet_requirement
- "An error in the test at one set of values is saved there": src/testerkit/pytest_plugin/hooks.py, _stamp_step_from_exception
- "the message is on the steps inside the call": src/testerkit/pytest_plugin/hooks.py, _build_collected_items (narrowed run), _stamp_container_outcome and _SequenceStepGate.settle_skip (required step)
- "counts the attempts from 0": src/testerkit/data/schemas.py, RUN_ROW_SCHEMA (step_retry); src/testerkit/data/backends/_event_accumulator.py, _build_step_results_from_events
- "how often the same vector had run before": src/testerkit/execution/run_scope.py, next_vector_occurrence
Runs:
- pytest --sequence flow --auto-confirm --uut-serial=SN001 (copy of examples/04-sequence): 10 passed, 1 rerun; two records of rail_checks/intermittent_glitch, step_retry 0 and 1; the values in the table of fields
- the same with `retry` removed from intermittent_glitch: run errored; the Steps tab in a browser shows the rows on the page (three rows and the other columns left out)
- pytest -k no_load (copy of examples/04-sequence): the other steps skipped, with the message on the page
- a test project with a failed assert, a missed limit, pytest.skip, `skip:` settings, an unmet `requires`, setup and cleanup steps, and calls: outcomes and messages as in the message table
- sweeps with a retry, by the runner and in a loop over the vectors fixture: a later attempt holds only the vectors that ran in it; vector_retry counts earlier runs of the vector
- a sweep that errors at its second value: the third vector is saved with its value, no outcome and the reason
- a plain pytest project, run whole, with -x and with -k: records from pytest's collected tests; no record for a class none of whose tests started
