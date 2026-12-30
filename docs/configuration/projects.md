# Projects

A project is a folder with a file named `testerkit.yaml` at its top. The folder holds your tests, and the files that describe your products and your benches. This is the project of the [`07-profiles` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles), which tests a 5 V to 3.3 V converter board:

```text
07-profiles/
├── testerkit.yaml               settings for the whole project
├── tests/
│   └── test_rail.py             the tests, in Python
├── drivers/
│   ├── dmm.py                   Python class for the multimeter
│   └── psu.py                   Python class for the power supply
├── parts/
│   └── buck_3v3.yaml            the board: its pins and its specification
├── stations/
│   └── bench_01.yaml            the bench: its instruments and their addresses
├── instruments/
│   ├── bench_dmm.yaml           a model of multimeter and what it can measure
│   ├── bench_psu.yaml           a model of power supply and what it can supply
│   └── ...
├── fixtures/
│   └── buck_3v3_bench.yaml      the wiring between the board and the instruments
├── sequences/
│   └── rail.yaml                the tests to run, in order, with their limits
├── profiles/
│   ├── development.yaml         settings for running the sequence in one situation
│   ├── production.yaml
│   └── characterization.yaml
└── pytest.ini                   settings for pytest
```

Settings for the whole project are written once, in `testerkit.yaml`. What a production run must record, for example, applies to every product in it.

Without a `testerkit.yaml`, tests run without defaults, and the results go to one folder in your user account, shared by every project without a `data_dir`.

## Project scope

**The project is the nearest folder with a `testerkit.yaml`,** starting at the folder you are in and going up. A run, a command and a script started in `tests/` use the same settings, profiles, definitions and data folder as one started in the project folder.

A run looks up names in its own project only: a station name from another project isn't found. A `--station-definition` or `--fixture-definition` path to a file of another project, also through a link, stops the run. So does a path into a project when the run has none: start `pytest` in that project.

In a git repository with several projects, each needs its own `testerkit.yaml` and its own pytest settings, in `pytest.ini` or a pytest section of `pyproject.toml`. Without these, a run may not find the sequence's tests. When the folder you start `pytest` in and pytest's [root folder](https://docs.pytest.org/en/stable/reference/customize.html#rootdir) are in two different projects, the run stops before the first test and names both.

## Project file

The example's file, without comments:

```yaml
# testerkit.yaml
name: profiles-example
data_dir: data
default_station: bench_01
default_fixture: buck_3v3_bench
default_sequence: rail
mock_instruments: true
default_profile: development

phases:
  production:
    fixture_serial_recorded: true
    instruments_in_calibration: true
    measurements_linked_to_spec: true
  characterization:
```

- `name` is saved with every run. Only this setting is required.
- `data_dir` is the [folder for the results](../data/data-directory.md), relative to `testerkit.yaml`.
- The `default_` settings name [what a run uses](#defaults) when nothing else does.
- `mock_instruments: true` replaces the instruments with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. To use real instruments, remove it and the `--mock-instruments` in `pytest.ini`.
- `phases` lists the stages of testing the product goes through, and [what each one asks of a run](../profiles/policies.md). Besides the defaults, such as the unit's serial number, `production` here asks for the serial number of a fixture that has one, instruments in calibration, and measurements linked to a pin or a specified value of the part. `characterization` keeps the defaults. `development` is built in.

The file can also hold values to [ask the operator for](../runs/required-inputs.md), [units](../limits/units.md) and [storage settings](../data/storage-settings.md). An unknown setting stops the run before the first test.

## Folders

The folder decides the kind of a YAML file, so these folder names are fixed:

- [`parts/`](../parts/parts.md), [`stations/`](../stations/stations.md) and [`instruments/`](../stations/instrument-definitions.md)
- [`fixtures/`](../fixtures/fixtures.md): the wiring. A pytest fixture is something else, a function that prepares what a test needs.
- [`sequences/`](../sequences/sequences.md) and [`profiles/`](../profiles/profiles.md)
- [`assets/`](definitions-and-assets.md): records of single physical items, such as one multimeter's serial number and calibration date

`tests/` and `drivers/` hold Python. The [Tests screen](../operator-ui/tests.md) lists only the tests in `tests/`.

**The file name is the name you refer to.** `default_station: bench_01` means `stations/bench_01.yaml`. Subfolders don't change the name. A run stops when two files of one kind have the same name, or when the station, fixture or sequence it should use has no file. [Validation](validation.md) checks each file as the kind of its folder.

## Defaults

A name you give for one run comes before the default. So do the fixture and the sequence that the profile names, and the station whose file or asset has this computer's name as its [`hostname`](../stations/stations.md). Naming a different sequence than the profile does stops the run.

Without `default_station`, a project's only station is used. A sequence is never used just because it is the only one: when nothing names one, `pytest` runs the tests it finds.

The project file has no default for the part. With one part file, every run uses that part. With several, a run needs the part number, so that no unit is recorded as the wrong product. [Run selection](../runs/run-selection.md) has the full order.

## Several products

A project can hold several products, each with its own part file and, if needed, its own fixture and sequence. A profile can name the sequence and the fixture that belong together:

```yaml
# profiles/buck_5v.yaml
sequence: rail_5v
fixture: buck_5v_bench
```

Both belong to a second board, a 5 V converter. If the fixture file lists its parts, a run with another part stops before the first test. Without a list, it accepts any part with the pins it connects. See [Several products on one bench](../runs/several-products.md).

## Related pages

- [Quickstart](../get-started/quickstart.md): create a project and run a test.
- [Setting precedence](setting-precedence.md): which value applies when a setting is in several places.
- [Project file](../reference/project-file.md): every setting of `testerkit.yaml`.
