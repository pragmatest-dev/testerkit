# sequences/step-selection
Checked: 9e604928
Code:
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/models/project.py
Decisions: Y137, Y138, Y149, Y219, Y220
Claims:
- what each selection selects: src/testerkit/pytest_plugin/hooks.py, _named_steps, _SequenceNarrowing
- "-k looks at the step's name and not at the test's": src/testerkit/pytest_plugin/hooks.py, _StepNode, pytest_collectstart
- "A step id also chooses the sequence", ids of two sequences, --no-sequence: src/testerkit/pytest_plugin/helpers.py, _choose_sequence, _check_step_ids
- "If the default sequence has no step for a test": src/testerkit/pytest_plugin/hooks.py, _named_steps (default_sequence only)
- required steps, setup and cleanup: src/testerkit/pytest_plugin/hooks.py, _required_items, with_support
- the reason in the results: src/testerkit/pytest_plugin/helpers.py, sequence_narrowing
- phase policy: src/testerkit/pytest_plugin/phase_check.py, check_launch, _steps_left_out; src/testerkit/models/project.py, DEFAULT_ON
Runs (a project with the sequence warm_board as default_sequence, temps, which calls it twice, and simulated drivers of its own):
- pytest -v sequences/warm_board.yaml::input_current: the output on the page, testerkit show too
- ::rail_warm, ::power_on, two ids, a test path, -k rail, -k test_rail, -k "not burn_in", -m slow: as on the page
- temps.yaml::warm, ::warm/input_current, ::input[vin=12.0]: as on the page; ids of two sequences: refused
- tests/test_power_board.py::test_ripple: refused; with --no-sequence: passed; with --sequence or a profile: exit 5, no run saved
- a test path without default_sequence: a plain run, a warning that the reading has no limit
- the same selection in production, and --no-sequence: refused, the message on the page
Runs after the reading review (daebbc7a, one simulated project for all pages):
- the sequence is warm_board; a step id, -k rail, -k test_rail, an unknown id, a test without a step, phase production
- temps.yaml::warm/rail_5v, rail.yaml::rail_holds_across_input[vin=5.0]
Open issues that change this page: none
