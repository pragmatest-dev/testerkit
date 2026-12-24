# Grafana

If your company already watches its machines in [Grafana](https://grafana.com/docs/grafana/latest/setup-grafana/installation/), you can put test results next to them. TesterKit comes with ten ready dashboards. If you don't use Grafana, stay with the **Metrics** screen: it needs no setup, and its yield numbers are more complete.

> **Draft note, remove before publishing.** Run with TesterKit 0.7.2 and Grafana 12.4.1, both on one PC, 2026-12-23. Not run again on main `e48fa091`; the dashboards haven't changed since. All ten dashboards showed data. Screenshot to be added.

## Set it up

You need Grafana running, and a login for it that may add dashboards.

```bash
pip install "testerkit[grafana]" python-dateutil
```

> **Draft note.** `python-dateutil` is here because the extra doesn't install it, and the next command crashes without it. Remove it when that is fixed.

In your project folder, start the data server and leave it running:

```bash
testerkit grafana serve --host 127.0.0.1
```

> **Keep `--host 127.0.0.1`.** Without it, every PC on your network can read all your results. Leave it out only if Grafana runs on another PC, and then let only that PC through the firewall.

In a second terminal, add the dashboards to Grafana:

```bash
testerkit grafana setup --grafana-url http://localhost:3000 --grafana-user admin --grafana-password admin
```

```text
Connecting to http://localhost:3000...
Created datasource: eg84qjyxx8b9cc
  Imported asset_utilization
  Imported channel_explorer
  …
Done! 10 dashboards imported to 'TesterKit' folder.
```

A token is better than a password, because you can take it back: `--grafana-token glsa_…`.

## The dashboards

Open the **TesterKit** folder in Grafana.

| Dashboard | Shows |
|---|---|
| Yield Overview | Runs, passes and failures, and the latest runs |
| Failure Pareto | Which measurements fail most |
| Measurement Trend, Measurement Distribution | One measurement over time, and its spread |
| Station Comparison, Test Duration | Yield and time per station and per step |
| Unit Traceability | All runs of one serial number |
| Asset Utilization | Which instruments are used, and their calibration dates |
| Event Log, Channel Explorer | What happened, and what the instruments read |

Choose phase, part or station at the top. **Choose your production phase first.** "All" mixes trial runs with real ones.

## If a dashboard is empty

Every panel says "No data" and has a red triangle. Move the mouse over it to read why.

| The reason | Do this |
|---|---|
| Datasource … was not found | You deleted the data source in Grafana. Run `testerkit grafana setup` again |
| Connection refused | Start `testerkit grafana serve` |
| Password authentication failed | Something else uses port 5433, often a PostgreSQL server. Use another port, as below |

```bash
testerkit grafana serve --host 127.0.0.1 --port 5544
testerkit grafana setup --port 5544 --grafana-url http://localhost:3000 --grafana-user admin --grafana-password admin
```

Delete the **TesterKit** data source in Grafana before this. Setup keeps an existing one, with its old port.

## Good to know

- **"First-Pass Yield Over Time" isn't first-pass yield.** It is the share of all runs that passed, retests included. Take the real number from **Metrics** or `testerkit metrics summary`.
- **Import again after an upgrade** to get new versions. Save your own changes under another name first, or they are overwritten.
- **Grafana in Docker** can't reach `127.0.0.1` on your PC. Tell setup which address to use with `--host`, and start the data server on that address.
- **Want another view?** Copy a dashboard in Grafana and change its panels. For other numbers, use the [Query API](../reference/data/query-api.md) in Python.
- **The data server shows one project.** Start it in that project's folder.

WAITS: Totals must never mix phases, and the Grafana dashboards still do under "All".
