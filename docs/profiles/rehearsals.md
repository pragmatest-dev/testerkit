# Rehearsals

A rehearsal is a run that is held to all the [policies](policies.md) of the [phase](phases.md) you or its profile names, but doesn't count. It is saved in that phase and marked as a rehearsal. A phase is the stage of testing the product is in, and a policy is one thing it requires of every run. For example, you can rehearse `line`, the production [profile](profiles.md) of a power board, with a real board on the bench.
Every normal run with `line` is saved as production and counts. A rehearsal lets you try the finished profile, under production's policies, without adding to production's results.

A profile whose phase is `development` needs no rehearsal: its runs are already kept apart.

## Why a run doesn't count

A run counts in TesterKit's [metrics](../analysis/metrics.md) when it is neither a rehearsal nor in `development`. The two differ in what the run had to meet:

| Run | Policies met | Counts |
|---|---|---|
| A normal run of the phase | yes | yes |
| A rehearsal | yes, all of them | no, by your choice |
| `development`, also with `--test-phase development` | no, the policies are off unless you turn them on | no |

## When to rehearse

- You bring up a station or a new test release, before it goes live.
- You finished maintenance: you swapped a fixture, calibrated or replaced an instrument.
- An agent or a developer finished a test, and you want it tried on a real station before you release it.
- You train an operator on a live line.
- You observe or debug a clean setup, with a debugger or extra logging and nothing else changed.
- You walk through a run before a customer or an auditor watches one.

A rehearsal is not the same as a dry run: it powers real instruments and a real unit, and "dry run" usually means that nothing happens.

## When it isn't a rehearsal

Work that breaks a policy is `development`: you edit code, run only some steps, use mocks or auto answers, or test without a serial number.

Work that happens again and again and whose results you report, such as a correlation between stations, a gauge R&R study or a check of a golden unit each shift, belongs in a phase of its own. You choose the names of your phases.

## Run comparison

The profile `line` asks for production. You can run it in different ways. `--rehearse` and `--test-phase development` are options you add to the `pytest` command:

```bash
pytest -v --test-profile line --uut-serial-number PB-0001 --rehearse
```

| | The real run | `--rehearse` | `--test-phase development` |
|---|---|---|---|
| Limits, steps and settings | the profile's | the profile's | the profile's |
| Production's policies | enforced | enforced | not used |
| [Mocks and auto answers](policies.md#mocks-and-auto-answers) | as production's policies say: refused by default | the same | allowed |
| Saved as | `production` | `production`, marked as a rehearsal | `development` |
| Counts | yes | no | no |
| Use it to | test the unit | check that everything is ready | work on the tests, or run without a bench |

The start of the output says which one you have. The real run names its phase, then each policy that is on and where it comes from: `built in` for a default, or the line in `testerkit.yaml` that turns it on:

```text
testerkit: phase 'production'
testerkit: requires require_limits (built in)
testerkit: requires require_uut_serial_number (built in)
testerkit: requires require_inputs (built in)
testerkit: requires require_committed_files (built in)
testerkit: requires require_all_steps (built in)
testerkit: requires require_real_hardware (built in)
testerkit: requires require_operator_answers (built in)
testerkit: requires require_calibration (testerkit.yaml:7)
```

The rehearsal has the same policies:

```text
testerkit: Rehearsal of production
testerkit: requires require_limits (built in)
...
```

With `--test-phase development` none are listed, because `development` has none unless you turn them on:

```text
testerkit: phase 'development'
```

A rehearsal powers the real instruments and the real unit. The only difference from the real run is that it's marked as a rehearsal, so it doesn't count.

What stops the real run stops the rehearsal too, such as a file that isn't committed or, if the phase requires calibration, an instrument past its date. If you don't give a serial number, you're asked for one, as in production.

## Development override

`--test-phase development` keeps the profile's limits and steps and drops production's policies. Use it while the tests are changing: the files don't have to be committed, the serial number can be missing, and instruments can be [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values.

`development` is the only phase you can switch a profile to.

Both `--rehearse` and this override are for one launch: type the flag, or set it in the [launch request](../runs/launch-requests.md), a start from the HTTP API or an AI tool. TesterKit refuses these two switches for `line` when they come from a file or an environment variable, because a setting left in place would stop later production runs from counting. A profile can still name `development` as its own phase.

`--rehearse` is an error together with `--test-phase development`, and when the run would be `development` anyway: there is no other phase to rehearse.

## Saved phase

A rehearsal is saved in the phase it rehearsed, and its column `run_rehearsal` is `true`. For every other run the column is empty. The column is set when the run starts, so a run that is still going or was stopped shows as a rehearsal too. A run with the development override is saved as `development`.

TesterKit's yield and other [metrics](../analysis/metrics.md) always leave rehearsals out, also when you filter for their phase. A rehearsal is not an attempt for first-pass yield. `development` runs are [left out](phases.md#results-by-phase) when the data you're looking at has another phase, unless you filter for `development`.

`testerkit show` and the run's page say `Rehearsal of production`. A list of runs shows `Rehearsal of production` in the phase column; a filter on `production` lists rehearsals too. The failure history of a rehearsal's reading compares it with the runs that count; other rehearsals are left out.

**Programs that read your results without TesterKit have to check `run_rehearsal` as well as the phase.** This applies to your own reads of the [run files](../reference/run-file.md) (Parquet), to [exported files](../reference/export-formats.md) (CSV, JSON, HDF5, TDMS) and to your own Grafana queries. In SQL, write `run_rehearsal IS NOT TRUE`; `NOT run_rehearsal` also drops every run where the column is empty.

The rehearsal stays on record under the unit's serial number. This matters for first-pass yield, the share of units that passed the first time they were tested. **Rehearsing a unit that fails until it passes, and then running it in the phase, hides its first failure from first-pass yield.**

## Launch form

The [launch form](../operator-ui/launch.md) in the operator UI has the same choices, in the field **Run as**:

- **The profile's phase** is the real run. The form starts with this choice.
- **Rehearsal (the phase's policies, does not count)** is `--rehearse`.
- **Development** is `--test-phase development`.

If nothing names a phase, the first choice runs as `development`, and a rehearsal doesn't start.

## Related pages

- [Set up a phase](set-up-a-phase.md): declare a phase, select it and see why a run was refused.
- [Launch](../operator-ui/launch.md): every field of the launch form.
- [Phases](phases.md): the stages of testing, and how results are kept apart.
