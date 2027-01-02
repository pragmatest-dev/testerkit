# Validation

Validation is the check that a project's YAML files are correct: TesterKit knows every setting in them, and names such as a step's test lead to something that exists. A limit with `min:` instead of `low:` is a mistake it finds.

A run checks the files it reads and stops before the first test if one is wrong. `testerkit validate` finds the mistake earlier: it checks the whole [project](projects.md) without a run.

## Checks at load

Every time TesterKit loads a file, it checks the settings. A message calls the name of a setting a key. This sequence has a wrong one in a limit:

```yaml
# sequences/rail.yaml (invalid)
steps:
  - name: within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {min: 3.2, high: 3.4, unit: V}
```

```text
sequences/rail.yaml: steps.within_spec.limits.v_rail: 'min' is not a limit key. Did you mean 'low'?
```

The messages on this page are shortened: TesterKit prints the full path of the file. For a sequence, pytest prints a long traceback, and the message is on the last lines that start with `E`.

A run also reads files that it doesn't use. A mistake in any profile stops it, and one in another station, part or asset file can too.

`testerkit station list`, like the `list` commands for sequences, parts, fixtures and instrument definitions, still works when a file is wrong. It shows the file with its problem, here a station whose `dmm` entry holds only an address:

```text
bench_01
bench_load  (problem: stations/bench_load.yaml: instruments.dmm.type: a role needs `type`, or a `definition` that gives one)
```

## Validate command

Run it in the project folder or a folder inside it. Outside a project, in a folder without definition files, it prints `No YAML files found.` and exits with code 0, as if all were well.

```bash
testerkit validate
```

```text
instruments/bench_dmm.yaml passed
instruments/bench_psu.yaml passed
instruments/generic_dmm.yaml passed
instruments/generic_psu.yaml passed
parts/buck_3v3.yaml passed
stations/bench_01.yaml passed
fixtures/buck_3v3_bench.yaml passed
sequences/rail.yaml failed
sequences/rail.yaml: steps.within_spec.limits.v_rail: 'min' is not a limit key. Did you mean 'low'?
testerkit.yaml passed

8 passed, 1 failed
```

It checks `testerkit.yaml` and the files in the [project's folders](projects.md) for each kind. It skips a file whose name starts with `_` or doesn't end in `.yaml`. To check less, name files or folders, as in `testerkit validate stations`. `testerkit validate .` checks the whole project, the same as without a path. A YAML file elsewhere, such as one in `.venv` or `old/`, is checked only when you give its path.

An assistant runs the same check through the [MCP server](../ai-agents/mcp-server.md#validation).

Besides the settings, it checks what the files refer to. For example:

- a step's test exists, and has an argument for each name under the step's `params` and `sweeps` (a test that takes `vectors` walks its own sweeps)
- a sweep has values: `[]` is an error
- every argument of a step's test gets a value or has a fixture; if not, you get a `warning:` line and the file still passes
- a role under a step's `roles` that the test doesn't take, when no Python file of the project writes its name, is a `warning:` too, since a fixture of an installed plugin can take it
- a station's drivers can be loaded, which imports their Python modules
- the pins and roles in a fixture exist in its parts and stations
- `default_profile` in `testerkit.yaml` names a file in `profiles/`, and `default_station` and `default_fixture` name a file in `stations/` and `fixtures/` — a `default_station` may also be a path to an existing file, as a run takes it
- a name under a step's `connections` that no fixture has
- each pin of a [characteristic](../parts/characteristics.md) is under the part's `pins`, when the part lists pins
- a fixture connection that states a `net` states the [net](../parts/pins.md#nets) of its pin
- a `characteristic` that a step's limit names is one the part has
- the values a step sweeps are all inside the bands of the characteristic that its limit reads
- at each planned point, the selected band supplies the value the step's [comparator](../limits/spec-limits.md) needs
- a `callable` limit that a step calls names a function that its module has, when one module file in the project has that name and it imports; the command imports it to see
- a param that a sequence declares and nothing uses is a `warning:`
- a name in a capability's `channels` or a characteristic's `pins` that looks like a range, such as `CH1:4` or `CH1-CH4`, is a `warning:`: it is read as one name, and the line gives the list to write for several (a list of more than eight names shows the first two and the last)

For a fixture without `parts:`, a `net` is a mistake only when no part that has all the fixture's pins puts the pin on that net. With several parts, a characteristic or a swept value is a mistake only when none of the parts can take it. A run takes characteristics and swept values from the one part it tests. It checks a fixture's nets against every part under the fixture's `parts:`, or, without `parts:`, against the part it tests.

The command doesn't check the part values and `callable` limits of a step that is skipped, or whose test has a `skipif` mark.

A profile is checked as a run of it applies it, see [Profile checks](#profile-checks).

A file that [builds on](base-definitions.md) a wrong file fails too. For a station or fixture, the message names the file with the mistake. For an instrument definition or part, it can name the file that builds on it, so correct the base first.

A file named `testerkit.yaml` in one of the folders for a kind, such as `stations/`, is a mistake: rename it. One in another folder below the project belongs to a project of its own.

A wrong setting in `testerkit.yaml` ends the check there, because the other files depend on it. The command lists all wrong settings of that file, and says that the other files were not checked.

With a correct `testerkit.yaml`, it lists the problems of all files in one run. A message that only follows from another one is left out, so run it again after the fixes.

A warning does not fail a file: the file passes and the exit code stays 0. Besides those above, the command warns of a `when:` name that is close to one declared under [`condition_names`](../limits/condition-names.md), and of an instrument type that is a synonym of another.

If a file fails, the command exits with code 1, so a script can stop on it. `--json` prints the result for a program to read. Each file has its `errors`, `warnings` and `notes`, and each warning and note has the `file`, the `field` it is about, the `problem` and the `fix`. `GET /api/validate` and the MCP tool return the same.

A `note:` line says something that may well be as you want it. A fixture that connects a [characteristic](../parts/characteristics.md) at some of its pins and not at all of them gets one, because a loop over the characteristic leaves the other pins out. The fixture still passes, and a run does not change:

```text
fixtures/bench.yaml passed
  note: fixture "bench" connects output_voltage at J1 and J2, not at J3; if that is not on purpose, connect J3 under `connections:`
```

A characteristic with no connected pin gets no note. The parts are the ones under the fixture's `parts:`. Without `parts:`, there is a note only when exactly one part has all the fixture's pins. A fixture with [sites](../fixtures/sites.md) is checked for each site, and the note names the site when it does not hold for all.

**A run can still stop on a file that passed.** The command doesn't find these, for example:

- a name under `characteristics` that the part doesn't have
- a phase that refuses the run
- a `callable` limit whose module the command can't import, or whose module name fits no file or several files in the project
- a `callable` under the `limits:` of a whole sequence, or in a profile that names no sequence
- an argument that gets no value: it is a `warning:`, since the command can't know every fixture
- a connection that exists in one fixture but not in the one the run uses

## Profile checks

For a [profile](../profiles/profiles.md) with a `sequence:`, the command lays the profile over the sequence and checks what a run of the profile would check: the steps the profile names, its sweeps, params, `requires` and `roles`, and the bands of each limit against the vectors the profile gives. It does this with each station that the profile's `stations:` lists, or with each station of the project. Under a profile that passed, you see its own numbers of vectors.

A mistake that the profile makes is reported for the profile's file, with the key in that file:

```text
profiles/lab.yaml: steps.rail.sweeps.vinn: step 'rail': `tests/test_power_board.py::test_rail` has no argument `vinn`
  Fix: use one of its arguments: vin, verify, or take the `vectors` fixture to walk the sweeps yourself
```

A profile that doesn't load is reported once, for its own file. The sequences and the other profiles are still checked, without it.

A mistake that the sequence has without the profile is reported once, for the sequence. Its profiles then show `not counted: the sequence has a problem`. If you check only the profile, the profile fails with the sequence's message.

The command also checks that the profile's `fixture` and each of its `stations` has a file. It warns when `testerkit.yaml` doesn't list the profile's `test_phase`.

For a profile without a `sequence:`, the command reads the project's test files and doesn't run them. A name under `steps:` that matches no test, or two tests, is a mistake, and so is a sweep of a name the test has no argument for. Reading doesn't show every test: a file that isn't valid Python, imports a test, or has a test class with a base class is read only in part. In a project with such a file, a name that matches no test is a `note:`, and the profile passes.

It also refuses a fixture that has the name of an instrument of a station, in a `conftest.py` file, a test file or a test class ([roles](../stations/roles.md)). It reads these files without running them. A fixture that a test class inherits from a class in another file, or that a file only imports, is found by the run and not by this command.

The command reads the tests without pytest. A name that matches no test, or two tests, is a mistake when the pytest configuration leaves no doubt about the tests of the project, as in a new project from `testerkit init`. It is a `note:` when pytest can find other tests than the command reads: `testpaths` doesn't name the folders of all the test files, `python_files`, `python_functions` or `python_classes` hold other values than pytest's own or those of `testerkit init`, or `addopts` names one of these settings, a path, `-c`, `--rootdir`, `--ignore`, `--deselect`, `-p` or `--import-mode`. The command doesn't check a sweep of a test with `parametrize` `ids`.

A profile with a `test_phase:` other than `development` gets a `note:` when it turns on mock instruments or `use_auto_answers`, or gives a step `mocks:`. A run in that [phase](../profiles/phases.md) doesn't start with them. The command doesn't check the `mocks:` of a sequence or `mock: true` in a station.

## Refused values

A value that can never be right is refused with one message, which names the file, the key, what is wrong and what to write. `testerkit validate` reports it, a run that loads the file stops before its first step, a save over HTTP or MCP writes nothing, and the [editors](../operator-ui/editing.md) don't take it as it is typed.

| Refused | Where |
|---|---|
| a range whose `low` is above its `high` (equal ends are allowed) | `range` of a signal, condition, control, attribute or band, and a band's `when`, in instrument and part definitions |
| a negative accuracy (`pct_reading`, `pct_range`, `absolute`) or resolution (`bits`, `digits`, `value`) | instrument and part definitions |
| a negative `sigma` of a mock reading | `mock_config` of a station or fixture role |
| `cal_due` before `cal_last` | instrument and fixture assets |
| a switch route with no channel, one channel twice, or a negative `settling_seconds` | fixture connections |
| a route channel that the switch doesn't have, or an instrument channel or terminal that the instrument doesn't have | fixture connections, when the role's instrument definition lists its `channels` (or the channel its `terminals`) |
| a unit of another quantity, such as `ac_voltage` in `A` | instrument definitions: the `voltage` of `dc_voltage` and `ac_voltage`, the `current` of `dc_current` and `ac_current`, the `resistance` of `resistance`, and the capability's `unit`. A prefix such as `mV` is fine, and `ac_voltage` may be in `Vpp`, `dBm` or `dB` |

Limits in tests, sequences and profiles have [their own rules](../limits/limits.md#refused-limits).

## Problem format

A message has these parts, though some lack the field, the line or the fix:

```text
stations/bench_01.yaml:13: name: duplicate key
  Fix: keep one 'name:' entry
```

| Part | Here |
|---|---|
| File | `stations/bench_01.yaml` |
| Line | `13`, given only for some mistakes, such as a repeated setting |
| Field | `name`; the names above it come first, as in `instruments.dmm.type` |
| Problem | `duplicate key` |
| Fix | what to change, if TesterKit can tell |

A step of a sequence is named, as in `steps.within_spec.test`. In another list, the field has a number that starts at 0.

`Extra inputs are not permitted` means that the setting is unknown, often because it is misspelled. In a step of a sequence, the fix names the setting with the nearest spelling, if there is one, and lists those that the step or entry takes. `(and 2 more)` at the end means that the file has further mistakes, which appear once you correct the first. For a file that isn't valid YAML, the message names the line, as in `line 2 is not valid YAML`, but not the field.

## Retired keys

A key that an earlier version of TesterKit used and this one doesn't is an error. For many of them, the message names the replacement:

```text
fixtures/buck_3v3_bench.yaml: uut_resource: `uut_resource` is no longer a key here
  Fix: use `uut_resource_name:`
```

No command converts old files. Change the key in the file yourself.

## Hardware checks

`testerkit validate` doesn't connect to an instrument, so a wrong address passes. These commands compare the files with the hardware:

- `testerkit station check bench_01` connects each instrument of a station, and compares what it reports with the files.
- `testerkit fixture check buck_3v3_bench` checks a fixture's wiring against the files, and connects the fixture's own instruments, if it has any.

## Related pages

- [Editor support](editor-support.md): see many of these mistakes while you type.
- [Set up a station](../stations/set-up-a-station.md): write the files for a bench and check its instruments.
- [Command line](../reference/cli.md): every option of the commands.
