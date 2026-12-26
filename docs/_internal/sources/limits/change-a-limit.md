# limits/change-a-limit
Checked: 9edc7f8b
Code:
- examples/05-part-spec
- src/testerkit/ui/pages/explore.py
- src/testerkit/ui/pages/explore_model.py
Decisions: none (no recorded reason for keeping old results: ask the owner)
Claims:
- a row for each limit: src/testerkit/ui/pages/explore_model.py, the cells' limit_low, limit_high, limit_comparator
- the last 90 days: src/testerkit/ui/pages/explore_model.py, DEFAULT_WINDOW_DAYS
- All days lists the serial numbers, a click opens the run: src/testerkit/ui/pages/explore.py
Runs (copy of example 05 with profiles/tight.yaml, instruments simulated):
- SN001 with 1 %, SN002 with 0.2 %: as on the page; SN001 printed again after the change, the same
- value 3.35 in the part: 3.283 to 3.417 on every v_rail reading
- the Measurements screen in a browser: both rows, the raw values of SN001
- value 3.35 with the profile at 0.2 %: 3.3433 to 3.3567, the other v_rail limits 3.283 to 3.417
