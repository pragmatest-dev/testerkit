# Keep, move and clean up your data

Results may have to last for years, longer than the PC they were made on. This page is about backing them up, moving them and deleting the ones you no longer need.

TesterKit never deletes results by itself, and it never backs them up either.

## Find the folder

```text
testerkit: results → data (local — remove data_dir from testerkit.yaml for global storage)
```

That line is at the start of every run. TesterKit takes the first of these:

1. `--data-dir` on the command line
2. `data_dir` in `testerkit.yaml`
3. `data` inside the folder named by the `TESTERKIT_HOME` environment variable
4. The **shared folder** for your user account, used by every project that doesn't set `data_dir`

Inside are four folders that belong together:

| Folder | Holds |
|---|---|
| `runs` | One file per run: steps, readings, limits, outcomes |
| `events` | What happened, in order. A run cut short is rebuilt from here |
| `channels` | Waveforms and live streams |
| `files` | Images, attachments and the settings each run used |

Keep all four. A run without `channels` and `files` still opens, but its waveforms and pictures are gone.

**How much space?** A small run with five steps and no waveforms took about 80 KB. The files that make lists fast came on top: about 8 MB for a handful of runs. Waveforms and images will outweigh all of it, so measure your own: run ten units and look at the folder.

## Back up

Copy the folder when no run is going. A copy taken during a run misses that run.

```bash
rsync -a --include='/*/_sections/' --exclude='/*/_*' data/ /mnt/backup/bench_1/
```

The two options leave out files that only mean something on this PC: the lists, which TesterKit builds again, and notes about running services.

> **Do leave those files out.** They hold process numbers from the first PC. When you import such a copy into an empty folder, TesterKit can end whatever program happens to have that number on the new one. The same goes for a copy made by dragging the folder.

**Restore,** or try out your backup, by importing it into a project:

```bash
testerkit data import /mnt/backup/bench_1
```

```text
Merged 37 file(s) from /mnt/backup/bench_1 into data.
Store daemons restarted; warm indexes rebuild on next access.
```

Then compare `testerkit runs` on both. A backup you have never restored is only a hope.

## Move to a new PC, or bring benches together

Both work the same way: copy the folder as above, then `testerkit data import` it on the PC where you want the results. Do it once per bench to collect several in one place.

Import adds and never replaces or deletes. It skips files that are already there, so repeating it is safe.

One data folder per PC. OPEN: whether a data folder on a network drive is supported has not been decided. Until it is, keep the folder on the PC's own disk and copy from there.

## Move a trial project to the shared folder

A new project keeps its results in its own `data` folder, so your first tries don't mix with real ones. When you want them with your other projects:

```bash
testerkit data promote --dry-run
testerkit data promote
```

This copies the project's runs, leaves out the starter examples, and removes `data_dir` from `testerkit.yaml`, so later runs go to the shared folder too. The old folder stays until you delete it.

## Free some space

Always look first. Deleting is permanent.

```bash
testerkit data prune --older-than 365d --store all --dry-run
```

```text
[dry-run] Removed runs/20261223T092627Z_ae885f16_SN1.parquet
[dry-run] Removed runs/20261223T092630Z_785f9106_SN2.parquet

2 items would be removed.
```

Then run it again without `--dry-run`. The age is in days only: `365d`, not `1y`.

To remove only the big things, name them: `--store channels --store files`. Those that a stored run still uses are kept.

> **After an upgrade, prune can delete runs you can't see.** Runs in an older format aren't listed, but prune still removes them by age. Check `testerkit runs --refused` and [back up](#back-up) first.

### Why it keeps things

| It says or does | Why |
|---|---|
| `Refusing to prune`, at the end of a long error | You're on the shared folder, which other projects use too. Prune works only on a project's own `data_dir` |
| Events are never removed, with no message | Events wait until they're uploaded. A bench that never uploads keeps them all |
| `Kept 1 run(s) older than 90d: damaged, cannot be read` | It won't delete what it can't identify |
| `Files and channels were not pruned` | One run file can't be read, so TesterKit can't tell which files it needs. Move the file it names away, then try again |
| It keeps runs on a bench that uploads | They haven't reached the server yet, or came from `TesterKitClient`, which never uploads |

## Good to know

- **You can't delete or change one run.** That's what makes the record worth trusting. A wrong serial number stays, so test the unit again under the right one.
- **Moving a run's file out of the folder** and running `testerkit data reindex` takes it off the list, if you must.
- **A full disk has not been tested.** Don't let it get that far: check the free space along with your backup.
- **The files are ordinary Parquet,** which many tools can read without TesterKit. The [format is documented](../../reference/data/parquet-schema.md).
