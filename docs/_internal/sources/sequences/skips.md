# sequences/skips
Checked: 9e604928
Code:
- src/testerkit/execution/sequence.py
- src/testerkit/models/sequence.py
- src/testerkit/models/project.py
- src/testerkit/pytest_plugin/hooks.py
Decisions: Y138, Y218 (60), Y218 (75), Y218 (76)
Claims:
- reason text: src/testerkit/execution/sequence.py, skip_text, unmet_requirement; src/testerkit/pytest_plugin/hooks.py, settle_skip
- skip: false lifts only @pytest.mark.skip: src/testerkit/pytest_plugin/hooks.py, _drop_code_skip
- empty reason: src/testerkit/models/sequence.py, _check_skip
- steps left out on the command line refused in a phase: policy all_steps_selected
Runs (one simulated power board project):
- skip with a reason, with true, by the profile, by both, un-skipped, in setup and cleanup, on a call and on one step inside it, on every step
- requires: [] in the profile
- mark.skip, skipif and pytest.skip, each with and without skip: false
- phase production: a skip in the profile runs, -k is refused
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the sequence is warm_board; profile no_oven, with and without requires: [] on rail_warm (the reading is saved as rail_warm without the burn-in)
Open issues that change this page: skipif in a sequence is saved as never_ran without its reason (not filed)
