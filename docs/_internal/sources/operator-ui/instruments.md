# operator-ui/instruments
Checked: f1fa48c8
Code:
- src/testerkit/ui/pages/instruments/list.py
- src/testerkit/ui/pages/instruments/detail.py
- src/testerkit/ui/shared/services.py
Decisions: Y218 (93), Y256
Claims:
- Versions tab: instruments/detail.py
- "one row for each Type": instruments/list.py, _render_catalog_tab, seen_types
- Observed: services.py, instrument_assets_with_provenance
- Linked Stations by definition: instruments/detail.py, stations_using_definition
- the first by file name: src/testerkit/store.py reads the files sorted
- New and Edit open the editors: instruments/list.py, instruments/detail.py
Runs (copies of examples/07-profiles and examples/10-artifacts-and-byte-streams with their own data, simulated instruments, screens opened in a browser):
- four definitions of two types: two rows; testerkit instrument list prints four
- filter Observed on Inventory, reload: Catalog opens, the filter applies on Inventory
- an asset with calibration dates opened
- both empty states
