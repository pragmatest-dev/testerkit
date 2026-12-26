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
- nothing converts the reading: src/testerkit/execution/verify.py, _compute_outcome (issue 88)
- the call's unit against the limit's: src/testerkit/execution/verify.py, _perform_verify
- the unit of a limit from the part: src/testerkit/execution/limits.py, derive_limit; src/testerkit/execution/sidecar.py, _tolerance_limit
- project units: src/testerkit/models/names_and_units.py, merge_names_and_units; reason for no factor: Y99
- unknown unit in a file: src/testerkit/models/names_and_units.py, _check_unit; reason: Y72
- unknown unit in a call is a warning: src/testerkit/execution/verify.py, _warn_unknown_unit
- %/V is unknown: issue 184; not on the page
- no unit for RMS: src/testerkit/models/names_and_units.yaml
Runs (the example project of limits/vary-a-limit, instruments simulated):
- high 50 mVpp and a reading of 0.062: passed, the output on the page
- the same with unit="Vpp" in the call: passed, saved as Vpp; both in the call: ValueError
- µV, kΩ and °C in a file: saved as uV, kohm and degC
- mvpp in a sequence, Vv in a profile: refused, also by validate; Vv in a marker: INTERNALERROR that ends with the message; in a call: the warning; from a limit function: no message
- rpm as a project unit: accepted; krpm, quantity pressure, si_prefix, factor and mV: refused
- Vrms in a sequence: refused as unknown
