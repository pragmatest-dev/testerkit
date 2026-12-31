# operator-ui/project-settings
Checked: ccd58ba9
Code:
- src/testerkit/ui/pages/project/editor.py
- src/testerkit/ui/pages/project/editor_data.py
- src/testerkit/models/project.py
- src/testerkit/ui/editor/hidden.py
- src/testerkit/pytest_plugin/helpers.py
Decisions: none
Claims:
- Versions beside the tabs: project/editor.py, tabs
- the tabs, the panel, New and the fields: project/editor.py
- what is written to and removed from the file, and the refusals on rename and delete:
  project/editor_data.py
- the phases and their requirements: PhasePolicy, DEFAULT_ON
Runs:
- tests/test_ui/test_editor_project.py
