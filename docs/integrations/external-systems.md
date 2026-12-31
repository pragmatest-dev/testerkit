# Send results to another system

At the end, a script sends each finished run to your manufacturing execution system (MES), or to another system that takes data over HTTP. You need a project with saved runs in the phase `production`.

## After each run

TesterKit doesn't call another system when a run ends. A script of your own asks TesterKit for the finished runs and sends the new ones. Start it every minute with the computer's scheduler, such as cron or Task Scheduler, in the project folder.

The script is separate from the test, so a network error doesn't change a unit's result or hold up the next one.

## Script

`RunsQuery` is part of the [Query API](../analysis/query-from-python.md), and `TesterKitClient` is the [results client](results-client.md), which also reads. Change `URL` and the fields in `body` to what your system expects:

```python
# scripts/send_results.py
import json
import urllib.request
from pathlib import Path

from testerkit import TesterKitClient
from testerkit.queries import RunsQuery

URL = "http://mes.example.com/test-results"
SENT = Path("sent_runs.txt")

sent = set(SENT.read_text().split()) if SENT.exists() else set()
client = TesterKitClient()

with RunsQuery() as query:
    runs = query.list_recent(limit=500, test_phase="production")

for run in reversed(runs):
    if run.run_id in sent:
        continue
    body = {
        "run_id": run.run_id,
        "serial": run.uut_serial_number,
        "station": run.station_definition,
        "outcome": run.outcome,
        "started_at": run.started_at.isoformat(),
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
    with urllib.request.urlopen(request, timeout=10):
        pass
    with SENT.open("a") as file:
        file.write(f"{run.run_id}\n")
    print("sent", run.run_id[:13], run.uut_serial_number, run.outcome)
```

The first start sends every run it finds, here against a small test server on the same computer:

```text
sent da1a1d56-7ba9 SN001 failed
sent 4d0c6902-1bca SN006 failed
```

A second start prints nothing, because `sent_runs.txt` lists the runs that were sent. If the other system is down, the script stops with an error and doesn't mark the run, so the next start tries again:

```text
urllib.error.URLError: <urlopen error [Errno 111] Connection refused>
```

- **Have the receiver check `run_id`.** It is different for each run. If the connection breaks after the other system stored a run, the run is sent again.
- **A run that the other system refuses stops the script too,** and holds up all later runs until you solve it.
- **The script looks at the latest 500 runs.** Raise `limit` if more can come together between two starts.
- **It sends every outcome,** `aborted` and `errored` too, and each retest of a unit as a run of its own.
- **Keep passwords out of the script.** Read them from an environment variable.

A program in another language can read the same runs over HTTP while `testerkit serve` is running: see [HTTP API](../reference/http-api.md).

## Exports

If the other system reads files, write one for each run. `54071f3a` is the start of the run ID, from `testerkit runs`:

```bash
testerkit export 54071f3a -f csv -o exports
```

```text
Matched run 54071f3a (12 events)
Exported: exports/54071f3a.csv
```

For a run saved by the results client, use `testerkit show da1a1d56 -f csv -o exports/`. [Exports](../analysis/exports.md) describes the formats. For all results in tables, see [Data warehouse](data-warehouse.md).

## Logging

For messages from your test code, use Python's `logging`. pytest can [write them to a file](https://docs.pytest.org/en/stable/how-to/logging.html):

```python
# tests/test_supply.py
import logging

log = logging.getLogger(__name__)


def test_supply(dmm, verify) -> None:
    log.info("range set by hand to 10 V")
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

```bash
pytest --log-file=logs/bench_01.log --log-file-level=INFO
```

```text
INFO     test_supply:test_supply.py:8 range set by hand to 10 V
```

pytest starts the file anew for each run. To collect it, point your log system at `logs/`. To keep a text with the run, [attach it as a file](../tests/attach-a-file.md).

## Related pages

- [Query from Python](../analysis/query-from-python.md): filter runs, and read steps and metrics.
- [Exports](../analysis/exports.md): formats for other tools.
- [Record runs from another tool](record-external-runs.md): the other direction.
