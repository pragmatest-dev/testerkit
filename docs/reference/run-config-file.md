# Run configuration file

`run_config.yaml` is the file that TesterKit saves with each `pytest` run. [Run configuration](../data/run-configuration.md) explains what it is for. It is in the project's [data directory](../data/data-directory.md), at `files/<date>/<session>/run_config.yaml`.

It is one YAML map with no other keys: each key is the path of a file the run used, and its value is that file's text exactly as written.

```yaml
# run_config.yaml
sequences/rail.yaml: |
  steps:
    - name: rail
      test: tests/test_rail.py::test_rail
testerkit.yaml: |
  name: buck-tests
```

## Files

| File | When it is in |
|---|---|
| `testerkit.yaml` | the project has one |
| the profile | the run has a profile |
| the station, part and test fixture | the run used one |
| the instrument definitions | a role of the station or fixture names one |
| the sequence | the run has a sequence, with each [sequence it calls](../sequences/called-sequences.md) |

A file that another one is built on with [`base:`](../configuration/base-definitions.md) is in too. Test code, [asset](../stations/assets.md) files and files the run did not use are not.

## Paths

| File | Path |
|---|---|
| in the project folder | from the project folder, such as `stations/bench_01.yaml` |
| outside the project folder | its kind's folder, then `_outside` and the file name, such as `stations/_outside/bench.yaml`; where the file was is not saved |
| a sequence the launch passed without a file | `sequences/_inline/inline.yaml` |
| a profile the launch passed without a file | `profiles/_inline/inline.yaml` |

The folder names `_inline` and `_outside` are reserved: a definition in a folder of either name in the project is a load error. Two files from outside the project with the same kind and file name can't be saved apart, so a run that used both doesn't start.
