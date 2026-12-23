# Test several units at once

If your fixture holds two boards, you can test both in the time of one. Each place for a board is a **site**. TesterKit runs your tests once per site, side by side, and saves one run for each board.

You don't change your tests for this. You do have to know what the sites share, because one board can spoil another board's result.

With one place for a board you don't need this page.

## Describe the sites

Two boards on one bench. The meter reads the left board on input 1 and the right one on input 2:

```yaml
# fixtures/two_boards.yaml
stations: [bench_1]
connections:
  vout: {uut_pin: VOUT, instrument_role: dmm, instrument_channel: "1"}
sites:
  - name: left
  - name: right
    connections:
      vout: {instrument_channel: "2"}
```

A site states only what's different. `left` changes nothing.

The test asks the fixture which input to use, so the same test fits both sites:

```python
# tests/test_rail.py
def test_rail(context, dmm, verify):
    for wire in context.connections:
        verify("v_rail", dmm.measure_dc_voltage(channel=wire.instrument_channel))
```

```yaml
# sequences/board_check.yaml
steps:
  - name: rail
    test: tests/test_rail.py::test_rail
    connections: [vout]
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}
```

With `default_fixture: two_boards` in `testerkit.yaml` you don't have to name the fixture each time. [Fixtures and wiring](../set-up-the-bench/fixtures-and-wiring.md) has the rest.

## Run it

Give every site its serial number:

```bash
pytest -v --sequence board_check --uut-serials left=PB-0001,right=PB-0002
```

The right board is bad. Site 0 is `left` and site 1 is `right`, in the order of the file:

```text
[site:0] sequences/board_check.yaml::rail PASSED                         [100%]
[site:1] sequences/board_check.yaml::rail FAILED                         [100%]
[site:1] E   testerkit.execution.verify.LimitFailure: v_rail = 3.05 V fails limit 3.2 ≤ v_rail ≤ 3.4 V
[site:1] E     pin: VOUT

Multi-UUT Results
  site[0]: PASS  1 passed in 1.14s
  site[1]: FAIL  1 failed in 1.25s
2 sites: 1 passed, 1 failed
```

`testerkit runs` lists one run per board:

```text
Run ID         UUT Serial   Project       Station    Outcome
5700d227-80c6  PB-0002      power_board   bench_1    failed
296e3fe9-e4ef  PB-0001      power_board   bench_1    passed
```

A bad board doesn't stop the other one. The exit code is `1` if any site failed, so to know which board is good, read its run.

To repeat one board, name its site:

```bash
pytest -v --sequence board_check --site right --uut-serial PB-0002
```

## What is shared and what isn't

| | Shared by the sites? |
|---|---|
| Your tests, limits and sequence | The same files for all |
| Run, serial number, outcome | **No.** One per board |
| Variables, pytest fixtures, class attributes | **No.** Each site is a separate Python program |
| Retries and stopping on a failure | **No.** Each site decides for itself |
| Recorded [channels](live-streams.md) | **No.** Each site has its own. [Read one site's samples](../analyze-results/read-channel-data.md#ask-for-less) |
| A meter that both sites are wired to | **Yes.** There's one, and they take turns |
| Its settings, such as range | **Yes.** The other site may have changed them since your last test |
| A chamber, a supply for both boards, an air line | **Yes,** and so is the temperature |

**A test has its instruments to itself.** It waits until everything it takes as an argument is free, keeps it for all its sweep vectors and retries, and gives it back after its cleanup. Two boards never read one meter at the same moment.

**Between two tests the instrument is free.** That's where one board can spoil another.

## Two boards in one chamber

This class steps the temperature, then checks the rail:

```python
# tests/test_over_temp.py
import pytest


@pytest.mark.testerkit_sweeps([{"temp": [25, 85]}])
class TestOverTemperature:
    def test_reach(self, temp, chamber):
        chamber.set_temperature(temp)

    def test_start_up(self, temp):
        ...  # wait until the board has booted

    def test_rail(self, temp, chamber, observe, dmm, verify):
        observe("chamber_temp", chamber.read_temperature(), unit="°C")
        ...  # then judge the rail
```

With one board it's right. With two, the right board booted more slowly. The left one finished at 25 °C and moved the chamber while the right one was still booting:

| Board | `test_rail` was for | The chamber was at |
|---|---|---|
| PB-0001 | 25 °C | 25 °C |
| PB-0001 | 85 °C | 85 °C |
| PB-0002 | 25 °C | **85 °C** |
| PB-0002 | 85 °C | 85 °C |

```text
  site[0]: PASS  6 passed
  site[1]: PASS  6 passed
2 sites: 2 passed
```

**Both boards passed, nothing warned, and one was never tested at 25 °C.** It depends on timing, so it may not happen while you try it out.

So keep the chamber for as long as its temperature matters. On a class, name it ([pytest: usefixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html#use-fixtures-in-classes-and-modules-with-usefixtures)):

```python
@pytest.mark.testerkit_sweeps([{"temp": [25, 85]}])
@pytest.mark.usefixtures("chamber")
class TestOverTemperature:
```

In a sequence, reserve it at the top of the file:

```yaml
# sequences/over_temp.yaml
reserve: [chamber]
```

The same two boards again: every reading was taken at the temperature it was meant for.

It costs time. The second board waits until the first has finished the whole class or sequence, so the chamber goes through both temperatures twice. TesterKit has no way to say "move once, when both boards are ready".

The `observe` line in `test_rail` is worth keeping either way. It saves the real temperature, and that's how the table above was made.

## Put the chamber in the fixture file too

The chamber isn't wired to a pin, so it's easy to leave out. Then each site opens its own connection to it, and some of the checks below don't happen. Add it to the shared connections:

```yaml
# fixtures/two_boards.yaml
connections:
  vout: {uut_pin: VOUT, instrument_role: dmm, instrument_channel: "1"}
  air: {net: CHAMBER_AIR, instrument_role: chamber}
```

It doesn't replace `reserve` or `usefixtures`. You need both.

## When it refuses to start

TesterKit stops the run if a fixture of yours holds a shared instrument for a whole file or run, for the same reason as above:

```text
Cannot start the run: the sites share the instruments dmm, and these fixtures take them but live longer than a class:
  ready  (module-scoped fixture, takes `dmm`; used by 1 test: tests/test_mod.py::test_a)
Fix: give the fixture `scope="class"` and use it from a test class, or set it up in each test (the default function scope).
```

It also refuses a test that takes `instrument` or `instruments`, because nobody can tell in advance which one it will use. Ask for `dmm` by name.

## Good to know

- **Two sites don't read exactly alike.** Each has [its own wires and contacts](../fundamentals/how-far-to-trust-a-result.md#where-the-reading-is-taken). If one site fails more often, swap the boards before you blame them.
- **Always give the serial numbers.** In `development`, boards started without them are saved with no number, and you can't tell the two runs apart.
- **Give a number for every site, and a different one for each.** Leave one out and the run stops with a long Python error. Give the same number twice and TesterKit accepts it.
- **Don't use `--uut-serials` with `--site`.** The numbers are dropped. One site takes `--uut-serial`.
- **Waiting for an instrument has no time limit.** If one site hangs while it holds the meter, the others wait. [Give the step a time limit](order-dependencies-and-stopping.md#end-a-step-that-hangs).
- **Take instruments in the same order everywhere.** If one class keeps the meter and then takes the supply, and another does the opposite, each could wait for the other for ever. TesterKit refuses to start and names both.
- **Ctrl-C stops every site,** and each one does its cleanup first. On Windows the sites end at once, without cleanup, so make the bench safe by hand.
- **Name the driver in the station file.** With several sites, a `driver:` that's only in the instrument's definition file isn't used, and the run stops.

How a relay is shared, and how to lock an instrument for longer, is in [Shared instruments and switching](../set-up-the-bench/shared-instruments-and-switching.md). All site settings are in the [configuration reference](../reference/configuration.md).

WAITS: fixes branch, for `--site` with `--uut-serials` (issue 10) and the ignored `driver:` (issue 66). Delete those lines when they're fixed.

WAITS: phases. Today both boards started without serial numbers are saved as `UUT001` (issue 16).

OPEN: issue 67. Should TesterKit warn, or refuse to start, when a shared instrument is set in one test and only read in the next, and nothing keeps it? Until that's settled, this page is the only protection.
