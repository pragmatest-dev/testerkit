# stations/recorded-calls
Checked: daebbc7a
Code:
- src/testerkit/instruments/observer.py
- src/testerkit/instruments/proxy.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/observers
Decisions: Y135
Claims:
- the table and the channel name: src/testerkit/instruments/observers/generic.py, GenericObserver.on_call, strip_prefix
- never recorded: src/testerkit/instruments/observer.py, LIFECYCLE_METHODS, DriverObserver._should_skip
- a call that ends with an error, a call inside the driver: src/testerkit/instruments/proxy.py, InstrumentProxy.__getattr__
- a setting is a sample and an event; a configuration is an event: src/testerkit/instruments/observer.py, InstrumentEventBuilder.set, configure
- recognised by the class's module: src/testerkit/instruments/observers/_base.py, detect_driver_library
- no driver class (mock, shared by sites, no driver) means the names decide: src/testerkit/instruments/pool.py, InstrumentPool._build_observer, _acquire_remote
- a value that can't be stored: src/testerkit/instruments/observer.py, _store_value, _warn_not_stored
Runs (PyVISA against simulated instruments on the same PC; the addresses on the page were redirected to them):
- the page's test: channels psu.voltage and dmm.dc_voltage, one instrument.set event, nothing for enable_output; the link in testerkit show
- configure_range(10, digits=6): only digits saved; a list: one sample; an attribute of an own class: not recorded
- PyMeasure's class directly: voltage and voltage_nplc recorded
- the same class shared by two sites: voltage not recorded
- a role with only resource_name: query() and write() not recorded
- mocks: recorded
