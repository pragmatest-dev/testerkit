# tests/ask-the-operator
Checked: 9edc7f8b
Code:
- examples/04-sequence/testerkit.yaml
- examples/04-sequence/conftest.py
- examples/04-sequence/tests/test_rail.py
- src/testerkit/models/test_config.py
- src/testerkit/models/sequence.py
- src/testerkit/prompts/core.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/hooks.py
Decisions: Y75, Y153, Y159, Y175
Claims:
- "A prompt with only a message is a confirm prompt", "takes the same settings as the prompt of a step": src/testerkit/models/test_config.py, PromptConfig
- "the run stops and ends as terminated": src/testerkit/prompts/core.py, PromptCancelledError; run below
- "is saved and the step fails", "later steps still run": src/testerkit/prompts/core.py, record_answer; Y75 (5)
- "shows the message, waits and returns the answer", "The name must be the name under prompts": src/testerkit/pytest_plugin/__init__.py, prompt
- "only a prompt step takes it": src/testerkit/models/sequence.py, PromptStep; Y153
- "save it with the run": src/testerkit/prompts/core.py, record_answer; src/testerkit/pytest_plugin/hooks.py, _prompt_step_callable; Y153, Y175
- "Give the serial number when you start the run": docs redesign log 2026-12-22; run below
Runs (copy of examples/04-sequence):
- pytest --sequence bench_check in a terminal, answers Enter, 1, Enter, 23: 5 passed; the terminal output, testerkit show and testerkit export -f json on the page
- the same with timeout_seconds: 2 and no answer to led: terminated, the later steps never ran
- an earlier form of the sequence with led last, answered 2 (amber): the answer is saved, led failed
- the same with hold_button in the sequence file: reset_line errored, room_temp never ran; the message on the page
- pytest --no-sequence tests/test_button.py: errored, known keys: none
- a prompt under prompts that the test never asks for: passed, nothing shown
- choices: [yes, no] without quotes: refused before the first step
- a text prompt step named uut_serial, answered SN001: the answer is saved, the run's serial number is empty
