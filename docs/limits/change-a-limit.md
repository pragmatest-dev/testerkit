# Change a limit

You change a limit or a spec, check the new one, and find the boards that were judged by the old one. You need to know where the limit is written; see [Trace a limit](trace-a-limit.md).

The example is the [`05-part-spec` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/05-part-spec) with a profile added. Its instruments are [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values.

## Place of change

| To change | Edit |
|---|---|
| the specification, for every limit linked to it | the value in the [part](../parts/parts.md) |
| the limit in a test's code | the `verify` call, or the [marker](../configuration/settings-on-a-test.md#marker-form) above the test |
| the limit of one step | the step in the [sequence](../sequences/sequences.md) |
| the limit of every step that takes the reading | the top of the sequence |
| the limit of a step in one situation, such as production | the [profile](../profiles/profiles.md) |

**A limit in a file applies over one in the test's code.** A profile's limit applies over the sequence's. If both state one, a change in the sequence has no effect on runs with that profile.

Here the profile changes from 1 % to 0.2 %:

```yaml
# profiles/tight.yaml
sequence: rail   # sequences/rail.yaml
steps:
  rail_within_spec:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 0.2}
```

## Check

Run `testerkit validate` to check the files. Then test a board, and print the run with `testerkit show <run_id>`. The mock multimeter always reads 3.31 V.

Board SN001, before the change:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.267 to 3.333
```

Board SN002, after the change:

```text
Measurements:
  v_rail: 3.31 V [failed]  limit 3.2934 to 3.3066
```

If the limit is still the old one, a place that comes first in the [order](trace-a-limit.md#order-of-places) states it, or the name is misspelled.

After a change in the part, check all steps that link to the characteristic. With `nominal: 3.35` for `rail_3v3`, the limits at 2 % move to 3.283 to 3.417, and the one in `tight` to 3.3433 to 3.3567. Then change it back.

If the phase requires [committed files](../profiles/policies.md#committed-test-files), commit the change before the run.

## Old results

**A new limit doesn't judge old results again.** SN001 stays `passed`, and its reading keeps the limit 3.267 to 3.333, although 3.31 V would fail now.

To find the boards judged by the old limit, open the [Measurements screen](../operator-ui/measurements.md) and choose the measurement. It opens on the last 90 days; for older runs, set **Since**. The table has a row for each limit, here with the columns that matter. `n` is the number of readings:

| Group | n | Failed | Limits |
|---|---|---|---|
| failed | 1 | 1 | 3.2934 … 3.3066 |
| passed | 1 | 0 | 3.267 … 3.333 |

Click the row with the old limit, then **All days**. The raw values are listed with the serial number of each board, the unit under test (UUT):

| UUT | Value | Outcome |
|---|---|---|
| SN001 | 3.31 | passed |

Compare the values with the new limit yourself. A click on a line opens its run. If a board has to meet the new limit, test it again.

Results from before and after the change were judged differently, so a change in yield can come from the limit. See [Comparable results](../analysis/comparable-results.md).

## Related pages

- [Trace a limit](trace-a-limit.md): find where a limit was written, also for an old run.
- [Run configuration](../data/run-configuration.md): the files and settings saved with each run.
