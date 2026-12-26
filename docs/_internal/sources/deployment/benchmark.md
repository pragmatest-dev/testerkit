# deployment/benchmark
Checked: f1fa48c8
Code:
- src/testerkit/cli/benchmark_cmd.py
- src/testerkit/benchmark/runner.py
- src/testerkit/benchmark/scenario.py
- src/testerkit/benchmark/system.py
Claims:
- "in the current folder, under today's date": src/testerkit/benchmark/runner.py, write_report
- "fast tier": src/testerkit/cli/benchmark_cmd.py, benchmark
- "uses a temporary folder and deletes it": src/testerkit/benchmark/runner.py, run_benchmark
- the example runs: src/testerkit/benchmark/scenario.py, PROFILES
- "time/run", "runs fit", "parts in parallel": src/testerkit/benchmark/scenario.py, predict_run_cost_s, derive_capacity, Capacity.parallel_parts
- "the disk of the folder you start the command in": src/testerkit/benchmark/system.py, collect_hardware
- "per-writer": src/testerkit/benchmark/scenario.py, ConcurrencySweep.factor
- "always printed": src/testerkit/benchmark/runner.py, _verdict
Runs:
- testerkit benchmark -o, and --no-save (the output on the page); the temporary folder was empty afterwards
Not run: --full, and a computer without psutil
