# Condition names

A condition is a named value that a [band](bands.md), a row of a limit, depends on, such as `temperature`. The band states the name under `when`, and the test run supplies the value.

You choose the names, so they fit what your product depends on. TesterKit has no list of allowed names and no synonyms. A misspelled name could otherwise choose the wrong limit without a message, so a name in `when` must match a supplied one exactly.

## Condition

In this step of a [sequence](../sequences/sequences.md), `temperature` is the condition:

```yaml
# sequences/ripple.yaml (under steps[]:)
sweeps:
  - {temperature: [25, 50]}
limits:
  ripple:
    unit: Vpp
    bands:
      - when: {temperature: {high: 50}}
        high: 0.05
```

The [sweep](../tests/sweeps.md) supplies `temperature`, first 25, then 50. The test has an argument of the same name and sets the temperature chamber with it. [Vary a limit](vary-a-limit.md) shows both files.

The numbers have no unit: 25 means what the test does with it. A bound in `when` can state one, such as `{high: 5000, unit: mV}`. It is converted to the unit without a prefix, so it is compared with 5, and the test has to supply volts. All bounds of one name need the same unit, apart from the prefix: `degC` beside `K` is refused.

## Value sources

These supply a condition:

- **A sweep,** on the step, on the sequence, or on the test with the [marker](../configuration/settings-on-a-test.md#marker-form) `testerkit_sweeps`.
- **pytest's [`parametrize`](https://docs.pytest.org/en/stable/how-to/parametrize.html#pytest-mark-parametrize-parametrizing-test-functions),** which runs a test with each value of a list.
- **`params` on a step,** for one fixed value, in place of the sweep:

```yaml
# sequences/ripple.yaml (under steps[]:)
params: {temperature: 50}
```

**`context.configure` doesn't supply one.** It records an input, but no band sees it. A default value of the test's argument isn't seen either.

**Quotes make text.** `1e6`, `2.5e1` and `1000000` are numbers. `"1e6"` in quotes is text, and text never equals a number.

## Exact names

With `temprature` in `when` and `temperature` in the sweep, the run stops before the first test:

```text
`when:` name `temprature` has no value source: no param or sweep of step `ripple_over_temperature` and no loop of the sequence supplies it
  Fix: give `temprature` as a param or sweep of the step, loop it in the sequence, or remove it from `when:`
```

The run stops also when the limit has a [fallback value](bands.md#fallback-value). If another band has the right name, the message says that the two bands constrain different conditions. Upper and lower case count: `Temperature` is another name.

Without a sequence, a limit on the test function is checked before the first test too. One on a test class is checked at the reading, which is then errored.

## Declared names

You can list your project's names in `testerkit.yaml`, the [project file](../reference/project-file.md):

```yaml
# testerkit.yaml
name: ripple_example
condition_names:
  temperature:
    description: Board temperature in degC
  load_current:
```

A name in `when` that is close to a listed one, but not the same, then gives a warning when the file is read:

```text
ConfigWarning: `when:` name 'temprature' is close to the project name 'temperature'
```

This finds a misspelled name in a file that no test uses yet, such as the file of a new [part](../parts/parts.md). The description is optional. Other names stay allowed, without a warning, and an entry has no unit.

## Related pages

- [Bands](bands.md): how a band is chosen.
- [Inputs and outputs](../tests/inputs-and-outputs.md): the conditions saved with a reading.
- [Sweeps](../tests/sweeps.md): run a test under several conditions.
- [Project file](../reference/project-file.md): all settings of the project.
