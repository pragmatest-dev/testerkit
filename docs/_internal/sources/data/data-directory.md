# data/data-directory
Checked: 9edc7f8b
Code:
- src/testerkit/data/data_dir.py
- src/testerkit/store.py
- src/testerkit/init.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/models/names_and_units.py
- src/testerkit/cli/_common.py
Decisions: Y140, Y141
Claims:
- the precedence of the folders: src/testerkit/data/data_dir.py, resolve_data_dir, project_data_dir, _global_home
- "in the folders above it": src/testerkit/models/names_and_units.py, find_project_root
- "doesn't use another folder": src/testerkit/store.py, load_project_file
- "writes this line": src/testerkit/init.py
- the shared folders: src/testerkit/data/data_dir.py, _global_home, global_data_dir (platformdirs.user_data_dir)
Runs:
- testerkit init with each tier and with none: data_dir and .gitignore as on the page
- pytest in a new project, in a subfolder, with --data-dir, without testerkit.yaml, with a misspelled key, and after data promote: the header lines and folders on the page
