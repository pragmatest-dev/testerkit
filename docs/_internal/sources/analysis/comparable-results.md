# analysis/comparable-results
Checked: f1fa48c8
Code:
- src/testerkit/data/read_models.py
- src/testerkit/analysis/history.py
- src/testerkit/analysis/measurements_query.py
- src/testerkit/execution/identity.py
Decisions: Y66, Y58, Y108
Claims:
- identity of a measurement: data/read_models.py, MeasurementIdentity
- conditions: data/read_models.py, input_set_text_expr
- unit: analysis/measurements_query.py, _YIELD_SQL, _YIELD_OVERALL_SQL; analysis/history.py, _unit
- attempts: data/read_models.py, comment above _attempt_rank
- run values: analysis/history.py, _run_facts
- part numbers: analysis/history.py, _readings_of (one part); ui/pages/explore_model.py, merge_cells (folded unless grouped)
- a required input is saved for the whole run: execution/profiles.py, record_required_inputs
Runs (one project, a sequence with a sweep, a retry and simulated instruments):
- input-sets: 5 and 5.0 two codes, both shown as 5; configure twice: saved at the last value; observe: empty set
- input-set-cells --include-retried: a swept attempt is retried, an unswept one final
- runs --uut-serial-number: runs of two part numbers
- two part numbers with the same names: a line each in input-set-cells
