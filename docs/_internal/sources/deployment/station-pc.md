# deployment/station-pc
Checked: f1fa48c8
Code:
- src/testerkit/copies.py
- src/testerkit/cli/_check.py
- src/testerkit/cli/serve_cmd.py
- src/testerkit/api/serve_stop.py
- src/testerkit/ui/pages/launch.py
Decisions: Y62, Y189
Claims:
- a second bench gets an asset, the station file stays: src/testerkit/cli/station.py, station_setup
- serve starts pytest with its own Python: src/testerkit/api/runner.py (sys.executable)
- "a run can still choose a station": src/testerkit/copies.py (the order of the station selection)
- "Stopping it waits ... without a time limit": src/testerkit/api/serve_stop.py, wait_for_runs_on_stop
- "Start Test": src/testerkit/ui/pages/launch.py
Runs:
- the example 06-station-instruments: pytest --mock-instruments --auto-confirm --test-phase development (9 passed); pytest --no-mock-instruments --test-phase development --uut-serial GOOD-01 (uses the real drivers; the example's raise NotImplementedError)
- testerkit serve by its full path without an active environment: the Launch screen answers
- pip freeze in one virtual environment, git clone of examples/06-station-instruments, pip install -r in a second one, testerkit --version, testerkit validate
- a station file with the hostname of another computer: the run and station check use it, "(the only station definition)"; with this computer's name: "(hostname ...)"
- testerkit serve: the two lines
Not run: station setup on a second PC (see stations/set-up-a-station), git pull, start of serve by the operating system, a passing run with real instruments, the Windows commands, macOS
