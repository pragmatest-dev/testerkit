# operator-ui/run-page
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/results/detail.py
- src/testerkit/ui/components/artifact_grid.py
- src/testerkit/ui/components/execution_gantt.py
- src/testerkit/ui/pages/results/configuration.py
- src/testerkit/ui/pages/results/live_parts.py
- src/testerkit/ui/components/file_streams.py
- src/testerkit/ui/components/event_timeline.py
- src/testerkit/ui/shared/dialogs.py
- src/testerkit/config_versions.py
Decisions: Y150, Y255, Y398
Claims:
- "below them the pictures of the prompts": src/testerkit/ui/pages/results/prompt_pictures.py
- All versions of: results/configuration.py, _section_panel
- the Configuration tab's lines, their words and order: src/testerkit/ui/pages/results/configuration.py, _STATES, _section_row, _code_row, _command_row; src/testerkit/config_versions.py, load_run_configuration
- the last commit and the differing settings: src/testerkit/config_versions.py, last_change, setting_changes
- compared in the folder serve was started in: src/testerkit/ui/pages/results/configuration.py, _load (served_project_root)
- what cannot be read: src/testerkit/ui/pages/results/configuration.py, _problem_text, _empty_card
- symlinks, shallow clones, hidden values, another file (asset): src/testerkit/config_versions.py, _follow, last_change, _Comparison, _compare, _asset_file
- a live run and Try again: src/testerkit/ui/pages/results/configuration.py, load_configuration
- tabs, Live, the Show filter: src/testerkit/ui/pages/results/detail.py, result_detail_page, _normalize_show
- Saved opens the step's files or captures: src/testerkit/ui/pages/results/detail.py, show_saved
- Sites: src/testerkit/ui/pages/results/detail.py, _chosen_runs, _render_site_filter
- the step beside Live, the bar, the step's row, the tab it opens on: src/testerkit/ui/pages/results/detail.py, _default_tab, render_progress; live_parts.py, step_of, step_rows
- the amber line and Stop run: live_parts.py, render_waiting; src/testerkit/ui/shared/dialogs.py, create_prompt_container
- latest values each second: detail.py, _watch_channels
- the kinds as switches: src/testerkit/ui/components/event_timeline.py, render_kind_switches
- Output: live_parts.py, create_output_panel
- before the first run, and the old /live address: live_parts.py, is_launch, render_launching; detail.py, old_live_address, result_detail_page
- files being written: src/testerkit/ui/components/file_streams.py, create_file_streams_panel
- the unit's newest 100 other runs: src/testerkit/ui/pages/results/detail.py, _load_unit_history, _render_history_tab
- Files from, Captures from: src/testerkit/ui/pages/results/detail.py, _render_saved
- a capture is one sample saved in a channel: src/testerkit/ui/components/artifact_grid.py, captures_by_step
Runs (a copy of examples/07-profiles with simulated instruments and its own data folder, chromium):
- every tab of a failed run, a passed run and a launch of two sites; the address after Show, All and Saved; an unknown id
- testerkit steps and testerkit history on a failed run
- the Inputs column, the step's vector count: src/testerkit/ui/pages/results/detail.py, _with_inputs, _meas_columns, _step_row; units: src/testerkit/ui/shared/services.py, get_run_input_units
