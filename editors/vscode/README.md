# TesterKit for VS Code

Run TesterKit sequences from the editor and see what happened.

- **Run**: the profile, sequence, station and instruments the next run uses. Click one to change it.
- **Needs Attention**: files that do not load, and units that failed a sequence and have not passed the whole of it since,
  with the reading and its limit.
- **Project**: sequences, profiles, parts, stations, fixtures and instruments.
- **Runs**: runs by unit, with their steps and readings, updated while a run is in progress.
- **Run sequence**, **Run step** and **Debug** above the lines of a sequence file. Debug stops at breakpoints in
  tests and drivers; Stop ends the step and runs the sequence's cleanup. It needs the Python Debugger extension.
- **Stop**, in the Run section while a run started here is going: the step ends and the cleanup runs. Pressing it again never
  skips the cleanup.
- **Each step's last result** beside it in the sequence file: passed or failed, the reading, the unit and the time.
- **Rerun failed**, above a sequence whose last run failed and on a failed run: only the failed steps, on the same unit,
  profile and station. Setup and cleanup run too.
- **A run that TesterKit does not start** (a phase that requires every step, say) tells you so, and offers the whole
  sequence when you had picked some of its steps.
- **Step**, in the Run and Debug panel while a run is paused: the step's inputs, limits, observations, station and part,
  also when the test does not take `context`. Drag it higher if you like; VS Code puts it last.
- A run's page opens in a tab beside the code.

TesterKit itself comes from your project's Python, never from the extension, so the editor, the terminal and your
tests use the same one. The panel says what is missing and offers to fix it:

- **Create Project** in a folder without a `testerkit.yaml`: makes a `.venv`, installs TesterKit and adds the starter files.
- **Install TesterKit** when the project's Python does not have it, or **Choose Python** if another one does.
- **Update TesterKit** when it is older than 0.8.0, which this extension needs.

Each shows its commands before it runs them.
It uses the Python named in `testerkit.python`, then the project's `.venv`, then the interpreter chosen in the Python extension.
