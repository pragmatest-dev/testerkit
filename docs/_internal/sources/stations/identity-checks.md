# stations/identity-checks
Checked: daebbc7a
Code:
- src/testerkit/instruments/lifecycle.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/discovery/_base.py
- src/testerkit/pytest_plugin/run_instruments.py
Decisions: Y38, Y41, Y257
Claims:
- what is compared, case and spaces, in every phase: src/testerkit/instruments/lifecycle.py, verify_instrument_identity, _same (no phase is read)
- clear identity: src/testerkit/instruments/lifecycle.py, get_instrument_info; src/testerkit/instruments/discovery/_base.py, is_standard_idn
- the warning: src/testerkit/instruments/lifecycle.py, check_identity
- checked once: src/testerkit/instruments/pool.py, InstrumentPool.connect (a connected role is returned as it is)
- the pinned number is saved and finds the calibration: src/testerkit/models/instrument.py, InstrumentRecord.recorded_serial; src/testerkit/instruments/loader.py, apply_asset_calibration
Runs (PyVISA against simulated instruments on the same PC; the addresses on the page were redirected to them):
- dmm at the supply's address: the error on the page; the supply received only *IDN?
- another serial number: the error on the page; the right one in small letters: passed
- a driver with manufacturer and a port as serial: the warning on the page
- a driver that reports nothing, a reply of two fields, a SCPI error as reply: the warning, the run went on
- the page's files with definition keysight_technologies_34461a: both errors on the page
- a phase with instruments_in_calibration and an instrument that reports no identity: refused without serial_number on the role, passed with it
- development and a phase without the policy: only a warning
