# reference/channels-schema
Checked: d3a8a21b
Code:
- src/testerkit/data/channels/models.py
- src/testerkit/data/channels/store.py
- src/testerkit/models/data_options.py
Decisions: none
Claims:
- 100 samples or 1 second: models/data_options.py, ChannelOptions
- columns by kind: data/channels/store.py
Runs (one project: the 07-profiles example with a sequence of a sweep, a retry and simulated instruments):
- the script on the page; schema and descriptor read with pyarrow
