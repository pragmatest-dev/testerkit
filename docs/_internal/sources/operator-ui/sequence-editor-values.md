# operator-ui/sequence-editor-values
Checked: 5383d182
Code:
- src/testerkit/ui/pages/sequences/params.py
- src/testerkit/ui/pages/sequences/sweeps.py
- src/testerkit/ui/pages/sequences/sweeps_ui.py
- src/testerkit/ui/pages/sequences/profile_edit.py
Decisions: none
Claims:
- the typed values and the loops: sequences/params.py, sweeps.py
- stopping every loop writes `sweeps: []` where the test's code has loops: src/testerkit/ui/editor/sweeps.py (_sweep_write)
- the page is carried over from the reference page of the editor branch
Runs:
- tests/test_ui/test_editor_sequence_params.py, test_editor_sequence_sweeps.py, test_editor_profile_limits.py
