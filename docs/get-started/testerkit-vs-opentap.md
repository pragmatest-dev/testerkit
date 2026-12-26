# TesterKit vs OpenTAP

[OpenTAP](https://github.com/opentap/opentap) is an open-source test automation project built on .NET: a test plan lists steps, and plugins add steps, instruments and result listeners. TesterKit is a plugin for [pytest](https://docs.pytest.org/en/stable/), Python's testing library: tests are Python functions, and sequences, limits and instruments are in YAML files.

This page translates your OpenTAP words, names what has no equivalent, and gives an order for moving.

## Vocabulary

| OpenTAP | TesterKit |
|---|---|
| [Test plan](https://doc.opentap.io/User%20Guide/Introduction/Readme.html), an XML file | [Sequence](../sequences/sequences.md), a YAML file |
| [Test step](https://doc.opentap.io/User%20Guide/Introduction/Readme.html) | [Step](../sequences/steps.md), which runs a Python [test](../tests/tests.md) or [action](../sequences/actions.md) |
| [Step settings](https://doc.opentap.io/User%20Guide/Introduction/Readme.html) | `params` of the step |
| [Verdict](https://doc.opentap.io/User%20Guide/Introduction/Readme.html) | [Outcome](../runs/outcomes.md) |
| [Break conditions](https://doc.opentap.io/User%20Guide/Introduction/Readme.html) | [`on_fail` and `on_error`](../sequences/failures-and-errors.md) |
| [Instrument](https://doc.opentap.io/Developer%20Guide/Resources/Readme.html) | [Instrument](../stations/instruments.md), with a Python [driver](../stations/drivers.md) |
| [DUT](https://doc.opentap.io/Developer%20Guide/Resources/Readme.html) | UUT, the unit under test, with an optional [UUT driver](../parts/uut-drivers.md) |
| [Bench settings](https://doc.opentap.io/User%20Guide/CLI%20Usage/Readme.html) | [Station file](../stations/stations.md) |
| [Test Plan Reference](https://doc.opentap.io/User%20Guide/CLI%20Usage/Readme.html) | [Called sequence](../sequences/called-sequences.md) |
| [External parameters](https://doc.opentap.io/User%20Guide/CLI%20Usage/Readme.html) | [Parameters](../sequences/parameters.md) of a sequence |

## Equivalents

A step that measures and sets its verdict becomes a test function, and its settings go into the sequence:

```python
# tests/test_power_board.py
def test_rail(dmm, verify, channel):
    verify("v_rail", dmm.measure_dc_voltage(channel))
```

```yaml
# sequences/power_board.yaml (under steps:)
  - name: rail_3v3
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

`dmm` is your multimeter's driver. `verify`, from TesterKit, saves the reading and judges it against the limit of that name.

- **Verdicts.** `Pass`, `Fail` and `Error` are `passed`, `failed` and `errored`. As in OpenTAP by default, the worst step decides the result of the run. A step without a verdict is `done`, and a run that somebody stops is `terminated`.
- **Stopping.** By default, OpenTAP [stops at an error](https://doc.opentap.io/User%20Guide/Introduction/Readme.html) and goes on after a failure. A sequence does the same, and then runs its [`cleanup` steps](../sequences/setup-and-cleanup.md).
- **Safe state.** OpenTAP calls an instrument's [`Close`](https://doc.opentap.io/Developer%20Guide/Resources/Readme.html) at the end, also after an early stop. TesterKit calls the driver's `disconnect()` or `close()`. Switch outputs off in a cleanup step, because an instrument can be [shared with another run](../stations/reservation.md).
- **Results.** OpenTAP passes results to [result listeners](https://doc.opentap.io/User%20Guide/Introduction/Readme.html), such as those for SQLite and PostgreSQL, which also store the logs and the test plan. TesterKit saves every [run](../runs/runs.md) by itself.

## Missing equivalents

- **A graphical editor.** [Two editors can be installed](https://doc.opentap.io/User%20Guide/Editors/Readme.html) for test plans: Keysight's graphical Developer System and a terminal editor. You write a sequence in a text editor, which can [check it as you type](../configuration/editor-support.md).
- **Steps that control their child steps.** In OpenTAP, a parent step [decides how its children run](https://doc.opentap.io/User%20Guide/Introduction/Readme.html), for example in parallel. The steps of a sequence run one after another. To test several units at once, use [sites](../fixtures/sites.md).
- **A package manager.** OpenTAP [installs versioned plugins](https://doc.opentap.io/User%20Guide/CLI%20Usage/Readme.html) and resolves their dependencies. For TesterKit, you use `pip` and Python packages.
- **The `Inconclusive` verdict.** In OpenTAP, it means that there is [too little information to decide](https://doc.opentap.io/User%20Guide/Introduction/Readme.html). TesterKit has no such outcome: a reading without a limit is `done`, and a missing one is `errored`.

Choose OpenTAP when your steps and instruments are OpenTAP plugins, in C# or [Python](https://doc.opentap.io/OpenTap.Python), when you want to build plans in an editor, or when an existing plugin already does the work.

## Migration order

1. **Send the results of your test plans** with the [results client](../integrations/results-client.md). For example, the [CSV listener](https://doc.opentap.io/User%20Guide/Introduction/Readme.html), a plugin, writes a file that a Python script can read. TesterKit judges the readings against the limits the script gives.
2. **Bring drivers for one bench.** An OpenTAP instrument plugin can't be used as a driver, but the instrument code of one in Python can be a start. You need a [Python class](../stations/bring-a-driver.md), from a library or your own.
3. **Describe the bench** in a [station file](../stations/set-up-a-station.md), with its instruments and addresses.
4. **Move one short test plan** into test functions and a [sequence](../sequences/write-a-sequence.md). Keep the names of steps and measurements, because results are [compared by them](../analysis/comparable-results.md).
5. **Test the same units with both,** and [compare the readings](../analysis/compare-runs.md) as well as the outcomes.

## Related pages

- [Instruments](../stations/instruments.md): how a test gets a connected instrument.
- [Results client](../integrations/results-client.md): what a sent result can hold.
- [Sweeps](../tests/sweeps.md): one test under several conditions.
