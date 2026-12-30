# Test several units at once

At the end, one command tests two boards side by side and saves a result for each. You start from a [fixture file](wire-a-fixture.md) for one board and a test that uses its connections.

This is the test. It doesn't change:

```python
# tests/test_output.py
import pytest


@pytest.mark.testerkit_connections(["vout"])
@pytest.mark.testerkit_limits(v_out={"low": 3.2, "high": 3.4, "unit": "V"})
def test_output_voltage(context, verify):
    for connection in context.connections:
        reading = connection.instrument.measure_dc_voltage(connection.instrument_channel)
        verify("v_out", reading)
```

`vout` is a [connection](connections.md) in the fixture file. `connection.instrument` is the multimeter from the station file, and its driver takes the channel as an argument. The boards already have power.

**Check that your test passes the channel on.** A test that calls `measure_dc_voltage()` without it measures the same board at every site.

## Two-site fixture

Add a `sites` list to the file. Each [site](sites.md) is a position for one board:

```yaml
# fixtures/two_up.yaml
name: Two boards side by side
connections:
  vout:
    uut_pin: VOUT
    instrument_role: dmm
    instrument_channel: "1"
sites:
  - name: left
  - name: right
    connections:
      vout:
        instrument_channel: "2"
```

The left board uses the connections at the top. The right one states only its other channel. Check the wiring with `testerkit fixture check two_up`.

## Serials

Give each board's serial number by the name of its site: `--uut-serial-numbers left=SN001,right=SN002`. One missing number stops the start:

```text
ERROR: phase 'development': the run does not start:
  - --uut-serial-numbers names no serial for site right. Fix: add one for every site
```

Each site tests its own board, so the same serial for two sites stops the start too:

```text
ERROR: phase 'development': the run does not start:
  - sites left and right are both given the serial 'SN001'; each site tests its own unit. Fix: correct --uut-serial-numbers
```

Serials in `addopts`, pytest's setting for default options, are saved like typed ones, and typed ones replace them. The `pytest.ini` of the [`12-parallel-sites` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/12-parallel-sites) has made-up serials there: take them out before you copy the file, or every board is saved with them.

## Run

```bash
pytest --fixture-definition two_up --uut-serial-numbers left=SN001,right=SN002 --mock-instruments
```

`--mock-instruments` replaces the instruments with [mocks](../stations/mocks.md), which return the values in your [station file](../stations/run-without-hardware.md#mock-values). Leave it out to measure the real boards. To see that your test passes the channel on, give the mock a different value for each:

```yaml
# stations/bench_01.yaml (under instruments:)
dmm:
  type: dmm
  driver: drivers.DMM
  mock_config:
    measure_dc_voltage: {"1": 3.31, "2": 3.29}
```

A test without the channel then stops with `EmptyReading`.

To test one board alone, name its site: `pytest --fixture-definition two_up --site right --uut-serial-number SN002`. One site takes `--uut-serial-number`, without a site name.

## Terminal output

In a terminal you see one line for each site, with a mark for each finished test:

```text
left   .          1/1  0 failed  passed
right  .          1/1  0 failed  passed
```

The output of a site that failed follows below. At the end there is a summary by site index, where `site[0]` is `left`, and pytest's last line (separator lines left out):

```text
  site[0]: PASS  1 passed in 0.30s
  site[1]: PASS  1 passed in 0.31s

testerkit: phase 'development'
2 sites: 2 passed in 1.96s
```

If a test [gives the operator an instruction or a question](../tests/prompts.md), it names the site. Those from several sites come one at a time:

```text
[left] Close the lid.
Press Enter to continue...
```

When the output goes to a file or a CI log, each line from a site starts with the site index instead: `[site:0]` is `left`.

## Results

`testerkit runs` lists a run for each board:

```text
Run ID         Started                    UUT Serial  ...  Outcome
09353f83-dccc  2026-12-25T22:55:43-0700   SN002       ...  passed
8e841c01-c776  2026-12-25T22:55:43-0700   SN001       ...  passed
```

The measurement of SN002 has `instrument_channel` `2`, that of SN001 has `1`. If one board fails, the other run stays `passed`.

## Related pages

- [Shared instruments](shared-instruments.md): what happens when both sites need the multimeter.
- [Live run](../operator-ui/live.md): watch the sites in the browser.
- [Find a run](../analysis/find-a-run.md): search the results.
