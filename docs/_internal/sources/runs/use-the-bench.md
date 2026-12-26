# runs/use-the-bench
Checked: 9edc7f8b
Code:
- src/testerkit/connect.py
- src/testerkit/instruments/lifecycle.py
- src/testerkit/instruments/observers/generic.py
- src/testerkit/channels.py
- src/testerkit/signals.py
- src/testerkit/ui/pages/channels/detail.py
- examples/09-instrument-streaming/drivers/dmm.py
- examples/09-instrument-streaming/scripts/live_dmm_reader.py
Decisions: none recorded (see runs/bench-sessions)
Claims:
- drivers are looked for beside the script (Python's own rule; connect adds no path): src/testerkit/connect.py; src/testerkit/instruments/lifecycle.py, require_driver_class
- dmm.voltage from measure_voltage: src/testerkit/instruments/observers/generic.py, strip_prefix
- live badge and growing chart: src/testerkit/ui/pages/channels/detail.py, channel_detail_page
- live and latest: src/testerkit/channels.py, live, latest
- a session without stop() ends with the process: src/testerkit/signals.py, register_cleanup; src/testerkit/connect.py, _emergency_stop
Runs (a copy of the example with its own data folder, Linux):
- monitor.py from the project folder: the output on the page, a ConfigWarning about calibration; Ctrl-C ends it
- a script in scripts/ without a path to the drivers: the ConfigError on the page
- testerkit serve while it ran: live badge, chart changed between pictures; live_dmm_reader.py received samples (lines left out; run for 2 seconds)
- the finally block with stand-in methods on the simulated driver: output off, then disconnect
- connect without with, no stop(): disconnect called at the end of the process
- the supply script on the page with a stand-in driver: limits set, ON, then OFF and disconnect after Enter
