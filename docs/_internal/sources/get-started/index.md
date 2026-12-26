# get-started/index
Checked: 7ae39de0
Code:
- pyproject.toml
- LICENSE
- CHANGELOG.md
- .github/workflows/ci.yml
- examples/02-verify/tests/test_rail.py
- examples/02-verify/conftest.py
- src/testerkit/execution/verify.py
- src/testerkit/models/test_config.py
- src/testerkit/instruments/mocks.py
- src/testerkit/pytest_plugin/hooks.py
- src/testerkit/store.py
- src/testerkit/data/schemas.py
- src/testerkit/data/data_dir.py
- src/testerkit/data/_ipc_writer.py
- src/testerkit/data/backends/parquet.py
- src/testerkit/data/channels/store.py
- src/testerkit/data/events.py
- src/testerkit/data/files/store.py
- src/testerkit/data/files/serializers.py
- src/testerkit/models/data_options.py
- src/testerkit/cli/runs.py
- src/testerkit/execution/_git.py
- src/testerkit/mcp/server.py
Decisions: Y22, Y24, Y238
Claims:
- "the reading passes from 3.2 V to 3.4 V, both ends included": src/testerkit/models/test_config.py, Limit.comparator (default GELE)
- "The example never switches the supply off": examples/02-verify/conftest.py, psu (no teardown); examples/02-verify/tests/test_rail.py
- "the multimeter always reads 3.31 V": examples/02-verify/conftest.py, dmm; src/testerkit/instruments/mocks.py, Mock
- "saves the reading with its limit, then fails the test": src/testerkit/execution/verify.py, LimitFailure
- "TesterKit never calls an AI model itself": src/testerkit/mcp/server.py, module text; no AI client library in pyproject.toml dependencies
- "Limits can be in Python or YAML": src/testerkit/models/test_config.py, coerce_limit, SequenceConfig
- "A finished run is a Parquet file": src/testerkit/data/backends/parquet.py, atomic_write_table call
- "saved as Arrow" (events, channel data): src/testerkit/data/_ipc_writer.py, BufferedIPCWriter
- "a misspelled setting in the sequence you run stops pytest before the first test": src/testerkit/store.py, load_sequence; src/testerkit/pytest_plugin/hooks.py, collect of the sequence file
- "TesterKit is a pytest plugin": pyproject.toml, entry point pytest11
- "versions of Python and TesterKit, and the commit", "the station and its instruments": src/testerkit/data/schemas.py, run row columns; src/testerkit/execution/_git.py, get_git_commit
- "Events", "Channel data": src/testerkit/data/events.py, StepStarted, MeasurementRecorded; src/testerkit/data/channels/store.py
- "Attached files keep their own format": src/testerkit/data/files/serializers.py, Path handler; src/testerkit/data/files/store.py, FileStore
- "a run for each unit": src/testerkit/pytest_plugin/hooks.py, _resolve_unit_serial (one serial per site); run of examples/12-parallel-sites
- "By default ... in a folder on the computer that runs the tests": src/testerkit/data/data_dir.py, resolve_data_dir; src/testerkit/models/data_options.py, the files backend setting is the exception
- "The command line shows runs": testerkit --help, src/testerkit/cli/runs.py
- "Python 3.11 or later", "alpha", licence: pyproject.toml, requires-python, classifiers, license
- "automated tests run on Linux": .github/workflows/ci.yml, test job matrix
- "names and settings can still change between versions": CHANGELOG.md, Pre-1.0 note
- "not if the PC loses power": Y238, aborted means ended without cleanup
- "most used testing library in Python": https://lp.jetbrains.com/python-developers-survey-2024/, chart "Unit-testing frameworks": pytest 53%, unittest 23% (opened 2026-12-25)
- "finds, runs and debugs pytest tests": https://code.visualstudio.com/docs/python/testing, first paragraph (opened 2026-12-25)
Runs:
- pytest tests/test_rail.py::test_rail_within_spec --uut-serial=SN001 (copy of examples/02-verify): 1 passed
- testerkit runs: the run with its ID
- testerkit show <run id>: the output on the page, lines left out
- the same test with the simulated multimeter at 3.12 V: LimitFailure, run saved as failed with the reading and its limit
- limits: misspelled as limitz: in sequences/rail.yaml (copy of examples/04-sequence): pytest stops at collection, no run saved
- pytest in a copy of examples/12-parallel-sites: 2 sites, two runs saved
- testerkit init first --tier bringup, then pytest: 1 passed with no hardware, account or server started by hand
