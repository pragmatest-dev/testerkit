# stations/write-a-definition
Checked: daebbc7a
Code:
- src/testerkit/cli/catalog_cmd.py
- src/testerkit/cli/validate.py
- src/testerkit/models/catalog.py
- src/testerkit/models/capability.py
Decisions: Y106, Y171
Claims:
- the shared edge: src/testerkit/models/capability.py, check_band_list, _partial_overlap_error
- the model is compared: src/testerkit/instruments/lifecycle.py, verify_instrument_identity
Runs:
- instrument new bd_65 --from generic_dmm; the blocks of the page joined into one file: validate OK
- the same file without GTLE: the message on the page
- the file with a second channel for current and with datasheet: validate OK
