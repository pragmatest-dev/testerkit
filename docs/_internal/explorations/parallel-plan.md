# Plan: many branches, few full test runs

Written 2026-12-23 for the owner's morning. Asked for: "a paralyze plan to make rapid progress and an intelligent way to aggregate trees without half a day of rest running. Consolidate before main merges". Proposal; only the consolidate-first rule is decided.

## Where the test time went

One day of the machine-wide test queue, ending 2026-12-23 02:07. Hours held are estimated from the queue log and include the 31-minute hang.

| Run | Count | Hours held | Hours waited |
|---|---|---|---|
| Full suite | 38 | 6.3 | 3.0 |
| Agents' own runs | 326 | 4.7 | 7.0 |
| Cloud server check | 101 | 2.8 | 5.5 |
| Tests for one commit | 88 | 2.7 | 6.8 |
| Docs check | 66 | 0.4 | 6.3 |

The latest full suite took 7:42. The cost is the number of runs, not the length of one: every merge into **any** branch runs the full suite, so each branch pays when it takes in `main` and again when it lands.

## Batches

1. A branch is **ready** when its own tests pass, nothing is uncommitted and it is reviewed against the decision log. It does not merge `main`.
2. One batch branch starts from `main` and takes every ready branch, one after the other. Conflicts are solved there, once, by one coordinator.
3. The cloud server check and the docs checks run once, on the batch.
4. The batch lands on `main` with one `--no-ff` merge, which runs the full suite once.
5. If it fails: the failing tests name the files, the files name the branch. That branch leaves the batch; the rest is tried again.
6. After a landing, open branches take in `main` only if they need something from it.

Three batches a day is three full suites, about 25 minutes, instead of 38.

## What needs a yes first

- **Merge hook:** run the full suite only for a merge into `main`. A merge into another branch runs the tests of the files it changes. Without this, building the batch costs a full suite per branch.
- **Cloud server check:** once per batch, not per commit.
- **Docs check** (about 3 seconds, reads files only): does not take the test lock.
- **Changelog:** `CHANGELOG.md` is the only conflict on five branches. Keep both sides automatically (git's `union` merge), then tidy at release.

## Branches today

Trial combination of the committed parts, nothing changed on disk. 16 active branches, 6 join with no conflict. Of the 10 conflicts, 5 are only the changelog.

| Batch | Branches | Collides on |
|---|---|---|
| 1, nothing uncommitted | newest-deps, lock-attempt-atomic, copied-project-daemon, file-address-check, run-status-sequence, simulate-uut, release-0.8.0 | changelog; simulate-uut on `tests/conftest.py` (the new hang guard) |
| 2, the bug fixes | docs-check-plain, -decided, -phases as one stack | `pytest_plugin/hooks.py`, changelog |
| 3, still being worked on | stop-in-retry-delay, event-files-close, diagnosis-evals, api-use-cases, demo-bench, docs/redesign | `tests/test_conventions.py`, `api/app.py`, changelog |

Not in a batch: `on-error-and-timeout` and `stop-and-cleanup`, two days old, over 20 conflicts each. Their features look landed through later branches; to be checked before anyone drops them. Whether batch 1 is reviewed is for the sessions that own those branches to say.

## Work side by side

Lanes are split by the files they touch, so they do not collide.

| Lane | Work | Tests needed |
|---|---|---|
| Batches | The coordinator above; the only one who touches `main` | one full suite per batch |
| Limits and part specs | About 25 open issues, one lane: they share the same models | small, own files |
| Yield | Issues 76 to 78 | small, own files |
| Docs | Several writers, one topic each, phases first | none until published |
| Double check | A fresh agent over the issue list | small reruns |

Instrument matching starts after the part-spec models, not beside them. Agents run single test files while they work and leave the wide runs to the batch.
