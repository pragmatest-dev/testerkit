# tests/automatic-answers
Checked: 67b1c66c
Code:
- examples/04-sequence/testerkit.yaml
- examples/04-sequence/tests/test_rail.py
- examples/06-station-instruments/sequences/rail.yaml
- examples/06-station-instruments/tests/test_rail.py
- src/testerkit/prompts/core.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/phase_check.py
- src/testerkit/execution/agent_launch.py
- src/testerkit/execution/sequence.py
- src/testerkit/models/sequence.py
- src/testerkit/models/test_config.py
- src/testerkit/models/project.py
Decisions: Y75, Y112, Y218 (83, 86, 120), Y223
Claims:
- "The first one that is set counts": src/testerkit/pytest_plugin/hooks.py, pytest_configure, _install_profile_checks; src/testerkit/prompts/core.py, auto_confirm_mode_of; Y112
- "written answers are ignored and the prompt waits for an answer, or stops the run in CI": src/testerkit/pytest_plugin/hooks.py, _prompt_step_callable; src/testerkit/prompts/core.py, _in_ci; Y112
- "sets no prompt_type, so it is a confirm prompt": src/testerkit/models/test_config.py, PromptConfig
- "TesterKit confirms it at once", "TesterKit doesn't pick one, not even the first choice": src/testerkit/prompts/core.py, auto_answer; Y75 (10)
- "never supplies the unit's serial number": src/testerkit/pytest_plugin/helpers.py; Y112
- "An answer in the step replaces the default, under that step in the profile's steps replaces both": src/testerkit/pytest_plugin/hooks.py, _plan_prompt; src/testerkit/execution/profile_steps.py; Y112
- "prompt step without a written answer stops the launch": src/testerkit/pytest_plugin/hooks.py, _plan_prompt
- "isn't one of the prompt's choices is refused": src/testerkit/models/sequence.py, check_stand_in
- "saved and judged like an operator's", "marks the answer as automatic": src/testerkit/prompts/core.py, record_answer, mark_stand_in_answer
- "a run in any other phase doesn't start", "A rehearsal is refused too": src/testerkit/pytest_plugin/phase_check.py; Y223
- "can use auto-confirm only when simulated instruments are switched on for the whole run": src/testerkit/execution/agent_launch.py, agent_auto_confirm_refusal
- "accepted with simulated and real instruments", "accepted only with simulated instruments, and is saved as the agent's", "the prompt stays open": src/testerkit/pytest_plugin/hooks.py, _agent_answers_allowed; src/testerkit/prompts/core.py, _take_offer
Runs (copies of examples/04-sequence and examples/06-station-instruments):
- pytest --sequence led --auto-confirm: 3 passed; testerkit show <run id>: the step results on the page; the saved run marks both answers as automatic
- the same with CI=1: 3 passed
- the same with auto_answer "amber": the led step failed
- the same without auto_answer: refused, no step run; with "blue": refused
- a profile with auto_confirm: true and auto_answer "amber" for led: the led step failed, so the profile's answer was used
- that profile with TESTERKIT_AUTO_CONFIRM=0 and CI=1: stopped at the first prompt; --auto-confirm with TESTERKIT_AUTO_CONFIRM=0: 3 passed
- --test-phase production, alone and with --rehearse: the run does not start; the message on the page
- examples/06 with --auto-confirm: 9 passed; without its auto_answers: operator_choice errored, the later steps never ran; with auto_answers at the top of the file: 9 passed; a different answer at the top and in the step: the step's is used
- a test with testerkit_auto_answers, --no-sequence: passed; without the marker: errored
- a run marked as started by an agent, --auto-confirm --no-mock-instruments: refused
- a run started by a person, --auto-confirm --no-mock-instruments: starts, and stops at the example's unfinished driver
