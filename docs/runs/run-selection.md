# Run selection

Run selection is how TesterKit chooses the station, part, sequence, fixture, profile and phase of a [run](runs.md). All but the phase are files in your project. The terminal shows each choice, most with the reason in brackets.

This starts the [`07-profiles` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles) without a profile. Some lines are left out:

```text
$ pytest --uut-serial-number=SN001 --no-test-profile
station:  bench_01   (default_station)
part:  buck_3v3   (the only part definition)
sequence:  rail   (default_sequence)
testerkit: phase 'development'
collected 6 items
fixture:  buck_3v3_bench   (default_fixture)
```

`bench_01` is the file `stations/bench_01.yaml`, which the output calls a station definition. The `default_` names are settings in the project's `testerkit.yaml`.

A unit judged with another product's limits can pass wrongly. TesterKit therefore never picks one of several files that fit.

With one file of each kind, you name only the sequence, a profile if you use one, and sometimes [the fixture](#hardware-choices). Tests also run without a sequence or profile.

## Selection order

TesterKit uses the first entry that applies, from the left. Entries joined by "or" have the same rank: if they name different things, the start is [refused](runs.md#refused-start). TesterKit adds the options starting with `--` to `pytest`.

| Kind | Order | If none applies |
|---|---|---|
| [Profile](../profiles/profiles.md): settings for running a sequence in one situation | `--test-profile`, `TESTERKIT_TEST_PROFILE`, `default_profile` | no profile |
| [Station](../stations/stations.md): the file that lists a bench's instruments | `--station-definition` or `--station-serial-number`, the computer's hostname, `default_station`, the only file, not counting a [base](../configuration/base-definitions.md) without bench details | none if there is no file, refused if there are several |
| [Part](../parts/parts.md): the specification of the product | `--uut-part-number`, the only file | none if there is no file, asked or refused if there are several |
| [Sequence](../sequences/sequences.md): the tests to run, in order | `--sequence` or the profile (one with step settings but no sequence means a plain pytest run) or a sequence file given as the test path, `default_sequence` | plain pytest run |
| [Fixture](../fixtures/fixtures.md): the hardware that wires the unit to the instruments | `--fixture-definition`, the profile, `default_fixture`, the only file that fits | none if no test asks for one, asked or refused if several fit, refused if none does |
| [Phase](../profiles/phases.md): the stage of testing the product is in | `--test-phase development`, the profile or `--test-phase` | `development` |

"Asked or refused": you are asked, in every phase. Where nobody can answer, as on a build server with `CI` set, the run is refused.

## Hardware choices

When several files fit equally, TesterKit asks or refuses the start. With a second station file and no `default_station`, the example doesn't start:

```text
ERROR: station: 2 station definitions found (bench_01, bench_02) and nothing selects one
  Fix: pass --station-definition <id>, or set default_station in testerkit.yaml
```

- **The hostname beats `default_station`.** A station file can name its computer, so all benches can share the project files. So can a [station asset](../stations/assets.md), the file of one physical bench, chosen by `--station-serial-number`.
- **A sequence that lists [`parts`](../sequences/sequences.md#parts-a-sequence-is-for) refuses another part.** So does a fixture.
- **A part has no default setting, and a profile can't name one.** This holds even if no test uses the part. If several files have the same part number, give `--uut-part-number` and `--uut-revision`.
- **A fixture fits** if its file allows the chosen part and station, and they have the pins and instruments it connects. If you, the profile or `default_fixture` name one, it is used even if no test needs it. Otherwise TesterKit looks for one only if a selected test asks for it, [such as with the argument `pins` or `connections`](../fixtures/use-connections.md). A test that only loops over `context.connections` doesn't: name the fixture, or the step is `errored`.

## Instruction choices

The profile and the sequence say what is tested and with which limits. Neither is used just because it is the only one. When no sequence or profile applies, the terminal lists them.

- **A test path keeps the sequence.** `pytest tests/test_rail.py` runs the steps of the default sequence [that use those tests](../sequences/step-selection.md). If none does, the start is refused.
- **For one run without the defaults,** use `--no-test-profile` and `--no-sequence`.

## Conflicts

The start is also refused when:

- the chosen name has no file
- you give both `--test-profile` and `--no-test-profile`
- you or the profile name a sequence and you give `--no-sequence`
- the station isn't in the profile's `stations:` list, which only checks the choice
- the named fixture doesn't fit, `default_fixture` included, even if another would

**`--fixture-definition` in place of the profile's fixture** gives a warning.

## Announced reason

The brackets name the entry that applied, such as `hostname` with the computer's name, or `from profile development`.

- **A part you were asked for** is shown with `--uut-part-number`.
- **With pytest's `-q` option,** only the fixture and the phase are shown.

## Related pages

- [Several products on one bench](several-products.md): name each product's files.
- [Projects](../configuration/projects.md): the project file and its folders.
