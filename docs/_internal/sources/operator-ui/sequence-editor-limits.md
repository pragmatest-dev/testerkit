# operator-ui/sequence-editor-limits
Checked: ccc85d7d
Code:
- src/testerkit/ui/pages/sequences/limits.py
- src/testerkit/ui/pages/sequences/limits_ui.py
- src/testerkit/ui/pages/sequences/readings.py
- src/testerkit/ui/pages/sequences/history_ui.py
Decisions: none
Claims:
- forms, colors, default profile, past readings: sequences/limits.py, limits_ui.py, history_ui.py
- the page is carried over from the reference page of the editor branch
- the profile's numbers in the list, and the click that opens the tab: limits.py, _replaced and worded; limits_ui.py, _measure_cells (tests/test_ui/test_editor_sequence_profile_limits.py)
Runs:
- tests/test_ui/test_editor_sequence_limits.py, test_editor_sequence_history.py, test_editor_sequence_profile_limits.py
