# Tutorial

The tutorial takes one power board, which makes 3.3 V from 5 V, from a plain pytest test to a production run. Each lesson adds one thing to the same project, and says what was missing without it. You can stop at any lesson: what you have then is a complete, working test.

Start with the [Quickstart](../quickstart.md), which creates the project. **Lessons 1 to 7 need no hardware,** because their instruments are [mocks](../../stations/mocks.md). A mock is an object that takes the place of a driver, the code that talks to an instrument. It returns the values you gave it.

## Plain pytest

```python
# tests/test_board.py (excerpt)
def test_rail(supply, dmm, vin):
    supply.set_voltage(vin)
    supply.enable_output()
    time.sleep(0.5)  # until the rail has settled
    assert 3.2 <= dmm.measure_dc_voltage() <= 3.4
```

[Lesson 1](plain-test.md) is a test without anything from TesterKit in its code. pytest reports passed or failed. That is enough while you only want to know if the board works now. The readings aren't saved.

## Saved measurements

[Lesson 2](saved-measurements.md) replaces `assert` with `verify`, which saves each [measurement](../../tests/measurements.md) with its [limit](../../limits/index.md). [Lesson 3](limits-and-sweeps.md) moves the limit and the input voltages out of the test's code, to a line above it. They are still in Python.

## Sequence

A [sequence](../../sequences/sequences.md) is a YAML file that lists what to run, in order, with the limits. After [lesson 4](sequence.md), you change a limit without editing Python. The limits are still plain numbers, repeated in each sequence that needs them.

## Part

A [part](../../parts/parts.md) file describes the product and its specification. In [lesson 5](part.md), the limit is worked out from the specified 3.3 V, which is then written in one place. The instruments are still defined in Python.

## Station

A [station](../../stations/stations.md) file describes the bench and its instruments. A [fixture](../../fixtures/fixtures.md) file describes the wiring between the bench and the board. After [lesson 6](station-and-fixture.md), each reading of the rail is saved with the pin it was taken at. There is still only one set of limits.

## Profile

A [profile](../../profiles/profiles.md) is a named set of settings for a run, such as tighter limits. In [lesson 7](profiles-and-phases.md), one sequence has three of them.

## Phase

A [phase](../../profiles/phases.md) is the stage of testing the product is in, such as production. It can require things of a run, such as a serial number. Lesson 7 adds two phases. [Lesson 8](real-instruments.md) connects real instruments and makes the first production run, and [lesson 9](results.md) reads the results.

## A different order

The order of the lessons isn't a rule. For example:

- **With a meter on the bench today,** go from the Quickstart to [lesson 8](real-instruments.md), which begins with one instrument. Then continue with lesson 1.
- **A station file works without a part or a sequence,** so you can describe the bench first.
- **A profile works without a sequence.** It then changes the settings of your tests directly.

[Tests](../../tests/index.md) and the topics after it explain each idea on its own, in the same order as this page.

## Example projects

Each stage also exists as a finished project, with a similar board:

| Project | Adds |
|---|---|
| [`01-vanilla`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/01-vanilla) | plain pytest tests |
| [`02-verify`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/02-verify) | saved measurements, retries |
| [`03-inline-limits`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/03-inline-limits) | limits and sweeps above the test |
| [`04-sequence`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence) | a sequence |
| [`05-part-spec`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/05-part-spec) | a part |
| [`06-station-instruments`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments) | a station and a fixture |
| [`07-profiles`](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles) | profiles and phases |

**Most of their tests never switch the supply off.** That does no harm while the instruments are mocks. For a real bench, start from the tests in the lessons, which switch it off.
