# Setting precedence

Setting precedence is the order in which TesterKit applies a setting that is written in several places. A limit, for example, can be in the test's code, in a [sequence](../sequences/sequences.md), which lists the tests to run, and in a [profile](../profiles/profiles.md), which holds settings for one situation, such as production. The last place that states it applies.

So a sequence or a profile can change a setting without an edit to the test.

## Precedence order

1. **Test code:** a setting [in the test's code](settings-on-a-test.md#marker-form): a marker, on a line above the test. A limit can also be in a `verify` call, as `limit=`, which applies over the marker.
2. **Top of the sequence:** applies to the file's steps, and replaces the code's setting. But `sweeps` there repeats the whole sequence, and `params` declares its parameters.
3. **Top of the profile:** the same, but only for `on_fail` and `on_error`, whether the sequence continues after a failure or an error. `timeout_seconds` at the top is not a setting of the steps: it [limits the whole sequence](../sequences/timeouts.md#sequence-limit).
4. **Step:** the [entry in the sequence](../sequences/steps.md) that runs the test.
5. **Step in the profile:** the profile's entry for that step.

**A limit in a `verify` call is a default.** A limit for the same measurement at the top of the sequence, on a step or in a profile replaces it whole, and `null` there removes it. So the limit in the code holds until a file states another.

A limit that depends on an earlier reading is best written as a [limit function](../limits/limit-functions.md#earlier-readings) in a file, not calculated in the call, so that a file can change it like any other.

In the [`03-inline-limits` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/03-inline-limits), `test_rail_within_spec` measures `v_rail`, a 3.3 V supply rail, and has a marker with its limit. These files, not in the example, state others:

```yaml
# sequences/rail.yaml
steps:
  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.25, high: 3.35, unit: V}
```

```yaml
# profiles/tight.yaml
sequence: rail   # sequences/rail.yaml
steps:
  rail_within_spec:
    limits:
      v_rail: {low: 3.28, high: 3.32, unit: V}
```

| Run | Limit that applies |
|---|---|
| test without a sequence | 3.2 to 3.4 V (marker) |
| sequence `rail` | 3.25 to 3.35 V (step) |
| profile `tight` | 3.28 to 3.32 V (profile) |

A profile without a sequence [names tests instead of steps](../profiles/profiles.md), and replaces their markers' settings.

No TesterKit command line option states a setting of a single step. Options [choose files](../runs/run-selection.md), for example, or replace a setting of the whole run, as `--mock-instruments` does with `mock_instruments`.

## Sequence and profile

Besides those three settings, the top of a profile can replace the default values of the sequence's [parameters](../sequences/parameters.md). A step with its own `on_fail` keeps it, unless the profile's entry for that step states another.

When a step [calls another sequence](../sequences/called-sequences.md), the three settings at the top of the profile apply inside the call. The calling sequence's defaults don't, but the calling step can set the called sequence's parameters.

## Named entries

These settings hold named entries, such as `v_rail`: `limits`, `params` (values for the test's arguments), `prompts` (questions to the operator), `auto_answers` (prepared answers) and `roles` (other names for [instruments](../stations/roles.md)). A later place replaces the whole entry of the same name. Other entries stay.

If `tight` stated only `v_rail: {high: 3.32}`, the limit would have no `low` and no unit, so a reading of 0 V would pass. State the whole limit: joining two would make one that nobody wrote.

Every other setting is replaced whole. A step with one entry under `mocks` (values that replace what an instrument returns) drops all the marker's mocks.

## Setting removal

- `v_rail: null` under `limits` records the reading without judging it. It removes a limit of a weaker place, and is allowed when there is none. `null` also removes an entry of `params`, `prompts` or `roles`.
- An empty list, such as `mocks: []`, clears the list. `marks: []` leaves the test's own pytest markers.
- `null` for `retry` (repeats after a failure), `on_fail`, `on_error` or `timeout_seconds` brings back TesterKit's default, which for `timeout_seconds` is no limit.

**Under `params`, `prompts` and `roles` there must be an entry to remove,** from a weaker place: the marker, the top of the sequence, or the step that a profile's entry changes. In a sequence run, otherwise the run stops before the first test, and the message names the profile's file when the `null` is there.

## Exceptions

- **A fixed value and a [sweep](../tests/sweeps.md), a list of values to repeat the test at, replace each other.** If one place states both for an argument, the sweep applies.
- **pytest's `parametrize` stays** when a step sweeps other arguments.
- **The limit of the [part](../parts/parts.md), the product's specification, is the weakest.** It applies by itself only when no `verify` call, marker, sequence or profile has a limit, and no file has `null`, for the reading.

[Bands](../limits/bands.md) (limits that depend on conditions) and [assets](definitions-and-assets.md#second-bench) (records of single instruments or benches) have their own rules.

## Limit origin

`testerkit show` prints the limit that judged each reading, here in a run with `tight`. [Trace a limit](../limits/trace-a-limit.md) leads from there to the file.

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.28 to 3.32
```

For a profile with a sequence, the [Profiles screen](../operator-ui/profiles.md) shows where each limit comes from, as does `testerkit profile show tight --json`, here in part:

```text
      "limits": [
        {
          "name": "v_rail",
          "origin": "profile",
          "value": "3.28 to 3.32 V"
        }
      ],
```

Neither lists a limit that only a marker or a `verify` call states. Without a profile, look in the step, then the top of the sequence, the `verify` call and the marker.

## Related pages

- [Settings on a test](settings-on-a-test.md): the marker form and the file form of a setting.
- [Write a profile](../profiles/write-a-profile.md): change a sequence's settings for one situation.
