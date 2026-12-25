# VS Code extension: design notes

Status 2026-12-23: proposed to the owner, first version not yet formally approved; the owner asked for
progress and screenshots. Branch `build/vscode-extension`. Code goes in `editors/vscode`, plain JavaScript
without a build step, like LVKit's.

## Where things go

| Place | First version | Later |
|---|---|---|
| Left panel | Run, Needs attention, Project (by kind), Runs (grouped by unit) | instruments reachable and who holds them |
| Document tab | a run's results page, or its live page while it runs | failure chart, instrument panels |
| Inside a sequence file | Run above the file and each step | past values beside a limit |
| Bottom bar | one item: the run in progress, else station and mock or real | |
| Command bar | run sequence, run settings, open last run, open last failure | |
| Pop-up | a failed run, with Open | operator questions |

- The serial number is asked for on every run, never remembered.
- No second test list: Microsoft's Testing panel already shows sequence steps (Y219 to Y221).
- No settings that the YAML files already hold.

## Where the data comes from

- File names from the project folders; everything that needs TesterKit's rules from one background
  `testerkit mcp serve` (stdio, no port). `testerkit serve` only for pages in a tab.
- Measured on examples/12-parallel-sites: about 2 s to start, then 1 to 3 ms a list (54 ms the first).
  A CLI call each time is 1 to 2.5 s. A large project is not measured.
- Runs have no push over MCP or HTTP; the panel polls.

## To find out first

- Does a `testerkit serve` page load and stay live in a VS Code tab, from WSL, Codespaces and Cursor?
  Use `vscode.env.asExternalUri`, never a fixed localhost. If not, open the browser.

## For the editors session (separate work, owner 2026-12-23)

- The local UI edits stations, parts and fixtures, and has the fixture designer. Sequences and profiles
  have no editor. The instrument editor was retired (ROADMAP "Editors", Y218 (93), (105)).
- The cloud does not edit config; it reads the customer's git (testerkit-server docs/24).
- Checked by running the save code behind the pages on two small files: saving a part and a station
  without `base:` deletes every comment; the station also gains `mock: false` and `mock_config: {}`.
  Y190 already requires in-place edits that keep comments, for `station setup` and `fixture setup`.
- VS Code can open one file as a form or as text, so a form can edit the same document: undo, the unsaved
  mark and git changes then work as for any file.

## What the first version showed (2026-12-24)

Tested in code-server 4.151 (VS Code 1.151) on WSL. Desktop VS Code, Codespaces and Cursor are not tested yet.

- The results page and the live page load in a tab, and the live page keeps updating.
- A run started as a VS Code task kept running through a page reload and finished. Its terminal did not come back.
- The page's own menu takes about 40% of a tab opened beside the code, and tables are cut off.
- The live page says "Launch: Starting…" for a run that TesterKit's own launch page did not start.
- A step with an outcome but no end time is still running: a sweep reports its outcome so far.
- A run can start and end between two checks, so a failure is told from the list of ended runs, not from having seen it run.
- The free port for the pages can be taken before the server starts, so the extension tries again on a new one.
- code-server serves ports under a path by default, and TesterKit's pages do not connect there. They need a host name per port.
- Names differ: the command line says `--uut-serial`, the API filter says `uut_serial_number`.

## Debug (2026-12-24)

- VS Code's own pytest support: Run is a hidden process with its output in Test Results, and does not stop at
  breakpoints; Debug is a debugger session, which does. The extension has both, for a sequence or one step.
- A debugger that launches the run kills it on Stop (SIGKILL to the process group on Linux), so cleanup never runs.
  The extension starts the run in its own terminal and the debugger only connects. Stop and Restart send Ctrl+C to
  that terminal: checked, the run ends `terminated` and its cleanup step ran. Restart waits for that cleanup.
- debugpy takes one connection: testing its port by connecting uses it up. So the debugger listens and the run connects.
- Open: with `timeout_seconds: 5` on the step, a 12 s pause at a breakpoint and then Continue hangs the run; a 2 s
  pause does not. Also on main at 0b5a0218. pytest-timeout skips its limit when a debugger is attached.

## Step section in the debugger (2026-12-24, owner: yes)

- While a run is paused, Run and Debug shows what the harness holds for the step: inputs, limits at those inputs,
  observations, vector, retry, connection, station (with simulated roles), part, profile. The test need not take `context`.
- It asks `testerkit.execution.paused_step.paused_step()` through the debugger. Read only. A limit worked out by the
  project's own code is named, not run. It also answers in a session VS Code's Testing panel started (not tried yet).
- VS Code puts an extension's section last and closed. The extension opens it once; the user can drag it.
- Needs VS Code 1.90 (`activeStackItem`).

## Setup panel (2026-12-24)

- **TesterKit is never bundled** (owner "Yes"). LVKit bundles its program and ignores the repo's; it only reads files.
  TesterKit imports the project's tests, drivers and plugins, so only the project's Python can run them.
- Like Git's panel before there is a repo: one message and its buttons in place of the views. States: no folder, no
  `testerkit.yaml` (Create Project), TesterKit not detected (Install, Choose Python), older than 0.8.0 (Update, Choose Python).
- A VS Code welcome message is fixed text, and a view with a dynamic message hides its buttons. So the version and the
  environment found are in the panel's title.
- Every button shows its commands first. `uv add` in a uv project, else `uv pip` or `pip`; never into the system's Python.
  Create makes the project its own `.venv`: the first version borrowed the one in the shell's `VIRTUAL_ENV`.
- A source checkout is accepted whatever its number, which is the last release's.
- Needs Attention runs `testerkit validate --json`. The MCP `validate` needs a path, and `.` includes the `.venv`,
  whose YAML files were all reported as errors. A whole-project validate in MCP and HTTP belongs to the API cleanup.
- Checked in browser VS Code on WSL with uv and a stand-in 0.8.0 package. The commands without uv were checked as text only.
  Not tried: Windows, macOS, conda, desktop VS Code.

## Step marks and Rerun Failed (2026-12-24)

- What VS Code's own test runner gives a Python test: a pass/fail icon in the gutter, the failure beside the line, and
  Rerun Failed Tests. Steps in a sequence file now have the same, from the stored runs, so a run from a terminal counts too.
- A mark is the step's last result in the newest 10 runs of that sequence. It names the unit, and says "(simulated)" first,
  because a narrow window cuts the end off. Hover shows all of it.
- Rerun Failed picks the failed steps by path (`call/step` inside a called sequence) and uses the failed run's unit, sequence,
  profile and station. It is a narrowed run (Y137): the other steps are SKIPPED, "not selected" (Y138).
- **A partial pass does not clear a unit.** Needs Attention looked at the latest run only, so passing one step, or another
  sequence, cleared a unit that had failed. Now a unit stays until the whole of the sequence it failed passes; its row in Runs
  keeps the failed icon, and the partial run reads "passed (some steps)".
- Checked in browser VS Code with simulated instruments: fail, rerun, partial pass (still listed), whole pass (cleared).
  Not run: rerun inside a called sequence (its path was checked with pytest's collection).
- Outside `development` a partial run does not start (`all_steps_selected`). The extension says that it did not start and
  offers **Run Whole Sequence**. It goes by pytest's exit code 4, not by the text, so every refusal is shown. Checked with a
  `production` profile.
- **Stop** for a run without the debugger sends Ctrl+C to the run's own terminal, as Stop in the debugger does. It reaches only
  runs started from this window; `testerkit stop` (issue 137) would reach the others. Checked: the step ends, cleanup runs, the
  run is saved as "stopped with Ctrl-C", with and without the debugger.
- **Tests**: `npm test` in `editors/vscode` (also in CI) runs the extension's own logic on Node's test runner with a stand-in for
  the `vscode` module, so it needs no packages. What VS Code draws is still checked by hand. They found that a step whose
  `name:` is not its first key had no Run button and no mark; fixed.
- "No runs yet" and "no unit's latest run failed" showed while the lists were still loading. They now wait for the lists.
