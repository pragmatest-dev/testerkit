# get-started/existing-pytest-project
Checked: 644d438b
Code:
- pyproject.toml
- src/testerkit/data/data_dir.py
- src/testerkit/pytest_plugin/autouse.py
Decisions: Y29, Y30
Claims:
- "pytest loads TesterKit by itself": pyproject.toml, entry point pytest11
- "with it, every test stops with an error": src/testerkit/pytest_plugin/autouse.py, _testerkit_push_params reads context.params
Runs:
- the three tests with -p no:testerkit and with TesterKit: 3 passed both times
- without testerkit.yaml: results in the user folder; with it: in data/
- a conftest.py fixture named verify: used; one named context: 3 errors
- verify in one test: reading saved
- -p no:testerkit with verify: fixture verify not found; addopts in pytest.ini: no run saved
