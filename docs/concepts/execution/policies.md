# Policies

A policy is something that must be true for a run to belong to a [phase](phases.md). For example: the unit's serial number is known.

Say a customer returns a board and you want its production results. If nobody recorded the serial number, you can't find them, and it's too late to ask. With the policy on, TesterKit asks before the test starts.

Each phase has its own policies. You turn them on and off by name in `testerkit.yaml`:

```yaml
# testerkit.yaml (under phases:)
phases:
  production:
    instruments_in_calibration: true
  characterization:
    verify_limit_configured: false
```

A policy you don't mention keeps its default. The policies belong to the project, so `production` means the same on every bench.

## The default policies

These five are on in every phase except `development`, where every policy is off until you turn it on.

### Unit serial recorded

`unit_serial_recorded`

The unit has a serial number, so you can find its results again. If you don't give one, you're asked for it. If nobody can answer, the run doesn't start.

Turn it off for a phase that tests units without serial numbers.

### Limits configured

`verify_limit_configured`

Every `verify` has a limit to judge the reading against. Without one it checks nothing, and a bad board would go through. A `verify` without a limit makes its step errored.

Turn it off while you're finding out what the limits should be, as in characterization. The same `verify` line then saves the reading as [done](outcomes.md), without judging it. Once you have limits, the test doesn't change.

### Required inputs recorded

`required_inputs_recorded`

Everything your project lists under [`required_inputs`](../../reference/configuration.md), such as a work order, has a value. A missing one is asked for. If nobody can answer, the run doesn't start.

Turn it off for a phase where those details don't apply.

### Files committed

`files_committed`

The test files are committed to git, so each result points to the exact version that made it. If somebody edits a test at the bench and never commits it, you can't get back to the version that judged those boards. If a file isn't committed, the run doesn't start.

Turn it off on a bench that doesn't use git.

### All steps selected

`all_steps_selected`

Nobody left a step out when starting the run. Say a board fails the current test. Someone runs it again without that step, and it passes: the record now shows a good board. With this policy on, the second run doesn't start, and the message names the missing step.

Turn it off for a phase where people often run one step alone.

## Policies you can turn on

These four are off in every phase, because they need something not every project has.

### Instruments in calibration

`instruments_in_calibration`

Every real instrument the run uses is [in calibration](../../how-to/execution/traceability.md). A meter that has drifted can pass a bad board. TesterKit has to connect to an instrument to learn which one it is, so this check comes later than the others, but still before the first step.

Turn it on when you keep calibration dates for your instruments.

### Fixture serial recorded

`fixture_serial_recorded`

A fixture marked `serialized: true` has a serial number. If one of three fixtures has a worn pin, you can then see which boards went through it. A missing number is asked for. If nobody can answer, the run doesn't start.

Turn it on when you have more than one copy of a fixture.

### Measurements linked to spec

`measurements_linked_to_spec`

Every reading names a characteristic or a pin of the part, so you can say which line of the datasheet it proves. A reading that names neither fails its step.

Turn it on for validation. It needs a part; without one, the run doesn't start.

### Bands covered

`bands_covered`

The station's instruments are specified for every condition in the part's spec. If the spec goes up to 85 °C and your meter is specified only up to 55 °C, the run doesn't start.

Turn it on when you need to show that your readings can be trusted at every condition. It needs a part too. If a condition has different names in the two files, TesterKit can't compare them and warns you instead.

## What you can't turn off

Outside `development`, a run never uses [simulated instruments](../../how-to/configuration/mock-mode.md), or automatic answers to the [questions a test asks the operator](../../how-to/execution/operator-prompts.md). A made-up reading or answer says nothing about the unit.

## Next

- [Set up a phase](../../how-to/execution/set-up-a-phase.md): turn policies on and off, and rehearse a run to see whether it meets them.
- [Phases](phases.md): the stages of testing, and why each run has one.
