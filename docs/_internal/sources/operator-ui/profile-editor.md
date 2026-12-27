# operator-ui/profile-editor
Checked: bd8d0172
Code:
- src/testerkit/ui/pages/sequences/profile_edit.py
- src/testerkit/ui/pages/sequences/profile_ui.py
- src/testerkit/ui/pages/sequences/editor.py
- src/testerkit/ui/pages/sequences/profile_layer.py
- src/testerkit/ui/pages/profiles/detail.py
- src/testerkit/ui/pages/sequences/compare.py
- src/testerkit/ui/pages/sequences/compare_ui.py
Decisions: none
Claims:
- what is written, the arrow, retry, rename, delete, refused values: sequences/profile_edit.py
- the fields and the tabs: sequences/profile_ui.py, editor.py
- which fields a kind of step takes: execution/profile_steps.py (check_profile_steps)
- limits and sweeps: see sequence-editor-limits and sequence-editor-values
- the note for mocks and auto answers: cli/validate_profiles.py (stand_in_notes)
- the tab Compare, its cells and its panel: sequences/compare.py, compare_ui.py; where the marks start: static/editor/editor.css
Runs:
- tests/test_ui/test_editor_sequence_compare.py
- tests/test_ui/test_editor_profile_edit.py, test_editor_profile_page.py, test_editor_profile_random.py
