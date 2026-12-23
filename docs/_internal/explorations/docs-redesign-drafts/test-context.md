# Test context

`context` tells a test what's true right now: which unit this is, which bench it's on, what this vector was asked for and which limit applies.

Most tests don't need it. `dmm`, `verify` and swept values arrive by name. Ask for `context` when a test has to decide something, such as talking to the unit by its serial number, and don't type into the test what the run already knows.

## Ask it

```python
# tests/test_label.py
def test_label(context, scanner):
    assert scanner.read() == context.run.uut.serial
```

| You want | Write | If there is none |
|---|---|---|
| The unit's serial number | `context.run.uut.serial` | |
| The phase | `context.run.test_phase` | |
| The bench | `context.station.name` | |
| The part's spec | `context.part` | `None` |
| The wires this test uses | `context.connections` | empty |
| A setting of this vector | `context.get_param("vin", 5.0)` | the second value, or `None` |
| The limit a reading will get | `context.get_limit("v_rail")` | `None` |
| A value from the vector before | `context.last("v_rail")` | `None` |
| Has it changed since the vector before? | `context.changed("temp")` | see below |

A limit has `low`, `high` and `unit`:

```python
def test_limit(context):
    limit = context.get_limit("v_rail")
    print(limit.low, limit.high, limit.unit)
```

```text
3.2 3.4 V
```

Use it to set a meter's range. Leave the judging to `verify`.

## Tell it something

`context.configure` saves a setting you applied, and `context.observe` something you noted. [Record a value](record-a-value.md) explains both. Configure each setting once in a test: the last value is saved with every reading in it, also with the earlier ones.

They're saved with the vector. When something holds for the whole run, such as the room or the shift, put it on the run:

```python
def test_rail(context, room, dmm, verify):
    context.observe("humidity", room.humidity(), unit="%", level="run")
    verify("v_rail", dmm.measure_dc_voltage())
```

`"run"` is the only other level. There's no `"step"`, because a test without a sweep has one vector, and that is the step:

```text
UsageError: level='step' is not allowed; use level="run"
```

Inside a fixture that lives for the whole run you don't need `level`. No test is running there, so the value can only belong to the run:

```python
# tests/conftest.py
import pytest


@pytest.fixture(autouse=True, scope="session")
def bench_facts(context):
    context.configure("shift", "day")
    context.observe("lab_temp", 21.5, unit="°C")
```

**You'll find these in an export and nowhere else today.** `testerkit export <run_id> -f json` has them. `testerkit show` and the run's page don't. If somebody has to see the value beside the reading, leave out `level`.

## `changed` and `last`

In a sweep, `context.changed("temp")` is true when this vector's `temp` differs from the one before, so you can skip a wait. It's true on the first vector, where there's nothing to compare with.

**It knows the list, not the hardware.** If the chamber never got there, or another site moved it, `changed` still says no. When the instrument can answer, ask the instrument. [Sweeps](sweeps.md#skip-the-wait-when-its-already-there) shows both.

**Check the spelling.** This never moves the chamber after the first vector, and the readings at 85 °C are taken at 25 °C:

```python
    if context.changed("tmep"):
        chamber.set_temperature(temp)
```

No error, no warning. An `observe` of the real temperature beside the reading is what shows it.

## Good to know

- **A misspelled name gives nothing, not an error.** That holds for `get_param`, `get_limit` and `last` too.
- **The serial number is `context.run.uut.serial`.** There's no `context.uut`.
- **Don't change the test by serial number.** Two units tested in two ways [can't be compared](../fundamentals/what-makes-results-comparable.md#the-same-conditions). Use a [profile](profiles.md).

Everything on `context` is in the [fixtures reference](../reference/pytest/fixtures.md).

WAITS: Y228. `context.changed` will remember a value only if the test asked about it, and forget it when the vector breaks right after the change. Then add to "`changed` and `last`": "If a vector breaks right after the change, the next one sees 'changed' again, so the setting is made once more."
