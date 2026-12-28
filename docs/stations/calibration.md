# Calibration

A calibration record says when an instrument was last calibrated and when it is due again, for example 30 November 2027. TesterKit compares the due date with today's date whenever a run connects the instrument.

After the due date, the instrument's accuracy is no longer confirmed, and neither are the readings made with it. TesterKit warns you, or doesn't start the run, and saves the dates with the results.

## Calibration record

The record is part of the instrument's [asset](assets.md), the file for one physical item:

```yaml
# assets/keysight_technologies_34461a_MY53000001.yaml
instrument: keysight_technologies_34461a
serial_number: MY53000001
cal_due: 2027-11-30
cal_last: 2026-11-30
cal_certificate: "CAL-2026-114"
cal_lab: "City Calibration"
```

| Setting | What it is |
|---|---|
| `cal_due` | the date the next calibration is due |
| `cal_last` | the date of the last one |
| `cal_certificate` | the certificate's number |
| `cal_lab` | who calibrated it |

All are optional. Only `cal_due` is judged; the others are saved for your information.

The run finds this file by the serial number the instrument reports. [Asset lookup](assets.md#asset-lookup) says what to do for an instrument that reports none.

A [fixture](../fixtures/fixtures.md) asset can have the same settings. `testerkit asset show` prints them, but a run doesn't check them or save them.

## Date sources

Some instruments keep their own due date. If your [driver](drivers.md) offers it as `cal_due`, as a date or as text such as `2027-11-30`, TesterKit reads it. A driver without `cal_due` is fine; nothing else is asked of it.

The two sources are used differently:

- **The run saves the driver's date**, if there is one, and the asset's otherwise.
- **Only the asset's date is judged.** With a driver's date alone, the instrument has no calibration record.

If both exist and differ, that is a problem too, because one of them is wrong.

## Warning

A run warns about each real instrument it connects that has one of these problems. This is the meter above before its calibration of 30 November 2026 was entered:

```text
ConfigWarning: dmm: calibration past due (2026-11-30)
```

| Message | Meaning |
|---|---|
| `calibration past due (2026-11-30)` | `cal_due` was before today; on the day itself the instrument still counts as in calibration |
| `no calibration record` | no asset was found, for example because no serial number is known, or it has no `cal_due` |
| `instrument-reported date 2027-12-31 conflicts with the record 2027-01-10` | the driver and the asset differ |
| `calibration due soon (2027-01-10, 15 days remaining)` | fewer than 30 days are left |
| `identity_source: none (no serial reported or pinned)` | the instrument doesn't report who it is, and the station file gives no serial number |

The warning is in pytest's summary at the end, and is [saved with the run](../data/events.md#warnings), so `testerkit show` and the run page have it too. It doesn't change the outcome: the run continues, and its tests can pass.

"Today" is the date in UTC, so near midnight it can differ from the date at your bench.

[Mocks](mocks.md) are never judged.

## Phase policy

To stop such a run, turn on `instruments_in_calibration` for a [phase](../profiles/phases.md). It is one of the phase's [policies](../profiles/policies.md#instrument-calibration), the things the phase requires of every run, and it is off by default in every phase. In this example, the phase `production` turns it on:

```yaml
# testerkit.yaml (under phases:)
production:
  instruments_in_calibration: true
```

A run in that phase then doesn't start. The message also says how to fix it, left out here:

```text
ERROR: testerkit.yaml:5: requirement 'instruments_in_calibration' (testerkit.yaml:5): instruments are not in calibration:
  dmm: calibration past due (2026-11-30)
```

Every problem in the table except "due soon" stops the run.

The policy judges the instruments the run uses. One that is on the bench, but that no selected test needs, doesn't stop it.

**An instrument that a test asks for only while it runs isn't stopped.** With TesterKit's fixture `instrument`, as in `instrument("dmm")`, a run in a phase that turns on `instruments_in_calibration` gives the warning and can pass with a multimeter past its date. Take the instrument as an argument, `def test_rail(verify, dmm)`, and it is checked before the first test.

## Calibration in results

Each run saves the calibration of its instruments as it was at that time, so a later change of the asset doesn't change old results. `testerkit show <run id> -f json` writes a report file with an entry for each instrument. These are some of its fields:

```json
{
  "role": "dmm",
  "serial_number": "MY53000001",
  "cal_due": "2027-11-30",
  "cal_last": "2026-11-30",
  "cal_certificate": "CAL-2026-114",
  "cal_lab": "City Calibration",
  "cal_source": "config"
}
```

`cal_source` says where the due date came from: `config` is the asset, `reported` the driver, and `none` means there is no date. An asset with other calibration entries but no `cal_due` also gives `config`.

## Related pages

- [Track calibration](track-calibration.md): enter the dates and require them.
- [Policies](../profiles/policies.md): what else a phase can require.
- [Traceability](../data/traceability.md): from a reading back to its instrument.
