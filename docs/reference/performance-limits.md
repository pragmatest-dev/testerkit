# Performance limits

How fast TesterKit saves data, and the fixed limits of each of its [data stores](../data/data-stores.md). The speeds were measured on one computer: Intel Core Ultra 9 275HX, 24 cores, 23 GB of memory, Linux in WSL2, TesterKit 0.7.2. [`testerkit benchmark`](../deployment/benchmark.md) measures them on yours.

## Runs

| Saving | Time | On disk |
|---|---|---|
| the file of a finished [run](../runs/runs.md) | 4.6 ms | |
| all data of a run with 100 measurements | 61 ms | 0.3 MB |
| all data of a run with 500 measurements, 5 waveforms of 100,000 points and 2 files | 325 ms | 8.4 MB |
| all data of a run with 2000 measurements, 20 waveforms of 1 million points and 3 files | 5.2 s | 290.5 MB |

The last three are calculated from the measured speeds. The time of your test itself isn't included.

One program saves for each [test site](../fixtures/sites.md).

| Programs saving runs at the same time | Runs per second, together |
|---|---|
| 1 | 13.5 |
| 2 | 23.2 |
| 4 | 29.2 |

Each run in this table sends 100 measurements while it runs and saves a file with 1500.

If a Python program starts others that save runs, start them with `multiprocessing.get_context("spawn")`. With `fork`, the default on Linux before Python 3.14, they can hang.

`testerkit runs` lists 20 runs and `RunsQuery().list_recent()` returns 50 unless you set a limit. `MeasurementsQuery().parametric()` returns 5000 points unless you do, [without a message when there are more](../analysis/query-from-python.md#measurements).

## Events

Each measurement is an [event](../data/events.md).

| Programs saving events at the same time | Events per second, together |
|---|---|
| 1 | 2700 |
| 2 | 4900 |
| 4 | 5060 |

- **Time for one measurement:** 0.37 ms.
- **Wait before events are on disk:** until there are 50, or for 1 second. A crash can lose the ones that wait. The start of a run and of a step, and a `failed` or `errored` reading, don't wait.

## Channels

- **Waveforms:** 0.44 ms to save a waveform of 1000 points. With 10,000 points in each, 4.47 million points per second.
- **Wait before samples are on disk:** until there are 100, or for 1 second.
- **Live view:** when a screen can't keep up, the oldest waiting samples are left out of it. The saved [channel](../data/channels.md) has them all.
- **Charts:** a chart draws up to 20,000 samples of a channel and is reduced above that.

[Storage settings](../data/storage-settings.md#channel-settings) change these limits.

## Files

This page has no measured speed for [files](../data/files.md); the benchmark measures them on your computer. A [file written piece by piece](../data/files.md#growing-files) is on disk up to its last write.
