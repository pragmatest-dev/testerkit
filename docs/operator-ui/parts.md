# Parts

The Parts screen shows the products the project tests: their pins, their specified values, and the stations that can test them. Open it at `/parts`.

![The Stations tab of a part: the required capabilities, and Bench 01 as the compatible station](../_assets/operator-ui/parts.png)

## Contents

The list has one row for each part, with its revision (**Rev**), number of characteristics (**Chars**), runs and last run. [**Status**](tour.md#file-status) says whether it has a file in `parts/`.

A part's own page has these tabs:

- **Pins:** the designator, type and net of each pin.
- **Characteristics:** the specified values. Click one to open it: its unit, and each [band](../parts/characteristics.md) with its values, accuracy and the values it applies at.
- **Stations:** the [capabilities](../stations/capabilities.md) the part needs, which are what an instrument can measure or source, and under **Compatible Stations** the stations that have all of them. A station there also shows **Notes**, such as one meter for two readings, and what [matching](../stations/matching.md) found uncovered or couldn't check.

**Function** is what has to be measured or sourced. **Inst. Direction** shows the part's direction, not the instrument's. For `rail_3v3`, the 3.3 V output of the example part, the instrument needs an input. **Signals** is empty unless the part file lists signals for the characteristic.

A fourth tab, **Versions**, has every [version](versions.md) of the part file.

A station with only some of the capabilities isn't on that tab. `/parts/<part>/stations`, typed as the address, lists those under **Needs Additional Instruments**, with what each one is missing.

## Actions

- Click a configured part to open its page. An observed one has no page.
- Click **New** on the list, or **Edit** on a part's page, to open the [part editor](part-editor.md).
- Click **View** on a compatible station to open that station.

**File to edit** names the part's file.

## Filters

**All**, **Configured** and **Observed** choose the rows.

## Command

`testerkit match` compares the part with every station. `missing` lists what a partial match lacks (lines left out):

```text
$ testerkit match --part-definition buck_3v3
part_definition: buck_3v3
stations:
  compatible:
    1:
      id: bench_01
      coverage: 100
      satisfied: 3
      total: 3
      missing: []
  partial: []
  incompatible: []
```

## Empty state

"No parts configured or observed." asks you to press **New** or to add a file in `parts/`.

## Related pages

- [Parts](../parts/parts.md): what a part file says.
- [Matching](../stations/matching.md): how a part is compared with a station.
