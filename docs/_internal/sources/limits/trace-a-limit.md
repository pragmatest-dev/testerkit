# limits/trace-a-limit
Checked: 9edc7f8b
Code:
- examples/05-part-spec
- src/testerkit/cli/runs.py
- src/testerkit/cli/profile.py
- src/testerkit/cli/sequence.py
- src/testerkit/api/config_lists.py
- src/testerkit/ui/pages/profiles/detail.py
- src/testerkit/execution/run_config.py
Decisions: Y79
Claims:
- the saved limit has no origin: src/testerkit/execution/run_scope.py, RunScope.measure
- the order: configuration/setting-precedence; src/testerkit/execution/run_scope.py, _resolve_measurement_limit
- the origin of each limit, not of markers: src/testerkit/api/config_lists.py, _step_view
- sequence show prints the file: src/testerkit/cli/sequence.py, sequence_show (no --resolved option)
- the folder of the hash: src/testerkit/execution/run_config.py, section_path
- modified: src/testerkit/models/run_config.py, SectionSource
- a profile has limits only under steps: src/testerkit/models/project.py, ProfileConfig
Runs (copy of example 05 with profiles/tight.yaml, instruments simulated):
- testerkit show, profile show --json, the run page, the Profiles and Files screens: as on the page
- the section file of the old profile after the change: "tolerance_pct":1.0
