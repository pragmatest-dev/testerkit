# stations/set-up-a-station
Checked: daebbc7a
Code:
- src/testerkit/cli/station.py
- src/testerkit/cli/_setup.py
- src/testerkit/cli/_check.py
- src/testerkit/instruments/lifecycle.py
Decisions: Y68, Y126, Y190
Claims:
- the questions and changes: src/testerkit/cli/_setup.py, _answer_for, plan_instrument_setup, confirm_plan
- "An instrument that can't be identified is left out": src/testerkit/cli/_setup.py, scan
- the second bench: src/testerkit/cli/station.py, station_setup, _new_copy; src/testerkit/cli/_setup.py, _plan_copy_facts
- the check's words, "even if mock_instruments": src/testerkit/cli/_check.py, check_roles; src/testerkit/instruments/lifecycle.py, get_instrument_info, verify_instrument_identity
Runs:
- setup, setup again after an address change (comment kept), check, on instruments simulated by pyvisa-sim
- swapped addresses: identity mismatch
- setup and check as bench-pc-2; setup on the first computer after that: an asset
- station check in examples/06-station-instruments: reachable, identity none (its drivers send nothing)
- the second bench with serial BENCH-0002: the lines on the page
- station check takes no reservation: src/testerkit/cli/_check.py, check_roles
