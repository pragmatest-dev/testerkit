# Choose your starting point

`testerkit init` makes a project folder. This page helps you choose how much it puts in, says what each folder is for, and what to keep in git. You need it once per project.

If you're not sure, take `bringup`. You can add everything else later without changing your tests.

> **Draft note, remove before publishing.** Checked on main `87c5dabd` (0.7.2), run 2026-12-23. Outputs are trimmed to the lines that matter. `init --discover` was read, not run: it needs instruments.

## Choose a size

| You have | Command | You get |
|---|---|---|
| A new board and a question | `testerkit init my_project --tier bringup` | One test with its limit inside, and two simulated instruments |
| A bench other people will use | `testerkit init my_project --tier bench` | The same idea with a file each for the station, the part, the fixture and the sequence |
| A line that builds units | `testerkit init my_project --tier factory` | All of `bench`, plus profiles for production, validation and characterization |
| Tests in pytest already | nothing new | See [Add TesterKit to an existing pytest project](existing-pytest-project.md) |

All three run without hardware:

```bash
testerkit init my_project --tier bringup
cd my_project
pytest -v
```

```text
tests/test_example.py::test_rail_within_spec PASSED                      [100%]
1 passed in 0.08s
```

> **Choose a size every time.** Without `--tier`, `init` asks. In a script it can't ask, makes a project with no test in it, and `pytest` says `no tests ran`.

## Know what goes where

| Folder or file | What it says | You need it when |
|---|---|---|
| `tests/` | How to measure | Always |
| `testerkit.yaml` | The project's name, defaults and data folder | Always |
| `drivers/` | [How to talk to an instrument](../set-up-the-bench/instrument-drivers.md) | You connect real instruments |
| `stations/` | [Which instruments a bench has, and where](../set-up-the-bench/stations.md) | A second person or bench runs your tests |
| `instruments/` | [What each instrument model is](../set-up-the-bench/instrument-definitions.md) | You have a station |
| `sequences/` | [The order and the limits](../build-tests/sequences.md) | The order matters, or someone who doesn't write Python changes limits |
| `parts/` | [What the product promises](../set-up-the-bench/parts.md) | Limits should come from the spec |
| `fixtures/` | [Which pin goes to which instrument](../set-up-the-bench/fixtures-and-wiring.md) | Results should name the pin |
| `profiles/` | [What's different for one situation](../build-tests/profiles.md) | One sequence serves several |
| `assets/` | [Serial numbers and calibration](../set-up-the-bench/serial-numbers-and-calibration.md) | You have to prove which meter was used |

`init` doesn't make `drivers/` or `assets/`. Make them when you need them.

A project with five tests and the limits inside them is finished. An empty folder isn't something you still have to do.

## Let a project grow

Add one file at a time, when you miss it. Usually the first is a station:

```bash
testerkit station setup
```

It [scans the bench and writes the station file](../set-up-the-bench/find-and-address-instruments.md#let-station-setup-write-the-addresses). Then delete the fixtures `dmm` and `psu` from `tests/conftest.py`. Your tests don't change, because the station gives them a `dmm` and a `psu` with the same names.

**Don't run `init --tier bench` in a `bringup` project.** `init` never overwrites a file. Your old `conftest.py` and test stay, the new sequence asks for a test that isn't there, and nothing tells you:

```text
sequences/example.yaml: steps.output_voltage.test: … tests/test_example.py has no function 'test_output_voltage'
```

To see how the larger project looks, make one beside yours and copy what you need.

### Turn the simulation off

A new project simulates its instruments. In a `bench` or `factory` project that is written in three places. Before you trust a reading, remove all of them:

1. `mock_instruments: true` in `testerkit.yaml`
2. `--mock-instruments` in `addopts` in `pyproject.toml`
3. `stations/starter.yaml`, once you have a station of your own

One is enough to keep the simulation on. With only the second left, a station with real addresses still gets simulated readings, and nothing in the output says so. A `bringup` project has only the first, plus the simulated instruments in `conftest.py`.

### Add a test

```bash
testerkit new-test ripple
```

It asks which instruments the test uses and writes `tests/test_ripple.py` with one reading in it. That's a skeleton: put in the method your driver has, and give it a [limit](../build-tests/limits.md). If the project has a `default_sequence`, as `bench` and `factory` do, add a step for the test. Until then `pytest` leaves it out.

## One project or several?

A project is a folder with a `testerkit.yaml`. One run uses one project, and projects don't see each other's files. So keep products that share benches in one project, each with its own sequence. Start another project when the benches or the people are different.

- **Several projects can live in one git repository.** Run `testerkit init` there with `--no-git`, so that it doesn't make a repository inside yours, and with `--name`, or the project gets the repository's name.
- **Run pytest in the project's own folder,** not at the top of the repository. Its defaults don't apply elsewhere.
- **Share drivers as a package.** Put them in a repository of their own and [install it with pip](https://pip.pypa.io/en/stable/topics/vcs-support/) in each project. A copied driver gets fixed in one place and not in the other.
- **Share results by sharing the data folder.** A new project keeps its results in its own `data` folder. [Where your data goes](../fundamentals/where-your-data-goes.md) shows how to change that.

## Put it in git

Commit everything you write: tests, drivers and all the YAML files. Each run saves the commit, so you can look up later what a unit was tested with. `init` prepares a repository and commits nothing, so do that yourself:

```bash
git add .
git commit -m "First test"
```

`init` writes a `.gitignore` that leaves out what TesterKit makes: `data/`, `reports/` and `.testerkit/`. If you export results, add `exports/`.

**With uv, remove the line `uv.lock` from `.gitignore` and commit that file.** It holds the exact version of every package, and [a station PC](../run-and-operate/set-up-a-station-pc.md) needs it.

## Get help in the editor

`init` also sets up VS Code. With the [YAML extension](https://marketplace.visualstudio.com/items?itemName=redhat.vscode-yaml), it completes the keys in TesterKit's files and underlines a wrong one. Your tests appear in VS Code's test list. After an upgrade, run `testerkit schema refresh`.

In any other editor, `testerkit validate` checks the same files.

## Good to know

- **A driver in `drivers/` isn't found?** `No module named 'drivers'` means pytest doesn't look in the project folder. Add `pythonpath = ["."]` under `[tool.pytest.ini_options]` in `pyproject.toml`.
- **`init --discover` is for a bench that's already connected.** It makes a project with no example, and a station file with the instruments that answered. `station setup` does more: it asks what each one is for.
- **`--tier` with `--discover` doesn't search.** The second option is dropped without a message.

## Open

- OPEN: question 8 in docs-plan.md, whether this page becomes "Organise a project".
- OPEN: which phases the `factory` project declares (docs-morning.md, question 9).
- WAITS: phases. The `factory` project's `phases:` block and the text about it change. Today its production profile, run on simulated instruments, is saved as `development`; after the change that run won't start. See [Phases](../fundamentals/phases.md).
- WAITS: issue 27. `init` should write the `pythonpath` line.
- WAITS: issues 21 and 22. `init` should keep the name you typed, and shouldn't tell you to run pytest in a project with no test.
- WAITS: Y226. A `dmm` both in `conftest.py` and in the station will be an error. Today the test reads from the one in `conftest.py`.

## Next

[Write a test](../build-tests/write-a-test.md), or do the [Quickstart](quickstart.md) if you haven't.
