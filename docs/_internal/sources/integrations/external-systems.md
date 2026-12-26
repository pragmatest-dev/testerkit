# integrations/external-systems
Checked: d3a8a21b
Code:
- src/testerkit/analysis/runs_query.py
- src/testerkit/client.py
- src/testerkit/cli/runs.py
Decisions: none recorded
Claims:
- finished runs only, newest first: analysis/runs_query.py, RunsQuery.list_recent
- no call after a run: no webhook or run hook in src/testerkit
Runs (one project, simulated instruments):
- the script against a small HTTP server: sent, a second start prints nothing, server down: URLError and nothing marked
- export of a pytest run, show -f csv of a client run into a folder
- pytest --log-file twice: the file starts anew
