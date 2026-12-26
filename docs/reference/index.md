# Reference

Every command, setting, function and saved field, for looking up. The other topics explain when to use them and why.

A word you don't know is in the [Glossary](glossary.md).

## Commands and pytest

- [Command line](cli.md): every `testerkit` command and its options.
- [pytest options](pytest-options.md): what TesterKit adds to the `pytest` command.
- [pytest fixtures](pytest-fixtures.md): what a test can ask for by name, such as `verify`.
- [pytest markers](pytest-markers.md): settings on a test, such as `testerkit_limits`.
- [Environment variables](environment-variables.md): settings from outside the project.

## Files you write

- [Project file](project-file.md): `testerkit.yaml`.
- [Sequence file](sequence-file.md), [profile file](profile-file.md) and [part file](part-file.md): what is tested, and how.
- [Station file](station-file.md), [fixture file](fixture-file.md) and [asset file](asset-file.md): the bench and its hardware.
- [Instrument definition file](instrument-file.md): what a model of instrument can do, with [examples from datasheets](capability-cookbook.md).
- [Limit fields](limit-fields.md): the keys of a limit, the same in every file.
- [Units](units.md) and [value lists](value-lists.md): the values that a field takes.

## Python

- [Recording functions](python-verbs.md): `verify`, `measure`, `observe` and `stream`.
- [Context](python-context.md): the conditions and outputs of a test.
- [Types](python-types.md): such as `Waveform` and `Limit`.
- [Channels and files](python-channels-files.md): save and read signals and files.
- [connect](python-connect.md): use a station from a script.
- [Results client](python-client.md): save the results of another program.
- [Query API](python-queries.md): read saved results.
- [Test harness](python-harness.md): run a test without pytest.
- [Driver libraries](driver-libraries.md): what is recorded from each library.

## HTTP and MCP

- [HTTP API](http-api.md): every address of `testerkit serve`.
- [MCP tools](mcp-tools.md): what an AI agent can call.
- [Data models](data-models.md): the objects that both return.

## Saved data

- [Run file](run-file.md), [events](event-types.md), [channel file](channels-schema.md) and [file records](files-schema.md): the columns and fields on disk.
- [Run configuration file](run-config-file.md): the files and settings a run was made with.
- [Export formats](export-formats.md): what each format holds.
- [Metric definitions](metric-definitions.md): every formula.
- [Performance limits](performance-limits.md): speeds and fixed limits.
