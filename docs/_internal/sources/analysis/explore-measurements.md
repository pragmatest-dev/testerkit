# analysis/explore-measurements
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/explore.py
- src/testerkit/ui/pages/explore_model.py
- src/testerkit/ui/pages/explore_chart.py
Decisions: none, Y408
Claims:
- default window, phases, attempts: explore.py, window_of, _fetch_view; explore_model.py, development_view
- cells: explore_model.py, merge_cells; margin: margin; order: worst_first
- drawing: explore_chart.py, module text, raw_box_option
- trend: explore_model.py, trend_prompt; stations: preset_availability
- more than ten sets: explore_model.py, TREND_LIMIT, trend_prompt; Std of one reading: Cell.std
- parts drawn together: explore_model.py, merge_cells
Runs (one project, a sequence with a sweep, a retry and simulated instruments):
- the screen opened in a browser on v_rail: Conditions, a row, All days, Trend: the tables on the page
- input-set-cells for the readings of the page: the output on the page, columns left out
