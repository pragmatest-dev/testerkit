# Trace a limit

You find the limit that judged a reading and the file it was written in. You need the id of a run, from `testerkit runs`, and to know what a [limit](limits.md) is.

The run here is from the [`05-part-spec` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/05-part-spec), with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. It was started with `pytest --test-profile tight --uut-serial-number SN001`. The profile isn't in the example:

```yaml
# profiles/tight.yaml
sequence: rail   # sequences/rail.yaml
steps:
  rail_within_spec:
    limits:
      v_rail: {characteristic: rail_3v3, tolerance_pct: 1}
```

## Saved limit

Each judged reading is saved with its limit. Print the run with `testerkit show <run_id>`:

```text
Measurements:
  v_rail: 3.31 V [passed]  limit 3.267 to 3.333
```

The [run page](../operator-ui/run-page.md) shows the same on its Measurements tab, with the name of the step. Here it is `rail_within_spec`.

The saved limit has the final numbers. It doesn't say which file they came from.

## Order of places

If several places state a limit for `v_rail`, one applies. Look in this order, and stop at the first that has one:

1. the profile, under the step
2. the step in the sequence
3. the top of the sequence
4. the `verify` call in the test, as `limit=`
5. the marker `testerkit_limits` on the test
6. the [part](../parts/parts.md), if it has a characteristic with the reading's name

A profile states limits only under a step, not for all steps at once. [Setting precedence](../configuration/setting-precedence.md) has the rules behind this order.

## Sequence view

For a run with a profile, you don't have to search the files. The [Profiles screen](../operator-ui/profiles.md) lists the sequence's steps, each limit with the place that states it:

```text
rail_within_spec   v_rail (profile): +/-1% from rail_3v3
no_load_voltage    v_rail (step): +/-2% from rail_3v3
```

`no_load_voltage` is another step that measures the rail. `testerkit profile show tight --json` prints the same; the field `origin` names the place.

So the limit of `rail_within_spec` is the `tolerance_pct: 1` in `profiles/tight.yaml`, applied to the `nominal` of `rail_3v3` in the part: 3.3 V ± 1 % is 3.267 to 3.333 V.

A limit that only a marker or a `verify` call states isn't listed. For a run without a profile, `testerkit sequence show rail` prints the sequence file, without the markers.

## Old results

The view shows the files as they are now. For an older run, open its [Configuration tab](../operator-ui/run-page.md#configuration-tab), or look at its [run configuration](../data/run-configuration.md), `run_config.json`. The [Files screen](../operator-ui/files.md) lists it. It names each file the run used:

```json
{
  "kind": "profile",
  "name": "tight",
  "source": "modified",
  "path": "profiles/tight.yaml",
  "content_hash": "b4b38517..."
}
```

`modified` means that the file differed from the last git commit, or wasn't in git. The hash is shortened here. The content is saved in the [data directory](../data/data-directory.md), in `files/_sections/`, in a folder named after the first two characters of the hash: `b4/b4b38517....json`. If the profile has since changed to 0.2, this copy still has:

```text
"tolerance_pct":1.0
```

A limit in a marker or a `verify` call is part of the test's code, which isn't saved there. The run's [git commit](../data/traceability.md) leads to it.

## Related pages

- [Change a limit](change-a-limit.md): change it, and find the boards judged by the old one.
- [Sequences](../operator-ui/sequences.md): the list of sequences on the screen.
