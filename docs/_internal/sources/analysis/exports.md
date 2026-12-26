# analysis/exports
Checked: d3a8a21b
Code:
- src/testerkit/cli/runs.py
- src/testerkit/data/exporters/
Decisions: none; no recorded reason
Claims:
- "two folders deeper": __init__ of the stdf, hdf5, tdms and mdf4 exporters
- "STDF marks the unit as failed when one attempt failed": exporters/stdf.py, _write
- "HDF5 stops with an error": exporters/hdf5.py, _write
- "TDMS stops with an error": exporters/tdms.py, _build_step_channels
- "one file" for a session: cli/runs.py, export
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- export in all six formats, of a run with a failure, with a retry, with a text condition and of a session with two sites; the STDF records read back
