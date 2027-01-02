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

The CSV and the JSON of a report differ from those of an export. A report has its times in local time and names the time zone, or in UTC with `--utc`. The report's CSV has no times, run ID, serial number or station. Both CSV formats use `limit_nominal` for the target value and `limit_comparator` for the comparison rule, such as `NE` for not equal.

## Contents

Exports:

| Fact | csv | json | stdf | hdf5 | tdms | mdf4 |
|---|---|---|---|---|---|---|
| reading, unit and limits | yes | yes | yes | yes | yes | yes |
| outcome of the reading | yes | yes | [passed, failed or no verdict](#stdf) | yes | yes | no |
| conditions, such as `vin` | yes | yes | [those of a sweep](#stdf) | yes | yes | no |
| run ID | yes | yes | no | yes | yes | yes |
| serial number | yes | yes | yes | yes | yes | yes |
| part number | no | yes | yes | yes | yes | yes |
| lot | no | yes | yes | yes | no | no |
| station, operator and phase | yes | yes | yes | yes | yes | no |
| start of the run | no | yes | yes | yes | yes | yes |
| outcome of the run | no | yes | [passed, failed or no verdict](#stdf) | yes | yes | yes |
| outcome of the steps | no | yes | no | yes | yes | no |
| pin and instrument role | yes | yes | no | yes | no | no |
| address and driver of the instruments | no | no | no | yes | no | no |

- **CSV:** columns that begin with `input_` are conditions and those with `output_` are [outputs](../tests/inputs-and-outputs.md). `run_input_` and `run_output_` are values of the sequence.
- **What a step runs:** the CSV column `step_target` and the field `step_target` of each step in JSON hold it, such as the file and function of a test. Without one, the CSV cell is empty and JSON leaves the field out.
- **Rehearsals:** CSV, JSON, HDF5 and TDMS hold them under their phase, marked in [`run_rehearsal`](../profiles/rehearsals.md#saved-phase), which a program that reads them has to check. In STDF, `MODE_COD` is `D` for a rehearsal, as for `development`. An MDF4 file has neither the phase nor a mark.
- **STDF:** see [STDF](#stdf).
- **TDMS:** conditions are channels that begin with `in_`, and outputs begin with `out_`. Such a channel holds numbers, or text when a value can't be read as a number, so a text such as `007` becomes the number 7; a list or a group of values is written as JSON. A measurement's outcome is in the channel with `_outcome` behind its name, and the vector's number in `vector_index`. A measurement always keeps its own name: when one is called `w_outcome`, the outcome of `w` is in `w_outcome_2`, whose property `usual_name` is `w_outcome`.
- **HDF5:** each measurement is a dataset, whose attribute `name` is the measurement's name. A `/` in the name is a `.` in that of the dataset, because HDF5 reads it as a folder: `rail/5V` is the dataset `rail.5V`. When another measurement has that name, it is `rail.5V_2`.
- **Large whole numbers:** a condition or output that is a whole number outside the signed 64-bit range is text with its digits in `json`, `hdf5` and `tdms`, so the whole TDMS channel is text. `csv` has the digits as they are.
- **MDF4:** the time axis is the number of the vector. The start time in the file is that of the run. The header of the file has the properties `run_id`, `started_at`, `outcome`, `uut_serial_number` and `uut_part_number`.

A run without a station has an empty station name. An export that fails writes no file, and a file of the same name from an earlier export stays as it was.

### STDF

STDF version 4 is a format of semiconductor test. `PTR`, `PRR`, `TEST_FLG` and the other names in capitals are names from its standard. A file holds one part and one `PTR` record for each reading.

Before the last record, `MRR`, one `PCR` record counts the parts of all test sites (`HEAD_NUM` 255): `PART_CNT` is 1, and `GOOD_CNT` is 1 if the run passed, else 0. TesterKit doesn't count retests, aborts or functional parts, so `RTST_CNT`, `ABRT_CNT` and `FUNC_CNT` hold the standard's value for "missing", 4294967295.

The result of a reading is in the flag byte `TEST_FLG`, where 0x80 is the highest bit:

| Result of the reading | `TEST_FLG` | Meaning of the bits |
|---|---|---|
| passed | 0x00 | |
| failed | 0x80 | test failed |
| done, so not judged | 0x40 | no pass/fail result |
| skipped, or not run | 0x50 | not run (0x10), no pass/fail result |
| errored, aborted or terminated | 0x42 | no valid value (0x02), no pass/fail result |

A reading without a value, or whose value is NaN or infinite, has 0x02 too, and its `RESULT` is not to be used.

The result of the unit follows the result of the run, also when no reading failed:

| Result of the run | `PART_FLG` | `HARD_BIN` and `SOFT_BIN` |
|---|---|---|
| passed | 0x00 | 1 |
| failed | 0x08, part failed | 0 |
| done, errored, stopped, skipped or none | 0x10, no pass/fail result | 0 |

Bin 1 means that the run passed. Bin 0 does not mean that the unit failed: read `PART_FLG`.

With a limit, `OPT_FLAG` says which limits there are (0x40: no low limit, 0x80: no high limit) and that there are no specification limits (0x04 and 0x08). A limit compared with `EQ` or `NE` is marked as no limit, because STDF can't express it.

`PARM_FLG` says where the value is and how the limits compare. 0x08 is a value above the high limit, 0x10 one below the low limit; a value equal to a limit is neither. 0x40 means that a value equal to the low limit passes, and 0x80 the same for the high limit. A skipped reading has 0.

STDF holds values and limits as 32-bit numbers. One too large for that stops the export with an error.

| Field | What it holds |
|---|---|
| `TEST_NUM` | the [test number](#test-number) |
| `TEST_TXT` | the path of the step, the name of the reading and the values that count in the [test number](#test-number) from the sweep and from a pytest fixture's `params` or `pytest_generate_tests`, such as `rail/v_rail vin=5`. The pin is not in it. See [characters](#characters) |
| `SETUP_T`, `START_T` | the start of the run, in seconds since 1970 in UTC |
| `FINISH_T` | the end of the run, in the same way; 0 for a run that never ended |
| `JOB_REV` | the git commit of the project, with `-dirty` at the end when files had changes that were not committed; empty without git |
| `MODE_COD` | `D` for the phase `development` and for a [rehearsal](../profiles/rehearsals.md), `P` for a run that counts |

#### Test number

Programs that analyze STDF files match a test across units by its number. TesterKit calculates it from four things:

- the path of the step, such as `power/rail`
- the name of the reading
- the pin of the unit, when the reading has one
- the names and values of the [sweep](../tests/sweeps.md), as written: those of `testerkit_sweeps`, `parametrize` and a sequence's `sweeps:`, also the sweeps around a step, such as a class's. The values of a pytest fixture's `params`, such as the 5 and 12 of `@pytest.fixture(params=[5, 12])` above a function `vin` that a test takes as an argument, count in the same way, and so do the values that `pytest_generate_tests` gives

Which values count:

- **A sweep value** counts when it is a number (a numpy number too), text, true, false or `None`, or a list, tuple or dictionary of these, whose keys are numbers or text.
- **A value of a pytest fixture's `params`** or of `pytest_generate_tests` counts when it is a number, text, true or false.

Any other value doesn't count, such as a driver or another object, a date, a file path, a plain `Enum`, bytes, a set, or a list that holds one of them. Readings that differ only in it share one number, and the export warns. The other values of the same sweep count. A name of a pytest fixture's `params` or of `pytest_generate_tests` that starts with `_` doesn't count, and there is no warning for it. When a test's own sweep has the name of a parametrized fixture, only the sweep's value counts, except for a reading that a test takes before or after its own `vectors` loop, which counts the fixture's value. The `params:` of a sequence step don't count. A run saved by an earlier version doesn't hold the values of a pytest fixture's `params` or of `pytest_generate_tests`, so they don't count in its export. Its sweep values all count, an object as the text that Python printed for it.

Other inputs don't count, also not the vectors of a [test harness](../integrations/test-harness.md) that a test runs itself. Readings that differ only in these share one number. The export doesn't warn about that.

A reading that the test itself takes has the same number in every file, as long as these four stay the same. One case breaks this: a test that sets a value with `context.configure` under the name of a sweep around it, and then runs its own `vectors` loop, can give the loop's readings the number of the value that it set.
A list or dictionary that a test changes while it runs can give another number, because the reading holds the changed value.

Attempt, test site, instrument, channel, position, test file, unit, limits, code, date, run and station don't count. **Renaming a step, a reading or a swept input gives a new number,** and so does another value of the sweep or another pin. The numbers have no order.

The formula is meant to stay the same in later versions, and a change would be in the [upgrade guide](../deployment/upgrades.md). It is the first 32 bits, big-endian and unsigned, of the SHA-256 of the [canonical JSON](https://www.rfc-editor.org/rfc/rfc8785) of `[step path, reading, pin, {name: value}]`, the names and values those of the sweep, of a pytest fixture's `params` and of `pytest_generate_tests`, with `null` for no pin. For example, `["rail","v_rail",null,{"vin":5}]` gives 3477078289.

When two different readings get the same number, the export warns and names both. Numbers that are equal count as one value, such as `1` and `1.0`, or `0.0` and `-0.0`: their readings get one number, with this warning. It writes the file and moves no number. A value of the sweep, of a pytest fixture's `params` or of `pytest_generate_tests` that is NaN or infinite has no canonical JSON, so the export stops with an error: export the run as CSV. A reading that a test takes before or after its own loop over a sweep has no value of that sweep: its number doesn't count it. When a run holds no value of any other swept input for a reading, as for a reading in a harness's vector inside a swept test, the export warns and the number doesn't count that input.

#### Characters

STDF text is ASCII. In every text of the file, such as the serial number, the lot number or `TEST_TXT`, a character outside ASCII is written as its code: `SN-µ1` becomes `SN-<U+00B5>1`. A `<` that begins `<U+` in your own text is written as `<U+003C>`, so a text of your own is never read as a code. In the unit of a reading, the usual ASCII spelling is used instead:

| In the unit | Written as | Such as |
|---|---|---|
| `µ` (micro sign or Greek mu) | `u` | `µV` as `uV` |
| `Ω` (ohm sign or Greek omega) | `ohm` | `kΩ` as `kohm` |
| `°` | `deg` | `°C` as `degC`, `°F` as `degF` |
| `℃`, `℉` | `degC`, `degF` | |

A text holds at most 255 characters. A longer one is cut off, never inside a code, so two texts that differ only after that become one. When a text is written differently or cut, the export warns once. It names the serial number, the lot number, the part number and at most ten other texts, and counts the rest. The [test number](#test-number) is calculated from the text as it was. Spaces, tabs and line ends at the start and end of a text are written as codes too: `A1 ` becomes `A1<U+0020>`. Around the unit of a reading they are removed instead. Control characters inside a text are written as they are.

### Report fields

A report template gets the run as `data`:

| Name | What it holds |
|---|---|
| `run_id`, `started_at`, `ended_at`, `outcome` | the run |
| `uut_serial_number`, `uut_part_number`, `uut_revision`, `uut_lot_number` | the unit |
| `part_definition`, `part_name`, `part_revision` | the part |
| `station_definition`, `station_location`, `fixture_definition` | the station and the test fixture |
| `operator_id`, `project_name`, `test_phase` | who, where and in which phase |
| `run_rehearsal` | `true` for a [rehearsal](../profiles/rehearsals.md), else `false` |
| `git_commit`, `git_branch`, `git_remote` | the version of the project |
| `measurements` | a list of the measurements |
| `instruments` | a list of the instruments, with the fields in [Run file](run-file.md#nested-values) |
| `warnings` | a list of TesterKit's [warnings](../data/events.md#warnings) during the run: `message`, `step_path`, `step_index` |
| `step_notes` | a list of every step, and after a step its vectors that did not start, each with its values in the message: `step_name`, `outcome`, `message`, `observed`. The name of a step has its section and its retry behind it, such as `power_on [setup]` or `test_x, retry 1`; the outcome is `not_started` or `running` for a step without one, and `skipped` for a vector that a [mark](../tests/sweeps.md#skipped-values) left out |
| `total_measurements`, `passed_measurements`, `failed_measurements`, `skipped_measurements`, `error_measurements`, `pass_rate` | the summary |

Each entry of `measurements` has `measurement_name`, `value`, `unit`, `outcome`, `limit_low`, `limit_high`, `limit_nominal`, `limit_comparator`, `inputs`, `outputs`, `step_name`, `step_path`, `step_retry`, `vector_retry`, `characteristic`, `spec_ref`, `uut_pin`, `fixture_connection`, `instrument_role` and `instrument_channel`.

## Omissions

No export holds samples of [channels](../data/channels.md), [files](../data/files.md), or messages of errors. Of the instruments' calibration, only HDF5 has the due date. The [run file](run-file.md) has the messages and the calibration, and links to the channels and files.

Some values differ from the saved run:

- **Tests of one name in two files,** in a run without a sequence: HDF5 and TDMS give each its own step group, named with its file, such as `test_voltage (tests.test_a.py)`. CSV and JSON keep the name and say which test it is in [`step_target`](../data/step-records.md), such as `tests/test_a.py::test_voltage`.
- **Step with several vectors, or in a swept class:** JSON, HDF5 and TDMS have it once, with the most severe outcome of its vectors and passes.
- **Retried step in JSON:** it is there once, with the outcome of its last attempt. Each attempt that took a reading has a vector of its own. `step_retry` is the attempt of the step and `vector_retry` that of the vector, both from 0, as in the CSV columns.
- **Vectors in JSON, HDF5 and MDF4:** every vector is kept. In a swept class, the vectors count on through its passes: two passes of two vectors are 0 to 3, and a test without its own sweep has one vector for each pass.
- **Repeated reading in HDF5 and MDF4,** such as that of a retried test: only the last one in its vector is kept, and `testerkit export` says so. CSV, JSON, STDF and TDMS hold them all. A reading that only an earlier attempt took is kept. A condition or output has its value from the last attempt that set it.
- **Output of a test without conditions:** CSV, JSON, HDF5 and TDMS hold it as they hold the outputs of a test with conditions. A test without a measurement has no row in CSV, so its outputs are not there; in JSON and HDF5 it has a vector without measurements.
- **Outputs in STDF and MDF4:** these files hold none.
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
