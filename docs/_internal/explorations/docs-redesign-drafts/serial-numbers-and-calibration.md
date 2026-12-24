# Serial numbers and calibration

A reading is only [as good as the meter behind it](../fundamentals/how-far-to-trust-a-result.md#is-the-meter-good-enough-for-this-limit). TesterKit checks that the right instrument is connected, warns when its calibration runs out, and saves both facts with every run.

When a customer asks two years later which meter tested their unit, [the run has the answer](../run-and-operate/traceability.md#one-bad-meter).

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter.

Three kinds of file describe an instrument:

| Folder | Describes | Holds |
|---|---|---|
| `instruments/` | the model | maker, model, driver |
| `stations/` | a place on this bench | the address, and which model belongs there |
| `assets/` | one physical instrument | its serial number and calibration date |

## Catch the wrong instrument

Someone borrows the meter and puts another back at the same address. Your tests would run on it without complaint.

When TesterKit connects, it compares the model the instrument reports with the one in its `instruments/` file. If they differ, the run stops before the first step, in every [phase](../fundamentals/phases.md), `development` included. Only the instruments the run uses are checked:

```text
dmm: the instrument at 'TCPIP::192.168.1.100::INSTR' is not the one the role
declares (model: expected 'DMM-9', found 'DMM-1').
```

A second meter of the same model passes this check. To insist on one particular meter, add its serial number to its entry in the [station file](stations.md):

```yaml
  dmm:
    definition: tutorial_dmm
    serial_number: "DMM001"
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

Your driver has to report these. TesterKit reads `manufacturer`, `model` and `serial` from it. If there's no `manufacturer`, it sends the standard identity question, `*IDN?`, through the driver's `query` method.

> **An instrument that can't say who it is only gets a warning,** even in production. TesterKit then trusts the serial number you wrote, and its calibration date with it. Make sure your driver reports both.

## Record a calibration

A date in the future doesn't prove that the meter is right: see [what calibration tells you](../fundamentals/how-far-to-trust-a-result.md#what-calibration-tells-you). The due date belongs to one physical meter, not to a model or a bench. Give each meter a file in `assets/`:

```yaml
# assets/bench_dmm.yaml
instrument: tutorial_dmm
serial_number: "DMM001"
cal_due: 2027-12-01
cal_certificate: CAL-2026-1234
```

TesterKit finds it by the serial number the meter reports. Move the meter to another bench and its calibration goes with it.

When it comes back from the calibration lab, enter the new date:

```bash
testerkit asset cal bench_dmm --due 2028-01-15 --cert CAL-2026-1234
```

This changes the file in `assets/`, so commit it. A production run doesn't start with an uncommitted change. `testerkit asset list` shows all your assets, and `testerkit asset show bench_dmm` shows how many days are left.

## Stop a run when it has run out

By default an overdue instrument only gives a warning:

```text
ConfigWarning: dmm: calibration past due (2026-06-01)
```

To stop the run, turn the rule on for each phase where it matters:

```yaml
# testerkit.yaml
phases:
  production:
    instruments_in_calibration: true
```

The other rules of the phase stay as they are. [Phases](../fundamentals/phases.md#the-rules-you-can-change) lists them.

```text
requirement 'instruments_in_calibration' (testerkit.yaml:7): instruments are not in calibration:
  dmm: calibration past due (2026-06-01)
  Fix: record a calibration due date for each (an asset file; a date the driver reports is not a record),
  pin or report its serial, or set `instruments_in_calibration: false` under phases.production in testerkit.yaml
```

No step ran.

| The date is | Rule off | Rule on |
|---|---|---|
| 30 days away or more | Nothing | Nothing |
| Less than 30 days away | A warning | A warning |
| Past | A warning, and the run goes on | No step runs |
| Not recorded | A warning, and the run goes on | No step runs |

The rule is off unless you turn it on, because a new bench has no calibration dates yet.

This check comes later than the phase's other checks. TesterKit has to connect to an instrument to learn which one it is, so an overdue meter isn't in the list of problems you get at launch. It still stops the run before the first step.

## See which instrument was used

The run saves the model, serial number and calibration date of every instrument it used. A [report](../analyze-results/export-results.md#a-report) lists them:

```bash
testerkit show <run_id> -f html
```

```text
Instruments
Role   Manufacturer   Model   Serial number   Cal Due
dmm    Tutorial       DMM-1   DMM001          2027-12-01
psu    Tutorial       PSU-1   PSU001          2027-12-01
```

The PDF report has the same table, and `-f json` gives it to a program. The run's page and plain `testerkit show` don't list them yet.

## Good to know

- **Put the serial number in quotes.** Without them, YAML reads `0123` as the number 83 and the run stops.
- **A [mock](../build-tests/mock-instruments.md) is never checked.** It has no serial number and no calibration. A run with one doesn't start outside `development`.
- **`no calibration record` means the serial number has no file in `assets/`.** Often a different meter of the same model is connected.
- **The maker isn't compared,** only the model and serial number. Makers change their names.
- **The date is checked when the run starts.** A result from last month keeps the date that applied then.
