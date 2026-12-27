# Export formats

What each format of `testerkit export` and `testerkit show` holds. [Exports](../analysis/exports.md) and [Reports](../analysis/reports.md) show how to make one.

## Formats

Exports, with `testerkit export <id> -f <format>`:

| Format | File | Layout |
|---|---|---|
| `csv` | `.csv` | one row for each measurement |
| `json` | `.json` | the run, with a list of steps and their [vectors](../data/data-model.md#vector) |
| `stdf` | `.stdf` | STDF version 4, one `PTR` record for each measurement |
| `hdf5` | `.hdf5` | groups `steps/<step>/vectors/<number>/measurements/<name>`; the facts are attributes |
| `tdms` | `.tdms` | a group for each step, a channel for each measurement |
| `mdf4` | `.mf4` | MDF 4.10, a channel group for each step, a signal for each measurement |

Reports, with `testerkit show <id> -f <format>`:

| Format | Layout |
|---|---|
| `html`, `pdf` | a page to read, from a [template](../analysis/reports.md#own-template) |
| `csv` | one row for each measurement |
| `json` | the unit, the station, the measurements and the instruments |

The CSV and the JSON of a report differ from those of an export. A report has its times in local time and names the time zone, or in UTC with `--utc`. The report's CSV has no times, run ID, serial number or station.

## Contents

Exports:

| Fact | csv | json | stdf | hdf5 | tdms | mdf4 |
|---|---|---|---|---|---|---|
| reading, unit and limits | yes | yes | yes | yes | yes | yes |
| outcome of the reading | yes | yes | passed or not | yes | yes | no |
| conditions, such as `vin` | yes | yes | no | yes | yes | no |
| run ID | yes | yes | no | yes | yes | yes |
| serial number | yes | yes | yes | yes | yes | yes |
| part number | no | yes | yes | yes | yes | yes |
| lot | no | yes | yes | yes | no | no |
| station, operator and phase | yes | yes | yes | yes | yes | no |
| start of the run | no | yes | yes | yes | yes | yes |
| outcome of the run | no | yes | passed or not | yes | yes | yes |
| outcome of the steps | no | yes | no | yes | yes | no |
| pin and instrument role | yes | yes | no | yes | no | no |
| address and driver of the instruments | no | no | no | yes | no | no |

- **CSV:** columns that begin with `input_` are conditions and those with `output_` are [outputs](../tests/inputs-and-outputs.md). `run_input_` and `run_output_` are values of the sequence.
- **Rehearsals:** an exported file holds them under their phase. A program that reads it has to check [`run_rehearsal`](../profiles/rehearsals.md#saved-phase).
- **STDF** (`PTR`, bin and `MODE_COD` are names from its standard): the test number is the position of the step times 1000, plus the number of the vector. The test text is `step/measurement`. A unit with a failed reading is in bin 0, every other unit in bin 1. **A run that errored without a failed reading is in bin 1 too;** only its part flag says failed. The field `MODE_COD` is `D` for the phase `development` and for a [rehearsal](../profiles/rehearsals.md), and `P` for a run that counts.
- **TDMS:** conditions are channels that begin with `in_`, and outputs begin with `out_`. Such a channel holds numbers, or text when a value can't be read as a number, so a text such as `007` becomes the number 7; a list or a group of values is written as JSON.
- **MDF4:** the time axis is the number of the vector. The start time in the file is that of the run. The header of the file has the properties `run_id`, `started_at`, `outcome`, `uut_serial_number` and `uut_part_number`.

A run without a station has an empty station name. An export that fails writes no file, and a file of the same name from an earlier export stays as it was.

### Report fields

A report template gets the run as `data`:

| Name | What it holds |
|---|---|
| `run_id`, `started_at`, `ended_at`, `outcome` | the run |
| `uut_serial_number`, `uut_part_number`, `uut_revision`, `uut_lot_number` | the unit |
| `part_definition`, `part_name`, `part_revision` | the part |
| `station_definition`, `station_location`, `fixture_definition` | the station and the test fixture |
| `operator_id`, `project_name`, `test_phase` | who, where and in which phase |
| `git_commit`, `git_branch`, `git_remote` | the version of the project |
| `measurements` | a list of the measurements |
| `instruments` | a list of the instruments, with the fields in [Run file](run-file.md#nested-values) |
| `step_notes` | a list of every step, and after a step its vectors that never ran, each with its values in the message: `step_name`, `outcome`, `message`, `observed`. The name of a step has its section and its retry behind it, such as `power_on [setup]` or `test_x, retry 1`; the outcome is `never_ran` or `running` for a step without one |
| `total_measurements`, `passed_measurements`, `failed_measurements`, `skipped_measurements`, `error_measurements`, `pass_rate` | the summary |

Each entry of `measurements` has `measurement_name`, `value`, `unit`, `outcome`, `limit_low`, `limit_high`, `limit_nominal`, `limit_comparator`, `inputs`, `outputs`, `step_name`, `step_path`, `retry`, `characteristic`, `spec_ref`, `uut_pin`, `fixture_connection`, `instrument_role` and `instrument_channel`.

## Omissions

No export holds samples of [channels](../data/channels.md), [files](../data/files.md), or messages of errors. Of the instruments' calibration, only HDF5 has the due date. The [run file](run-file.md) has the messages and the calibration, and links to the channels and files.

Some values differ from the saved run:

- **Step with several vectors, or in a swept class:** JSON, HDF5 and TDMS have it once, with the most severe outcome of its vectors and passes.
- **Retried step in JSON:** it is there once, with the outcome of its last attempt and the readings of all attempts.
- **Retried step in STDF:** the unit is in bin 0 when a reading of any attempt failed, also when the run passed.
- **Repeated reading in HDF5,** such as that of a retried test, of a test without its own sweep in a swept class, or of a fixture that records after each test of a class: the export stops with an error and writes no file. Export as CSV.
- **Repeated reading in MDF4,** in the same cases: the last one is kept, without a warning.
- **Output of a step without conditions:** it is missing from every export.
- **Report of a run without measurements:** the revision, the lot, the part's name, the location, the test fixture, the operator, the project, the part's revision and the git fields are empty.

## Extras

| Format | Install |
|---|---|
| `csv`, `json`, `html` | nothing |
| `stdf` | `pip install "testerkit[stdf]"` |
| `hdf5` | `pip install "testerkit[hdf5]"` |
| `tdms` | `pip install "testerkit[tdms]"` |
| `mdf4` | `pip install "testerkit[mdf4]"` |
| all export formats | `pip install "testerkit[all-exporters]"` |
| `pdf` | `pip install "testerkit[pdf]"` |
