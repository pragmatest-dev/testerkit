# Send results to other systems

Your factory system (MES or ERP) must know whether a unit passed. Or your results must also be on a server. TesterKit has nothing ready-made for a particular MES, and it doesn't call other systems when a run ends. You write a short script that does it.

> **Draft note, remove before publishing.** Run on 0.7.2 (main `87c5dabd`) against a small web server on the same PC, 2026-12-23. WAITS: question 8 (this title, or "Logs and external storage").

## Send each finished run

Change the address and the fields to what your system expects:

```python
# scripts/send_results.py
import json
import urllib.request
from pathlib import Path

from testerkit import TesterKitClient
from testerkit.queries import RunsQuery

URL = "http://127.0.0.1:9000/test-results"
SENT = Path("sent_runs.txt")

sent = set(SENT.read_text().split()) if SENT.exists() else set()
client = TesterKitClient()

with RunsQuery() as query:
    runs = query.list_recent(limit=500)

for run in reversed(runs):
    if run.run_id in sent:
        continue
    body = {
        "run_id": run.run_id,
        "serial": run.uut_serial_number,
        "station": run.station_definition,
        "phase": run.test_phase,
        "outcome": run.outcome,
        "started_at": str(run.started_at),
        "measurements": [
            {
                "name": m["measurement_name"],
                "value": m["measurement_value"],
                "unit": m["measurement_unit"],
                "outcome": m["measurement_outcome"],
            }
            for m in client.get_measurements(run.run_id)
        ],
    }
    request = urllib.request.Request(
        URL, json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    urllib.request.urlopen(request, timeout=10)
    with SENT.open("a") as f:
        f.write(run.run_id + "\n")
    print("sent", run.run_id[:13], run.uut_serial_number, run.outcome)
```

```text
sent 97c9eb0a-5875 PB-0040 failed
sent cefb6fb0-6522 PB-0040 passed
```

Start it every minute with the system's scheduler (cron, or Task Scheduler on Windows), in your project folder.

If the other system is down, the script stops with an error and the run isn't marked as sent:

```text
urllib.error.URLError: <urlopen error [Errno 111] Connection refused>
```

The next start tries again. That is why this is a separate script and not part of a test: **a network problem must not fail a unit or hold up the line.**

## Make it safe to repeat

If the connection breaks after your system stored the run but before the script heard back, the run is sent twice. Let the receiver use `run_id` to recognise it. Each run has its own, and it never changes.

## Send only what counts

Leave trial runs out:

```python
runs = query.list_recent(limit=500, phase="production")
```

## Copy results to another place

| You want | Do this |
|---|---|
| A safe copy | [Back up the data folder](../run-and-operate/keep-move-and-clean-up-data.md#back-up) |
| All results in a database for reports | [Data warehouse](data-warehouse.md) |
| A report file per run, for a customer | [Export results](../analyze-results/export-results.md) |
| Charts next to your other machines | [Grafana](grafana.md) |

## Text logs

For messages from your own test code, use Python's logging. pytest shows them [while the test runs](https://docs.pytest.org/en/stable/how-to/logging.html#live-logs) and can write them to a file:

```bash
pytest --log-file=logs/bench_1.log --log-file-level=INFO
```

The file is replaced at each run. TesterKit doesn't save it with the results. To keep a log with the run, save it [as a file](../build-tests/files-and-images.md).

## Good to know

- **500 runs at a time.** If the script was off for long, raise the limit, or older runs are never sent.
- **A unit can have several runs.** Your MES has to decide which one counts. See [When a unit fails](../run-and-operate/when-a-unit-fails.md).
- **Ask before you test, too.** TesterKit doesn't check whether a unit passed the station before. Your MES knows.
- **Keep passwords out of the script.** Read them from an environment variable.
