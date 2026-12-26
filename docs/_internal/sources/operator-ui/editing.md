# operator-ui/editing
Checked: 222d109c
Code:
- src/testerkit/ui/editor/page.py
- src/testerkit/ui/editor/keep.py
- src/testerkit/ui/editor/keeping.py
- src/testerkit/ui/editor/session.py
- src/testerkit/ui/editor/dialogs.py
- src/testerkit/ui/editor/controls.py
- src/testerkit/ui/editor/frame.py
- src/testerkit/ui/shared/layout.py
- src/testerkit/ui/_asgi.py
- src/testerkit/editing.py
Decisions: none
Claims:
- saving, undo, unsaved changes, comments: editor/session.py, editor/keeping.py; src/testerkit/editing
- a drop shorter than the reconnect time loses nothing, a longer one loads the page again: ui/shared/layout.py, ui/_asgi.py
- Save refused for typed text the server never got: editor/controls.py, editor/frame.py
- a change in two files is dropped from both: src/testerkit/editing.py
- the page is carried over from the reference page of the editor branch
Runs:
- tests/test_ui/test_editor_keeping.py, test_editor_outside_changes.py
