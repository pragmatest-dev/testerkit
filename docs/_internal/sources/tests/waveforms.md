# tests/waveforms
Checked: 9edc7f8b
Code:
- examples/08-waveform-evidence/tests/test_psu_step_response.py
- examples/08-waveform-evidence/conftest.py
- examples/08-waveform-evidence/drivers/scope.py
- src/testerkit/data/models.py
- src/testerkit/execution/harness.py
- src/testerkit/execution/verify.py
- src/testerkit/data/channels/models.py
- src/testerkit/data/channels/window.py
- src/testerkit/data/files/serializers.py
- src/testerkit/data/ref.py
- src/testerkit/data/retention.py
- src/testerkit/instruments/observer.py
- src/testerkit/models/data_options.py
- src/testerkit/ui/pages/results/detail.py
- src/testerkit/ui/components/artifact_grid.py
- src/testerkit/ui/components/artifact_viewer.py
Decisions: Y255
Claims:
- "as the evidence behind the numbers": examples/08-waveform-evidence/README.md, Why this pattern
- "given a waveform, it stops the test with an error", a limit as a dictionary: src/testerkit/execution/verify.py; runs below
- Fields of Waveform and XYData, "TesterKit doesn't check it": src/testerkit/data/models.py, Waveform, XYData; probe below
- "the browser can't draw it": src/testerkit/ui/components/artifact_viewer.py, _render_plot; src/testerkit/ui/components/artifact_grid.py, sparkline (ArrowInvalid, probe below)
- "the time between them is not saved": src/testerkit/execution/harness.py, Context.observe (a list is written without sample_interval)
- "stored in a channel", "stored as a file": src/testerkit/execution/harness.py, Context.observe; src/testerkit/data/channels/models.py, waveform_channel_fields; src/testerkit/data/files/serializers.py, _write_xydata
- "The remaining parts name the instrument, its channel and the pin", "observe leaves them empty": src/testerkit/data/ref.py, make_channel_uri; src/testerkit/execution/harness.py, Context.observe; src/testerkit/instruments/observer.py, InstrumentEventBuilder._store_value
- "traces and curves that a saved run refers to are kept": src/testerkit/data/retention.py, prune_all, _prune_channels_ref_aware
- "belongs to the measurements that the same test makes under the same condition": src/testerkit/ui/components/artifact_grid.py, SavedBy; src/testerkit/ui/pages/results/detail.py, _build_meas_rows
- "1 capture", the Saved column, a curve counts as a file: src/testerkit/ui/pages/results/detail.py, _MEAS_COLUMNS, _SAVED_LINKS; src/testerkit/ui/components/artifact_grid.py, captures_by_step, files_by_step (read in the code, not opened in a browser)
- "more than 20,000 samples", "lowest and highest sample": src/testerkit/models/data_options.py, ChannelOptions.display_max_points; src/testerkit/ui/components/artifact_viewer.py, _render_plot; src/testerkit/data/channels/window.py, m4_table
- "Traces saved under one name in one start of pytest share the attributes of the first": src/testerkit/data/channels/store.py, ChannelStore._register; run by the reviewer
Runs:
- pytest tests/test_psu_step_response.py (copy of examples/08-waveform-evidence), then testerkit show <run id>: the first output, lines left out
- pytest tests/test_diode.py, then testerkit show <run id>: the file:// line
- verify with a waveform: TypeError
- observe twice with one name: two traces stored, the output refers to sample_offset=1
- Waveform(unit="V"): accepted, the unit is dropped; XYData with unequal lengths: accepted and saved; sparkline with unequal lengths: ArrowInvalid
- m4_table on 30,000 points with a spike of one sample: 10,002 points, the spike kept
