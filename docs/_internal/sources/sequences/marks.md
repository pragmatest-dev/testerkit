# sequences/marks
Checked: 9ca1bf40
Code:
- src/testerkit/models/sequence.py
- src/testerkit/config_errors.py
- src/testerkit/pytest_plugin/markers.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/execution/sequence.py
- src/testerkit/execution/profile_steps.py
Decisions: Y130, Y131, Y146
Claims:
- marks that are errors, the form of an entry: src/testerkit/models/sequence.py, check_marks; src/testerkit/config_errors.py, USEFIXTURES_PROBLEM
- which steps can have marks: src/testerkit/models/sequence.py, _StepFields (test, action), SequenceStepConfig, PromptStep
- arguments, "the file's comes first": src/testerkit/pytest_plugin/markers.py, apply_entry_markers (append=False)
- "replaces the whole list": src/testerkit/execution/sequence.py, _LAYER_FIELDS
- "reads only the closest one": pytest-rerunfailures, get_closest_marker("flaky")
Runs (the project of sequences/step-selection):
- slow on burn_in and rail_warm, -m "not slow": the output on the page; slow on burn_in only: both ran
- marks at the top: on setup, steps and cleanup, not on a called sequence's step; replaced by a step and by a profile; marks: [] leaves the code's mark
- flaky(reruns=1) in the code and reruns: 3 on the step: three reruns
- usefixtures, timeout, parametrize, skip, testerkit_limits, a bare name, two keys, marks on a prompt and on a call step: refused
- a mark that isn't registered: a warning
- skipif on a step: skipped in pytest, never_ran without the reason in the results
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the sequence is warm_board; -m "not slow", timeout in marks: the outputs on the page
Open issues that change this page: none
