# sequences/sequences
Checked: 9edc7f8b
Code:
- src/testerkit/models/sequence.py
- src/testerkit/execution/sequence.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/sequence_cleanup.py
- src/testerkit/utils/paths.py
Decisions: S1, S2, Y14, Y15, Y29, Y30, Y75, Y138, Y218 (185)
Claims:
- "A test stays loose and reusable": S1, S2
- the three lists and their order: src/testerkit/models/sequence.py, SequenceConfig.all_steps
- "The rest of setup and all of steps are skipped": src/testerkit/pytest_plugin/hooks.py, pytest_runtest_protocol of the sequence flow (the setup rule)
- "The other cleanup steps still run", "Cleanup also runs when you stop the run": src/testerkit/pytest_plugin/sequence_cleanup.py, SequenceCleanup
- "Cleanup does not run if the program is killed": src/testerkit/pytest_plugin/sequence_cleanup.py, module text (a crash)
- step types: src/testerkit/models/sequence.py, _step_kind
- defaults after a failure and an error: src/testerkit/pytest_plugin/hooks.py, StepPolicy, _policy_of
- "TesterKit never picks a sequence by itself": Y30; src/testerkit/pytest_plugin/helpers.py, select_sequence, no_sequence_tip
Runs (a project with the page's sequence, its two simulated instruments, and an input_current step):
- testerkit show of a sequence with setup: and steps: prints [setup] and [main]
- the sequence: passed; a wrong limit in rail_3v3: failed, the run goes on
- an OSError in rail_3v3 (without input_current): the output on the page
- a setup step that failed, and one that errored: rest of setup and steps skipped, cleanup done
- a first cleanup step that errored: power_off still ran
- SIGTERM during a step: terminated, the rest never_ran, power_off done
- one step selected: the others are in the results as skipped, "not selected"
- examples/04-sequence without default_sequence: the "Running without a sequence" line; the run is saved
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the page's file with a multimeter that raises OSError: the output on the page
Open issues that change this page: #220 (main: beside setup: and cleanup:)
