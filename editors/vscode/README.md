# TesterKit for VS Code

Run TesterKit sequences from the editor and see what happened.

![A sequence file with each step's last result beside it, and the unit that failed under Needs Attention](https://raw.githubusercontent.com/pragmatest-dev/testerkit/main/editors/vscode/pictures/results.png)

**Tried on Linux only so far,** in VS Code in the browser. Nobody has tried it on Windows, on macOS or in the desktop
program yet. If you use it there, check first that **Stop** runs your cleanup, with no unit connected.

- **Run**: the profile, sequence, station, instruments, part and UUT the next run uses. Click one to change it.
  Development runs use the UUT you set there without asking, so you can repeat a test on it. Runs in any
  other phase ask each time. A fixture with several sites asks for each site's unit.
- **Needs Attention**: files that do not load, and units that failed a sequence and have not passed the whole of it since,
  with the reading and its limit. Rehearsals don't count.
  It is collapsed while nothing does.
- **Project**: sequences, profiles, parts, stations, fixtures and instruments.
- **Runs**: the project's 10 latest runs, newest first, with their steps and readings, updated while a run is in progress.
  **All Runs** opens the Results page, which lists the runs of every project in the same results folder.
  A project is known by its `name` in `testerkit.yaml` and its git repository. Worktrees and branches are the same project.
- **Run sequence**, **Run step** and **Debug** above the lines of a sequence file. Debug stops at breakpoints in
  tests and drivers; Stop ends the step and runs the sequence's cleanup. It needs the Python Debugger extension.
- **Stop**, in the Run section while a run started here is going: the step ends and the cleanup runs. Pressing it again never
  skips the cleanup.
- **Each step's last result** beside it in the sequence file: passed or failed, the reading, the unit and the time.
  A result from another git branch names it, such as `passed on new-bench`.
- **Rerun failed**, above a sequence whose last run failed and on a failed run: only the failed steps, on the same unit,
  site, profile, phase, fixture and station. A rehearsal is rerun as a rehearsal. Setup and cleanup run too.
- **A run that does not start** (a phase that requires every step, or a file that does not load) tells you so. When only the
  steps you picked were refused, it offers the whole sequence.
- **Step**, in the Run and Debug panel while a run is paused: the step's inputs, limits, outputs, station and part,
  also when the test does not take `context`. Drag it higher if you like; VS Code puts it last.
- A run's page opens in a tab, like a file. Drag the tab to the side to see it next to your code.
  Pages are light or dark as your VS Code theme is, unless you choose Light or Dark in the page.
- **Testing view**: VS Code's own list shows the project's tests, or the steps of its default sequence. The extension turns
  on pytest for the `tests` folder in `.vscode/settings.json`, unless you chose a test setup there already. It needs the Python extension.
- **AI assistants**: Copilot gets TesterKit's tools from the extension, in VS Code 1.101 or newer. **Set Up AI Assistant** adds
  the skills that tell it when to use them. For Claude Code, Cursor, Cline and Codex, it runs the matching
  `testerkit setup` command. It is in the **…** menu of the Run and Project sections, in the Command Palette, and in the section itself while the
  assistant in your editor is not set up. The tools can start runs and change project files; whether the assistant
  asks first depends on its own settings.

![A step stopped at a breakpoint, with its inputs and limits in the Step section](https://raw.githubusercontent.com/pragmatest-dev/testerkit/main/editors/vscode/pictures/debug.png)

TesterKit itself comes from your project's Python, never from the extension, so the editor, the terminal and your
tests use the same one. The panel says what is missing and offers to fix it:

- **Create Project** in a folder without a `testerkit.yaml`: choose **Blank** or one with an example test, and the AI
  assistant to set up. It installs TesterKit in the folder's own `.venv`, or the Python
  you chose, and adds the project's files.
- **Install TesterKit** when the project's Python does not have it, or **Choose Python** if another one does.
- **Update TesterKit** when it is older than 0.8.0, which this extension needs.

Each shows its commands before it runs them. With Copilot in the editor, **Install** has a second button that adds
its skills too, and **Update** renews them. Later, **Install or Update TesterKit** and **Choose Python** are in the **…** menu of the Run and Project sections.
It uses the Python named in `testerkit.python`, then the project's `.venv`, then the interpreter chosen in the Python extension.
