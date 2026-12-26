# get-started/quickstart
Checked: 644d438b
Code:
- src/testerkit/init.py
- src/testerkit/cli/project.py
- src/testerkit/cli/runs.py
- src/testerkit/data/data_dir.py
- pyproject.toml
Decisions: Y85, Y140, CLAUDE.md philosophy 5
Claims:
- "Python 3.11 or later", the extras table: pyproject.toml, requires-python, optional-dependencies
- "production run needs git, unless you turn the check off": src/testerkit/models/project.py, PhasePolicy.files_committed (default on)
- the tier table: src/testerkit/init.py, init_project, _create_starter_files, _create_factory_profiles
- "--no-ai": src/testerkit/cli/project.py, init
- "init wrote data_dir: data": src/testerkit/init.py, init_project
- the starter project and its button: README.md of the repository testerkit-starter, opened on 2026-12-26; the button leads to a new codespace; its devcontainer.json makes the project with mock instruments. No codespace was started
Runs:
- fresh venv, pip install of this commit, testerkit --version: as on the page
- testerkit init first_board --tier bringup --no-ai, pytest -v, testerkit runs, testerkit show: as on the page
- testerkit init --tier bench: 3 passed; --tier factory: three profiles written
