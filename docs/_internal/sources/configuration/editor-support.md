# configuration/editor-support
Checked: 9edc7f8b
Code:
- src/testerkit/cli/schema_cmd.py
- src/testerkit/schema_export.py
- src/testerkit/init.py
Decisions: none recorded
Claims:
- "A project made with testerkit init has both": src/testerkit/init.py, init_project
- which schema is for which files: src/testerkit/schema_export.py, SCHEMA_MAP, GLOB_MAP
- the output of export and refresh, "replaces yaml.schemas as a whole", "replaces everything in it": src/testerkit/cli/schema_cmd.py, schema_export, schema_refresh
- "these paths start there": the YAML extension's own documentation of yaml.schemas
Runs:
- schema export and schema refresh: the output on the page
- schema refresh with a comment in settings.json: a warning, and only yaml.schemas is left; with other settings: they stay
- testerkit init: .vscode/settings.json and .vscode/schemas/ are created
- the schemas against the files of examples/07-profiles with a JSON Schema validator: bench_dmm.yaml and bench_psu.yaml miss manufacturer and type, a phase with nothing under it and a null entry are refused, stesp is refused; testerkit validate accepts all but stesp
Not run: VS Code itself
