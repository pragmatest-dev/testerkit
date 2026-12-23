# Limits that change with conditions

A rail that must stay above 3.2 V at room temperature may be allowed down to 3.1 V when hot. One limit for both is either too loose at 25 °C or fails good boards at 85 °C. A **band** is a limit that holds only under the conditions you state.

Use bands when a reading is [swept](sweeps.md) over temperature, load or input voltage and the limit isn't the same everywhere. If it is, a plain [limit](limits.md) is all you need.

> **Draft note, remove before publishing.** Checked on main `87c5dabd` (0.7.2), run 2026-12-23 with simulated instruments. Outputs are trimmed to the lines that matter.

## Give one condition its own limit

The test sweeps two conditions and says nothing about limits:

```python
# tests/test_rail.py
import pytest


@pytest.mark.testerkit_sweeps([{"temp": [25, 85]}, {"load": [0.0, 1.0]}])
def test_rail(temp, load, chamber, eload, dmm, verify):
    chamber.set_temperature(temp)
    eload.set_current(load)
    verify("v_rail", dmm.measure_dc_voltage())
```

The [sequence](sequences.md) gives the normal limit, and under `bands` the exception:

```yaml
# sequences/power_board.yaml
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    limits:
      v_rail:
        low: 3.2
        high: 3.4
        unit: V
        bands:
          - when: {temp: {low: 60}}
            low: 3.1
            high: 3.4
```

`when` says where the band applies: here, from 60 °C up. `temp` is the name in the sweep. Below 60 °C no band applies, so the limit around the bands counts.

A weak board shows both limits at work. `testerkit show` prints the one each reading was judged by:

```text
v_rail: 3.086 V [failed]  limit 3.1 to 3.4  at temp=85, load=1
v_rail: 3.186 V [passed]  limit 3.1 to 3.4  at temp=85, load=0
v_rail: 3.14 V [failed]  limit 3.2 to 3.4  at temp=25, load=1
v_rail: 3.24 V [passed]  limit 3.2 to 3.4  at temp=25, load=0
```

**Write both edges in every band.** Then each band can be read on its own. An edge you leave out is taken from the limit around the bands, and so are the unit, the tolerance and the guardband.

## Say when a band applies

| You want | Write |
|---|---|
| From 60 up | `when: {temp: {low: 60}}` |
| From 0 to 60, both included | `when: {temp: {low: 0, high: 60}}` |
| Exactly 85 | `when: {temp: 85}` |
| One of several values | `when: {temp: [-20, 0]}` |
| A word | `when: {mode: sleep}` |
| Two conditions at once | `when: {temp: {low: 60}, load: {low: 0.5}}` |

A range takes a unit too: `load: {high: 500, unit: mA}`. TesterKit then reads the swept `load` in amps, so 0.5 is 500 mA.

## Make an exception to an exception

Hot and fully loaded, the board may go down to 3.0 V. Add a band inside the first one:

```yaml
        bands:
          - {when: {temp: {low: 60}}, low: 3.1, high: 3.4}
          - {when: {temp: {low: 60}, load: {low: 0.5}}, low: 3.0, high: 3.4}
```

At 85 °C and 1 A both bands apply. **The innermost one wins,** because it describes the conditions most exactly. The order of the lines doesn't matter.

| | below 0.5 A | 0.5 A and up |
|---|---|---|
| **below 60 °C** | 3.2 to 3.4 V | 3.2 to 3.4 V |
| **60 °C and up** | 3.1 to 3.4 V | **3.0 to 3.4 V** |

The weak board's hot, loaded reading now passes:

```text
v_rail: 3.086 V [passed]  limit 3 to 3.4  at temp=85, load=1
```

For that rule to give one answer, a band must lie wholly inside another or not touch it. Two bands that only partly overlap are refused. Here one is for any hot board and the other for any loaded one, and neither is inside the other:

```yaml
        bands:
          - {when: {temp: {low: 60}}, low: 3.1, high: 3.4}
          - {when: {load: {low: 0.5}}, low: 3.0, high: 3.4}
```

```text
steps.0.limits.v_rail.bands[1]: bands[0] (temp) and bands[1] (load) constrain different conditions,
so they overlap wherever both hold, and neither lies inside the other
  Fix: add the other row's conditions to each row, or nest one row inside the other
```

The message counts from 0: `bands[0]` is the first band.

## Put two ranges side by side

Both edges of a range belong to it. So `{low: 0, high: 60}` and `{low: 60, high: 90}` both claim 60, and the file is refused:

```text
steps.0.limits.v_rail.bands[1]: bands[0] and bands[1] overlap at temp = 60, and neither lies inside the other
  Fix: make the shared edge belong to one row: write `comparator: GELT` on bands[0] (it ends at 60),
  or `GTLE` on bands[1] (it starts there)
```

`GELT` means from the low edge up to, but not including, the high one:

```yaml
        bands:
          - {when: {temp: {low: 0, high: 60, comparator: GELT}}, low: 3.2, high: 3.4}
          - {when: {temp: {low: 60, high: 90}}, low: 3.1, high: 3.4}
```

59.9 °C is judged from 3.2 V, and 60 °C from 3.1 V. Don't write 59 and 60 instead: 59.5 would then be in neither.

## Leave no gap

The limit around the bands catches every condition that no band covers. You can leave it out, and write only bands, when there is no normal case. Then every vector you plan must be in a band. With bands for 0 to 50 °C and 100 to 120 °C, a sweep to 85 °C doesn't start:

```text
steps.rail.limits.v_rail.bands: no band of limit `v_rail` holds the planned vector temp=85, load=0;
the bands apply when: {temp: {low: 0, high: 50}}, {temp: {low: 100, high: 120}}
  Fix: add a band whose `when:` covers it, or give the limit its own low/high
```

That's the safer form for a spec that says nothing about some temperatures: you find the hole before the chamber heats up. `testerkit validate` finds it too.

A misspelled condition is also an error, so the band isn't silently left out:

```text
steps.rail.limits.v_rail.bands: `when:` name `tmep` has no value source: no param or sweep of step
`rail` and no loop of the sequence supplies it
```

## In a marker or a profile

A marker takes the same keys, in Python form:

```python
@pytest.mark.testerkit_limits(v_rail={
    "low": 3.2, "high": 3.4, "unit": "V",
    "bands": [{"when": {"temp": {"low": 60}}, "low": 3.1, "high": 3.4}],
})
```

In a [profile](profiles.md), `v_rail` replaces the sequence's `v_rail` whole, [bands included](../fundamentals/where-a-setting-comes-from.md#combined-or-replaced). A profile with `v_rail: {low: 3.25, high: 3.35, unit: V}` judges hot boards by those numbers too.

## Good to know

- **A band goes by the temperature you asked for,** not the one the chamber reached. Values you `observe` don't choose a band. [Check the chamber in the test](sweeps.md#skip-the-wait-when-its-already-there).
- **A condition is a value the step gets from `sweeps` or `params`,** or from the sequence's own sweep. [The name must match exactly](../fundamentals/where-a-limit-comes-from.md#condition-names-must-match-exactly): `temp` and `temperature` are two conditions.
- **Put a limit with bands on the step, not at the top of the sequence.** At the top it goes to every step, and a step without a `temp` stops the run.
- **Write large numbers in full:** `1000000`, not `1e6`. YAML reads the short form as text.
- **The band's unit is a label for the reading,** as in every [limit](limits.md#good-to-know). Nothing is converted.

To take limits from the product's spec, see [Limits from a part spec](limits-from-a-part-spec.md). Every key is in the [reference](../reference/data/models.md#measurementlimitconfig), and so is the full list of [comparators](../reference/data/models.md#comparator).

## Open

- OPEN: Should a limit with bands at the top of a sequence be refused because of a step that never uses it? Today it is.
- WAITS: issue 86. An edge left out of a band is not taken from the limit around it today, so `{when: {temp: {low: 60}}, high: 3.45}` passes 0.146 V. A band with only a tolerance leaves `verify` without a limit.
- WAITS: issue 87. A `guardband_pct` beside `bands` isn't used inside a band today. Written in the band itself, it is.
- WAITS: issue 91. In a marker, without a sequence, a misspelled condition isn't found: the limit around the bands judges, and a bad board can pass.
- WAITS: issue 94. In a marker, without a sequence, a gap is found when that vector runs, which is then errored, not before the start.
- WAITS: issue 92. `1e6` as a single value loads as text today, and the band never applies.
- WAITS: the limits rule (Y230). `nominal` alone in a band will be an error, as in every limit.
