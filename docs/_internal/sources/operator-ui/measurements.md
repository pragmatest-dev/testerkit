# operator-ui/measurements
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/explore.py
- src/testerkit/ui/pages/explore_model.py
- src/testerkit/ui/pages/explore_chart.py
Decisions: none, Y408
Claims:
- what a cell draws: src/testerkit/ui/pages/explore_chart.py, module docstring
- margin, worst first: src/testerkit/ui/pages/explore_model.py, margin, worst_first
- the buttons and why one is dimmed: src/testerkit/ui/pages/explore_model.py, preset_availability
- 90 days: src/testerkit/ui/pages/explore.py, window_of
- Panels by, Group by, Connect: src/testerkit/ui/pages/explore_model.py, GROUP_COLUMNS, CONNECT_LABELS
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- v_rail at three inputs; Trend and Conditions, a row, All days, a value; the address
- no measurements, and a window without readings
- Multi-vari, Stations, Connect and the ticked rows not run
