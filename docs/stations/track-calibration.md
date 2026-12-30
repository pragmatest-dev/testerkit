# Track calibration

At the end, each instrument has its calibration dates, and a run in a phase that turns on `instruments_in_calibration` doesn't start if an instrument its tests take as an argument is past its date, and stops if a test asks for such an instrument while it runs. You need a [station file](set-up-a-station.md) whose roles have a `definition`. [Calibration](calibration.md) explains how the dates are used.

The output on this page comes from two stand-in driver classes. On your bench, `testerkit station check` and `pytest` contact the real instruments.

## Asset record

Each instrument needs an [asset](assets.md), a file for one physical item. `testerkit station setup` writes it when you [answer its question about calibration](set-up-a-station.md#scan). To add one by hand, create the file:

```yaml
# assets/keysight_technologies_34461a_MY53000001.yaml
instrument: keysight_technologies_34461a
serial_number: MY53000001
```

`instrument` is the `definition` of the role in the station file. `serial_number` is the one the instrument reports. If it reports none, write the same text as `serial_number` on the role.

`testerkit validate` checks the file without contacting an instrument.

## Update command

After each calibration, enter the dates from the certificate:

```bash
testerkit asset cal keysight_technologies_34461a_MY53000001 --due 2027-11-30 --last 2026-11-30 --cert CAL-2026-114 --lab "City Calibration"
```

```text
Updated calibration for keysight_technologies_34461a_MY53000001
```

The name is the file's, without `.yaml`. The serial number works too, if only one asset has it. `testerkit asset list` prints both. Write dates as year-month-day. An option you leave out keeps its old value, so give all four each time.

The command changes the YAML file. If git tracks the file, the command names it and tells you to commit it. You can also edit it yourself.

```bash
testerkit asset show MY53000001
```

```text
Asset: keysight_technologies_34461a_MY53000001
----------------------------------------
Instrument: keysight_technologies_34461a
Serial: MY53000001

Calibration:
  Due date: 2027-11-30 (339 days remaining)
  Last cal: 2026-11-30
  Certificate: CAL-2026-114
  Lab: City Calibration
```

## Policy

Without a policy, an instrument past its date gives only a warning. Turn on the check for the [phase](../profiles/set-up-a-phase.md) that needs it, here one called `production`:

```yaml
# testerkit.yaml (under phases:)
production:
  instruments_in_calibration: true
```

By default, every phase except `development` also requires that the project's files are committed to git, so commit the changed asset.

## Calibration check

`testerkit station check` connects each instrument and finds its asset. Run it while no test is running:

```bash
testerkit station check
```

```text
station: bench_01 (hostname bench-pc-1)
  psu: reachable; identity reported; calibration config, due 2027-06-30 (186 days)
  dmm: reachable; identity reported; calibration config, due 2027-11-30 (339 days)
```

`calibration config` means the date is from the asset. If you see `calibration none`, compare the asset's `instrument` and `serial_number` with the role's `definition` and the number the instrument reports.

Then start a run in the phase. `rail` is a sequence in this project, and `PB-0001` is the board's serial number:

```bash
pytest -v --sequence rail --test-phase production --uut-serial-number PB-0001
```

```text
testerkit: requires instruments_in_calibration (testerkit.yaml:5)
...
sequences/rail.yaml::rail PASSED                                         [100%]
```

Before the multimeter's new dates were entered, the same command started no test:

```text
ERROR: testerkit.yaml:5: requirement 'instruments_in_calibration' (testerkit.yaml:5): instruments are not in calibration:
  dmm: calibration past due (2026-11-30)
```

A test that gets its instrument with TesterKit's fixture `instrument`, as in `instrument("dmm")`, [is checked at that line](calibration.md#phase-policy): the step is errored and the run stops.

## Related pages

- [Set up a phase](../profiles/set-up-a-phase.md): choose what else a phase requires.
- [Set up a station](set-up-a-station.md): the files these assets belong to.
- [Assets](assets.md): how a run finds the file.
