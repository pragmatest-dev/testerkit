# Unit identity

Unit identity is what a [run](runs.md) records about which unit it tested, for example a board. The serial number tells one unit from all others. The part number, revision and lot number say what kind of unit it is and which batch it came from.

These runs in the project `02-verify-example` are of two boards, the first tested twice, and of one without a serial number:

```text
$ testerkit runs
Run ID         Started                    UUT Serial      Project              Station              Outcome    Phase
-------------------------------------------------------------------------------------------------------------------------------
0640c960-956b  2026-12-25T18:45:37-0700                   02-verify-example    lab-pc               passed     development
d6c7f004-5327  2026-12-25T18:45:34-0700   SN002           02-verify-example    lab-pc               passed     development
7e5a120d-2c3a  2026-12-25T18:45:31-0700   SN001           02-verify-example    lab-pc               passed     development
aff08ba1-9273  2026-12-25T18:45:29-0700   SN001           02-verify-example    lab-pc               passed     development
```

TesterKit takes the serial number from the unit itself, from your command (`pytest --uut-serial-number=SN001`) or from a question before the first test. It never suggests an earlier number, because picking the last one would save one unit's data under another.

Without the number, you can't find a board's earlier results, and a retest counts as another unit. You can leave it out in `development`, the [phase](../profiles/phases.md), or stage of testing, that is used unless you choose another.

## Unit

A unit under test (UUT) is one physical item, such as the board labelled SN001. What all units of a product share, such as their pins, is in the [part file](../parts/parts.md). The part number and revision say which file that is.

## Identity sources

TesterKit uses the first source that applies, from the left. Names in capitals are environment variables.

| Value | Sources |
|---|---|
| Serial number | the unit, `--uut-serial-number`, `TESTERKIT_UUT_SERIAL_NUMBER`, a question |
| Part number | `--uut-part-number`, `TESTERKIT_UUT_PART_NUMBER`, the only part file, a question if there are several |
| Revision | `--uut-revision`, `TESTERKIT_UUT_REVISION`, a question if several part files have the part number, the part file |
| Lot number | `--uut-lot-number`, `TESTERKIT_UUT_LOT_NUMBER`, a [required input](required-inputs.md), a value the phase asks for |

If several part files fit, the start asks which one, in every phase, and is refused where nobody can answer. Without part files, their variables are ignored, but the options work.

**A unit can report its own serial number.** The part file then names a [UUT driver](../parts/uut-drivers.md), the Python class that talks to the unit. TesterKit connects the unit before the first test and reads it. With [mocks](../stations/mocks.md), objects that take the place of drivers and return preset values, the unit is replaced by a mock too, and reports nothing.

**What the unit reports is checked.** If it differs from the serial number you give, or from the part number or revision in the part file, the start is [refused](runs.md#refused-start): no test runs and no run is saved. If it reports no serial number, a wrong one is accepted.

## Launch question

TesterKit asks for a missing serial number if the phase requires one. By default, all except `development` do. Here the phase is `production`, and you type `PB-0001`. Some lines are left out:

```text
$ pytest --test-phase production
testerkit: phase 'production'

[Prompt] Serial number of the unit under test
Enter value: PB-0001
collected 1 item

tests/test_rail.py .                                                     [100%]

============================== 1 passed in 0.60s ===============================
```

An empty answer refuses the start. So does a missing number on a build server, which sets the variable `CI` and where nobody can answer.

Questions about part number, revision and required inputs do offer earlier answers.

The [policy](../profiles/policies.md) `require_uut_serial_number`, a setting of the phase, makes the number required. Turn it off for units without serial numbers. `development` has it off; turned on there, it asks or refuses in the same way.

## Missing serial

If a run has no serial number, the value stays empty. TesterKit never makes one up, so you can recognize these runs.

## Several sites

A fixture can hold several units, each in its own [site](../fixtures/sites.md), or position. Every site has its own run and serial number. `left` and `right` are site names from the fixture's file:

```text
--uut-serial-numbers left=SN001,right=SN002
```

- **One `--uut-serial-number` for several sites** is refused.
- **`--uut-serial-numbers` must name every site,** or the start is refused.
- **If you give none and the phase requires them, you are asked site by site,** before any unit is connected. If a unit then reports a different number, only its site has no run.
- **The same number for two sites** is refused, since each site tests its own unit.
- **Keep `--uut-serial-numbers` out of `addopts`,** pytest's setting for default options. Otherwise a run started without typed numbers is saved with those, in `production` too. Typed numbers replace them.

## Identity in results

The browser shows the serial number in the list of runs and has a [list of units](../operator-ui/uuts.md).

The run also saves where the identity came from: `reported` by the unit, `operator` if you gave it, or `config` if only the part file was known or a CI job gave it. For a number from an AI assistant, it says [`agent_relayed` or `agent`](../ai-agents/agent-runs.md#values-from-an-assistant).

## Related pages

- [Trace a unit](../data/trace-a-unit.md): find all runs of one unit.
- [Comparable results](../analysis/comparable-results.md): which runs can be judged together.
