# tests/capture-a-waveform
Checked: 9edc7f8b
Code:
- examples/08-waveform-evidence/tests/test_psu_step_response.py
- examples/08-waveform-evidence/conftest.py
- examples/08-waveform-evidence/pytest.ini
- examples/08-waveform-evidence/drivers/scope.py
- examples/08-waveform-evidence/drivers/psu.py
- src/testerkit/data/models.py
- src/testerkit/data/channels/models.py
- src/testerkit/data/channels/store.py
- src/testerkit/execution/harness.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/ui/pages/results/detail.py
- src/testerkit/ui/components/artifact_viewer.py
Decisions: none
Claims:
- "as a list or a NumPy array": src/testerkit/data/models.py, Waveform; run below
- "which fails every limit": run below
- "TesterKit sets no maximum number of samples": src/testerkit/data/channels/store.py, _append_and_publish (no check of the length); run below
- "Each sample takes 8 bytes on disk": src/testerkit/data/channels/models.py, waveform_channel_fields (float64); run below
- "A simulated run gets a stand-in for Scope", "enter the oscilloscope's address there": examples/08-waveform-evidence/conftest.py, scope
- "use pytest --no-mock-instruments": src/testerkit/pytest_plugin/helpers.py, the order of the mock settings; run below
Runs (copy of examples/08-waveform-evidence):
- pytest with the low limit at 1: passed; the same with psu.set_voltage(0.0) and scope.arm() added: the show output on the page (testerkit show <run id>); testerkit serve and a headless browser: Measurements tab, "1 capture", preview on the Channels tab, plot, "Download the channel's data"
- the same with a simulated trace of 5 V throughout: the message on the page, the trace saved, no overshoot; with the low limit at 0: rise_time_us passed at 0 us
- a trace of 0 V throughout: rise_time_us = nan us fails the limit, the trace saved
- the Scope class of the page with a stand-in vendor_scope that returns a NumPy array, pytest --no-mock-instruments, and a stand-in for set_voltage: arm() called, passed, trace saved
- a trace of 3,000,000 samples: saved, 24,001,608 bytes on disk
- the test of the page with powered_psu and the three functions: passed, the show output; the example's Scope without arm: AttributeError, with arm added: passed
- a simulated trace that starts after the edge: the message on the page
- the Scope class of the page with a stand-in vendor_scope that takes timeout: arm and capture work
- not run: an oscilloscope that never triggers
