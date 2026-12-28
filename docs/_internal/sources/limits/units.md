# limits/units
Checked: 9edc7f8b
Code:
- src/testerkit/models/names_and_units.py
- src/testerkit/models/names_and_units.yaml
- src/testerkit/execution/verify.py
- src/testerkit/models/test_config.py
- src/testerkit/models/project.py
- src/testerkit/execution/limits.py
Decisions: Y72, Y99, Y168
Claims:
- the table, the prefixes and the units without one: src/testerkit/models/names_and_units.yaml; src/testerkit/models/names_and_units.py, SI_PREFIX_EXPONENTS
- the limit is converted to the reading's unit: src/testerkit/execution/limits.py, limit_in_unit (Y306, issues 88, 265)
- the call's unit and two stated units: src/testerkit/execution/verify.py, _perform_verify; src/testerkit/execution/run_scope.py, check_one_unit (issue 99)
- units in a part and beside a part limit: src/testerkit/models/part.py, band_in_unit; src/testerkit/execution/sidecar.py, _in_characteristic_unit (issue 91)
- project units: src/testerkit/models/names_and_units.py, merge_names_and_units; reason for no factor: Y99
- unknown unit in a file: src/testerkit/models/names_and_units.py, _check_unit; reason: Y72
- unknown unit in a call: a warning without a limit (verify.py, _warn_unknown_unit), an error with one (limits.py, limit_in_unit)
- %/V is unknown: issue 184; not on the page
- no unit for RMS: src/testerkit/models/names_and_units.yaml
Runs (the example project of limits/vary-a-limit, instruments simulated):
- high 50 mVpp and a reading of 0.062: passed, the output on the page
- the same with unit="Vpp" in the call: passed, saved as Vpp; both in the call: ValueError
- µV, kΩ and °C in a file: saved as uV, kohm and degC
- mvpp in a sequence, Vv in a profile: refused, also by validate; Vv in a marker: INTERNALERROR that ends with the message; in a call: the warning; from a limit function: no message
- rpm as a project unit: accepted; krpm, quantity pressure, si_prefix, factor and mV: refused
- Vrms in a sequence: refused as unknown
