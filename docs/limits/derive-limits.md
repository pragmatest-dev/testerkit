# Derive limits from a part

You link the limit of a 3.3 V rail to the part, so that the limit follows the specification. You need a [sequence](../sequences/sequences.md) with a step that measures the rail, and to know what a [spec limit](spec-limits.md) is.

The files are from the [`05-part-spec` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/05-part-spec), shortened here. `mock_instruments: true` in its `testerkit.yaml` and `--mock-instruments` in its `pytest.ini` replace the instruments with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values; the rail always reads 3.31 V. Work in a copy. For a real bench, remove both settings and put your own drivers and addresses in `conftest.py`.

## Characteristic

Find the rail in the part file, or [add it](../parts/describe-a-part.md):

```yaml
# parts/buck_3v3.yaml
part_number: DEMO-BUCK-3V3
name: Demo 3.3 V Buck Converter
pins:
  TP_VOUT: {designator: TP2, net: VOUT_3V3, type: signal}
characteristics:
  rail_3v3:
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands:
      - nominal: 3.3
```

The name to link to is `rail_3v3`.

If `parts/` has one file, a run uses it. If it has several, choose one by its `part_number`:

```bash
pytest --uut-part-number DEMO-BUCK-3V3
```

If you choose none, the run doesn't start. In a phase other than `development`, you are asked for the number first, except when `CI` is set.

## Linked limit

In the step, replace numbers such as `{low: 3.2, high: 3.4, unit: V}` with the name and a [tolerance](tolerances.md):

```yaml
# sequences/rail.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      rail_3v3: {tolerance_pct: 2}
```

**The example's own tests leave the supply on.** Add the fixture `powered_psu` from [Set a limit](set-a-limit.md#safe-exit) to `conftest.py`: it sets a current limit, waits for the rail and switches the supply off. Then replace the test file, and keep only the step above in the sequence:

```python
# tests/test_rail.py
def test_rail_within_spec(verify, powered_psu, dmm) -> None:
    """Check the 3.3 V rail with 5 V at the input."""
    verify("rail_3v3", dmm.measure_dc_voltage())
```

The step's limit replaces a `limit=` in the `verify` call, so the number in the test no longer applies. A limit that depends on an earlier reading comes from a [limit function](limit-functions.md#earlier-readings), not from a calculation in the call.

Don't leave the tolerance out here. Without one, the band itself is the limit: its `low` and `high`, or `nominal` ± `accuracy`. This band has only `nominal`, so the reading [isn't judged](limits.md#unjudged-readings).

## Marker form

Without a sequence, write the same link above the test. It also applies to a step that states no limit. The `verify` call must have no `limit=`, because [that one applies over the marker](../configuration/setting-precedence.md):

```python
# tests/test_rail.py
import pytest


@pytest.mark.testerkit_limits(rail_3v3={"tolerance_pct": 2})
def test_rail_within_spec(verify, powered_psu, dmm) -> None:
    """Check the 3.3 V rail with 5 V at the input."""
    verify("rail_3v3", dmm.measure_dc_voltage())
```

## Check

Run `pytest --sequence rail` (for a marker without a sequence, `pytest`), copy the run's id from `testerkit runs`, and print the run with `testerkit show <run_id>`:

```text
Measurements:
  rail_3v3: 3.31 V [passed]  limit 3.234 to 3.366
```

To see that it follows the part, change `nominal` to 3.35 and run again: the limit is now 3.283 to 3.417. Then change it back.

**`testerkit validate` finds a misspelled name.** With `characteristic: rail_33` in the limit, it says, among other things:

```text
characteristic 'rail_33' is not on part 'buck_3v3'
```

A run with that part stops before its first step with the same message. A limit that several tests get, at the top of a sequence or in a marker on a class or module, is only a warning: not every one of them may measure it. A test that judges by it is errored.

## Related pages

- [Spec limits](spec-limits.md): what the link does.
- [Trace a limit](trace-a-limit.md): find where the limit of a reading was written.
