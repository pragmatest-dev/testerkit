# analysis/diagnosis
Checked: f1fa48c8
Code:
- src/testerkit/analysis/history.py
- src/testerkit/cli/reads.py
- src/testerkit/mcp/reads.py
- src/testerkit/api/app.py
Decisions: none recorded
Claims:
- same part, phase, conditions: analysis/history.py, _readings_of, reading_history
- "finished runs": analysis/history.py, _readings_of; data/read_models.py, local_input_set_values_select
- groups of numbers: _groups; chance: _patterns; 150 readings: _TABLE_READINGS
- left out by the command: cli/reads.py, _echo_history
- no screen: no use of analysis/history.py in ui/
Runs (one project, a sequence with a sweep, a retry and simulated instruments):
- testerkit history of a failed and of a passed run, --json, --measurement-name; GET /api/runs/{id}/history
- the same after a limit change: limit_low is a column
- testerkit history of a run that hasn't ended: the message on the page
