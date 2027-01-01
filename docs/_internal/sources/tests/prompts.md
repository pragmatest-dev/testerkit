# tests/prompts
Checked: 9ca1bf40
Code:
- examples/04-sequence/testerkit.yaml
- examples/04-sequence/conftest.py
- examples/04-sequence/tests/test_rail.py
- src/testerkit/models/test_config.py
- src/testerkit/prompts/core.py
- src/testerkit/prompts/relay.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/execution/step_timeout.py
- src/testerkit/api/prompts/service.py
- src/testerkit/cli/prompts_cmd.py
- src/testerkit/ui/shared/dialogs.py
- src/testerkit/ui/pages/results/live_parts.py
Decisions: Y75, Y159, Y218 (83, 86, 107, 112, 120, 121), Y227
Claims:
- "waits for the answer and saves it": src/testerkit/prompts/core.py, ask, record_answer
- "can be answered in the terminal, in the browser or by command": Y218 (107, 112), "terminal is not the only way to start a run"; src/testerkit/cli/prompts_cmd.py
- "presses Enter in the terminal or Confirm in the browser", "There is no no": src/testerkit/prompts/core.py, _tty_handler; src/testerkit/ui/shared/dialogs.py; src/testerkit/prompts/relay.py, answer_problem
- "By default, later steps still run": Y75 (5), Y20; run below (a number after a failed number)
- "It is the default", the four types, "A confirm takes no limit", "compared with the text in nominal": src/testerkit/models/test_config.py, PromptConfig
- "is refused, and the prompt stays open": src/testerkit/prompts/core.py, _tty_handler; src/testerkit/prompts/relay.py, answer_problem, parse_number_text
- "asks, waits and returns the answer", "fails the test at that line": src/testerkit/pytest_plugin/__init__.py, prompt; src/testerkit/prompts/core.py, record_answer
- "The marker takes the same settings", "limit included": src/testerkit/pytest_plugin/__init__.py, prompt (PromptConfig.model_validate); run below
- "saved as a measurement", "ends as done": src/testerkit/prompts/core.py, record_answer; Y75 (5, 6)
- "without a time limit unless you set one": Y159
- "pauses meanwhile": src/testerkit/execution/step_timeout.py, paused_step_timeout
- "the run stops and ends as terminated", "the same happens when the operator cancels": src/testerkit/prompts/core.py, PromptCancelledError; src/testerkit/pytest_plugin/hooks.py, request_stop
- "The first valid answer counts": src/testerkit/prompts/relay.py, OfferWatch; Y218 (107)
- "a choice opens with nothing selected": src/testerkit/ui/shared/dialogs.py, create_prompt_container; Y227
- "accepted only when the run uses simulated instruments", "saved as the agent's": src/testerkit/pytest_plugin/hooks.py, _agent_answers_allowed; src/testerkit/prompts/core.py, _take_offer, record_answer
- "When the environment variable CI is set": src/testerkit/prompts/core.py, _in_ci, _ask_interactively; Y218 (120, 121)
Runs (copy of examples/04-sequence):
- an empty message and limit: {} on a prompt step: testerkit validate refuses them
- pytest --sequence led in a terminal, option 2: the terminal output on the page; testerkit show <run id>: the step results on the page
- the same without a terminal: waits; an option outside the list is refused and the prompt stays open; green from testerkit dialogs answer: passed
- the same answered on the live page in a browser: OK without a selection is refused; green: passed
- the same cancelled from another terminal: terminated
- an agent's own answer: accepted with mocks; with mocks off the prompt stays open until a person answers
- a sequence with a confirm, a text and two numbers: done, done, failed at 41 with limit 15 to 30 and saved as a measurement, done; the text "warm" for a number is asked again
- timeout_seconds: 2 on a prompt: terminated, the next step not started, the cleanup step run
- timeout_seconds: 1 on a step whose test asks, answered after 3 s: passed
- CI=1: the led prompt stops the run at once; a prompt with timeout_seconds: 2 waits, then terminated
- pytest tests/test_button.py: refused, no step of the default sequence; with --no-sequence: asks, 1 passed
- the same led prompt as a marker on a test, answered amber: the test fails at the prompt call
