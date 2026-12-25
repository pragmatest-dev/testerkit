# Policies

A policy is something a [phase](phases.md) requires of every run. For example, production can require that the unit's serial number is known.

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

`production` and `characterization` are only example names: any phase can have any of these policies. One you don't mention keeps its default. The policies belong to the project, so a phase means the same on every bench.

## Default policies

A phase you add starts with these on. `development` starts with none, so you can try things freely.

### Unit serial number

`unit_serial_recorded`

The unit has a serial number, so you can find its results again. If you don't give one, you're asked for it. If nobody can answer, the run doesn't start.

Turn it off for a phase that tests units without serial numbers.

### Required limits

`verify_limit_configured`

Every `verify` has a limit to judge the reading against. Without one it checks nothing, and a bad board would go through. A `verify` without a limit makes its step errored.

Turn it off while you're finding out what the limits should be. For instance, when you're characterizing boards you might not require limits. The same `verify` line then saves the reading as [done](outcomes.md), without judging it. Once you have limits, the test doesn't change.

### Required inputs

`required_inputs_recorded`

Everything your project lists under [`required_inputs`](../../reference/configuration.md) has a value. Say you list the work order. When a bad batch of capacitors turns up, you can find every board built on the same order. A missing value is asked for. If nobody can answer, the run doesn't start.

Turn it off for a phase where those details don't apply.

### Committed test files

`files_committed`

The test files are committed to git, so each result points to the exact version that made it. If somebody edits a test at the bench and never commits it, you can't get back to the version that judged those boards. If a file isn't committed, the run doesn't start.

Turn it off on a bench that doesn't use git.

### Complete step selection

`all_steps_selected`

Nobody left a step out when starting the run. Say a board fails the current test. Someone runs it again without that step, and it passes: the record now shows a good board. With this policy on, the second run doesn't start, and the message names the missing step.

Turn it off for a phase where people often run one step alone.

## Optional policies

These start off, because they need something not every project has.

### Instrument calibration

`instruments_in_calibration`

Every real instrument the run uses is [in calibration](../../how-to/execution/traceability.md). A meter that has drifted can pass a bad board. TesterKit has to connect to an instrument to learn which one it is, so this check comes later than the others, but still before the first step.

Turn it on when you keep calibration dates for your instruments.

### Fixture serial number

`fixture_serial_recorded`

A fixture marked `serialized: true` has a serial number. If one of three fixtures has a worn pin, you can then see which boards went through it. A missing number is asked for. If nobody can answer, the run doesn't start.

Turn it on when you have more than one copy of a fixture.

### Spec traceability

`measurements_linked_to_spec`

Every reading names a characteristic or a pin of the part, so you can say which line of the datasheet it proves. A reading that names neither fails its step.

Turn it on when you have to show that a design meets its datasheet. It needs a part; without one, the run doesn't start.

### Instrument coverage of the spec

`bands_covered`

An instrument's accuracy depends on the conditions, so its datasheet gives it in bands: one accuracy from 45 Hz to 10 kHz, for example, and another above that. This policy checks that the station's instruments have a band, or a general figure, for every condition in the part's spec. If the part is specified at 100 kHz and your meter's bands stop at 10 kHz, nobody can say how good that reading is, so the run doesn't start.

Turn it on when you need to show that your readings can be trusted at every condition. It needs a part too. If a condition has different names in the two files, TesterKit can't compare them and warns you instead.

## Mock and auto-confirm restrictions

Outside `development`, a run never uses mocks, which are [simulated instruments](../../how-to/configuration/mock-mode.md), or auto-confirm: automatic answers to the [questions a test asks the operator](../../how-to/execution/operator-prompts.md). A made-up reading or answer says nothing about the unit.

## Related pages

- [Set up a phase](../../how-to/execution/set-up-a-phase.md): turn policies on and off, and rehearse a run to see whether it meets them.
- [Phases](phases.md): the stages of testing, and why each run has one.
