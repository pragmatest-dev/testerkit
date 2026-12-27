# Instrument definition editor

The instrument definition editor changes one file in `instruments/`. Open it at `/instruments/<name>/edit`, where `<name>` is the file's name, with **Edit** on a definition's page, or **New** on the [Instruments](instruments.md) screen. It lists every definition file, also those the catalog leaves out because another has the same type. A new definition can't be saved until it has a maker, a model and a type. [Editing files](editing.md) covers saving, undo and renaming.

## Parts of the page

| Part | What you do there |
|---|---|
| Ranges | One row per thing the model measures or supplies. Type **From** and **To**, with a prefix if you like (`100u`, `1.5 M`). The ruler marks each value that your parts' specs ask for, red when outside the range. A typed unit (`5 mV`) is refused: the unit is picked separately. |
| Range panel | What it is, measured or supplied, From, To and unit; accuracy, with what it comes to at the whole, half and a tenth of the range; the part specs that ask for it; the file. |
| Channels | Each channel's terminals, connector and ground. |
| Channel panel | Label, terminals, connector, ground, the fixture wires on it, and its name in the title. |
| Settings | The file name (in the title), name, maker, model, type, driver, datasheet, description, the definition it builds on, and the stations that have one. |

A row shows the first signal of a [capability](../stations/capabilities.md). Its other signals, conditions, attributes and bands are in the file; change them in a text editor.

## Changing what a range is

When the new function's unit has the same base unit, the numbers stay. Otherwise the range's ends, accuracy, resolution and bands are cleared, the note says so, and **Undo** brings them back.

## Building on another definition

Inherited rows are in italics. A file that states no capabilities of its own gets the whole list copied into it when you change one, and the note says how many lines. A channel that you delete from an inherited definition is left out with `name: null`, and **Settings** offers to take it back.

## Channels

A channel that a fixture connection or a sequence step names, also through a definition that builds on this one, is not renamed or deleted. An inherited channel is renamed where it is declared. Renaming or deleting a channel also changes the `channels:` lists of the capabilities. Deleting the only channel of a capability is refused: delete that range first.

A file that a station role, an asset, a fixture or another definition names is not renamed.

## Related pages

- [Instruments](instruments.md): the screen that lists them.
- [Write a definition](../stations/write-a-definition.md): from a datasheet.
- [Editing files](editing.md): saving, undo and unsaved changes.
