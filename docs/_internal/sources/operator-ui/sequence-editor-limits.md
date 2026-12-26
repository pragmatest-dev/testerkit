# operator-ui/sequence-editor-limits
Checked: 222d109c
Code:
- src/testerkit/ui/pages/sequences/limits.py
- src/testerkit/ui/pages/sequences/limits_ui.py
- src/testerkit/ui/pages/sequences/readings.py
- src/testerkit/ui/pages/sequences/history_ui.py
Decisions: none
Claims:
- forms, colors, default profile, past readings: sequences/limits.py, limits_ui.py, history_ui.py
- the page is carried over from the reference page of the editor branch
Runs:
- tests/test_ui/test_editor_sequence_limits.py, test_editor_sequence_history.py, test_editor_sequence_profile_limits.py
