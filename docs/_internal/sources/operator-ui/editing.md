# operator-ui/editing
Checked: 222d109c
Code:
- src/testerkit/ui/editor/page.py
- src/testerkit/ui/editor/keep.py
- src/testerkit/ui/editor/keeping.py
- src/testerkit/ui/editor/session.py
- src/testerkit/ui/editor/dialogs.py
Decisions: none
Claims:
- saving, undo, unsaved changes, comments: editor/session.py, editor/keeping.py; src/testerkit/editing
- the page is carried over from the reference page of the editor branch
Runs:
- tests/test_ui/test_editor_keeping.py, test_editor_outside_changes.py
