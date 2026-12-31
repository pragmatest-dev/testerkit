# Traceability

Traceability is what a saved run says about how a reading was made: which unit, on which bench, with which instruments, by whom and with which code. For example, a reading of 3.31 V on unit SN001 leads to the multimeter with serial number DM-10352 and its calibration date.

TesterKit saves this with each `pytest` run. How much it can say depends on what your project describes: without a [station file](../stations/stations.md), a run has no instruments.

## Measurement links

This is one measurement of a production run that checks a 3.3 V supply rail:

| Field | Value | What it says |
|---|---|---|
| `measurement_name` | `rail_3v3` | the name given in the test |
| `value`, `unit` | 3.31 V | the reading |
| `limit_low`, `limit_high` | 3.267, 3.333 | the limit it was checked against |
| `characteristic` | `rail_3v3` | the [characteristic](../parts/characteristics.md), a named property in the part file, that the limit is for |
| `uut_pin` | `TP_VOUT` | the pin of the unit |
| `fixture_connection` | `vout_measure` | the [connection](../fixtures/connections.md), a wire of the fixture between the unit and an instrument |
| `instrument_role` | `dmm` | the [role](../stations/roles.md), the name of the instrument in the station file |
| `instrument_channel` | `1` | the channel of that instrument |

The details of the instrument are saved once in the run, under its role.

You don't write these fields in the test. The pin, the role and the channel come from the connection the test measured through, and the characteristic comes from the limit, or else from what the test names: `characteristic=`, the marker or a loop. A measurement taken without a connection or a part file has empty fields. The [policy](../profiles/policies.md) `require_characteristics` fails a test whose measurement names no characteristic.

## Unit

A run has the unit's serial number, part number, revision and lot number. If nobody gave a serial number, it is empty. The part number comes from the part file, and so does the revision unless you give one.

`uut_identity_source` says where the identity came from:

- `reported`: the unit's own driver read it.
- `operator`: a person scanned it, typed it or gave it on the command line or in a variable.
- `config`: only the part number is known, copied from the part file, or a CI job gave the number with an option or a variable.
- `agent_relayed` or `agent`: an AI assistant sent the number when it [started the run](../ai-agents/agent-runs.md#values-from-an-assistant), or answered the prompt for it. It passed on your number, or chose it itself.

A serial number that was given decides the word, else the part number does. Runs saved by 0.7 say `entered` where a person or a CI job gave the number.

[Unit identity](../runs/unit-identity.md) explains how the serial number is found.

## Bench

A run has the station's name and location, the name of the computer, and the name of the fixture. When several benches are built from one station file, the serial number of the station says which one it was. The fixture can have a serial number too. The options `--station-serial-number` and `--fixture-serial-number` set them.

## Instruments

The run has one entry for each role of the station. This is the multimeter of the example:

| Field | Value |
|---|---|
| `role` | `dmm` |
| `resource_name` | `TCPIP::192.168.1.102::INSTR` |
| `serial_number` | `DM-10352` |
| `cal_due` | 2030-01-01 |
| `mocked` | false |
| `identity_source` | `config` |
| `cal_source` | `config` |

In `identity_source` and `cal_source`, `reported` means the instrument's driver gave the value. `config` means it comes from your files: the serial number from the station, the calibration from an [asset file](../stations/assets.md), the record of one physical instrument. `none` means it is not known.

A [mock](../stations/mocks.md), an object that takes the place of a driver and returns the values you gave it, has `mocked` true, and no serial number or calibration from your files.

## Operator

`operator_id` is the value of `--operator`. Without it, TesterKit takes the project's required input `operator_id`, if there is one, or the login name of the computer. On a bench with a shared login, give `--operator` for each run.

## Code version

For a project in git, the run has the commit, the branch and the address of the remote repository. The commit ends in `-dirty` when the code was not fully committed, for example when a file was changed or the run used a file git doesn't track.

The policy `require_committed_files` refuses to start a run with such code. It is on by default in each phase except `development`. The [run configuration](run-configuration.md) holds the YAML files the run used.

## Environment

The run saves the versions of Python, TesterKit and the operating system. It also saves the dependencies listed in `pyproject.toml`, as written there, and a fingerprint of the lock file, such as `uv.lock`. A `pytest` run also saves the list of installed packages, in the file `packages.json`, which [`testerkit sbom`](trace-a-unit.md#software-list) reads.

## Related pages

- [Trace a unit](trace-a-unit.md): look these facts up for a given serial number.
- [Run configuration](run-configuration.md): the files and settings of a run.
- [Calibration](../stations/calibration.md): record due dates and check them.
- [Policies](../profiles/policies.md): refuse runs that can't be traced.
