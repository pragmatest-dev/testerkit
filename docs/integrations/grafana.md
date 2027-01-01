# Show results in Grafana

At the end, TesterKit's dashboards are in your [Grafana](https://grafana.com/docs/grafana/latest/), with the data of one project. You need a running Grafana and a login that may add data sources and dashboards. If you don't use Grafana, the [Metrics screen](../operator-ui/metrics.md) needs no setup.

## Data server

Grafana reads the results through TesterKit's data server:

```bash
pip install "testerkit[grafana]"
```

Start it in the project folder, and leave it running:

```bash
testerkit grafana serve --host 127.0.0.1
```

`--host` is the address it listens on, here for a Grafana on the same computer. It prints `TesterKit pgwire server listening on 127.0.0.1:5433` and keeps running. Port 5433 is the default. If another program has that port, choose one with `--port`, here and in the setup.

## Setup

In a second terminal, give the address of your Grafana and a [service account token](https://grafana.com/docs/grafana/latest/administration/service-accounts/):

```bash
testerkit grafana setup --grafana-url http://localhost:3000 --grafana-token glsa_xxx
```

```text
Connecting to http://localhost:3000...
Created datasource: dg8f64tgn3h1ce
Created folder: TesterKit
  Imported asset_utilization
  Imported channel_explorer
  ...
Done! 10 dashboards imported to 'TesterKit' folder.
```

Then open Grafana, and the folder `TesterKit` under Dashboards. `--grafana-user` and `--grafana-password` work in place of the token.

Run the command again after an upgrade of TesterKit. **It replaces the dashboards,** so save your own changes as a copy with another name. A data source `TesterKit` with another address gets the address of this setup, and the command says so. So to change the port, run the setup again with the new `--port`.

## Shipped dashboards

| Dashboard | Shows |
|---|---|
| Yield Overview | number of runs by outcome, pass rate, first-pass yield over time, latest runs |
| Failure Pareto | the measurements that fail most |
| Measurement Trend | one measurement over time, with its limits |
| Measurement Distribution | the spread of one measurement, with Cp and Cpk |
| Station Comparison | pass rate and test time of each hostname and station definition |
| Test Duration | how long runs and steps take |
| Unit Traceability | the runs of one serial number, and its latest 500 readings |
| Asset Utilization | the instruments, and how much they are used |
| Event Log | what happened in the sessions |
| Channel Explorer | recorded instrument readings over time, by driver method |

The two numbers differ:

- **Pass Rate** is the share of runs that passed, among the runs that passed, failed or errored. A retest counts as a run of its own.
- **First-Pass Yield Over Time** is the share of units that passed on their first run with one of those outcomes, [as Metrics counts it](../analysis/yield.md).

Choose phases at the top of Yield Overview to keep them apart. On `All`, and on Station Comparison, the runs of all [phases](../profiles/phases.md) count together, development included. [Metrics](../analysis/metrics.md) leaves development runs out when other phases exist.

## Export

To set up Grafana with files of your own, write the dashboards to a folder:

```bash
testerkit grafana export -o grafana-export
```

`dashboards/` has a JSON file for each dashboard. `provisioning/` has templates for [Grafana's provisioning files](https://grafana.com/docs/grafana/latest/administration/provisioning/), in which you fill in the address, the port and the folder.

`testerkit grafana setup --grafana-home <folder>` fills them in and copies everything into `conf/provisioning` of a Grafana installed on this computer. If your Grafana reads another provisioning folder, copy them there. Restart Grafana afterwards.

## Related pages

- [Metrics](../analysis/metrics.md): what the numbers mean, and how phases are kept apart.
- [Command line](../reference/cli.md): every option of `testerkit grafana`.
