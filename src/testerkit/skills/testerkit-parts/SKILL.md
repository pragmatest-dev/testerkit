---
name: testerkit-parts
description: Use when a user wants to spec a part, the product under test — capture its documented characteristics (nominal + accuracy band), pin map, or a datasheet limit as reusable part YAML.
---

# Specing a part

A part is `parts/<id>.yaml` — the product's documented characteristics (what a
`dc_voltage` output is nominally, with what accuracy, at which pin) plus its
pin map. It exists so a limit and a pin mapping live once and get referenced
by name from every test, instead of retyped per test file.

Don't scaffold `parts/` for a one-off bench check — an inline `limit={...}`
or a sequence `limits:` entry (`testerkit-tests`) covers that. Reach for a part
spec once several tests share a limit, or a non-developer needs to edit a
spec value without touching test code.

## 1. The boundary (read this before writing anything)

A **characteristic** is the part's documented spec — the datasheet nominal and
its accuracy band. A **test limit** is what a test actually checks a
measurement against, and is usually *tighter* than the characteristic via a
guardband. **Defining** the characteristic is this skill. **Using** it —
`{characteristic: rail_3v3, guardband_pct: 5}` in a test's limit config — is
`testerkit-tests`. Don't duplicate the guardband math here; write the
characteristic, then hand off.

## 2. Write the part YAML

```yaml
# parts/buck_3v3.yaml            (the file name is the part id; no `id:` key)
part_number: DEMO-BUCK-3V3         # printed/scanned identifier; stamped as
name: Demo 3.3 V Buck Converter    # uut_part_number on every run; optional, defaults to the id
revision: A

pins:
  TP_VIN:  {designator: TP1, net: VIN_5V}
  TP_VOUT: {designator: TP2, net: VOUT_3V3}
  TP_GND:  {designator: TP3, net: GND, type: ground}

characteristics:
  rail_3v3:
    function: dc_voltage      # MeasurementFunction enum
    direction: output          # the UUT provides this; input = UUT receives it
    unit: V
    pin: TP_VOUT
    bands:
      - when: {temperature: {low: 0, high: 50, comparator: GELT}}   # 50 belongs to the next row
        nominal: 3.3
        accuracy: {pct_reading: 3.0}
      - when: {temperature: {low: 50, high: 85}}
        nominal: 3.3
        accuracy: {pct_reading: 5.0}   # wider tolerance at high temp
```

`function` and `direction` are required on every characteristic. At least
one physical interface is required — `pin` (single), `pins` (a list of
names; a range in one text such as `"GPIO[0:7]"` is refused), `net`, or `signal_group`; `pin` wins if
more than one is set. `bands:` is unordered: the band whose `when:` holds for
the active vector params wins, and when several hold the innermost one (the
one wholly inside the others) wins. Bands that overlap must be nested, so two
rows meeting at an edge need `comparator: GELT` on one of them (as above). A
band with no `when:` holds everywhere. In a sequence, a
sweep value that falls in no band stops the run before the first test; without a
sequence, it errors the step.

Each band is complete: a band with only `high` has no lower limit. A band takes `low`, `high`, `nominal` and `typical`, each copied from the datasheet's column
of that name. `low` and `high` are the limit; one alone is a limit with one end. `nominal` judges
only with an `accuracy` or a limit's tolerance. `typical` never judges. A band states `low` /
`high` or `accuracy`, not both.

**`testerkit_match` compares the bands too.** It reads `low` and `high`, else `nominal`, never
`typical`, with the band's `when:`. A band names no signal, so the instrument's signal in the
same unit's quantity is taken. State `signals:` only for a range the equipment needs that no
band states:

```yaml
# parts/buck_3v3.yaml (under characteristics.rail_3v3:)
signals:
  voltage: {range: {low: 0, high: 5, unit: V}}
```

## 3. Selecting the active part

```bash
pytest --uut-part-number DEMO-BUCK-3V3
pytest --uut-part-number DEMO-BUCK-3V3 --uut-revision B
```

Resolution order (first match wins): `--uut-part-number <number>` (matched
case-insensitively against `part_number:`, which defaults to the file name;
`--uut-revision` narrows it, and a file with `revision:` serves only that
revision and wins over a file with none; several revisions and no
`--uut-revision` is an error) → the single file in `parts/` if there's exactly one → no active
part (bringup tier). Two or more `parts/*.yaml` files with neither flag set is
an error listing the part numbers. The session header shows
`part:  <name>   (<why>)`.

## 4. Product families — variants share a base

```yaml
# parts/buck_3v3_industrial.yaml
base: buck_3v3           # inherits pins + characteristics from the parent
characteristics:
  rail_3v3:                        # replaces the inherited entry whole: restate all of it
    function: dc_voltage
    direction: output
    unit: V
    pin: TP_VOUT
    bands:
      - nominal: 3.3
        accuracy: {pct_reading: 1.0}   # tighter accuracy on this SKU
```

Use `base:` when only a few characteristics differ across an otherwise
identical family — the variant restates only those entries; `pins`,
`signal_groups` and `characteristics` merge by name, and `name: null` removes
an inherited entry.

## 5. Save and validate

```bash
testerkit validate parts/buck_3v3.yaml
testerkit validate                         # scans parts/, stations/, fixtures/, instruments/
testerkit part list                        # one part id per line; a broken file shows its problem
testerkit part show buck_3v3               # the part as loaded, `base:` resolved
```

MCP equivalent (agent writing on the user's behalf) — call the schema before
any save:

```python
testerkit_schema(yaml_type="part")
testerkit_project(action="save", type="part", id="buck_3v3", content={...}, project=project_root)
```

Saving over a file that exists needs its `version`: `get` it first and pass `version=` to `save`. `content` then holds only what changes (a field left out stays, `null` removes it, a list is sent whole), and `preview=True` returns the diff without writing.

## Gotchas

- Omitting both `function` and `direction` on a characteristic fails
  validation immediately — both are required, no defaults.
- A characteristic with no physical interface (`pin`/`pins`/`net`/
  `signal_group`) fails validation at load, not at test time.
- A `when:` key is any name, matched exactly against the test's sweep or param of
  the same name (`temperature` does not match `temp`). Every `when:` name of a
  characteristic needs such a value in every test that reads it, else the load or
  the measurement is an error. `condition_names:` in
  `testerkit.yaml` is optional: it lists the condition names the project uses, each
  with an optional `description:`, and once it lists names a `when:` name close to
  one (`tempurature`) warns with the listed spelling. A bound is
  `{low, high, comparator, unit}`. A bound with a `unit:` is read in its quantity's
  standard unit (`mV` as `V`) and a swept value is a plain number in that unit;
  bounds of one name in units of two quantities (`V` and `A`) fail the load. On an
  instrument capability a key may instead be a sibling
  `signals`/`conditions`/`controls` name.
- Pins take `designator` (required), `net`, `type`. `unit:` is checked against
  the shipped and project units.

## Deeper
Read the docs:
```bash
testerkit docs show parts/describe-a-part
testerkit docs show stations/capabilities
```
Sibling skills: `testerkit-tests` (guardbanding a characteristic into a test
limit — the other half of this skill's boundary), `testerkit-stations` (pin
routing via `fixtures/<name>.yaml`, which references this part's pin keys).
