# Find a run

At the end you have found a [run](../runs/runs.md), the saved results of testing one unit once, and know which step and reading decided its outcome. You need a project with saved runs. The runs below are of a 3.3 V power board, tested without real instruments.

## Search

List the runs that failed in the last day:

```bash
testerkit runs --outcome failed --since 1d
```

```text
Run ID         Started                    UUT Serial  Project      Station  Outcome  Phase
------------------------------------------------------------------------------------------------
39cf2c0e-0a24  2026-12-25T22:45:33-0700   SN008       power-board  bench_1  failed   development
```

UUT is the unit under test. Without options, `testerkit runs` lists the latest 20; `--limit` changes that. You can also filter by serial number, part number, lot, station and phase. `testerkit runs --help` lists the options.

In the operator UI, which `testerkit serve` starts, the [Results screen](../operator-ui/results.md) lists all runs, newest first. Click one to open its page. The screen has no search field, so use the command to look for one serial number.

**Any start of the ID that only one run has is enough.** If several runs share it, you get an error that names two of them:

```text
Error: Run id '3' is ambiguous: more than one run starts with it, such as 39cf2c0e-0a24-4f72-96ae-12d14559e638 and 3ebf4636-4c54-4037-b8da-b76f05775c5a. Give more characters.
```

## Run summary

```bash
testerkit show 39cf2c0e
```

```text
Test Run: 39cf2c0e-0a24-4f72-96ae-12d14559e638
  UUT Serial: SN008
  Station: bench_1
  Outcome: failed
  Phase: development
  Started: 2026-12-25T22:45:33-0700
  Ended:   2026-12-25T22:45:33-0700
  Steps: 3
  Measurements: 5 (1 failed)

Step Results:
   0. rail_across_input: failed (3 measurements)
   1. ripple: passed (1 measurements)
   2. idle_current: passed (1 measurements)

Measurements:
  v_rail: 3.17 V [failed]  limit 3.2 to 3.4  at vin=4.5
  v_rail: 3.305 V [passed]  limit 3.2 to 3.4  at vin=5
  v_rail: 3.312 V [passed]  limit 3.2 to 3.4  at vin=5.5
  ripple: 32.4 mV [passed]  limit <= 50
  i_idle: 12.1 mA [passed]  limit <= 15
```

Start with `Outcome`. `failed` means that a reading was outside its limit, an `assert` was false or the test called `pytest.fail()`, `errored` that something else went wrong, such as an instrument that didn't reply. [Outcomes](../runs/outcomes.md) describes them all.

## Steps

Look for the first step whose last attempt didn't pass. An errored step has its reason on the next line, except when a later value of its sweep passed. This is a run of another unit:

```text
Step Results:
   0. rail_across_input: passed (3 measurements)
   1. ripple: errored
      TimeoutError: no reply from the DMM
   1. ripple: errored
      TimeoutError: no reply from the DMM
   2. idle_current: not_started
      run stopped after `ripple` errored (on_error: stop)
```

`ripple` is listed twice because a [retry](../tests/retries.md) repeated it. `not_started` means that the unit wasn't tested for that step.

On the [run page](../operator-ui/run-page.md), the **Steps** tab has the same list, with the reason under **Message**.

## Measurements

Each line has the reading, its outcome, its limit and the conditions it was taken under. In the first run, `v_rail` was 0.03 V under its low limit, and only at an input of 4.5 V.

The **Measurements** tab lists the readings and limits without the conditions.

## Unfinished runs

A run that hasn't ended is listed as `RUNNING`. `testerkit show` gives its outcome as `running`, and already prints its finished steps, `running` for the one that is running, and `not_started` for those still to come. On the run page, those have no status until the run ends.

A run whose process was killed also stays `RUNNING` until TesterKit [saves it as `aborted`](../runs/runs.md#run-end).

If the run isn't listed at all, it may have been [refused at the start](../runs/runs.md#refused-start), or its file [can't be read](../data/refused-runs.md). `testerkit runs --refused` lists the second kind with the reason.

## Related pages

- [Failed units](failed-units.md): what to do next with a unit that failed.
- [Trace a unit](../data/trace-a-unit.md): all runs of one unit.
- [Compare two runs](compare-runs.md): put a failed run beside a good one.
