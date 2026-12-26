# stations/instrument-definitions
Checked: daebbc7a
Code:
- src/testerkit/models/catalog.py
- src/testerkit/models/enums.py
- src/testerkit/store.py
- src/testerkit/cli/catalog_cmd.py
- src/testerkit/instruments/pool.py
- src/testerkit/instruments/loader.py
Decisions: Y56, Y60, Y106, Y171
Claims:
- a role takes the type from its definition: src/testerkit/store.py, load_station
- synonyms replaced, other types kept: src/testerkit/models/enums.py, canonical_instrument_type
- subfolders, unique name: src/testerkit/store.py, _catalog_file_candidates, _load_unique_catalog_hit
- templates only copied: src/testerkit/store.py, instrument_templates, copy_instrument_template, find_catalog_dirs
- an empty model isn't checked: src/testerkit/instruments/pool.py, _expected_identity
- the driver of the definition: src/testerkit/instruments/pool.py, _resolve_driver_class
- the asset needs the definition: src/testerkit/instruments/loader.py, apply_asset_calibration
- "left out of the list of definitions and of matching": src/testerkit/store.py, _skip_catalog_file, _iter_catalog_files
Runs:
- instrument new --from generic_dmm, and with an unknown template
- validate of a station with an unknown definition; types scope and vacuum_gauge
- instruments/_x.yaml and instruments/bench_dmm.variants.x.yaml: not in testerkit instrument list; validate checks the second one
