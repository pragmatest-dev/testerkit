# tests/write-a-test
Checked: 9edc7f8b
Code:
- examples/02-verify/conftest.py
- examples/02-verify/pytest.ini
- src/testerkit/cli/project.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/sequence_cleanup.py
- src/testerkit/pytest_plugin/stop_signals.py
Decisions: Y218 (197)
Claims:
- "It asks which instruments the test uses", "An existing file is never overwritten", "new-test lists their names in its question": src/testerkit/cli/project.py, new_test; runs below
- "With both, the run stops before the first test": run below (message of pytest and of testerkit validate)
- "a failed verify stops the test at its own line, and the supply stays on": run below
- "The test is interrupted once, then the cleanup runs to its end", "because that could leave an output on": src/testerkit/pytest_plugin/stop_signals.py, module text; Y218 (197); runs below
- "Ctrl-\ skips the rest of the cleanup": src/testerkit/pytest_plugin/stop_signals.py, module text (SIGQUIT); run below
- "On Python 3.13 ...", "powered_psu has no loop, so its cleanup still runs": src/testerkit/pytest_plugin/helpers.py, skipped_finally_warning
- "In a project with neither, plain pytest uses the real instruments": src/testerkit/pytest_plugin/helpers.py, mocks_active; examples/02-verify/testerkit.yaml and pytest.ini
Runs:
- copy of examples/02-verify: testerkit new-test output_voltage with "psu, dmm": the file, the output; a second time: error, exit code 1
- the page's test and fixture: passed, the show output; with a supply that logs its calls: on, then off
- the same with the multimeter at 3.12 V, with an OSError in the test, with an OSError in enable_output: off each time
- disable_output as the last line of the test, 3.12 V: stays on
- an OSError in disable_output: test and run errored
- Ctrl-C (SIGINT) once and three times during the test, with a switch-off that takes 2 s: ends each time, run terminated
- a step with timeout_seconds: 1 and the same slow switch-off: errored, switch-off ends
- copy of examples/06-station-instruments: the page's test and fixture pass with the station's psu; new-test names "dmm, psu"; a psu fixture in conftest.py as well: refused at collection
- Ctrl-\ (SIGQUIT) during the slow switch-off: the switch-off never ends, run aborted
- pytest --no-mock-instruments: the example's own drivers are used and raise NotImplementedError
- the fixture with the settling wait: passed, the show output
