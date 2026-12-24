# Set up a station PC

This page takes you from a blank PC to an operator pressing Start: install, check, start at boot, update, and go back when an update is bad.

It's for whoever looks after the bench PCs. Without a fixed recipe, every PC ends up with slightly different versions, and a unit can pass on one bench and fail on the next. On your own laptop, `pip install testerkit` is enough.

> **Draft note, remove before publishing.** Checked on Linux with TesterKit 0.7.2 from PyPI and uv, 2026-12-23. The install, the locked versions, `validate`, the runs, the offline install and the start of the operator UI were run. The service file was checked with `systemd-analyze verify`, but not installed, and no PC was restarted. The `git` commands were not run. `station check` was tried again on main `e48fa091`, and finds the project's drivers without `PYTHONPATH`. WAITS: the next release, for that line. **Everything about Windows is not tested.**

OPEN: Which operating systems may these docs promise? TesterKit's own tests run on Linux only (Python 3.11 to 3.14). (docs-plan.md, question 9)

OPEN: Which section does this page belong to? (docs-plan.md, question 7)

## Before you start

You need:

- the test project in git, with a [station file](../set-up-the-bench/stations.md) for this PC
- [uv](https://docs.astral.sh/uv/getting-started/installation/), which installs Python and the packages
- the [VISA library](../set-up-the-bench/find-and-address-instruments.md#install-a-visa-library) and vendor drivers your instruments need. uv doesn't install those, so write their versions down

Use one user account for everything on this page. Results are saved in that user's own folder unless the project says otherwise, so a second account wouldn't see them.

## Fix the versions

List what the project needs, with exact versions:

```toml
# pyproject.toml
[project]
name = "power-board-tests"
version = "1.4.0"
requires-python = ">=3.12"
dependencies = [
    "testerkit==0.7.2",
    "pyvisa-py==0.8.1",
]

[tool.uv]
package = false

[tool.pytest.ini_options]
pythonpath = ["."]
testpaths = ["tests"]
```

```bash
uv lock
```

This writes `uv.lock`, with the exact version of every package, the ones TesterKit needs included. Commit both files. The lock file is what makes two PCs the same.

## Install

On the station PC:

```bash
git clone <your repository> /srv/power-board
cd /srv/power-board
git checkout v1.4.0
uv sync --locked
```

`--locked` installs exactly what the lock file says. If somebody changed `pyproject.toml` and forgot the lock file, it stops:

```text
The lockfile at `uv.lock` needs to be updated, but `--locked` was provided.
To update the lockfile, run `uv lock`.
```

## Check it before the first unit

Do these in order. Each one finds what the one before can't.

| Run | Finds |
|---|---|
| `uv run --locked testerkit validate` | Mistakes in the YAML files |
| `uv run --locked pytest -v --mock-instruments` | Broken tests and missing packages, with no bench |
| `uv run --locked testerkit station check bench_1` | Wrong addresses and wrong instruments |
| `uv run --locked pytest -v --uut-serial GOOD-1` with a board you know is good | Wrong wiring |

```text
instruments/tutorial_dmm.yaml OK
instruments/tutorial_psu.yaml OK
stations/bench_1.yaml OK
testerkit.yaml OK

4 passed, 0 failed
```

The first two also work on a build server, so run them there before you release a version. The mock run needs values for the readings: see [Mock instruments](../build-tests/mock-instruments.md). Look at its result with `testerkit show`. Here `mock_config` was missing, and pytest still said `1 passed`:

```text
  UUT Serial: CHECK-1
  Outcome: errored
  v_rail: — V [errored]
```

For a line, also do the list in [Production runs](production-runs.md#before-the-first-unit).

## Start the operator UI at boot

`testerkit serve` starts the pages the operator uses. On Linux, let systemd start it:

```ini
# ~/.config/systemd/user/testerkit.service
[Unit]
Description=TesterKit operator UI

[Service]
WorkingDirectory=/srv/power-board
ExecStart=/srv/power-board/.venv/bin/testerkit serve
Restart=on-failure

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now testerkit
loginctl enable-linger
```

The last line lets it start at boot, before anybody logs in. `WorkingDirectory` matters: TesterKit serves the project in the folder it was started from.

On Windows (**not tested**), make a task in Task Scheduler that starts when the operator logs on. The program is `.venv\Scripts\testerkit.exe`, the argument is `serve`, and "Start in" is the project folder.

Open `http://localhost:8000` in the browser and set it as the start page. The operator chooses the test there and presses Start.

> **There is no login.** By default only this PC can open the UI. Read [Who can reach TesterKit](who-can-reach-testerkit.md) before you open it to others.

## Update, and go back

Give every release a git tag. To move a PC to a new one, wait until no test is running:

```bash
cd /srv/power-board
git fetch --tags
git checkout v1.5.0
uv sync --locked
systemctl --user restart testerkit
```

Then repeat the checks. If the new tag also brings a new TesterKit, read [Upgrade TesterKit](upgrade.md) first.

If it's bad, do the same with the old tag. The code, the limits and the packages all go back together, because they're all in that tag. Results aren't touched.

If the update changed TesterKit's data format, the old version doesn't list the runs made in between. They are still on disk. See [Go back](upgrade.md#go-back).

## Work without a network

TesterKit doesn't need the network, a server or an account to run tests. Results are saved on the PC. Only the install does.

For a PC that's never online, collect the packages on another one with the same operating system and Python version, and carry the `wheels` folder over:

```bash
# on the PC with a network
uv export --locked --no-hashes -o requirements.txt
uv run --with pip python -m pip download -r requirements.txt -d wheels

# on the station PC, in the project folder
uv venv
uv pip install --no-index --find-links wheels -r requirements.txt
```

Python itself and uv have to be there already. Afterwards, start programs from `.venv/bin/` instead of with `uv run`, which would look for the network.

## Copy a PC

Each PC gets a random **machine id** the first time TesterKit saves something. It's stored with every run, and tells two PCs apart even when they have the same name.

If you make a disk image, delete the `machine_id` file first, or all copies count as one machine. It's in TesterKit's user folder: `~/.local/share/testerkit/machine_id` on Linux, or in `TESTERKIT_HOME` if you set that. Then give each PC its own name and its own [station file or asset](../set-up-the-bench/stations.md#record-a-second-identical-bench).

## Good to know

- **The only station file is used on any PC.** A second PC without its own saves results under the first bench's name.
- **The operator's name isn't checked.** The run saves who is logged in to the PC, unless you [ask for a badge](production-runs.md#ask-for-more-than-a-serial-number).
- **Back up the results folder.** The PC has the only copy.
- **Check the PC's clock and time zone.** They decide which day a run counts in.
