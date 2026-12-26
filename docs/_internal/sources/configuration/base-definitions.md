# configuration/base-definitions
Checked: 9edc7f8b
Code:
- examples/07-profiles (instruments)
- src/testerkit/store.py
- src/testerkit/cli/catalog_cmd.py
- src/testerkit/cli/station.py
- src/testerkit/cli/fixture.py
- src/testerkit/cli/part.py
- src/testerkit/cli/_common.py
- src/testerkit/models/station.py
Decisions: Y56, Y63, Y78, Y167, Y171
Claims:
- "states only what differs", "a chain that leads back to its start is an error", "The base is a file of the same kind": src/testerkit/store.py, _load_with_inheritance, _read_based_data, load_part, _catalog_base_finder
- the merge rule and the table: src/testerkit/store.py, merge_definition, _STATION_KEYED_MAPS, _FIXTURE_KEYED_MAPS, _CATALOG_KEYED_MAPS, _PART_KEYED_MAPS
- "With only the address, the entry is incomplete": src/testerkit/store.py, _fill_role_types
- "null also clears an optional single setting": src/testerkit/store.py, merge_definition
- "base: finds only files in your own project": Y171; src/testerkit/store.py, _catalog_base_finder, find_catalog_dirs, copy_instrument_template
- "a run can't use it": Y167; src/testerkit/store.py, station_templates; src/testerkit/copies.py, choose_station
- "show prints the merged definition, and first the files": src/testerkit/store.py, base_chain_comment
- "marks a definition that others build on": src/testerkit/cli/_common.py, with_base_suffix
Runs (copies of examples/07-profiles):
- the two stations of the page: validate OK; station show bench_load has psu, dmm (without definition) and load; with psu: null it has no psu
- scope: null, and a dmm entry with only an address: the messages on the page
- location: null in a station built on one with a location: show prints no location
- an instrument definition built on bench_dmm with one entry in capabilities: show prints one capability and the chain of three files
- part and fixture variants with a null entry: merged as described
- a base chain that loops, a base that doesn't exist, generic_dmm.yaml deleted: load errors; testerkit instrument new --from generic_dmm restores it
- base: in a profile, a sequence and an asset: "Extra inputs are not permitted" or a load error
- a station without bench facts that another builds on: station check with its name is refused
