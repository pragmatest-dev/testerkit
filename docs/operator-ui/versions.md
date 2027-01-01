# Versions of a file

The **Versions** tab lists every version of one file: who changed it, what changed, and which units ran with it. It also shows a version that was never committed to git, such as an address changed at the bench.

## Where to find it

| For | Open |
|---|---|
| A station, fixture, part, instrument definition or profile | The **Versions** tab of its page |
| A sequence | **Versions** in the [sequence editor](sequence-editor.md) |
| `testerkit.yaml` | **Versions** in the [project settings editor](project-settings.md) |
| A file a run used | **All versions of** in the details on the run's [Configuration tab](run-page.md#configuration-tab) |

## The list

The newest version is at the top, and each has one line. A version is one of these:

- a commit that changed the file, or a file it is built on with `base:`
- settings that a `pytest` run saved and git does not have
- the file as it is now, when neither git nor a run has it

| Dot | Meaning |
|---|---|
| Black | A commit. |
| Orange | Git does not have this version. |
| Grey | The project is not in git, or the file is not part of its repository. |

A line shows the first setting that differs from the version before, with the old and the new value, or the new value alone when both don't fit. It also shows the units that ran with the version, and how many of them failed in their newest run with it. When a run gave no serial number, the line counts runs instead of units. A tick is one unit; a failed one is taller. **Current** marks the version that holds the same settings as the file on disk. A comment or a setting written at its default changes nothing. When a setting is put back, the older version is marked again. **Older versions** shows more.

A run of a committed file belongs to the version the file had at the run's commit. A renamed file keeps its history when git shows the rename.

## Runs of a changed file

A run of a file that was not committed belongs to the current file, or to a commit's file, when that file gives the same settings. The file is read with the run's phase and site, and with its asset and fixture files as they are now. The line's details then say how many of its runs were not committed, with the same settings. So a run before a commit moves to that commit's line once the settings are committed.

A run keeps a line of its own when no file gives its settings, for example after its asset file was replaced. That line says what was applied, such as **with asset S1** or **in phase production**, and its YAML is what the run used, not the file. A hidden password or token can't be compared, and the details say so.

When a file that is needed can't be read, such as a missing base file, the older versions are still listed and a line names the file.

A file that only runs and git know, such as a station file that was deleted, has the badge **Observed** and no current version. In the Stations and Fixtures lists, click an observed row to open it.

## The details

Click a line to see its details beside the list, or over it on a phone:

- **Settings:** what differs from the version before. Without one, the settings that are not defaults.
- **YAML:** the file. For a version that git does not have, it is written from the settings the run saved, without the file's comments. A file that holds a password or token is not shown, and a user and password in an address in a comment are hidden.
- **Units:** each unit and the outcome of its newest run with the version. Click one to see that run's Configuration tab.

## Use this version

**Use this version** opens the file's editor with the settings of the version filled in. Nothing is saved until you press **Save** there, and **Undo** takes it back. [Editing files](editing.md) says what the editor checks.

A commit's version is the file as it was. It can be used unless a file it is built on has changed since, or this release cannot read it.

A version that only runs have holds what the run used, which can be more or less than the file held. It is not offered:

- for a fixture, because a run does not say whether the fixture has sites
- for `testerkit.yaml`, which a run saves with its phase applied
- for a station when the run used an asset or a fixture
- when a password or token in it was saved hidden
- when writing it to the file would not give the same settings

The panel says which applies. A definition with no file now can't be used.

## Runs that are not listed

A run is found by the project's name, its git repository, and the file's path. The SSH and HTTPS addresses of one repository are the same repository. The runs of a project without a name are found among the runs that have none. Runs that are still going are not listed. A run whose saved configuration [pruning](../data/manage-data.md#pruning) has removed can't be placed under a version, and the page says how many there are. Only `pytest` runs save a configuration. The list needs `testerkit serve` to be started in the project's folder.

## Related pages

- [Run configuration](../data/run-configuration.md): what a run saves.
- [Run page](run-page.md): one run compared with git.
