# Run configuration

The run configuration is a file, `run_config.yaml`, that TesterKit saves with each `pytest` run. It holds the text of each configuration file the run used, such as the [station file](../stations/stations.md).

A YAML file can change after the run, and it may never have been committed. The saved configuration still has the text the run used.

The [Configuration tab](../operator-ui/run-page.md#configuration-tab) of a run shows it.

## Saved configuration

This is part of the configuration of a run. The project checks the 3.3 V rail of a board:

```yaml
# run_config.yaml
stations/bench_01.yaml: |
  name: Bench 01
  instruments:
    psu:
      type: psu
      driver: drivers.PSU
testerkit.yaml: |
  name: buck-tests
```

Each entry is the path of a file and, under it, the file's text exactly as written, with its comments. The file is in the [files store](files.md), in the folder of the run's [session](sessions.md). The [Files screen](../operator-ui/files.md) lists it too. [Run configuration file](../reference/run-config-file.md) says which files it holds and how their paths are written.

TesterKit saves it whether or not the files are committed. The run's [git commit](traceability.md#code-version) says which test code ran; the configuration holds no test code, and no [asset](../stations/assets.md) files.

> **Nothing is hidden in the saved file.** A password or token written in one of these files is in `run_config.yaml` too.

## Configuration comparison

Each run also saves `config_hash`, the SHA-256 of its `run_config.yaml`. Two runs with the same `config_hash` used the same files with the same text. A changed comment gives another one. The phase, the serial numbers, the options of the `pytest` command and the git state don't change it.

## The address in the run

Each run also saves `run_config_uri`, the address of its `run_config.yaml`, such as `file://2026-12-30/3f2a1b0c-…/run_config.yaml`. The part after `file://` is the path under `files/` in the [data directory](data-directory.md). Like the other run columns, it is on every row of the [run file](../reference/run-file.md), and `RunsQuery` returns it with the run.

[Pruning old files](manage-data.md#pruning) keeps `run_config.yaml` as long as the run is there, and `testerkit data promote` copies it with the run. A run saved without `run_config_uri` doesn't keep its file in this way.

## Related pages

- [Traceability](traceability.md): what a run says about the unit, the bench and the code.
- [Trace a limit](../limits/trace-a-limit.md): find where a limit came from.
- [Compare two runs](../analysis/compare-runs.md): see what changed between them.
- [Run configuration file](../reference/run-config-file.md): which files, under which paths.
