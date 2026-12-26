# data/storage-settings
Checked: 9edc7f8b
Code:
- src/testerkit/models/data_options.py
- src/testerkit/models/project.py
- src/testerkit/data/channels/store.py
- src/testerkit/channels.py
- src/testerkit/connect.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/data/files/_backend.py
- src/testerkit/data/files/catalog_manager.py
- src/testerkit/data/files/streaming.py
- src/testerkit/data/_session_reaper.py
- src/testerkit/ui/pages/channels/detail.py
- src/testerkit/ui/components/artifact_viewer.py
Decisions: none; no recorded reason. The reason for the display limit is the comment on ChannelOptions.display_max_points
Claims:
- "Tests started with `pytest` use the defaults": src/testerkit/pytest_plugin/hooks.py, _open_session_for_pytest (ChannelStore without options); src/testerkit/connect.py passes options
- "have no effect today": src/testerkit/data/files/streaming.py (open_frame_relay without options, its only caller)
- "also applies to the table", "waveform charts of a run": src/testerkit/ui/pages/channels/detail.py, _load; src/testerkit/ui/components/artifact_viewer.py, _render_plot
- "wins over it", "looks for files only in the current place": src/testerkit/data/files/_backend.py, resolve_files_backend
- "on the same computer", "used when TesterKit can't check the processes": src/testerkit/data/_session_reaper.py, module docstring, find_to_reap
- "at least one hour": src/testerkit/connect.py, _INTERACTIVE_IDLE_LEASE_SECONDS
- "doesn't find a value that is too large": src/testerkit/models/data_options.py, StreamTuning.resolve_cadence
- Defaults: src/testerkit/models/data_options.py
- "fewer than 500 remain", "125 columns": src/testerkit/data/channels/window.py, m4_indices
Runs:
- 3000 samples in rail.soak, channel page in a browser: 3000 samples with the default, 269 with display_max_points 500, the spike drawn in both; serve not restarted between
- writer_flush_interval 5: 1.0 in a pytest run, 5.0 in testerkit.connect
- files.backend with a file:// address: the file is saved there; after the setting is removed it is not found
- idle_lease_seconds 600, checkpoint_cadence 1000, a misspelled key, display_max_points 0: the messages on the page; testerkit validate reports all but checkpoint_cadence
- an s3:// address was not run
