# Test Vectors & Sweeps

Most hardware tests vary one or more inputs and measure the result at
each combination. In code, that's a nested loop:

```yaml
# sequences/buck.yaml
steps:
  - name: load_regulation
    test: tests/test_rail.py::test_load_regulation
    sweeps:
      - {temp: [-40, 25, 85]}                                  # outer — slow to change
      - {vin: [3.3, 5.0, 5.5]}                                 # middle
      - {load: {linear: {start: 0.0, stop: 1.0, step: 0.1}}}   # inner — fast to change
```

A step's `sweeps:` declares the nested loop `for temp: for vin: for load: measure()` without you
writing it. Each combination is one **test vector** — pytest runs your
test once per combination and logs the values. Do the expensive setup
(chamber soak) only when needed: [ask the instrument, or use
`context.changed`](#skip-expensive-setup-with-contextchanged).

Three places to declare vectors, all using the same shape:

- **Sequence step** — `sweeps: [...]` on a step of a [sequence](sequences.md). The usual home for operator-edited sweeps.
- **Inline Python** — `@pytest.mark.testerkit_sweeps(...)` on the test function. Bare `pytest` runs use it.
- **Profile YAML** — same shape, in the active profile's `steps:` entry for a sequence step or a plain test (see [profiles guide](profiles.md))

A step that states `sweeps:` uses its own value and replaces the test's inline marker for it. A profile's entry that states `sweeps:` replaces both. See [Concepts → Sequences](../../concepts/execution/sequences.md).

`testerkit_sweeps` is the **recommended** marker for code-owned sweeps.
Pytest's own `@pytest.mark.parametrize` keeps working unchanged for
existing tests. Don't *mix* the two on a single test — pick one.

---

## The basics

### One loop

Sweep one variable across some values. Test runs once per value:

```yaml
# sequences/buck.yaml (under sweeps:)
sweeps:
  - {vin: [3.3, 5.0, 5.5]}
```

```python
@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5]}])   # the same sweep, inline
def test_x(vin): ...
# 3 cases
```

### Paired values (one loop, two variables stepping together)

When you have a list of input/expected pairs (think: rows in a spec
table), put both keys in one dict. The two lists
**must be the same length**; mismatched lists raise a clear error
right away, before pytest tries to run anything:

```python
@pytest.mark.testerkit_sweeps([{"vin": [3.3, 5.0, 5.5], "expected": [3.30, 3.31, 3.30]}])
def test_x(vin, expected): ...
# 3 cases — vin and expected step together
```

```yaml
# sequences/buck.yaml
sweeps:
  - {vin: [3.3, 5.0, 5.5], expected: [3.30, 3.31, 3.30]}
```

If the two lists differ in length (two vs three), collection stops with
an error that names both lengths:

```text
vin: vin and expected change together, so they need the same number of values: vin has 2, expected has 3
  Fix: give them as many values, or write them as separate items under `sweeps:`
```

### Nested loops (every combination)

To sweep two independent variables, pass two dicts
in one marker (or two list items in YAML). The order reads
top-to-bottom as **outer-to-inner**:

```python
@pytest.mark.testerkit_sweeps([
    {"temp": [-40, 25, 85]},    # outer — changes 3 times
    {"vin": [3.3, 5.0, 5.5]},    # inner — changes every test
])
def test_x(temp, vin): ...
# 3 × 3 = 9 cases
```

```yaml
# sequences/buck.yaml
sweeps:
  - {temp: [-40, 25, 85]}     # outer
  - {vin: [3.3, 5.0, 5.5]}     # inner
```

### Class-level sweeps (the outermost loop)

When a test class is decorated with `@pytest.mark.testerkit_sweeps`,
the marker applies to **every method in the class**. The class
becomes the outer loop — pytest runs the entire class sequence
once per outer iteration, in source order:

```python
@pytest.mark.testerkit_sweeps([{"voltage": [1, 2, 3]}])      # class-level → outermost
class TestPowerSequence:
    def test_warmup(self, voltage):
        ...                                          # runs 3 times
    @pytest.mark.testerkit_sweeps([{"current": [4, 5, 6]}])  # method-level → inner
    def test_load_regulation(self, voltage, current):
        ...                                          # runs 9 times
    def test_cooldown(self, voltage):
        ...                                          # runs 3 times
```

Execution order is **condition-first** — full class sequence per
voltage condition:

```text
warmup[1] → load_regulation[1,4] → load_regulation[1,5] → load_regulation[1,6] → cooldown[1]
warmup[2] → load_regulation[2,4] → load_regulation[2,5] → load_regulation[2,6] → cooldown[2]
warmup[3] → load_regulation[3,4] → load_regulation[3,5] → load_regulation[3,6] → cooldown[3]
```

This is how you'd write the equivalent nested `for` loops by hand: the
outer dimension changes least often, so expensive setup (chamber soak,
fixture swap) only fires when the slow parameter rolls over.

Class sweeps run **condition-first**: the full class sequence
(warmup → load_regulation → cooldown) repeats once per outer value, so
each value gets a complete pass before the next.

Each class iteration emits its own **container step** in the event
log — see [Step Hierarchy](../../concepts/execution/step-hierarchy.md) for what
the event stream looks like and how it composes with measurements.

### Where you put the decorator matters

| Decorator site | Effect |
|---|---|
| Module level (`pytestmark = [...]`) | Applies to every test in the file. Outer-most. |
| Class level | Applies to every method in the class. One full class sequence per outer value. |
| Method level | One pytest item per variant of that method only. |
| Inside the method, via `vectors` fixture | Test owns the loop; one pytest item with N internal iterations (see Self-loop mode below). |

When you stack class-level + method-level decorators, the class
markers are the outer dimension and the method markers are the
inner dimension — pytest fans out one item per outer iteration
of each method.

### Outer simple, inner paired

Combine the patterns: outer loop is a single variable, inner loop
has paired values:

```python
@pytest.mark.testerkit_sweeps([
    {"temp": [-40, 25, 85]},
    {"vin": [3, 4], "expected": [5, 6]},  # paired
])
def test_x(temp, vin, expected): ...
# 3 outer × 2 paired = 6 cases
```

```yaml
# sequences/buck.yaml
sweeps:
  - {temp: [-40, 25, 85]}
  - {vin: [3, 4], expected: [5, 6]}
```

---

## Loop ordering

The rule for both inline decorators and YAML lists: **top-to-bottom
reads as outer-to-inner**. Same as a nested `for` loop you'd write
by hand. Put the **slow / expensive** parameter at the top so it
changes least often:

<!-- skip: next "pseudo-code: arguments elided or a bare signature" -->
```python
@pytest.mark.testerkit_sweeps([
    {"temp": [-40, 25, 85]},              # outer — 20-min soak per change, runs 3 times
    {"vin": [4.5, 5.0, 5.5]},             # middle — 500-ms PSU settle, runs 9 times
    {"load": [0.0, 0.2, 0.4, 0.6, 0.8]},  # inner — instant, runs 45 times
])
```

> **Note for pytest users:** this is **opposite** to
> `@pytest.mark.parametrize`'s stacking convention, which puts the
> bottom decorator at the outer loop. The pytest convention is a
> well-known footgun; `testerkit_sweeps` flips it (first list entry =
> outer) so your code reads the way you'd write the equivalent
> nested `for` loop. (One of the reasons `testerkit_sweeps` is its own
> marker rather than a rename.)

### Skip expensive setup with `context.changed()`

Ask the instrument whether it is already where the vector needs it. For a
setting that cannot be read back, `context.changed("vin")` returns `True`
when the value differs from the last one the test asked about. A vector that
breaks (an error or a failed `assert`, not a missed limit) right after the
change forgets it, so the setup runs again. Pair either with the outer-to-inner
ordering to set up expensive things only when they actually change:

```python
@pytest.mark.testerkit_sweeps([
    {"temp": [-40, 25, 85]},
    {"vin": [4.5, 5.0, 5.5]},
    {"load": [0.0, 0.2, 0.4, 0.6, 0.8]},
])
def test_load_regulation(temp, vin, load, context, psu, eload, chamber, dmm, verify):
    if abs(chamber.read_temperature() - temp) > 1.0:  # 3 times in 45 cases
        chamber.set_temperature(temp)
        chamber.wait_for_stable(timeout=300)
    if context.changed("vin"):                        # 9 times
        psu.set_voltage(vin)
        psu.enable_output()
    eload.set_current(load)                           # every case
    eload.enable()
    verify("output_voltage", dmm.measure_dc_voltage())
```

Chamber sets 3 times. PSU sets 9 times. Load sets 45 times. The
20-minute soak only runs when temperature actually rolls over.

---

## Generating values

Numeric sweeps usually want evenly-spaced or log-spaced values. In YAML, a sweep dimension can be a generator with named arguments instead of a list:

```yaml
# sequences/buck.yaml
sweeps:
  - {vin: {linear: {start: 3.3, stop: 5.5, count: 11}}}            # 11 evenly spaced
  - {load: {linear: {start: 0.0, stop: 0.9, step: 0.1}}}           # 0.0, 0.1, ... 0.9
  - {freq: {logarithmic: {start: 10, stop: 1000000, count: 6}}}    # 10 Hz ... 1 MHz
  - {soak: {repeat: {value: 5.0, count: 100}}}                     # 100 copies of 5.0
```

| Generator | Arguments | Result |
|---|---|---|
| `linear` | `start`, `stop`, and one of `step` or `count` | Evenly spaced; both ends included; goes down when `stop` is below `start` |
| `logarithmic` | `start`, `stop`, `count` | Log-spaced real values (not exponents); `start` and `stop` both greater than 0; both ends included |
| `repeat` | `value`, `count` | `value` repeated `count` times |

A `linear` `step` that does not land on `stop` is a load error that suggests a step or count that does. `linspace`, `arange`, `logspace`, `geomspace`, `range` and range strings such as `"0:1:0.1"` are load errors that name the generator to use instead. In Python, `linspace`, `arange`, `logspace` and `geomspace` raise an error naming the replacement.

A generator argument can be a `{param: name}` reference to a [sequence param](sequences.md#sequence-params), and a whole dimension can be one: `{vin: {param: vin_list}}`.

The inline `testerkit_sweeps` marker takes lists, not the YAML generator form. The functions `linear`, `logarithmic` and `repeat`, imported from `testerkit`, take the same named arguments and return a list: `@pytest.mark.testerkit_sweeps([{"vin": linear(start=3.0, stop=5.0, count=3)}])`.

### Generated paired values

When two paired variables both come from generators, put each as its own key. The list-length check catches mismatches:

```yaml
# sequences/buck.yaml
sweeps:
  - vin:      {linear: {start: 3.3, stop: 5.5, count: 5}}
    expected: {linear: {start: 3.30, stop: 3.32, count: 5}}
```

If the two generators produce different counts, you get a clear
error pointing at the mismatch.

---

## Looping the whole sequence

`sweeps:` at the top of a sequence file loops every step, in file order, once per row. The loop key must be declared under the sequence's `params:`, and a step receives the value with `{param: name}`:

```yaml
# sequences/buck.yaml
params:
  temp: 25

sweeps:
  - {temp: [25, 85]}

steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    params: {temp: {param: temp}}
```

This is the YAML form of a test class under `testerkit_sweeps`: the whole class repeats per value. See [How-to → Sequences](sequences.md#looping-the-whole-sequence).

---

## Inline ↔ YAML cheat sheet

| Inline Python | YAML on a sequence step |
|---|---|
| `testerkit_sweeps([{"vin": [3, 4]}])` | `sweeps:`<br>`  - {vin: [3, 4]}` |
| `testerkit_sweeps([{"vin": [3, 4], "expected": [5, 6]}])` | `sweeps:`<br>`  - {vin: [3, 4], expected: [5, 6]}` |
| `testerkit_sweeps([{"outer": [...]}, {"inner": [...]}])` | `sweeps:`<br>`  - {outer: [...]}`<br>`  - {inner: [...]}` |
| `testerkit_sweeps([{"vin": [3, 4, 5]}])` | `sweeps:`<br>`  - {vin: {linear: {start: 3, stop: 5, count: 3}}}` |

---

## Self-loop mode — `vectors` fixture

Sometimes you want the test body to own the loop — to amortize
expensive setup, stream samples, or skip rows conditionally. Request
the `vectors` fixture; TesterKit pre-builds the full table and your
test iterates it as one pytest case:

```python
@pytest.mark.testerkit_sweeps([{"vin": [3.3, 3.85, 4.4, 4.95, 5.5]}])
def test_sweep(vectors, psu, dmm, verify):
    psu.enable_output()
    for v in vectors:
        psu.set_voltage(v["vin"])
        verify("output_voltage", dmm.measure_dc_voltage())
```

`context.changed`, `verify`, and the run record all behave the same
as in normal parametrized mode.

### When a limit fails in the loop

A failing `verify` follows the step's [`on_fail`](sequences.md#on_fail-stops-the-run-at-the-first-failure-that-matters):

| `on_fail` | What the loop does |
|---|---|
| `continue` (the default, and the rule in a plain pytest run) | Records the failure and goes on. The test fails when its body ends and lists every failed limit. |
| `stop`, or pytest's `-x` | Ends at the first failure. The later vectors do not run. |

With `continue`, the lines after a failing `verify` run too. When they
are only safe or useful after a pass, check the result and move on to
the next vector:

```python
for v in vectors:
    psu.set_voltage(v["vin"])
    if verify("output_voltage", dmm.measure_dc_voltage()).outcome == "failed":
        continue
    eload.set_current(2.0)
    verify("loaded_voltage", dmm.measure_dc_voltage())
```

An `assert` that fails, or any other error, ends the loop whatever
`on_fail` says.

### `vectors` fixture inside a swept class

When the method using `vectors` lives inside a class that's also
swept, the two dimensions split:

- **Outer (class-level) sweeps** produce one pytest item per outer
  value, one class-container iteration each.
- **Inner (method-level) sweeps** run inside the `vectors` loop for
  that item.

The outer parameter must appear in the method signature so pytest
can pass it as an argument:

```python
@pytest.mark.testerkit_sweeps([{"voltage": [1, 2, 3]}])              # outer
class TestLoadRegulation:
    @pytest.mark.testerkit_sweeps([{"current": [4, 5, 6]}])          # inner
    def test_response(self, voltage, vectors, psu, eload, dmm, verify):
        #                  ^^^^^^^  ^^^^^^^
        #         outer param        inner matrix
        psu.set_voltage(voltage)
        for v in vectors:                                   # 3 inner iterations
            eload.set_current(v["current"])
            verify("vout", dmm.measure_dc_voltage())
```

Result: **3 pytest items** (one per voltage). Each item runs the
test body once and the inner loop spins through 3 currents. **9
measurements** total, each carrying the full `inputs={voltage,
current}` so analytics queries can filter on either dimension.

If you forget to declare the outer param in the signature, pytest
will refuse to collect the test:

```text
In test_response: function uses no argument 'voltage'
```

Why split outer from inner? It keeps the **class container** as
the unit of "one full sequence" — perfect for chamber soaks,
fixture swaps, or any setup that should happen once per outer
condition before the inner loop fires off measurements.

---

## Choosing where to declare your vectors

| Scenario | Use |
|---|---|
| Code-owned sweep, IDE-friendly | Inline `@pytest.mark.testerkit_sweeps(...)` |
| Operator-edited sweep (no code deploy) | `sweeps:` on a sequence step |
| Different sweeps per scenario | Profile YAML (selected with `--test-profile`) |
| Test owns the loop (amortize setup) | `vectors` fixture in the signature |
| Input / expected pairs from a spec table | Paired values (multi-kwarg or multi-key) |
| All combinations of N parameters | Stacked decorators / multiple list items |
| Dense numeric range | `linear` / `logarithmic` generator in a step's `sweeps:` |

---

## Performance tips

1. **Top = outer = slowest.** Put expensive-to-change parameters at
   the top decorator (or first list item). They'll change least often
   in the nested loop. Pair with `context.changed("name")` to skip
   redundant setup.
2. **Generators run at collection time** — `{linear: {start: 3.3, stop: 5.5, count: 1000}}`
   has no per-iteration cost. With thousands of vectors, the overhead is in
   pytest's collection, not the loop.
3. **Use `vectors` fixture** when per-test pytest setup/teardown is
   the bottleneck — one pytest case with N internal iterations is
   often dramatically faster than N pytest cases.


## See also

**Related quadrants:**

- [Concepts → Execution](../../concepts/execution/index.md) — concepts entry point for this category
- [Reference](../../reference/index.md) — reference entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
