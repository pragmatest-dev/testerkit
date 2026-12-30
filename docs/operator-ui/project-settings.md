# Project settings editor

The project settings editor changes `testerkit.yaml`, the [settings of the whole project](../reference/project-file.md). Open it with **Project** in the sidebar, or at `/project/edit`. [Editing files](editing.md) covers saving, undo and unsaved changes.

A project without `testerkit.yaml` offers **New**. The new file holds the folder's name as the project name, and nothing is written until you save it.

## Tabs

| Tab | What you do there |
|---|---|
| General | Say which station, fixture, sequence and profile a run uses when it names none, and whether it uses real or simulated instruments. Set the project's name, results folder, server address and where attachments go. **Rarely needed** has the session timeout, the points drawn per chart and the time a stopped site gets. |
| Phases | Say what a run of each [phase](../profiles/phases.md) must meet: one row for each policy, one column for each phase. |
| Prompts | The [required inputs](../runs/required-inputs.md) of every run: a name, the text shown and the kind of answer. |
| Names | The names of your test conditions, and units of your own. |

**Versions**, beside the tabs, lists every [version](versions.md) of the file.

A station file or asset that names this computer wins over the default station here, and a profile wins over the default fixture and sequence. After a change of **Attachments go to**, links to earlier files stop working: see [Storage settings](../data/storage-settings.md#file-settings).

An empty field leaves the setting out of the file, and an empty number field shows in grey the value that then holds. A station or other default that the project doesn't have is marked **not in the project**.

## Phases

A grey tick is what a phase requires by itself. A box with a blue frame is set in the file. Clicking a box back to what the phase requires by itself removes the setting.

**+ Phase** adds one. Click a phase name to read what a run of it must have, and to rename or delete it. A phase that a profile names is not renamed or deleted; the message names the profiles. `development` can't be renamed or deleted.

## The file

With nothing picked, the panel shows `testerkit.yaml`; on a phone, **Show testerkit.yaml** on the General tab opens it. Settings that have no field on the page stay in the file as they are.

Passwords in addresses aren't shown.

A change of the results folder takes a restart of `testerkit serve`; runs already saved are not moved.

## Related pages

- [Project file](../reference/project-file.md): every setting of `testerkit.yaml`.
- [Validation](../configuration/validation.md): what is checked, and the messages.
- [Editing files](editing.md): saving, undo and unsaved changes.
