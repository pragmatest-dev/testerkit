# stations/run-without-hardware
Checked: daebbc7a
Code:
- examples/06-station-instruments
- src/testerkit/instruments/mocks.py
- src/testerkit/execution/mocks.py
Decisions: none
Claims:
- a method without a value: src/testerkit/instruments/lifecycle.py, load_and_connect; src/testerkit/execution/verify.py, EmptyReading
Runs:
- every command on the page, on a copy of the example
- measure_dc_voltage at 4.0 and misspelled
- the driver test of the page; with a default sequence it needs --no-sequence; without pythonpath: No module named drivers
- the driver test with drivers/simple_meter.py: passed
