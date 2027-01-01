# stations/drivers
Checked: daebbc7a
Code:
- src/testerkit/instruments/lifecycle.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/proxy.py
Decisions: Y40, Y84, Y135
Claims:
- "address as its only argument", connect() if it exists, PyVISA's object without a driver and pyvisa-py: src/testerkit/instruments/lifecycle.py, load_and_connect
- disconnect() or close(), an error is a warning: src/testerkit/instruments/lifecycle.py, disconnect, warn_cleanup_failed
- the station's driver before the definition's: src/testerkit/instruments/pool.py, _resolve_driver_class
- attributes, then *IDN?: src/testerkit/instruments/lifecycle.py, get_instrument_info
- cal_due saved instead of the asset's, the check goes by the asset: src/testerkit/instruments/lifecycle.py, read_reported_cal_due, calibration_problems; src/testerkit/models/instrument.py, InstrumentRecord.cal_due_iso
- "the only command TesterKit sends by itself": log of every command the simulated instruments received
Runs (PyVISA against simulated instruments on the same PC; the addresses on the page were redirected to them):
- the class outlined on the page, with the code from bring-a-driver: connect, readings, disconnect
- a driver that can't be found: the error on the page; the project folder: src/testerkit/pytest_plugin/hooks.py, _keep_project_folder
- a driver whose disconnect() raises: a warning, the tests passed
- a role with only resource_name: query() reached the instrument; pyvisa.ResourceManager("@py") without pyvisa-py: ValueError
- a driver with cal_due: the date saved, source "reported"
- disconnect() that switches an output off, with a second run on the same supply: see stations/reservation
