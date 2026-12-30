# Policies

A policy is one thing a [phase](phases.md) requires of every run. For example, production can require that the unit's serial number is known.

TesterKit checks a policy as early as it can, in most cases before the test starts. Some conditions can't be corrected afterwards: a serial number that wasn't recorded can't be added by looking at the results.

Each phase has its own policies. You turn them on and off by name in [`testerkit.yaml`](../reference/project-file.md), the project's settings file:

```yaml
# testerkit.yaml
name: power_board
phases:
  production:
    require_calibration: true
  characterization:
    require_limits: false
```

`production` and `characterization` are only example names: any phase can have any of these policies. One you don't mention keeps its default. The policies belong to the project, so a phase means the same on every bench.

## Default policies

A phase you add starts with these on. `development` starts with none.

Each entry begins with what must be true of the run. If a value is missing that you can be asked for, the run waits for your answer. With an empty answer, or when the `CI` environment variable is set, it doesn't start. `development` never asks for serial numbers: if you turn on a policy that needs one, give the number when you start the run.

### Unit serial number

`require_uut_serial_number`

The unit has a serial number, so you can find its results again. If you don't give one and the unit doesn't report its own, you're asked for it.

Turn it off for a phase that tests units without serial numbers.

### Required limits

`require_limits`

Every `verify` has a [limit](../limits/limits.md). `verify` is the function TesterKit gives a test to judge a reading; without a limit it checks nothing. A `verify` without a limit makes its step, the test it is in, [errored](../runs/outcomes.md), unless you removed the limit on purpose with `null`.

Turn it off while you're finding out what the limits should be. For instance, when you're characterizing boards you might not require limits. The same `verify` line then saves the reading as done, without judging it. Once you have limits, the test doesn't change.

### Required inputs

`require_inputs`

Each [required input](../runs/required-inputs.md) has a value. These are details your project wants to know at the start of a run, listed under `required_inputs`. With the work order, for example, you can look up later which order a unit was tested under.

Turn it off for a phase where those details don't apply.

### Committed test files

`require_committed_files`

The files the run uses are committed to git, so each result points to the exact version that made it. That includes the tests, the drivers and the YAML files, such as sequences with their limits. If one of them isn't in git, or any file in git has uncommitted changes, the run doesn't start.

Turn it off if your project doesn't use git.

### Step selection

`require_all_steps`

No step of the [sequence](../sequences/sequences.md), the list of tests to run, was left out when starting the run. Otherwise a unit that failed one step could be run again without it and pass. If a step is left out, the run doesn't start, and the message names the step. A step that the sequence or profile skips doesn't count.

Turn it off for a phase where you run single steps.

## Optional policies

These start off, because they need something not every project has.

### Instrument calibration

`require_calibration`

Every real instrument the run uses is [in calibration](../stations/calibration.md). A reading from an instrument that is out of calibration can't be relied on. If its calibration is past due or not recorded, or TesterKit can't tell which instrument it is, the run doesn't start. An instrument that a test asks for only while it runs, with `instrument("dmm")`, is checked at that line: the step is errored before the test gets the instrument, and the run stops.

Turn it on when you keep calibration dates for your instruments.

### Fixture serial number

`require_fixture_serial_number`

The [test fixture](../fixtures/fixtures.md), the hardware that connects the unit to the instruments, has a serial number. The results then show which copy of it each unit was tested on. This applies to fixtures with `serialized: true` in their [fixture file](../reference/fixture-file.md).

Turn it on when you have more than one copy of a fixture.

### Spec traceability

`require_characteristics`

Every reading names a [characteristic](../parts/characteristics.md), such as the output voltage, so you can say which line of the datasheet it proves. Characteristics are defined in the [part](../parts/parts.md), the file that describes your product. A reading names one with its limit, or the test does. A reading that names none makes its step [failed](../runs/outcomes.md), also when it names a [pin](../parts/pins.md): several characteristics, such as voltage and ripple, can share a pin.

Turn it on when you have to show that a design meets its datasheet. If no part is selected, the run doesn't start.

### Instrument coverage

`require_band_coverage`

An instrument's accuracy depends on the conditions, so its datasheet gives it in bands: one accuracy from 45 Hz to 10 kHz, for example, and another above that. This policy compares the bands in the [instrument definition](../stations/instrument-definitions.md) with the `conditions` of the part's characteristics. If a characteristic is specified at 100 kHz and your meter's bands stop at 10 kHz, the accuracy of that reading isn't known, so the run doesn't start.

Some gaps aren't found:

- A characteristic that none of the station's instruments can measure isn't reported.
- A general range, accuracy or resolution for the signal counts for every condition.
- Conditions in the characteristic's own `bands` aren't compared.
- Of a range, such as 1 to 15 kHz, only the middle is compared.
- If a condition has different names in the part file and the instrument definition, you get a warning and the run starts.

Turn it on when your instrument definitions give accuracy in bands. If no part is selected, the run doesn't start.

## Mocks and auto answers

[Mocks](../stations/mocks.md) take the place of drivers and return the values you gave them. Auto answers answer the [questions a test asks the operator](../tests/prompts.md). A made-up reading or answer says nothing about the unit.

If you ask for either one outside `development`, the run doesn't start. This isn't a policy, so you can't turn it off. A mocked instrument that a test asks for only while it runs stops the run at that step.

## Related pages

- [Set up a phase](set-up-a-phase.md): declare a phase and turn its policies on and off.
- [Rehearsals](rehearsals.md): check whether a run meets the policies, with a run that doesn't count.
- [Phases](phases.md): the stages of testing, and why each run has one.
