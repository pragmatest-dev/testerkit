# Set up a station PC

At the end of this page, the computer at a bench has your project, knows its instruments, and shows the screen where an operator presses Start. You need a [project](../configuration/projects.md) in a git repository that works on another computer.

TesterKit is meant for Windows and Linux; its automated tests run on Linux only today. The commands are for Linux, with the Windows form where it differs.

## Installation

On the computer where the project works, activate the project's virtual environment, the folder with its Python packages. Then write down the version of every installed package, and commit the file:

```bash
pip freeze > requirements.txt
git add requirements.txt
git commit -m "Fix versions"
```

On the station PC, install git, the same version of Python, and the software your instruments need, such as a [VISA library](../stations/find-instruments.md#backends). `requirements.txt` doesn't include software from outside Python.

## Project copy

Copy the project and install its packages in a new [virtual environment](https://docs.python.org/3/library/venv.html):

```bash
git clone <address of your repository> power-board
cd power-board
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows, use these lines in PowerShell instead of the `python3` and `source` lines:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

In a new terminal, repeat the `cd` line and the one that activates the environment.

Then check the files, and run the tests with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values:

```bash
testerkit validate
pytest --mock-instruments --use-auto-answers --test-phase development
```

`validate` ends with `0 failed`, and pytest with the number of tests that passed. `--use-auto-answers` confirms plain messages to the operator. Any other question needs an [auto answer](../tests/automatic-answers.md#an-auto-answer-for-each-prompt) in the sequence. Both options need the `development` [phase](../profiles/phases.md).

## Station check

The project's files hold a bench's addresses and the name of its computer. TesterKit keeps no bench settings outside the project.

**Do this before the first run with real instruments.** On a computer that no file names, a run can still choose a station, for example the only one, and controls the instruments at that station's addresses.

```bash
testerkit station setup
testerkit station check
```

`setup` finds the instruments, asks for their roles, and writes the computer's name. For a second bench of the same design, give the same station id. If the station file already names the first bench's computer, `setup` leaves that file as it is and writes this bench's addresses to a file in `assets/`. **Check that its list of changes has every role,** and add any other to that file by hand: a run stops until [every role has an address](../stations/assets.md#station-copies). [Set up a station](../stations/set-up-a-station.md#second-bench) shows this case. `check` connects each instrument. Its first line has to name this computer:

```text
station: bench_01 (hostname bench-pc-1)
```

If it says `(the only station definition)` or `(default_station)` instead, no file names this computer.

Commit and push the files that `setup` wrote. Then test a board that you know is good, with the real instruments:

```bash
pytest --no-mock-instruments --test-phase development --uut-serial-number GOOD-01
```

Replace `GOOD-01` with the board's serial number.

## Server start

In the project folder, start the operator screens:

```bash
testerkit serve
```

```text
testerkit: stopping serve stops its runs and waits for their cleanup
NiceGUI ready to go on http://127.0.0.1:8000
```

Open `http://localhost:8000` on this computer. On the [Launch](../operator-ui/launch.md) screen, the operator chooses what to run and presses **Start Test**.

`testerkit serve` shows the project of the folder it is started in. To start it when the computer starts, use the operating system's own settings, with the project folder as the working folder and the full path of `.venv/bin/testerkit` as the command, on Windows `.venv\Scripts\testerkit.exe`. Stopping it waits for the [cleanup of its runs](../runs/stop-a-run.md#stopped-server) without a time limit. Don't let the system end it earlier, because an output could stay on.

## Updates

When no test is running, stop `testerkit serve` with Ctrl-C. With the virtual environment active, get the new version of the project:

```bash
git pull
pip install -r requirements.txt
testerkit validate
testerkit station check
```

Then start `testerkit serve` again. To go back, check out the earlier commit and repeat the other commands. Your results aren't changed.

If `requirements.txt` has another version of TesterKit, read [Upgrade TesterKit](upgrades.md) first: some runs may not be listed afterwards.

## Related pages

- [Go live](go-live.md): everything to check before the first production unit.
- [Operator screens](../operator-ui/tour.md): what each screen is for.
- [Background services](../data/background-services.md): the processes that keep running after a test.
