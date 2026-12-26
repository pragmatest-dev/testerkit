# tests/stream-a-signal
Checked: 9edc7f8b
Code:
- examples/09-instrument-streaming/stations/bench_01.yaml
- examples/09-instrument-streaming/drivers/dmm.py
- examples/09-instrument-streaming/scripts/live_dmm_monitor.py
- src/testerkit/channels.py
- src/testerkit/connect.py
- src/testerkit/execution/harness.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/models/data_options.py
- src/testerkit/data/channels/store.py
Decisions: Y218 (22) is not in docs/_internal/decisions; nothing on the page rests on it
Claims:
- "declare sets the unit", "before the first sample": src/testerkit/channels.py, declare
- "observe links the recording to the test": src/testerkit/execution/harness.py, Context.observe; run below
- "every 100 samples, or after one second", the two settings: src/testerkit/models/data_options.py, ChannelOptions; src/testerkit/data/channels/store.py
- "on Python 3.13, an interruption can skip the end of a with block": src/testerkit/pytest_plugin/helpers.py, skipped_finally_warning
- "There is no run": run below
- "Every recording with this name is added to the same channel": src/testerkit/channels.py, query; run below
Runs (copy of examples/09-instrument-streaming):
- the test and the script of the page, extracted from it (script with 3 s): passed; samples in both channels; testerkit runs lists only the test
- an error inside the with block: the samples so far are saved and the test refers to them
- live_dmm_monitor.py for 2 s: 100 streamed samples and 100 recorded readings under dmm.voltage
- testerkit serve and a headless browser while the script records: the chart grows, the channel is in the list
- a script at about 20 samples a second killed (SIGKILL), four times, counted after testerkit data reindex: 100 of 104, 80 of 81, 66 of 84, 80 of 86 saved; at 1000 a second: 4073 of 4090
- with the settings of the page, three times: 66 of 70, 85 of 86, 77 of 77 saved
- Ctrl-C (SIGINT): 3091 of 3091 saved
- not run: a power cut
- the test with the for loop: passed with python -m pytest; plain pytest: driver 'drivers.DMM' could not be loaded
- the script with the for loop: 600 samples; Ctrl-C (SIGINT) after 30 samples: 30 saved
