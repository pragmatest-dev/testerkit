# Exports

At the end you have a run as a file that another program can read. You need the ID of the [run](../runs/runs.md), the saved results of testing one unit once; [Find a run](find-a-run.md) shows how to get it.

## Export command

The run here is of a 3.3 V power board, tested without real instruments. STDF, a format of semiconductor test, needs an extra package:

```bash
pip install "testerkit[stdf]"
testerkit export ec0b3300 -f stdf
```

```text
Matched run ec0b3300 (49 events)
Exported: exports/stdf/exports/stdf/ec0b3300.stdf
```

The start of the ID is enough, and it is also the name of the file. Without `-o`, the file goes to `exports/` and a folder named after the format. **STDF, HDF5, TDMS and MDF4 files go two folders deeper,** as you see here: a fault of these formats, not of your command. With `-o results`, this file is in `results/exports/stdf/`, and a CSV file is in `results/`.

The command reads the run's [events](../data/events.md), the record of what happened, so it works as long as they are kept.

## Format choice

| `-f` | Choose it for |
|---|---|
| `csv` | a spreadsheet, with one row for each measurement |
| `json` | a script, with the run as a tree of steps |
| `stdf` | software that reads semiconductor test data |
| `hdf5` | Python or MATLAB, with every fact beside its reading |
| `tdms` | LabVIEW and DIAdem |
| `mdf4` | tools for vehicle measurement data |

## Contents per format

Every format holds the measurements with their units and limits. They differ in the rest: MDF4, for example, has no lot number. [Export formats](../reference/export-formats.md#contents) compares them.

**No format holds [waveforms](../tests/waveforms.md), files or error messages.** To get a signal, [read the channel](../data/read-channel-data.md).

Check these cases before you pass a file on:

- **A run with a [retry](../tests/retries.md):** CSV lists the readings of every attempt, with the attempt in the column `retry`. [STDF](../reference/export-formats.md#stdf) has them all too, and the result of the unit is that of the run. MDF4 keeps the last reading only. HDF5 stops with an error when a reading was repeated; export such a run as CSV.
- **A test without its own sweep in a swept class,** such as one run at `temp` 25 and 85: HDF5 stops with an error, and MDF4 keeps the last reading only, without a warning. Export such a run as CSV.
- **A fixture that records after each test of a class,** under one name: HDF5 stops with an error, and MDF4 keeps the last reading only. Export such a run as CSV.
- **A whole session:** export each run by its own ID. With the ID of a [session](../data/sessions.md), which can hold several runs, you get one file. In CSV, all readings in it have the serial number of one unit, and the other formats hold one run only.

A run without measurements gives no CSV file, and the command says so.

An export that fails ends with one line that says why. It writes no file, and a file of the same name from an earlier export stays as it was.

## Extras

An extra is an optional part of TesterKit's Python package:

```bash
pip install "testerkit[all-exporters]"
```

This installs all of them. For one, use the name of the format, as in `testerkit[tdms]`. CSV and JSON need none. Without the extra, you get:

```text
No subscriber registered for format 'stdf'. Available: csv, json
```

## Related pages

- [Export formats](../reference/export-formats.md): what each format holds and leaves out.
- [Reports](reports.md): a run to read or print.
- [External systems](../integrations/external-systems.md): send results on by themselves.
