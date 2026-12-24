# TesterKit for VS Code

Run TesterKit sequences from the editor and see what happened.

- **Run**: the profile, sequence, station and instruments the next run uses. Click one to change it.
- **Needs Attention**: files that do not load, and units whose last run failed, with the reading and its limit.
- **Project**: sequences, profiles, parts, stations, fixtures and instruments.
- **Runs**: runs by unit, with their steps and readings, updated while a run is in progress.
- **Run sequence**, **Run step** and **Debug** above the lines of a sequence file. Debug stops at breakpoints in
  tests and drivers; Stop ends the step and runs the sequence's cleanup. It needs the Python Debugger extension.
- **Step**, in the Run and Debug panel while a run is paused: the step's inputs, limits, observations, station and part,
  also when the test does not take `context`. Drag it higher if you like; VS Code puts it last.
- A run's page opens in a tab beside the code.

It needs a folder with a `testerkit.yaml`, and a Python environment with TesterKit installed.
It uses the Python named in `testerkit.python`, then the project's `.venv`, then the interpreter chosen in the Python extension.
