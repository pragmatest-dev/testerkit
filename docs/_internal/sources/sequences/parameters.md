# sequences/parameters
Checked: c6194c1e
Code:
- src/testerkit/execution/sequence.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/analysis/steps_query.py
Decisions: Y21, Y54, Y161, Y192, Y151, Y94, Y409
Claims:
- "A step sets only its own arguments", a wrong name: src/testerkit/execution/sequence.py, resolve_step_params
- where references work: src/testerkit/execution/sequence.py, _step_refs, _stand_in_refs, _sequence_refs; src/testerkit/models/sequence.py, _LIMIT_REF_FIELDS
- an undeclared reference: src/testerkit/execution/sequence.py, check_declared_params
- the sweep applies: src/testerkit/execution/sequence.py, resolve_names
- a parameter no step uses: src/testerkit/execution/sequence.py, unused_params
- a parameter without a value: src/testerkit/execution/sequence.py, unset_params, without_unset, without_unset_call, without_unset_loop; src/testerkit/pytest_plugin/hooks.py, _check_step_values
Runs (the project of sequences/called-sequences):
- both forms of usb_board: 5 V set, passed
- no value, a misspelled argument, a misspelled reference: the messages on the page
- the sequence declares vin, the step has no params: refused, no value
- supply left empty (#267): tests/test_execution/test_sequence_unset_params.py
- a step without params for an argument with a default: the default is used and not among the saved inputs
- an entry named like a fixture: the test gets the entry's value
- a profile with params: its value is used; a whole sweep list from a parameter: works
- StepsQuery.list_vectors_for_run: vin on power_on, channel on rail_3v3; list_for_run: the passed values on the call
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the sequence is rail_check; both forms, a missing value, vim, suply: the outputs on the page
- sweeps at the top: power_on, rail_3v3, power_off for each value
Open issues that change this page: none known
