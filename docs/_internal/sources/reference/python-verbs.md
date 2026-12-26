# reference/python-verbs
Checked: 644d438b
Code:
- src/testerkit/verbs.py
- src/testerkit/execution/verify.py
- src/testerkit/execution/harness.py
- src/testerkit/data/channels/store.py
Claims:
- "The import works only while a test runs": src/testerkit/verbs.py, _active_context
- "The first two are raised after the reading is saved": src/testerkit/execution/verify.py, _perform_verify
- "A limit is saved with the reading and not compared": src/testerkit/execution/verify.py, _perform_measure
- where observe saves: src/testerkit/execution/harness.py, Context.observe
- "unit is fixed by the first call": src/testerkit/data/channels/store.py, ChannelStore.write
