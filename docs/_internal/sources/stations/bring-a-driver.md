# stations/bring-a-driver
Checked: daebbc7a
Code:
- src/testerkit/instruments/lifecycle.py
- src/testerkit/instruments/pool.py
- src/testerkit/cli/validate.py
Decisions: Y40, Y135
Claims:
- "has no query method and no manufacturer": PyMeasure 0.16.0, KeithleyDMM6500, Instrument, SCPIMixin
- "Some connections open without an answer": run below; src/testerkit/instruments/lifecycle.py, get_instrument_info (an error means no identity)
- names that are recorded: src/testerkit/instruments/observers/generic.py
Runs (PyVISA against simulated instruments on the same PC; the addresses on the page were redirected to them):
- the files on the page as one project, with each of the two classes: validate, the test and testerkit show
- PyMeasure's class named directly: works, warning "could not query instrument identity"
- a driver without a question in connect(), nothing listening (pyvisa-py socket): the run started and failed at the first reading
- model DMM6500 against the reply MODEL DMM6500: not the one the role declares
- a misspelled driver module: validate reports it
- the PyMeasure class with the question in connect(), and a meter that doesn't answer: the run stops before the first test
- addresses in the long form, stations/bench_01.yaml
- a driver file that imports a missing package: validate reports it as not loaded; with try and except ImportError: OK
