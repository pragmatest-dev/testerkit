# integrations/record-external-runs
Checked: d3a8a21b
Code:
- src/testerkit/client.py
- src/testerkit/api/app.py
Decisions: as results-client
Claims:
- no route receives a result: api/app.py, the POST routes
- the reason in message: client.py, RunBuilder.abort
Runs (one project, simulated instruments):
- both scripts as shown, and show: the output on the page
- an OSError at the second reading with abort, and with finish in finally
- null as a value: errored measurement, step and run
- not run from LabVIEW or another program
- TesterKitClient in a test function: testerkit runs lists two runs, one of the client and one of pytest
