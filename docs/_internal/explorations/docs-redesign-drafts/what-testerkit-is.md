# What TesterKit is

TesterKit is a Python platform for testing electronics, on the bench and in production. You write tests in [pytest](https://docs.pytest.org/en/stable/). TesterKit connects the instruments, judges readings against limits, and saves every result. Read this page to decide whether it fits your work.

> **Draft note, remove before publishing.** Checked against main `87c5dabd` (TesterKit 0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter.

## What you write, and what you get

```python
# tests/test_board.py
def test_rail(powered, dmm, verify):
    verify("v_rail", dmm.measure_dc_voltage(), limit={"low": 3.2, "high": 3.4, "unit": "V"})
```

```text
v_rail: 3.12 V [failed]  limit 3.2 to 3.4
```

`powered` switches the supply on before the test and off after it; the [Quickstart](quickstart.md) shows how. There's nothing in the test about addresses, files or databases. For each reading TesterKit saves the limit, and for each run the unit, the station, the time and the version of the test. You can look it up on a web page, on the command line or from Python.

| Part of the job | Who does it |
|---|---|
| Running the tests | pytest |
| Limits, sweeps, retries, order | TesterKit, from Python or from YAML files |
| Connecting instruments | TesterKit, with **your** driver |
| Talking to instruments | your driver, or a library such as [PyVISA](https://pyvisa.readthedocs.io/en/latest/) or a vendor's |
| Saving results, yield, charts, export | TesterKit |
| Screens for the operator | TesterKit, in the browser |

You can start with one test and no hardware, and add a [station](../set-up-the-bench/stations.md), a [sequence](../build-tests/sequences.md) or a [part](../fundamentals/parts-stations-and-fixtures.md) when you need it. [From test to result](../fundamentals/from-test-to-result.md) follows one run through all of it, and the [Glossary](../fundamentals/glossary.md) explains the words.

## The facts

| | |
|---|---|
| Price and licence | Free. Open source under [Apache 2.0](https://github.com/pragmatest-dev/testerkit/blob/main/LICENSE), so you can use it commercially and change it. |
| Status | **Alpha,** version 0.7. Files and names can still change between versions. |
| Runs on | Python 3.11 to 3.14. It is tested automatically on Linux only. |
| Your data | Files on your own computer, in open formats. No account. Nothing is sent anywhere unless you set that up. |
| AI | Optional. An AI assistant can read results and help write tests. TesterKit never calls one itself. |

## When to use something else

- **You need something finished and supported today.** TesterKit is alpha and has no support contract. Pin the version if you use it on a line.
- **Nobody in the team writes Python.** Limits and order can be changed in YAML, but each test and driver is Python.
- **You need user accounts or approval by role.** There is no login. See [Who can reach TesterKit](../run-and-operate/who-can-reach-testerkit.md).
- **You need a safety function.** TesterKit can switch outputs off after a test. It can't promise that when the computer, the cable or the program fails. Use hardware for that.
- **You want to control something in real time.** Python on a normal computer doesn't keep exact timing. Let the instrument do it, and read the result.
- **You only test software.** Plain pytest is enough.

## Compared with others

| | TesterKit | [TestStand](https://www.ni.com/en/shop/electronic-test-instrumentation/application-software-for-electronic-test-and-instrumentation-category/what-is-teststand.html) | [OpenHTF](https://github.com/google/openhtf) | [OpenTAP](https://opentap.io/) |
|---|---|---|---|---|
| You write tests in | Python | LabVIEW, C/C++, .NET, Python | Python | C#, Python |
| You arrange them in | YAML or Python | its own editor | Python | a graphical or text editor |
| Source | open, Apache 2.0 | commercial | open, Apache 2.0 | open, MPL 2.0 |

[Coming from TestStand, OpenHTF or OpenTAP](coming-from-teststand-openhtf-opentap.md) says what they do better and what you would miss.

## Open

- OPEN: Which operating systems do we promise? (docs-plan.md, question 9.) The automatic tests run on Linux only. The table states that fact and promises nothing.
- OPEN: A cloud service is being built. It's left out until it exists.
- OPEN: Is there a support offer to mention under "When to use something else"?

## Next

[Install it](install.md), then do the [Quickstart](quickstart.md).
