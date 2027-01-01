# runs/answer-a-prompt
Checked: d23454b9
Code:
- src/testerkit/prompts/core.py
- src/testerkit/prompts/relay.py
- src/testerkit/cli/prompts_cmd.py
- src/testerkit/api/prompts/service.py
- src/testerkit/ui/shared/dialogs.py
- src/testerkit/ui/shared/layout.py
- src/testerkit/ui/pages/results/live_parts.py
- src/testerkit/mcp/server.py
- examples/04-sequence/tests/test_rail.py
Decisions: Y218 (107), Y218 (112), Y218 (119), Y218 (125)
Claims:
- terminal and event log asked at once, first valid answer wins: src/testerkit/prompts/core.py, _ask_interactively, _ask_at_terminal_or_relay; src/testerkit/prompts/relay.py, OfferWatch
- terminal counts from 1: src/testerkit/prompts/core.py, _tty_handler; the command from 0: src/testerkit/cli/prompts_cmd.py, _describe; src/testerkit/prompts/relay.py, answer_problem
- a confirm discards what was typed before, others take it: Y218 (119); src/testerkit/prompts/core.py, _Keyboard, _ask_at_terminal_or_relay (typed_ahead; not run)
- bell lists all open questions of the project, Go opens the run page: src/testerkit/ui/shared/layout.py, _create_prompts_bell, _render_bell_row
- Confirm / OK / Cancel, Answer button: src/testerkit/ui/shared/dialogs.py, create_prompt_container; src/testerkit/ui/pages/results/live_parts.py, render_waiting
- cancel ends the run: src/testerkit/prompts/core.py, _take_offer
- the start of an ID is enough; options of the command: src/testerkit/cli/prompts_cmd.py, prompts_answer
- a run without a keyboard prints the ID: src/testerkit/prompts/core.py, _ask_at_terminal_or_relay
- testerkit_dialogs; an agent's own answer: src/testerkit/mcp/server.py, dialogs; src/testerkit/prompts/relay.py, OfferWatch._on_event (refusal without mocks not run)
- the list shows no unit: src/testerkit/cli/prompts_cmd.py, _describe
Runs (a copy of the example with its own data folder, Linux):
- pytest --sequence led in a pseudo-terminal, answered 9 then 1: refused, then passed
- the same, answered by dialogs answer: list, wrong ID, --confirm, --choice 3 and --value on the choice refused, then accepted; terminal shows "Answered elsewhere"; a later answer gets "No open question has that id"
- dialogs answer --cancel: the run ended as terminated
- pytest without a keyboard: the ID printed; --choice 1 recorded amber
- testerkit serve and a browser: bell, Go, OK without a choice refused, Esc then Answer, green and OK: the run passed
- dialogs answer --cancel in a sequence with a cleanup step: the step ran, the run ended as terminated
