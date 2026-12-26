# Datasheet to tests

At the end, an AI assistant has turned a product's datasheet into a test that runs with [mocks](../stations/mocks.md) and, if you want, into a part, a station and more. A mock is an object that takes the place of a driver and returns the values you gave it. You need an assistant that is [connected to TesterKit](connect-an-agent.md) and the datasheet as a file.

The assistant follows a fixed workflow from the [`testerkit-datasheets` skill](skills.md). It asks for your approval, and you can stop when you have what you need.

## Inputs

Open the assistant in your [project](../configuration/projects.md) folder, and ask:

```text
Use the testerkit-datasheets skill to create tests from buck_3v3.pdf.
```

In an assistant without skills, pick the prompt `datasheet-to-test` of the TesterKit server. If there is no project yet, the assistant asks where to create one.

The datasheet in this example is for a converter from 5 V to 3.3 V:

| Characteristic | Value | Pin |
|---|---|---|
| Input voltage | 5.0 V | TP1 |
| Output voltage | 3.2 V to 3.4 V | TP2 |

The assistant first shows the part number, pins and characteristics it found, and how sure it is of them. **Compare them with the datasheet,** because every later stage uses these values.

## Stages

| Stage | You get |
|---|---|
| One test | `tests/test_buck_3v3.py` with the limits in the code, and mock instruments in `tests/conftest.py` |
| Sequence | the limits in `sequences/buck_3v3.yaml`, where you can change them without code |
| Part | `parts/buck_3v3.yaml` with the datasheet's characteristics, so that limits can refer to them |
| Station | a file for each instrument in `instruments/` and one for the bench in `stations/`, for real hardware |
| Profiles | other limits or settings for a phase, such as production |

Only the first stage is required. Ask for a test like this one, which sets a current limit, waits, and switches the supply off:

```python
# tests/test_buck_3v3.py
import time

import pytest


@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
def test_rail_within_spec(verify, psu, dmm):
    psu.set_voltage(5.0)
    psu.set_current_limit(0.5)
    psu.enable_output()
    try:
        time.sleep(0.1)
        verify("v_rail", dmm.measure_dc_voltage())
    finally:
        psu.disable_output()
```

`verify` comes from TesterKit and judges and saves a reading. `psu` and `dmm` are the mock supply and multimeter from `conftest.py`. A pass says nothing about a real board, because the mock multimeter returns a value the assistant chose.

**The workflow's own pattern sets no current limit, doesn't wait and leaves the supply on,** so name these points in your request.

**`tests/conftest.py` is replaced in the first stage.** If yours holds fixtures you need, say so before you approve.

## Stopping points

The assistant waits for you before it saves the test, the sequence, the part, the station and a profile. In the station stage it writes the instrument files before it asks. A stage you decline is skipped, and the next one is still offered.

In the station stage, the assistant removes the mock instruments from `conftest.py`, because the station now provides `psu` and `dmm`. **From then on, a role without `mock: true` is a real instrument,** unless instruments are mocked for the whole run. It needs a [driver](../stations/drivers.md) that you bring. Do the [review](#review) before the next run.

## Review

Before the test runs on a real board, check:

- **Limits:** each one matches the datasheet, with its unit and conditions.
- **Supply:** the voltage and current limit fit your board, the test waits until the rail has settled, and the output is switched off also when the test fails.
- **Addresses:** each address in the station file is an instrument on your bench.

Then run `testerkit validate`. It finds misspelled settings in the YAML files. It can't tell whether a limit is right.

## Related pages

- [Describe a part](../parts/describe-a-part.md): write the part file yourself.
- [Write a test](../tests/write-a-test.md): a test that leaves the bench safe.
- [Write a definition](../stations/write-a-definition.md): describe an instrument from its datasheet, which the same skill can also do.
- [Check a match](../stations/check-a-match.md): see whether your bench can test the part.
