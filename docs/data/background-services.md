# Background services

Background services are TesterKit processes that keep running for a while after a command or a test has ended. One of them, for example, collects the runs of a project so that `testerkit runs` can list them. The commands call them daemons.

You don't start them, and in normal work you don't stop them. This page is for when you see them in a list of processes, or when a message names the data daemon.

## Services

There is one service for each [data store](data-stores.md): runs, events, channels and files. It keeps the [index](manage-data.md#index-rebuild) of its store and answers the questions of the commands and the operator UI. The runs service also writes the file of a finished run.

Each [data directory](data-directory.md) has its own services. Two projects with their own `data` folders have two sets, and projects that share a folder share the services.

## Status

After a test run, `testerkit daemon status` shows:

```text
daemon     pid      alive  refs  location
--------------------------------------------------------------------------------
runs       1633653  yes    0     grpc://127.0.0.1:38885
events     1632845  yes    1     grpc://127.0.0.1:34883
channels   1635378  yes    0     grpc://127.0.0.1:39061
files      1635401  yes    0     grpc://127.0.0.1:41517
```

- `pid` is the number of the process in the operating system.
- `alive` says whether the process is running.
- `refs` is the number of programs that use the service, such as a running `pytest`. A program that has just ended can still be counted for a moment.
- `location` is the address on this computer where the service answers.

`-` or `no` under `alive` means that the service is not running. That is not a fault: it starts when something needs it.

## Start and stop

A service starts when a program first needs it: `pytest`, a `testerkit` command or a script. `testerkit serve` starts all of them and keeps them running while it runs.

The runs service never starts the events service, and `testerkit runs` starts only the runs service. A run that has events and no file yet, for example after the computer was switched off, is saved once `pytest`, `testerkit events` or `testerkit serve` has started the events service. Until then it can be missing from the list with no notice.

A service ends by itself about five minutes after the last program that used it has ended. After an [upgrade](../deployment/upgrades.md), the first command of the new version replaces a service of the old one.

To end all of them at once:

```bash
testerkit daemon stop
```

```text
[runs] stopped (pid 1633653)
[events] stopped (pid 1632845)
[channels] stopped (pid 1635378)
[files] stopped (pid 1635401)
```

To stop one, name it: `testerkit daemon stop runs`. Your data stays on disk, and the next command starts the services it needs.

Do this when no test is running. If you stop the services during a test, the test goes on and its results are kept, but `pytest` can print warnings and take longer.

## Restart cases

`testerkit daemon restart` ends the services too. In spite of its name, it doesn't start new ones: the next command does.

```text
[runs] restarted (next acquire spawns fresh)
```

When a screen says "Check the data daemon", use `testerkit daemon restart runs` and reload the page. If a list looks wrong after you copied files by hand, [rebuild the index](manage-data.md#index-rebuild).

The first `testerkit runs` after a restart can miss the newest runs, because the service is still reading them. Repeat the command after a few seconds.

## Related pages

- [Manage data](manage-data.md): rebuild an index, and back up or delete data.
- [Troubleshooting](../deployment/troubleshooting.md): other problems and their messages.
- [Refused runs](refused-runs.md): runs that stay missing from the list.
