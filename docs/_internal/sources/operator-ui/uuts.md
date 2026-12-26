# operator-ui/uuts
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/uuts/list.py
- src/testerkit/ui/shared/services.py
Decisions: none
Claims:
- order, counts, runs without a serial number: services.py, uuts_from_runs
- the rows open nothing: uuts/list.py, no on_row_click
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- six units; a click on a row changes nothing
- testerkit runs --help: --uut-serial-number
- a project without runs: the empty state
