# Where a setting comes from

The same limit can be written in the test, in a sequence and in a profile. This page says which one counts. You need it when you change a number and nothing happens, or when a unit fails a limit you didn't expect. To decide where to write a number in the first place, see [Which file a number belongs in](where-a-limit-comes-from.md#which-file-a-number-belongs-in).

> **Draft note, remove before publishing.** Checked against main `87c5dabd` (TesterKit 0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter. The `null` example ran in `development`; other phases follow [Phases](phases.md).

## The rule

1. **A file beats a [marker](../get-started/the-pytest-you-need.md#a-marker-is-a-setting-above-the-test) in the test code.** A marker, the `@pytest.mark.` line above a test, is a starting value.
2. **In the files, a setting for one step beats a setting for every step.**
3. **If that's a tie, the profile beats the sequence.**

The sequence gives the normal values, and the [profile](../build-tests/profiles.md) says what's different this time.

## See it happen

The test brings its own limit, so it also works on its own:

```python
# tests/test_board.py
import pytest


@pytest.mark.testerkit_limits(v_rail={"low": 3.2, "high": 3.4, "unit": "V"})
def test_rail(dmm, verify):
    verify("v_rail", dmm.measure_dc_voltage())
```

The [sequence](../build-tests/sequences.md) sets a tighter one for its step:

```yaml
# sequences/power_board.yaml
steps:
  - name: rail
    test: tests/test_board.py::test_rail
    limits:
      v_rail: {low: 3.25, high: 3.35, unit: V}
```

The profile sets a tighter one still, for the same step:

```yaml
# profiles/tight.yaml
description: Tighter rail limit
sequence: power_board
steps:
  rail:
    limits:
      v_rail: {low: 3.28, high: 3.31, unit: V}
```

The board reads 3.32 V each time:

| Command | Limit used | Result |
|---|---|---|
| `pytest` | 3.2 to 3.4, from the test | passed |
| `pytest --sequence power_board` | 3.25 to 3.35, from the sequence | passed |
| `pytest --test-profile tight` | 3.28 to 3.31, from the profile | failed |

```text
profile:  tight   (--test-profile)
sequence:  power_board   (from profile tight)
sequences/power_board.yaml::rail FAILED
LimitFailure: v_rail = 3.32 V fails limit 3.28 ≤ v_rail ≤ 3.31 V
```

`testerkit show <run>` prints the limit each reading was judged against. It doesn't say which file the limit came from. For a run with a profile, open the profile on the **Profiles** screen, or use `testerkit profile show tight --json`: each limit names the place it comes from.

## Combined or replaced

When two places set the same thing, the stronger one either adds to the weaker one or takes its place. You don't need to know every setting here. [What a step can set](../build-tests/sequences.md#what-a-step-can-set) says what each is for.

| Setting | What happens |
|---|---|
| `limits`, `params`, `prompts`, `auto_answers` | Combined by name. A name in the stronger place replaces that name; the others stay. |
| `sweeps`, `mocks`, `retry`, `characteristics`, `connections`, `roles`, `marks` | The stronger place replaces all of it. |
| `on_fail`, `on_error`, `timeout_seconds`, `skip` | One value, so the stronger place wins. |

**A name is replaced whole, never one number of it.** This profile entry looks as if it changes only the upper limit. It also removes the lower one, so a dead rail passes:

```yaml
# profiles/high_only.yaml
steps:
  rail:
    limits:
      v_rail: {high: 3.35, unit: V}   # no lower limit any more
```

```text
v_rail: 0 V [passed]  limit <= 3.35
```

To take something away:

- `v_rail: null` removes one named entry. That reading is then saved as [done](outcomes.md), without being judged.
- `mocks: []` or `sweeps: []` clears the list.

## Settings for the whole run

Some settings belong to the run, not to a step. The one closest to this launch wins:

**command line, then environment variable, then profile, then `testerkit.yaml`**

| Setting | Command line | Environment | Profile | `testerkit.yaml` |
|---|---|---|---|---|
| Profile | `--test-profile` | `TESTERKIT_TEST_PROFILE` | | `default_profile` |
| Sequence | `--sequence` | | `sequence` | `default_sequence` |
| Station | `--station` | | | `default_station` |
| Fixture | `--fixture` | | `fixture` | `default_fixture` |
| [Mock instruments](../build-tests/mock-instruments.md) | `--mock-instruments` | `TESTERKIT_MOCK_INSTRUMENTS=1` | `mock_instruments` | `mock_instruments` |
| Auto-confirm | `--auto-confirm` | `TESTERKIT_AUTO_CONFIRM` | `auto_confirm` | |
| Serial number | `--uut-serial` | `TESTERKIT_UUT_SERIAL` | | |

An empty cell means you can't set it there. A [station file whose `hostname` is this computer](../set-up-the-bench/stations.md#choose-the-station) beats `default_station`. A run started from the operator UI, the HTTP API or an AI tool follows the same order: each field it fills in counts as the matching command-line option. The [phase](phases.md#choose-the-phase-of-a-run) has stricter rules of its own. [How each file is picked](../run-and-operate/run-tests.md#how-each-file-is-picked) says what happens when nothing names a station, a part or a fixture.

## Good to know

These are the places where the rule alone would mislead you.

- **A limit written inside `verify(…, limit=…)` beats every file.** No sequence or profile can tighten it, and nothing tells you. If a limit may ever change, put it in a marker or a file.
- **A sequence-wide setting beats the marker on a single test.** `limits`, `mocks` or `retry` at the top of a sequence is still a file, so rule 1 applies.
- **A file's `sweeps` replaces `@pytest.mark.parametrize` only for the same argument.** For another argument both apply, and the vectors multiply. Use `testerkit_sweeps` if a file should be able to change the whole [sweep](../build-tests/sweeps.md).
- **A profile can't point at one sequence while you name another.** `--sequence` with a different sequence is an error, not an override.
- **`null` doesn't cancel a timeout yet.** For `timeout_seconds`, `on_fail` and `on_error` the weaker value still applies. `retry: null` does switch retries off.
- **`mock: true` on one instrument in the station file always holds.** `--no-mock-instruments` doesn't undo it.
- **The data folder is the other way around.** `data_dir` in `testerkit.yaml` beats the `TESTERKIT_HOME` variable. `--data-dir` beats both.
- **Run pytest from the project folder.** From a subfolder such as `tests/`, the defaults in `testerkit.yaml` are ignored: no default profile, no default sequence, no mock setting.
- **A limit from the [part](parts-stations-and-fixtures.md) is the last resort.** It counts only when no marker or file gives a limit for that reading.

## Open

- WAITS: Y218 (191). `testerkit sequence show power_board --test-profile tight --resolved` will print each step's final settings and where each came from. It replaces the last lines of "See it happen".
- WAITS: Y218 (95) and (96). `null` clears a plain setting too. The rule is older than `timeout_seconds`; confirm that it covers it.
- OPEN: Should these exceptions stay? They are listed with their decision rows in the findings: the inline limit, `parametrize`, `roles`, and starting from a subfolder.

## Next

Every key is in the [configuration reference](../reference/configuration.md).
