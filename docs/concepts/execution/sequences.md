# Sequences

A hardware test run is an ordered list of checks. TesterKit has one idea for that list at every size: the **sequence**. A sequence is a list of steps; a step is one thing the run does and records. This page explains what a step is, where its configuration comes from, and how the code forms (a test class, a bare `pytest` run) relate to the YAML form.

For the recipe, see [How-to → Sequences](../../how-to/execution/sequences.md).

## A step is one of three things

| Step kind | What it does | Where it is written |
|---|---|---|
| **test** | Runs one pytest test function and records its measurements | A `steps:` entry with `test:` in a sequence file |
| **sequence** | Groups steps; a looped sequence records one vector per pass | The sequence file itself when it has `sweeps:`, or a test class |
| **prompt** | Asks the operator something | Not available in a sequence file yet |

A sequence file lists test steps. The run data records a step's kind as `step_type` (`test` or `sequence`), so a step recorded from a YAML sequence and one recorded from a bare pytest class read the same way. See [Step hierarchy](step-hierarchy.md).

A step is an **instance**: the same test can appear twice in a sequence, once per rail, each with its own limits and params. Each instance records as its own step.

## The test stays plain pytest

The test function knows what to do: set the supply, read the meter, call `verify`. It does not know which limits apply or which values to sweep. Those belong to the step:

```python
def test_rail(verify, psu, dmm, vin: float = 5.0):
    psu.set_voltage(vin)
    verify("v_rail", dmm.measure_dc_voltage())
```

```yaml
steps:
  - name: rail_a
    test: tests/test_rail.py::test_rail
    limits: {v_rail: {low: 3.2, high: 3.4, unit: V}}
  - name: rail_b
    test: tests/test_rail.py::test_rail
    limits: {v_rail: {low: 4.9, high: 5.1, unit: V}}
    params: {vin: 5.0}
```

Separating the two means an operator can tighten a limit in a reviewable one-file diff, and one test serves many products.

## Where a step's configuration comes from

Three layers, lowest first. A later layer wins.

1. **The test's own code.** Inline markers such as `@pytest.mark.testerkit_limits(...)` on the function, its class or its module, and `@pytest.mark.parametrize` values. A step that names a class method (`tests/test_rail.py::TestRails::test_rail`) gets the class's fixtures and markers too.
2. **The sequence's defaults.** `limits`, `mocks`, `retry`, `prompts` and `marks` at the top of the file apply to every step. (`characteristics`, `connections`, `params` and `roles` are step keys.)
3. **The step.** The keys written on the step itself.

How a layer combines with the one below depends on the field:

| Field | A later layer... |
|---|---|
| `limits`, `prompts`, `params` | **merges by name.** A name it repeats replaces the entry whole; a new name adds; `name: null` removes. |
| `sweeps`, `mocks`, `retry`, `characteristics`, `connections`, `roles` | **replaces the whole value.** Stating the field anywhere above the test's own marker discards that marker's value. (`@pytest.mark.parametrize` values are the exception: they stand unless the step states the same names under `sweeps:` or `params:`.) |

A field neither the sequence nor the step states is left to the test's own marker. So a bare test with inline markers keeps working inside a sequence until a step takes the field over.

Two things are not defaults for the steps:

- The sequence's `params:` are its **interface**: the names and default values it exposes. A step receives one only by writing `{param: name}`.
- The sequence's `sweeps:` loop the whole sequence. Every step runs once per row, in file order, then the next row.

A profile's per-test `tests:` entries do not apply to sequence steps; they apply to bare pytest runs. See [Profiles](../../how-to/execution/profiles.md).

## What a run records

A step runs under the same outcome rules as any pytest test. See [Outcomes](outcomes.md).

- A step's resolved `params:` and its sweep values are its vector inputs.
- A looped sequence records one step for the sequence, with one vector per pass and the loop values as the vector's inputs.
- Every run records the id of the sequence it ran (`sequence_id`); a bare run has none.
- A step that `-k`, `-m` or a test path left out is recorded as **skipped**, so a narrowed run still shows the whole sequence. The reason appears in pytest's skip output, not in the run data.

## Classes are sequences written in code

A pytest test class is the same idea written in Python: a named, ordered group of tests that run together and roll their outcome up to the class. A class with `testerkit_sweeps` is a sequence with `sweeps:`: the whole class loops, one pass per row.

| In code | In YAML |
|---|---|
| A test class | A sequence file |
| A method of the class | A `steps:` entry |
| `@pytest.mark.testerkit_sweeps` on the class | `sweeps:` at the top of the file |
| `@pytest.mark.testerkit_limits` on a method | `limits:` on a step |

Use a class when the group of checks is part of the test's design and moves with the code. Use a sequence file when an operator or a second product needs to edit, reorder or reuse the list without a code change.

## A bare run is still a run

With no sequence selected, `pytest` collects tests the way pytest always does. The inline markers drive limits and sweeps, and the run data has the same shape; it only has no `sequence_id`. A project starts here and adds a sequence when it needs the config out of Python. The session header prints one line saying the run has no sequence and which ones exist.

## See also

- [How-to → Sequences](../../how-to/execution/sequences.md) — write, run and narrow a sequence
- [Step hierarchy](step-hierarchy.md) — the run, step, vector and measurement levels the steps become
- [Reference → Markers](../../reference/pytest/markers.md) — the code form of every step field
