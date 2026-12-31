# Environment variables

The environment variables you can set for TesterKit. An option on the command line comes before its variable.

A variable that switches something on or off takes `1`, `true`, `yes` or `on` for on, and `0`, `false`, `no` or `off` for off, in any case. Empty counts as not set. Any other word is an error that names the variable. The run or the connection stops before any instrument is connected.

## Run settings

| Variable | Meaning | Option |
|---|---|---|
| `TESTERKIT_TEST_PROFILE` | the [profile](../profiles/profiles.md) to use instead of `default_profile`. Use `--no-test-profile` to skip both defaults for one run. Giving both options together is an error. | `--test-profile`, `--no-test-profile` |
| `TESTERKIT_TEST_PHASE` | the [phase](../profiles/phases.md), such as `production` | `--test-phase` |
| `TESTERKIT_MOCK_INSTRUMENTS` | on replaces the instruments with mocks; off uses the real ones, also when a profile or `testerkit.yaml` asks for mocks. See [Mocks](../stations/mocks.md) | `--mock-instruments` |
| `TESTERKIT_USE_AUTO_ANSWERS` | [auto answers](../tests/automatic-answers.md) to prompts: on or off, or `stop`, which stops the run at every prompt | `--use-auto-answers` |
| `CI` | set by most build servers. A [prompt](../tests/prompts.md#prompts-in-ci) without a time limit then fails at once, because nobody can answer it, unless auto answers are on. Empty, `0` and `false` count as not set | |
| `TESTERKIT_FIXTURE_SERIAL_NUMBER` | the serial number of the [fixture](../fixtures/fixtures.md) on the bench | `--fixture-serial-number` |
| `TESTERKIT_UTC` | on makes commands print times in UTC, and read a date in `--since` or `--until` as UTC. See [Time zones](../data/time-zones.md) | `--utc` |

A phase that conflicts with the one in the profile is an error, except the option `--test-phase development`.

## Unit identity

| Variable | Meaning | Option |
|---|---|---|
| `TESTERKIT_UUT_SERIAL_NUMBER` | serial number | `--uut-serial-number` |
| `TESTERKIT_UUT_PART_NUMBER` | part number; read only if the project has a [part file](../parts/parts.md). The option always works | `--uut-part-number` |
| `TESTERKIT_UUT_REVISION` | revision; read only if the project has a part file. The option always works | `--uut-revision` |
| `TESTERKIT_UUT_LOT_NUMBER` | lot or batch number | `--uut-lot-number` |
| `TESTERKIT_<NAME>` | an input your project requires, with its name in capitals: `work_order` is `TESTERKIT_WORK_ORDER`. See [Required inputs](../runs/required-inputs.md) | `--work-order` |

```bash
TESTERKIT_UUT_SERIAL_NUMBER=SN001 pytest
```

[Unit identity](../runs/unit-identity.md) has the order in which TesterKit looks for each value. A variable that stays set applies to every later run in that terminal, so a serial number set this way is also given to the next unit.

## Data location

| Variable | Meaning |
|---|---|
| `TESTERKIT_HOME` | the folder for what all projects on this computer share: the reservations of instruments, the computer's id, the server address and login of `testerkit connect`, and in its subfolder `data` the results of projects without a `data_dir`. The login is a secret, so don't share this folder. See [Data directory](../data/data-directory.md) |
| `TESTERKIT_FILES_BACKEND` | the address where attached files are saved, before `files.backend` in `testerkit.yaml`. See [Storage settings](../data/storage-settings.md) |
| `TESTERKIT_SERVER_URL` | the server that `testerkit forward` sends to; its option is `--url` |
| `TESTERKIT_TOKEN` | the token for that server; its option is `--token` |

`data_dir` in `testerkit.yaml` comes before `TESTERKIT_HOME`. Two programs with different values of `TESTERKIT_HOME` don't see each other's instrument [reservations](../stations/reservation.md).

## Tuning

You don't need these for normal use.

| Variable | Default | Meaning |
|---|---|---|
| `TESTERKIT_SERVICE_IDLE_TIMEOUT_SECONDS` | `300` | seconds a [background service](../data/background-services.md) stays running after its last use |
| `TESTERKIT_SERVICE_SPAWN_TIMEOUT_SECONDS` | `30` | seconds to wait for one to start |
| `TESTERKIT_SERVICE_CPU_CAP` | `4` | processor cores each one uses; `0` removes the cap. Linux only |
| `TESTERKIT_CHANNELS_SYNC_PUSH` | off | on sends each [channel](../data/channels.md) sample to the background service before the program goes on. It is slower, and only for finding faults |
| `TESTERKIT_RUN_ORPHAN_TIMEOUT_SECONDS` | `900` | seconds without activity after which an unfinished run is closed as `aborted`, if TesterKit can't check its process, such as a run from another computer |
| `TESTERKIT_MEASUREMENTS_CELL_LIMIT` | `5000` | the most rows of statistics that one request for a measurement chart may return; a larger request is refused with advice how to narrow it |
| `TESTERKIT_MEASUREMENTS_TREND_LIMIT` | `10` | the most sets of conditions in a chart by day |
| `TESTERKIT_MEASUREMENTS_BATCH_LIMIT` | `150` | the most chart requests in one call of the [HTTP API](http-api.md) |

The three chart limits must be whole numbers of at least 1. `testerkit forward` also reads variables that start with `TESTERKIT_FORWARD_` and `TESTERKIT_LIVE_`; each is named beside its option in [Command line](cli.md).

## Related pages

- [pytest options](pytest-options.md): every option of a run.
- [Setting precedence](../configuration/setting-precedence.md): the order of files, options and variables.
