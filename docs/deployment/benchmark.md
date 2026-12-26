# Benchmark a computer

At the end of this page, you have a report on how fast TesterKit saves and reads results on this computer. You need TesterKit installed, and no project. The benchmark uses a temporary folder and deletes it afterwards. It doesn't touch your results or your instruments, and it sends nothing.

## Command

Run it while no test is running, because both use the same disk and processor:

```bash
testerkit benchmark
```

It took a minute and a half on the computer below. The report is printed and saved in `.benchmarks` in the current folder, under today's date: `report.md` to read, and `report.json` with every number.

| Option | Effect |
|---|---|
| `--full` | tests more sizes and more simultaneous writers, and takes longer |
| `--rounds 10` | repeats the measurements with one writer ten times |
| `-o reports` | saves the report under `reports` |
| `--no-save` | only prints it |

For the line about memory and processor use, install `psutil` with `pip install "testerkit[benchmark]"`.

## Report

This is the first part, with some lines left out:

```text
TesterKit performance on this machine

  Intel(R) Core(TM) Ultra 9 275HX · 24 cores · 23.47 GB RAM · Linux 6.18.58 (WSL2) · testerkit 0.7.2 · duckdb 2.0.1 · pyarrow 23.0.0 · fast tier · 91s

  Recording a production test run costs ~61 ms and ~0.3 MB. This machine finalizes ~29 runs/s (≈291 parts in parallel at a 10s cycle) and can hold ~84.9k runs. TesterKit stays out of your test's way.

  Recording test runs (by phase):
    phase              time/run    on disk     runs fit
    characterization      5.2 s    290.5MB           81
    validation           325 ms      8.4MB        2.82k
    production            61 ms      0.3MB        84.9k

  Per-operation rates:
    operation                    latency   sustained rate
    Log a measurement            0.37 ms          2.67k/s
    Write a waveform block       0.44 ms   4.47M points/s
    Save a finished run           4.6 ms            217/s

  Concurrent writes (per store, aggregate rate):
    store                       1w          2w          4w  per-writer
    events                  2.7k/s      4.9k/s     5.06k/s        0.47
    runs                    13.5/s      23.2/s      29.2/s        0.54
```

## Report values

**The three phases are examples built into the benchmark,** not your own [phases](../profiles/phases.md). Compare your runs with their contents:

| Example | Measurements | Waveforms | Files |
|---|---|---|---|
| `characterization` | 2000 | 20, of 1 million points each | 3 |
| `validation` | 500 | 5, of 100,000 points each | 2 |
| `production` | 100 | none | none |

- **`fast tier`** is the normal, short benchmark. With `--full` it says `full tier`.
- **`time/run`** is the time TesterKit needs to save such a run, calculated from the measured rates. Your test's own time isn't in it.
- **`runs fit`** is the free space divided by the size of a run. It is for the disk of the folder you start the command in, so start it on the disk that holds your [data directory](../data/data-directory.md).
- **`parts in parallel`** is calculated from the runs saved per second, for tests that take 10 seconds each. It isn't a test with that many units.
- **`1w`, `2w`, `4w`** are the rates with that many programs writing at once. `per-writer` compares one writer's rate at the highest number with a single writer's: near 1, more writers don't slow each other down.

The speeds are for the disk with the system's temporary folder. If your data is on another disk, set the environment variable `TMPDIR` to a folder there on Linux or macOS.

The sentence "TesterKit stays out of your test's way" is always printed, whatever the numbers are.

If TesterKit is slow, add `report.md` to your [issue](https://github.com/pragmatest-dev/testerkit/issues). It names your processor, memory and operating system.

## Related pages

- [Performance limits](../reference/performance-limits.md): numbers to compare with.
- [Data stores](../data/data-stores.md): what events, channels, files and runs are.
- [Manage data](../data/manage-data.md#pruning): make room on a full disk.
