# Rehearsals

A rehearsal is a run that is held to the [policies](policies.md) of the [phase](phases.md) you or its profile names, but is saved as `development`. A phase is the stage of testing the product is in, and a policy is one thing it requires of every run. For example, you can rehearse `line`, the production [profile](profiles.md) of a power board, with a real board on the bench.
Every normal run with `line` is saved as production. A rehearsal lets you try the finished profile, under production's policies, before you use it for real.

A profile whose phase is `development` needs no rehearsal: its runs are already kept apart.

## Run comparison

The profile `line` asks for production. You can run it in different ways. `--rehearse` and `--test-phase development` are options you add to the `pytest` command:

```bash
pytest -v --test-profile line --uut-serial PB-0001 --rehearse
```

| | The real run | `--rehearse` | `--test-phase development` |
|---|---|---|---|
| Limits, steps and settings | the profile's | the profile's | the profile's |
| Production's policies | enforced | enforced | not used |
| [Mocks and auto-confirm](policies.md#mocks-and-auto-confirm) | refused | refused | allowed |
| Saved as | `production` | `development` | `development` |
| Use it to | test the unit | check that everything is ready | work on the tests, or run without a bench |

The start of the output says which one you have. The real run names its phase, then each policy that is on and where it comes from: `built in` for a default, or the line in `testerkit.yaml` that turns it on:

```text
testerkit: phase 'production'
testerkit: requires verify_limit_configured (built in)
testerkit: requires unit_serial_recorded (built in)
testerkit: requires required_inputs_recorded (built in)
testerkit: requires files_committed (built in)
testerkit: requires all_steps_selected (built in)
testerkit: requires instruments_in_calibration (testerkit.yaml:7)
```

The rehearsal has the same policies:

```text
testerkit: Rehearsal of production, saved as development
testerkit: requires verify_limit_configured (built in)
...
```

With `--test-phase development` none are listed, because `development` has none unless you turn them on:

```text
testerkit: phase 'development'
```

A rehearsal powers the real instruments and the real unit. The only difference from the real run is that it's saved as `development`.

What stops the real run stops the rehearsal too, such as a file that isn't committed or, if the phase requires calibration, an instrument past its date. If you don't give a serial number, you're asked for one, as in production.

## Development override

`--test-phase development` keeps the profile's limits and steps and drops production's policies. Use it while the tests are changing: the files don't have to be committed, the serial number can be missing, and instruments can be [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values.

`development` is the only phase you can switch a profile to.

Both `--rehearse` and this override are for one launch: type the flag, or set it in the [launch request](../runs/launch-requests.md), a start from the HTTP API or an AI tool. TesterKit refuses these two switches for `line` when they come from a file or an environment variable, because a setting left in place would save later production runs as `development`. A profile can still name `development` as its own phase.

`--rehearse` is an error together with `--test-phase development`, and when the run would be `development` anyway: there is no other phase to rehearse.

## Saved phase

A rehearsal and a run with the development override are both saved as `development`. Yield and most other [metrics](../analysis/metrics.md) [leave them out](phases.md#results-by-phase) when the data you're looking at includes measurements from another phase, unless you filter for `development`.

For a rehearsal, TesterKit also saves the phase it rehearsed. `testerkit show` and the run's page say `Rehearsal of production, saved as development`. A list of runs shows only `development`.

The rehearsal stays on record under the unit's serial number, but it isn't one of the unit's production runs. This matters for first-pass yield, the share of units that passed the first time they were tested, which TesterKit works out for each phase separately. If a board fails a rehearsal and then passes in production, production counts it as passed the first time. **Rehearsing until a unit passes hides its first failure from first-pass yield.**

## Launch form

The [launch form](../operator-ui/launch.md) in the operator UI has the same choices, in the field **Run as**:

- **The profile's phase** is the real run. The form starts with this choice.
- **Rehearsal (the phase's rules, saved as development)** is `--rehearse`. "Rules" here means the policies.
- **Development** is `--test-phase development`.

If nothing names a phase, the first choice runs as `development`, and a rehearsal doesn't start.

## Related pages

- [Set up a phase](set-up-a-phase.md): declare a phase, select it and see why a run was refused.
- [Launch](../operator-ui/launch.md): every field of the launch form.
- [Phases](phases.md): the stages of testing, and how results are kept apart.
