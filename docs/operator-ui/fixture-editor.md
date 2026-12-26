# Fixture editor

The fixture editor changes a [fixture file](../fixtures/fixtures.md). Open it at `/fixtures/<fixture>/edit`, with **Edit** on a fixture's page, or **New** on the [Fixtures](fixtures.md) screen. [Editing files](editing.md) covers saving, undo and renaming.

## Wiring

The part's pins are on the left, the instrument channels and terminals on the right, and each connection is a wire between them.

The pins are those of the parts in `parts:`, or of the project's only part when the list is empty. The instruments are those of one station and the fixture's own. The station is the first in `stations:` that loads. When the list is empty, it is the project's default station, or else the first station that no other builds on. A line says which station is drawn when the fixture lists several.

Pick a pin, then a terminal, with the mouse, a tap or the keyboard. Terminals that serve the pin's specs show **+**. The others are dimmed, say why on hover, and can still be wired. Whether a channel serves a spec is what a [station match](../stations/matching.md) decides. A wire moved to another pin takes that pin's net.

A new wire is named after the spec it serves, or after the pin. A terminal that is already reached through a switch is wired through the same switch, on its next free channel. When the editor can't choose the channel, it says so.

Warnings name the pins that have specs and no wire, specs that no wire to their pin is for, and pins joined at one terminal with nothing to switch between them. `testerkit validate` accepts all of these.

## Wire panel

| Tab | What you do there |
|---|---|
| Wire | The pin, what the wire is used for, the instrument, channel and terminal. |
| Switch | What the wire goes through: the switch, the channels to close, and how long to wait. |
| Used by | The specs measured through the wire and the steps that use it. |
| YAML | The file as it will be saved. |

The wire's name is the title of the panel. **+ Wire** adds another from the same pin. A wire can't be renamed or deleted while a sequence, profile or test's own YAML file names it, or while a fixture that builds on this one would stop loading. Names inside test code are not searched. A wire with a switch and no channel holds **Save** until it has one.

## Sites

**Settings**, then **Sites**, adds, names and removes [sites](../fixtures/sites.md). A fixture has none or at least two. Each site is a tab above the drawing. There, only what differs from the shared wire is saved for the site, and **↺ shared** takes it back. Wires are added, renamed and deleted under **All sites**. A site that an asset names can't be renamed or removed.

## Settings

What the fixture builds on, its name, description, unit address, maker, model, revision, the parts and stations it lists, whether each copy has a serial number, its sites and the file name. A part or station is refused when the fixture's wires don't fit it. A change that copies lines from the fixture it builds on says how many.

The fixture's `driver`, `resource_name` and `instruments`, a wire's `net` and `description`, and a site's `uut_resource_name` and `description` are edited in the file.

## Related pages

- [Fixtures](fixtures.md): the screen that lists them.
- [Wire a fixture](../fixtures/wire-a-fixture.md): the file, and checking it.
- [Editing files](editing.md): saving, undo and unsaved changes.
