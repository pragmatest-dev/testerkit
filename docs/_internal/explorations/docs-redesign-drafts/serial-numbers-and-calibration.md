# Serial numbers and calibration

A reading is only as good as the meter behind it. TesterKit checks that the right instrument is connected, warns when its calibration runs out, and saves both facts with every run.

When a customer asks two years later which meter tested their unit, the run has the answer.

## Catch the wrong instrument

Someone borrows the meter and puts another back at the same address. Your tests would run on it without complaint.

When TesterKit connects, it compares the model the instrument reports with the one in its `instruments/` file. If they differ, the run stops before the first step:

```text
dmm: the instrument at 'TCPIP::192.168.1.100::INSTR' is not the one the role
declares (model: expected 'DMM-9', found 'DMM-1').
```

To insist on one particular meter, add its serial number to its entry in the [station file](stations.md):

```yaml
  dmm:
    definition: tutorial_dmm
    serial_number: "DMM001"
    resource_name: "TCPIP::192.168.1.100::INSTR"
```

Your driver has to report these. TesterKit reads `manufacturer`, `model` and `serial` from it. If there's no `manufacturer`, it sends the standard identity question, `*IDN?`, through the driver's `query` method.

> **An instrument that can't say who it is only gets a warning,** even in production. TesterKit then trusts the serial number you wrote, and its calibration date with it. Make sure your driver reports both.

## Record a calibration

The due date belongs to one physical meter, not to a model or a bench. Give each meter a file in `assets/`:

```yaml
# assets/bench_dmm.yaml
instrument: tutorial_dmm
serial_number: "DMM001"
cal_due: 2027-12-01
cal_certificate: CAL-2026-1234
```

TesterKit finds it by the serial number the meter reports. Move the meter to another bench and its calibration goes with it.

## See what happens when it runs out

| The date is | In development | In production, with `instruments_in_calibration` |
|---|---|---|
| More than 30 days away | Nothing | Nothing |
| Less than 30 days away | A warning | A warning |
| Past | A warning, and the run goes on | The run doesn't start |
| Not recorded | A warning, and the run goes on | The run doesn't start |

The last column only applies if you ask for it in `testerkit.yaml`:

```yaml
phases:
  production:
    require:
      - instruments_in_calibration
```

This replaces the built-in list for production, so include the other requirements you rely on. [Production runs](../run-and-operate/production-runs.md) lists them.

## Good to know

- **Put the serial number in quotes.** Without them, YAML reads `0123` as the number 83 and the run stops.
- **A [mock](mock-instruments.md) is never checked.** It has no serial number and no calibration, and a production run doesn't object.
- **Commit your work first.** With uncommitted changes, a production run is saved as `development`, and an overdue meter only gets a warning.
- **The date is checked when the run starts.** A result from last month keeps the date that applied then.
