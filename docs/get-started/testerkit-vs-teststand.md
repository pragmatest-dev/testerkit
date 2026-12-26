# TesterKit vs TestStand

[TestStand](https://www.ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand.html) is NI's test management software: you build sequences in its sequence editor, and their steps call code in several languages. TesterKit is a plugin for [pytest](https://docs.pytest.org/en/stable/), Python's testing library: tests are Python functions, and sequences and limits are text files.

This page translates your TestStand words, names what has no equivalent, and gives an order for moving.

## Vocabulary

| TestStand | TesterKit |
|---|---|
| [Sequence](https://www.ni.com/en/support/documentation/supplemental/06/guide-to-effective-test-software-development-with-teststand.html) | [Sequence](../sequences/sequences.md), a YAML file |
| [Step](https://www.ni.com/en/support/documentation/supplemental/06/guide-to-effective-test-software-development-with-teststand.html) | [Step](../sequences/steps.md), an entry in that file |
| [Code module](https://www.ni.com/en/support/documentation/supplemental/06/guide-to-effective-test-software-development-with-teststand.html) | A Python function: a [test](../tests/tests.md) that judges, or an [action](../sequences/actions.md) that only does something |
| [Setup, Main and Cleanup](https://www.ni.com/en/support/documentation/supplemental/06/a-guide-to-developing-effective--maintainable-teststand-sequence.html) | [`setup`, `steps` and `cleanup`](../sequences/setup-and-cleanup.md) |
| [Numeric Limit step](https://www.ni.com/en/support/documentation/supplemental/06/a-guide-to-developing-effective--maintainable-teststand-sequence.html) | A test that calls [`verify`](../tests/measurements.md), with a [limit](../limits/limits.md) |
| [Subsequence](https://www.ni.com/en/support/documentation/supplemental/06/a-guide-to-developing-effective--maintainable-teststand-sequence.html) | [Called sequence](../sequences/called-sequences.md) |
| UUT | UUT, the unit under test |
| [Test socket](https://www.ni.com/en/support/documentation/supplemental/06/guide-to-effective-test-software-development-with-teststand.html) | [Site](../fixtures/sites.md) |
| [Operator interface](https://www.ni.com/en/support/documentation/supplemental/06/guide-to-effective-test-software-development-with-teststand.html) | [Operator UI](../operator-ui/tour.md), in the browser |

**A phase isn't a part of a sequence here.** A [phase](../profiles/phases.md) is the stage of testing the product is in, such as validation or production.

## Equivalents

This sequence powers a board, checks its 3.3 V rail and switches the supply off:

```yaml
# sequences/power_board.yaml
setup:
  - name: power_on
    action: tests/bench.py::power_on
    params: {vin: 12.0}

steps:
  - name: rail_3v3
    test: tests/test_power_board.py::test_rail
    params: {channel: 1}
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

cleanup:
  - name: power_off
    action: tests/bench.py::power_off
```

```python
# tests/test_power_board.py
def test_rail(dmm, verify, channel):
    verify("v_rail", dmm.measure_dc_voltage(channel))
```

`power_on` and `power_off` are functions in your project, shown in [Actions](../sequences/actions.md#action). `dmm` is your multimeter's driver, and `verify` is from TesterKit. **On a real bench, `power_on` powers the board,** so set the voltage, current limit and settling time to suit it.

- **Errors.** In TestStand, a run-time error [skips to the Cleanup group](https://www.ni.com/en/support/documentation/supplemental/06/a-guide-to-developing-effective--maintainable-teststand-sequence.html). A TesterKit sequence also [goes to `cleanup`](../sequences/failures-and-errors.md) by default. After a failed limit, a TesterKit sequence goes on with the next step, unless you write `on_fail: stop`.
- **Limits from a file.** TestStand's [Property Loader](https://www.ni.com/en/support/documentation/supplemental/06/a-guide-to-developing-effective--maintainable-teststand-sequence.html) loads limits from a text file, an Excel file or a database. Here they are in the sequence, which is a text file. A [profile](../profiles/profiles.md) replaces some of them for one situation, such as production.
- **Results.** TestStand's process model [handles reports and database logging](https://www.ni.com/en/support/documentation/supplemental/06/guide-to-effective-test-software-development-with-teststand.html). TesterKit saves every [run](../runs/runs.md) by itself. `testerkit show <run id> -f html` writes a report.

## Missing equivalents

- **A sequence editor.** In TestStand's, you [create, edit, run and debug sequences](https://www.ni.com/en/support/documentation/supplemental/06/guide-to-effective-test-software-development-with-teststand.html). You write the YAML in a text editor, which can [check it as you type](../configuration/editor-support.md).
- **Steps in other languages.** TestStand calls [LabVIEW, C/C++, .NET and Python](https://www.ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand.html). A TesterKit step runs a Python function, asks the operator or calls another sequence.
- **Conditions and loops in the sequence.** TestStand sequences can have [conditional logic](https://www.ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand.html). A TesterKit sequence has [`requires`](../sequences/dependencies.md), [skips](../sequences/skips.md), [retries](../tests/retries.md) and [sweeps](../tests/sweeps.md); other logic goes into Python.
- **Automatic scheduling.** TestStand can [start test steps when equipment becomes available](https://www.ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand.html). In TesterKit, a test waits for a [reserved instrument](../stations/reservation.md), but the order of the steps stays.
- **An installer.** TestStand packs a system [into a single installer](https://www.ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand.html). A TesterKit station gets the project with git and its packages with `pip`: see [Set up a station PC](../deployment/station-pc.md).
- **ATML and XML reports.** TestStand [writes both](https://www.ni.com/en/support/documentation/supplemental/08/teststand-report-generation-and-customization.html). TesterKit reports are HTML, PDF, JSON or CSV.

Choose TestStand when your tests are LabVIEW VIs that you want to keep as steps, when you want an application for building sequences, or when you need an installer.

## Migration order

1. **Send the results of your TestStand tests** with the [results client](../integrations/results-client.md). Have TestStand write a result file, and [read it with a Python script](../integrations/record-external-runs.md). The tests stay as they are.
2. **Move one short sequence.** Write its code modules as Python functions. An instrument needs a [Python driver](../stations/drivers.md), from a library or your own.
3. **Put the limits in the sequence file.** Keep the names of steps and measurements, because results are [compared by them](../analysis/comparable-results.md).
4. **Test the same units with both,** and [compare the readings](../analysis/compare-runs.md) as well as the outcomes.
5. **Write [profiles](../profiles/write-a-profile.md)** when the sequence runs in several situations.

## Side-by-side operation

Both can stay in use. TestStand has [an adapter for Python](https://www.ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand.html), and [Record runs from another tool](../integrations/record-external-runs.md) has a script that saves a result file as a run. These runs then appear in the same lists as your TesterKit runs. TesterKit judges each reading again, against the limits you send.

**Don't let both use one instrument at the same time.** A [reservation](../stations/reservation.md) keeps TesterKit runs apart, but TestStand doesn't know about it.

## Related pages

- [Sequences](../sequences/sequences.md): steps, setup and cleanup in one file.
- [Profiles](../profiles/profiles.md): one sequence in several situations.
- [Results client](../integrations/results-client.md): what a sent result can hold.
