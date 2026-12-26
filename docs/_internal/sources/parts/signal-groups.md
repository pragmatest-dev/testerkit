# parts/signal-groups
Checked: f1fa48c8
Code:
- src/testerkit/models/part.py
- src/testerkit/execution/run_scope.py
- src/testerkit/execution/connections.py
Decisions: none recorded
Claims:
- fields: src/testerkit/models/part.py, SignalGroup, BusSignal
- readers: only src/testerkit/execution/run_scope.py, _refuse_another_pin, and the commands that print a part
- a loop does not find the group: src/testerkit/execution/connections.py, _resolve_chars_to_connections
Runs (a copy of examples/06-station-instruments, instruments simulated):
- bus_level with only signal_group: errored in a loop, limit 3.234 to 3.366 without one
- with pins as well: the loop visits the connected pin and saves it
- a misspelled pin, group and protocol: validate OK
