# operator-ui/sequence-editor-limits
Checked: 5383d182
Code:
- src/testerkit/ui/pages/sequences/limits.py
- src/testerkit/ui/pages/sequences/limits_ui.py
- src/testerkit/ui/pages/sequences/readings.py
- src/testerkit/ui/pages/sequences/history_ui.py
Decisions: none
Claims:
- the sentence under a limit on a profile's tab: src/testerkit/ui/pages/sequences/history_ui.py (_against_sequence)
- forms, colors, past readings: sequences/limits.py, limits_ui.py, history_ui.py
- the page is carried over from the reference page of the editor branch
- the limits of a profile: sequences/limits.py (measures, layers_said), limits_ui.py (_strike,
  _profile_layers), profile_edit.py, history_ui.py (_by_sequence, _history_block)
Runs:
- tests/test_ui/test_editor_sequence_limits.py, test_editor_sequence_history.py, test_editor_sequence_profile_layer.py, test_editor_profile_limits.py
