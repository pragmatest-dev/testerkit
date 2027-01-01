# data/manage-data
Checked: 9ca1bf40
Code:
- src/testerkit/cli/data_cmd.py
- src/testerkit/data/retention.py
- src/testerkit/data/_runs_prune.py
- src/testerkit/data/_events_prune.py
Decisions: Y218 (179), (183), (186)
Claims:
- "`prune` then deletes the old ones like any other run": src/testerkit/data/retention.py, _why_kept; tests/test_data/test_runs_prune.py; Y411
- "`testerkit forward` sends every run": src/testerkit/replication.py, iter_new_run_artifacts; src/testerkit/data/_index_epoch.py, runs_scan_roots
- "Part files ... a day old": src/testerkit/data/retention.py, _prune_part_files
- "A prompt's picture is never deleted": src/testerkit/data/retention.py, _prune_files_ref_aware (only date folders and _inline); tests/test_execution/test_prompt_pictures.py
- "Nothing is overwritten": src/testerkit/cli/data_cmd.py, _merge_data_dir, _copy_into
- "left out unless you add `--include-starter`": src/testerkit/cli/data_cmd.py, data_promote, _is_starter_parquet
- the prune table: src/testerkit/data/retention.py, prune_all, _prune_runs, _prune_files_ref_aware, _prune_channels_ref_aware, _why_events_kept
- "only when it is known to have arrived": src/testerkit/data/retention.py, _why_kept
- "deleted only when `forward` has noted", "every `forward` leaves out", "Also kept are", "sends what is not noted", "reads every date folder and notes": src/testerkit/data/retention.py, _upload_state, _goes_to_server, _SentChannels, _prune_channels_ref_aware, _prune_files_ref_aware; src/testerkit/cli/forward_cmd.py, _record_left_out, _send_skipped, --full-check; tests/test_data/test_prune_unsent.py; Y447
- "stops with `Refusing to prune`": src/testerkit/data/retention.py, _is_project_owned
- "the import doesn't include it", "stops after ten files": src/testerkit/cli/data_cmd.py, _merge_data_dir, data_import
Runs:
- cp -r of a data directory, testerkit data import of the copy into an empty project, testerkit runs: the runs are listed
- testerkit data import twice, promote --dry-run, promote, prune of each store with the clock 100 days ahead (dry and real), prune of the shared folder, reindex: the output on the page (paths shortened, two of five runs shown)
- prune --dry-run of the shared folder: refused; with data_dir set to that folder: accepted
