# reference/driver-libraries
Checked: d3a8a21b
Code:
- src/testerkit/instruments/observers/
- src/testerkit/instruments/proxy.py
Decisions: none
Claims:
- packages: observers/_base.py, _PREFIX_MAP
- MinimalModbus: its class is in the module minimalmodbus, the prefix is `minimalmodbus.`
- parts of a driver: proxy.py, __getattr__
- objects: channel store refuses a value that is not numeric
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- proxies around stand-in classes with the module names of the libraries: the names in the table
- minimalmodbus 2.1.1, pymodbus, nidaqmx, nidmm: module names read from the packages; no hardware
