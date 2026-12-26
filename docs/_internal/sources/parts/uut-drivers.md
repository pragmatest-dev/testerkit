# parts/uut-drivers
Checked: f1fa48c8
Code:
- src/testerkit/execution/identity.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/__init__.py
- src/testerkit/store.py
- src/testerkit/models/test_config.py
Decisions: Y61, Y101, Y177, Y178, Y179, Y182
Claims:
- creation, connect, disconnect or close, a misspelled class: src/testerkit/execution/identity.py, connect_unit_driver, disconnect_unit_driver
- connected before the instruments and before the question: src/testerkit/pytest_plugin/hooks.py, _resolve_serials, _connect_unit
- attributes read, only text that is not empty: src/testerkit/execution/identity.py, read_reported_identity
- several sites are asked first: src/testerkit/pytest_plugin/hooks.py, _resolve_serials
- the address of a site and of an asset: src/testerkit/models/test_config.py, site_uut_resource_name; src/testerkit/store.py
- uut: src/testerkit/pytest_plugin/__init__.py, uut
Runs (a copy of examples/06-station-instruments, instruments simulated):
- the driver on the page with pySerial on a simulated serial port: passed in production without a question; the messages on the page
- an empty serial number: no serial in the run
- --mock-instruments: the test fails without the mocks entry and passes with it
- an address that is a link to a simulated serial port: connected, VER? answered, the serial read
- a /dev/serial/by-id path that is missing: the message on the page
- by-id and by-path: udev, 60-serial.rules (outside TesterKit)
