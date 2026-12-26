# reference/python-client
Checked: 644d438b
Code:
- src/testerkit/client.py
- src/testerkit/data/models.py
- src/testerkit/data/backends/parquet.py
Claims:
- "An exception in the block is not saved as a result": src/testerkit/client.py, RunBuilder.step, StepBuilder.vector (seen in a run)
- "A value outside the limit is saved as failed and raises nothing": src/testerkit/client.py, _build_measurement
- "total_steps is always 0 today": src/testerkit/data/models.py, RunSummary
- "A phase the project doesn't declare is saved as given": src/testerkit/client.py, _warn_on_unknown_phase
