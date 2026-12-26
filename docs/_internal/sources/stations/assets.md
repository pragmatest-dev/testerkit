# stations/assets
Checked: daebbc7a
Code:
- examples/06-station-instruments
- src/testerkit/models/asset.py
- src/testerkit/store.py
- src/testerkit/copies.py
- src/testerkit/instruments/loader.py
- src/testerkit/cli/instrument.py
Decisions: Y59, Y60, Y63, Y65, Y167
Claims:
- settings per kind, exactly one kind: src/testerkit/models/asset.py, asset_kind, InstrumentAsset, StationAsset, FixtureAsset
- definition and serial number are unique; an error stops every run on a station: src/testerkit/store.py, _asset_cross_errors, list_assets
- lookup of an instrument: src/testerkit/instruments/loader.py, apply_asset_calibration; src/testerkit/store.py, find_instrument_asset, same_serial
- lookup of a station and a fixture: src/testerkit/copies.py, choose_station, choose_fixture_copy
- what a station's asset replaces: src/testerkit/store.py, overlay_station_asset
Runs:
- asset list and show
- validate with a duplicate, an unknown definition, a number, two kinds, an address, no serial number, a driver
- a run with a wrong asset it does not use: refused
- a run with --station-serial: the address of the asset was used, the others were the station file's
