# stations/track-calibration
Checked: daebbc7a
Code:
- src/testerkit/cli/instrument.py
- src/testerkit/cli/_check.py
- src/testerkit/execution/phase_policy.py
Decisions: Y84
Claims:
- options left out keep their value, the date format: src/testerkit/cli/instrument.py, asset_cal
Runs:
- every command on the page with simulated drivers
- a changed asset that is not committed: production refused
- a role without a serial number from the instrument: found with serial_number in the station file
- the files that station setup writes, then every command on the page: station bench_01 (hostname bench-pc-1)
