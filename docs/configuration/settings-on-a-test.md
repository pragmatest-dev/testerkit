# Settings on a test

The settings of a test are the values it runs with, such as its limits, the input voltages it repeats at, and how often it is retried. You can write them in Python, as a marker on the test, or in a YAML file: a [sequence](../sequences/sequences.md), which lists the tests to run in order, or a [profile](../profiles/profiles.md), which holds settings for one situation, with or without a sequence. Most settings can move from a marker to a file without a change to the test function.

In a file, a setting can change without an edit to the test code, and the same test can have different settings in each place that uses it. For settings that never change, a marker is enough.

## Marker form

A [pytest marker](https://docs.pytest.org/en/stable/how-to/mark.html) is a line above a test function that attaches information to it. TesterKit's own markers start with `testerkit_` and hold settings. This one, from the [`03-inline-limits` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/03-inline-limits), sets a limit. The test applies 5 V to a board and checks its 3.3 V supply rail, named `v_rail`:

```python
# tests/test_rail.py (excerpt)
@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
def test_rail_within_spec(verify, psu, dmm) -> None:
    """Marker supplies ``v_rail``; ``verify`` resolves it by name."""
    psu.set_voltage(5.0)
    psu.enable_output()
    verify("v_rail", dmm.measure_dc_voltage())
```

- The arguments are [pytest fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html#what-fixtures-are), functions that prepare something a test needs. `psu` and `dmm`, a [mock](../stations/mocks.md) power supply and multimeter, are defined in [`conftest.py`](https://docs.pytest.org/en/stable/reference/fixtures.html#conftest-py-sharing-fixtures-across-multiple-files), the file for shared fixtures. A mock takes the place of a driver and returns preset values.
- `verify` comes from TesterKit. It saves the reading, 3.31 V, as `v_rail` and compares it with the limit of that name.

A marker can also be on a test class, for all its tests.

**A limit inside the test function stays there.** `verify` also accepts one, as `verify(..., limit=...)`. A limit for the same name in a file is then ignored, without a warning. To set the limit from a file, remove `limit=` from the call.

## File form

Each entry in a sequence's list is a [step](../sequences/steps.md). A step that runs a test can state its settings. This file (not in the example) holds the same limit:

```yaml
# sequences/rail.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

If the test has a marker for `v_rail` too, the step's entry replaces the marker's whole entry when the sequence [runs](../runs/run-a-test.md). Limits with other names stay. [Setting precedence](setting-precedence.md) has the full order.

## Setting names

The setting's name in a step is the marker's name without `testerkit_`: `testerkit_limits` is `limits`. Every TesterKit marker has this form in a step that runs a test. The words inside, such as `low` and `high`, are the same, apart from these differences:

- **Python objects.** A marker can hold, for example, a function that replaces an instrument's method. A file holds only YAML values, such as numbers, text and lists.
- **Generated values.** For `testerkit_sweeps`, the values a test repeats at, TesterKit's function `linear(start=3.3, stop=5.5, count=5)` gives five evenly spaced values. In a file, write `{linear: {start: 3.3, stop: 5.5, count: 5}}`.
- **Only in files.** Settings such as `requires`, the steps that must succeed first, and `on_fail`, whether the sequence continues after a failure, have no marker. Under `limits`, `v_rail: null` (or `testerkit_limits(v_rail=None)` on the test) records the reading without judging it, also when nothing else states a limit. In a sequence, a limit's `low` or `high` can be a [parameter](../sequences/parameters.md), `{param: name}`.
- **Tests without a sequence.** In a file, their settings go in a profile. `params` (fixed values for the test's arguments) and `auto_answers` (prepared answers to operator prompts) need a step or a marker.

## Marker to file

**Without the marker, a run without the sequence no longer judges the reading,** unless a profile or the [part](../parts/parts.md), the product's specification, gives a limit. A unit outside the limit can then pass in pytest, with only a warning. Keep the marker if you also run the test that way.

To move the limit, state it in the step, as above, and delete the marker. A run of the sequence still judges the reading. The saved run shows:

```text
Step Results:
   0. rail_within_spec: passed (1 measurements)

Measurements:
  v_rail: 3.31 V [passed]  limit 3.2 to 3.4
```

Without the sequence or another limit, the reading is only saved, without the unit, which was part of the limit:

```text
Step Results:
   0. test_rail_within_spec: done (1 measurements)

Measurements:
  v_rail: 3.31 [done]
```

This run is in `development`, the [phase](../profiles/phases.md), or stage of testing, used when you choose none. By default, it requires no limit. In every other phase, a test that checks a reading without a limit stops with an error, unless a file states `null` for the limit or you turn off [the policy that requires one](../profiles/policies.md).

## Related pages

- [Steps](../sequences/steps.md): what an entry in a sequence can hold.
- [Setting precedence](setting-precedence.md): which value applies when a setting is in several places.
- [pytest markers](../reference/pytest-markers.md): every TesterKit marker and its arguments.
