# limits/condition-names
Checked: 9edc7f8b
Code:
- src/testerkit/models/names_and_units.py
- src/testerkit/models/capability.py
- src/testerkit/execution/sequence.py
- src/testerkit/execution/sidecar.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/pytest_plugin/helpers.py
- src/testerkit/pytest_plugin/autouse.py
Decisions: Y168, Y22, Y99
Claims:
- names are free: src/testerkit/models/names_and_units.py, module docstring, check_when_name; reason: Y168, Y22
- a bound with a unit is read in the unit without a prefix: src/testerkit/models/capability.py, _decimal, band_matches; one base unit per name: check_when_units
- value sources: src/testerkit/pytest_plugin/helpers.py, item_vector_params; src/testerkit/pytest_plugin/autouse.py, _testerkit_push_params
- 1e6 is a number: src/testerkit/yaml_save.py, NumberLoader (issue 95)
- a name without a source: src/testerkit/execution/sequence.py, check_when_names; a test function's own marker: src/testerkit/pytest_plugin/hooks.py, _check_limit_names; a class marker: src/testerkit/execution/sidecar.py, _check_band_names
- declared names: src/testerkit/models/names_and_units.py, ConditionName (only a description), check_when_name; Y99 describes unit, values and synonyms, which the code does not have
Runs (the example project of limits/vary-a-limit, instruments simulated):
- temperature from the sweep, from testerkit_sweeps, from parametrize, from params, from a sweep of the sequence: selects the band
- only context.configure, or only a default value: refused
- temprature in when, with and without a fallback: refused, the message on the page
- vin 4.5 and 5.5 against 5000 mV: different bands; degC beside K: refused
- 1e6 as a value in when or in the sweep: no band holds it; as an end of a range in when it works
- dimensions with temperature and temprature in a part file: the warning on the page, also from validate; a name that is not listed and not close: no warning
- the sweep on the page, and params {temperature: 50} in its place: limit 0.05
