# Show results in Grafana

At the end, TesterKit's dashboards are in your [Grafana](https://grafana.com/docs/grafana/latest/), with the data of one project. You need a running Grafana and a login that may add data sources and dashboards. If you don't use Grafana, the [Metrics screen](../operator-ui/metrics.md) needs no setup.

## Data server

Grafana reads the results through TesterKit's data server. It needs `python-dateutil`, which `testerkit[grafana]` doesn't install by itself:

```bash
pip install "testerkit[grafana]" python-dateutil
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

Run the command again after an upgrade of TesterKit. **It replaces the dashboards,** so save your own changes as a copy with another name. **It keeps an existing data source as it is.** To change the port, delete the data source `TesterKit` in Grafana first.

## Shipped dashboards

| Dashboard | Shows |
|---|---|
| Yield Overview | number of runs by outcome, share that passed, latest runs |
| Failure Pareto | the measurements that fail most |
| Measurement Trend | one measurement over time, with its limits |
| Measurement Distribution | the spread of one measurement, with Cp and Cpk |
| Station Comparison | yield and test time of each station |
| Test Duration | how long runs and steps take |
| Unit Traceability | the runs of one serial number, and its latest 500 readings |
| Asset Utilization | the instruments, and how much they are used |
| Event Log | what happened in the sessions |
| Channel Explorer | recorded instrument readings over time, by driver method |

**Leave the choices at the top of Yield Overview, Failure Pareto, Event Log and Asset Utilization on `All`.** When you choose a phase, a station or another value there, the panels that use it show an error and no data. The choices on Measurement Trend, Measurement Distribution, Unit Traceability and Channel Explorer work.

So Yield Overview and Station Comparison count the runs of all [phases](../profiles/phases.md) together, development included. The panel **First-Pass Yield Over Time** counts retests too: it is the share of all runs that passed. For the yield of one phase, and for first-pass yield, use [Metrics](../analysis/metrics.md).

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
