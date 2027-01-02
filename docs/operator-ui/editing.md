# Editing files

The editors change the project's YAML files from the browser, so you can use them or a text editor. There is one for [parts](part-editor.md), [sequences](sequence-editor.md), [profiles](profile-editor.md), [stations](station-editor.md), [fixtures](fixture-editor.md), [instrument definitions](instrument-editor.md), [assets](asset-editor.md) and [project settings](project-settings.md).

This page covers what all of them do. An editor page names the kind of file it shows, and no instrument is contacted from it.

## Saving

Changes are not written to the files as you type. **Save** shows what will change in each file, and writes only when you press Save again. If the changes are no longer what the window showed, it shows them again and asks again. The fields take nothing while the files are written.

**Save** is off while nothing has changed, or while your changes add a problem that [`testerkit validate`](../configuration/validation.md) would report. Pressing it then says why. The **left** button lists what is still needed.

## Unsaved changes

Each browser tab has its own unsaved changes, held in the memory of `testerkit serve`. A duplicated tab starts from a copy. Restarting the server loses them, and the editor says so when the tab is next opened. Closing a tab with unsaved changes makes the browser ask first.

Text you have typed and the cursor stay while the page redraws.

## A lost connection

If the connection to `testerkit serve` drops and is back within about three seconds, the page sends what you clicked and typed in between, and nothing is lost. After a longer drop the page loads again. The changes you made before the drop are still there, unsaved. What you clicked or typed while the connection was gone is not, and neither is text in a field you had not left yet. Look at the field you typed into last.

**Save** is refused when a field shows typed text that the server never got. The line names the field; type the text again.

## Undo

**Undo** and **Redo** take back and repeat one change at a time. Ctrl+Z and Ctrl+Shift+Z do the same, except while a window is open. When a step changes a file other than the one shown, the note names it.

## New files

**New** starts another file. Nothing is written until you save it. A file that was never saved can be dropped, which is one undo step and leaves your other unsaved changes. The drop is refused while another unsaved change uses the file, and the note names that file. [Project settings](project-settings.md) are always one file, `testerkit.yaml`, so it has no **New** once the file exists, and no other name.

## Renaming

Type another name in the title to rename a file. The file's text is kept as it is, and **Save** shows one rename. A file that other files name is often not renamed; the note names them. The `default_profile` is neither renamed nor deleted.

## Comments

Comments in the file are kept. When a change has to remove one, the note says which before you save.

## Changes outside the page

A file that you edit elsewhere and that has no unsaved changes is read again when the page is opened, when it gets the focus and before a change. A line says so, and the undo steps of that file go with it.

A file with unsaved changes keeps them. A line says that it changed on disk, and **Save** is refused until you press **Read it again**. That drops your unsaved changes to the file, after you confirm. Some changes go into two files at once, such as renaming a step that a profile also sets. Such a change is dropped from both, and the question names the other file. Your other changes are kept.

## Another git branch

The top bar of every page shows the git branch of the project, or the commit when no branch is checked out. It is only shown: switch with git or your code editor, and the page follows within a few seconds. A project without git shows nothing there.

If the branch changes while you have unsaved changes, they are kept. The branch turns amber and a line names both branches. **Save** then says which branch you started on, and its button names the one that is written to, such as **Save on new-bench**. Switch back and the notice goes away.

## Refused values

An editor does not take a [value that can never be right](../configuration/validation.md#refused-values) as you type it, and says what is wrong and what to write. A file that already holds one opens, shows the field and the message, and lets you change it. It can be saved once every file you changed loads.

## Driver code and test code

The editors read your test and driver files and never run them. A driver from an installed package is not checked there; `testerkit validate` does check it.

## Related pages

- [Operator UI](tour.md): the screens and the file status.
- [Validation](../configuration/validation.md): what is checked, and the messages.
