# Data directory

The data directory is the folder where TesterKit saves its data, such as the results of your runs. It is a folder in your project, for example `my-project/data`, or a shared folder for all projects on the computer.

A new project can have its own folder, so practice runs don't mix with the results of other projects.

## Location

The header of each `pytest` run shows the folder, except with `-q`. In a new project:

```text
testerkit: results → data (local — remove data_dir from testerkit.yaml for global storage)
```

`data` is the folder in the project. After [`testerkit data promote`](manage-data.md#promotion), which moves the project to the shared folder, the line has a full path:

```text
testerkit: results → /home/user/.local/share/testerkit/data
```

"Local" and "global storage" in the first message are the project folder and the shared folder.

## Folder precedence

TesterKit takes the first of these that is set:

1. The option `--data-dir` of `pytest` or of a `testerkit` command.
2. `data_dir` in `testerkit.yaml`, the [project file](../reference/project-file.md).
3. The folder `data` inside the folder named by the environment variable `TESTERKIT_HOME`.
4. The shared folder of your user account.

`--data-dir` is for one command. Data saved with it is only found with it: after `pytest --data-dir=../other`, use `testerkit runs --data-dir ../other`. Write the `=` for `pytest`: without it, pytest can take the folder for a test path.

TesterKit looks for `testerkit.yaml` in the current folder and then in the folders above it. You can start a command in a subfolder of the project and get the same data directory. If the file has a mistake, the command stops with an error and doesn't use another folder.

## Project data

```yaml
# testerkit.yaml
name: my-project
data_dir: data
```

A relative path starts at the folder of `testerkit.yaml`. `testerkit init` writes this line when you choose a `--tier`, the size of the project to create, or `--starter`, a project with example files. It also adds `data/` to `.gitignore`, so git leaves the results out. A project made with neither uses the shared folder.

The commands and the operator UI of the project then show the runs of this project only.

## Shared data

A project without `data_dir` uses the shared folder:

| System | Shared folder |
|---|---|
| Linux | `~/.local/share/testerkit/data` |
| Windows | `%LOCALAPPDATA%\testerkit\testerkit\data` |
| macOS | `~/Library/Application Support/testerkit/data` |

The runs of all projects that use it are listed together, and the `Project` column of `testerkit runs` tells them apart. Tests that run outside a project are saved here too.

Set `TESTERKIT_HOME` to put the shared folder in another place, such as a second disk.

## Folder layout

[Data stores](data-stores.md#store-contents) shows the folders inside the data directory. Some of those with a name that begins with `_` hold [indexes](manage-data.md#index-rebuild), which TesterKit can rebuild from the data.

## Related pages

- [Manage data](manage-data.md): back up, move, merge and delete data.
- [Projects](../configuration/projects.md): what belongs in a project folder.
- [Project file](../reference/project-file.md): all settings of `testerkit.yaml`.
