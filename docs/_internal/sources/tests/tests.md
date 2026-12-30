# tests/tests
Checked: 9ca1bf40
Code:
- examples/02-verify/tests/test_rail.py
- examples/02-verify/conftest.py
- examples/01-vanilla/tests/test_rail.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/execution/verify.py
- src/testerkit/execution/harness.py
- src/testerkit/data/models.py
- src/testerkit/data/schemas.py
- src/testerkit/cli/runs.py
Decisions: S1, S2, Y29, Y75, Y76, Y124, Y193, Y210
Claims:
- "saves the reading as v_rail and compares it with the limit": src/testerkit/execution/verify.py, _perform_verify
- "simulates them", "never switches the supply off": examples/02-verify/conftest.py, psu, dmm (no teardown)
- "would still save it, then fail the test at that line": src/testerkit/execution/verify.py, _perform_verify (recorded, then LimitFailure); in a loop over `vectors` the failure is raised later, so the page speaks of this test only
- "most used testing library in Python", "designed to be extended": docs/get-started/index.md, Built on pytest, and its sources file; CLAUDE.md, Core Philosophy 2
- "runs too, and its result is saved": src/testerkit/pytest_plugin/hooks.py, _stamp_step_from_call_outcome; run of the 01-vanilla test
- "a fixture for each instrument in the file, with its name there": src/testerkit/pytest_plugin/hooks.py, pytest_configure (instrument role fixtures)
- "a sweep, which runs the test with each value in a list": examples/02-verify/tests/test_rail.py, test_rail_holds_across_input
- "Provided fixtures": src/testerkit/pytest_plugin/__init__.py, verify, measure, observe, stream, context, prompt
- "without a limit and not as a measurement": src/testerkit/execution/harness.py, Context.observe (saved as an output)
- "the test's file, its start and end time, and the message of an error that ended it": src/testerkit/data/schemas.py, step_name, step_target, step_started_at, step_ended_at, step_outcome, step_message
- "passed", "failed", "errored", "done": src/testerkit/pytest_plugin/hooks.py, _stamp_step_from_call_outcome, _stamp_step_from_exception; src/testerkit/data/models.py, escalate_outcome
- "An assert in the test counts as judging": src/testerkit/pytest_plugin/hooks.py, pytest_assertion_pass
- "Each entry is a step, which can name a test and hold its settings", "Several sequences can use the same test": S1, S2, Y75, Y76; run of a sequence with the same test twice
- "called a step", "a test's step has the name of its test function": Y29, Y76; output of testerkit show
Runs:
- pytest tests/test_rail.py::test_rail_within_spec --uut-serial=SN001 (copy of examples/02-verify), then testerkit show <run id>: the output under "Recorded data", lines left out
- the test of examples/01-vanilla in a copy of examples/02-verify, then testerkit show <run id>: the output under "Test outcome", lines left out
- tests with a true assert, a false assert, only measure, a verify outside its limit, an OSError, and no check: passed, failed, done, failed, errored, done; pytest printed PASSED for done and FAILED for errored
- a fixture that raises OSError: pytest printed ERROR, saved as errored; a line after a failing verify did not run, and the reading was saved
- a missed verify and a false assert in a fixture: errored; a true assert in an imported helper file: passed (Y390); a test class: a step of its own; a function named testnounderscore: found and run
- observe with a number, a text and a file: saved on the step, no measurement; context.run.uut.serial gave the serial number
- pytest --sequence rails with the same test as two steps, rail_first and rail_again: two step records with the same target
- pytest in a copy of examples/06-station-instruments: the tests that ran took psu and dmm from the station file, no conftest.py (stopped at the operator prompt)
