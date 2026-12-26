# Skips

A skip leaves a [step](steps.md) out of a run on purpose. For example, a bench without an oven skips the burn-in. The step stays in the results as `skipped`, with the reason.

If you delete the step from the sequence instead, the results don't show that it is missing.

## Skip setting

`skip` takes a reason, or `true`. You can write it on a step of the sequence, or in a [profile](../profiles/profiles.md), a file that changes a sequence's settings for one situation. This profile is for the bench without an oven:

```yaml
# profiles/no_oven.yaml
description: Bench without an oven
sequence: warm_board
test_phase: development
steps:
  burn_in:
    skip: "no oven on this bench"
```

`burn_in` is a step of the [warm board sequence](dependencies.md#requirement). On the step itself, the setting looks the same:

```yaml
# sequences/warm_board.yaml (under steps:)
  - name: burn_in
    action: tests/bench.py::burn_in
    params: {seconds: 2}
    requires: [rail]
    skip: "no oven on this bench"
```

If both state `skip`, the profile's value applies.

On a step that calls [another sequence](called-sequences.md), `skip` leaves out every step of the call, its cleanup included. In a profile, `call/step` names one step inside it.

**A cleanup step can be skipped too.** If you skip `power_off`, the supply stays on after the run.

## Skipped dependents

`testerkit show` prints the reason. This is from a run with `pytest --test-profile no_oven`:

```text
Step Results:
   3. burn_in [steps]: skipped
      skipped by profile no_oven: no oven on this bench
```

A step that [requires](dependencies.md) a skipped step is skipped as well. In the warm board sequence, `rail_warm` requires `burn_in`, so it is skipped too.

To run `rail_warm` without the burn-in, remove its requirement in the same profile:

```yaml
# profiles/no_oven.yaml (under steps:)
  rail_warm:
    requires: []
```

**The board is then cold, and the reading is still saved as `rail_warm`.**

**A skipped step doesn't make a run fail.** This run is `passed`. If `skip` leaves out every step, the run is `skipped`. If marks in the code skip every step, no run is saved.

## Skip removal

`skip: false` in a profile runs a step that the sequence skips:

```yaml
# profiles/lab.yaml (under steps:)
  burn_in:
    skip: false
```

The steps that require it then run too, if it succeeds.

## pytest skips

A test can also be skipped in its code, in the ways [pytest offers](https://docs.pytest.org/en/stable/how-to/skipping.html):

| In the code | In the results | `skip: false` runs it |
|---|---|---|
| `@pytest.mark.skip(reason="...")` on the test function | `skipped`, with the reason | yes |
| `pytest.skip("...")` inside the test | `skipped`, with the reason | no |
| `@pytest.mark.skipif(condition, reason="...")` | `never_ran`, without the reason | no |

In a sequence, a step skipped by `skipif` is shown with the text `not started: the run ended before it started`, although the run went on. pytest's own output has the reason, with `pytest -rs`.

## Recorded reason

`testerkit show` prints the reason under the step. It says what left the step out:

| Reason | Left out by |
|---|---|
| `skipped by sequence warm_board: no oven on this bench` | `skip` in the sequence |
| `skipped by profile no_oven: no oven on this bench` | `skip` in the profile |
| `step 'rail_warm' requires 'burn_in', which was skipped` | a requirement that wasn't met |
| `step 'rail' not run: setup step 'power_on' errored` | a setup step that failed or errored |
| `not selected (narrowed by -k burn_in)` | a [selection of steps](step-selection.md) on the command line |

With `skip: true`, the text ends after the name of the file. An empty reason, `skip: ""`, is an error.

A step that the run didn't reach, for example after an error, is `never_ran` instead of `skipped`.

A [phase](../profiles/phases.md) can refuse runs in which steps were left out on the command line. A `skip` in a file is allowed there. [Policies](../profiles/policies.md) has the details.

## Related pages

- [Dependencies](dependencies.md): steps that need an earlier one.
- [Write a profile](../profiles/write-a-profile.md): change a step for one situation.
- [Outcomes](../runs/outcomes.md): what `skipped` does to a run.
