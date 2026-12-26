# integrations/extension-points
Checked: d3a8a21b
Code:
- src/testerkit/instruments/discovery/_base.py
- src/testerkit/instruments/discovery/__init__.py
- src/testerkit/instruments/observers/_base.py
- src/testerkit/instruments/observers/__init__.py
- src/testerkit/data/files/serializers.py
- src/testerkit/reports/core.py
- src/testerkit/ui/custom.py
Decisions: Y133, Y135, Y258
Claims:
- silent plugin errors: instruments/discovery/__init__.py; instruments/discovery/_base.py, discover_and_identify
- recognised libraries only: instruments/observers/_base.py, detect_driver_library
- order of formats: data/files/serializers.py, find_serializer
- template search: reports/core.py, _resolve_template
- fixture plugins: cli/fixture.py, setup
Runs (one project, simulated instruments):
- a package with both entry points, installed: discover with and without --protocol
- a plugin that raises: No instruments found; one that cannot be imported: absent
- the observer with a stand-in for seabreeze: a sample in spectrometer.spectrum; without it: none
- the conftest.py: trace.txt
- short and default templates, an unknown name
