# Station editor

The station editor changes a [station file](../stations/stations.md). Open it at `/stations/<station>/edit`, with **Edit** on a station's page, or **New** on the [Stations](stations.md) screen. [Editing files](editing.md) covers saving, undo and renaming.

## Instruments

There is one card for each role: the instrument, its address, how much of its calibration period has gone, and its channels with the pins that fixtures wire to them. The calibration is that of the asset file with the role's definition and serial number, the one a run takes. A card marked **simulated** has `mock: true`, and a dashed one comes from the station this one builds on. **+ Add an instrument** adds a role named `new_role`.

Pick a card to set it up:

| Tab | What you do there |
|---|---|
| Settings | The instrument definition, or a type when it isn't in the list; the address, serial number (typed, or picked from the assets) and driver; whether to use it for real or always simulate it. Turning simulation off removes what turning it on copied from the base station. |
| Simulated readings | What each method answers when a run is simulated, with an optional spread around a number. In a new reading, `true` and `false` are read as such, digits with a leading zero stay text, and a number is a number. |
| Used by | The fixture connections that go through this role. |
| YAML | The file as it will be saved. |

The role name is the title of the panel. Type another to rename it. Spaces and other characters that a name can't have become `_`.

## Roles in use

A role can't be renamed or deleted while something names it: a fixture's wiring, a station asset, a sequence, a profile or a test's own YAML file. The note says which. Python tests that ask for a role by name are not searched, so check them yourself.

A change to a role that comes from the base station copies the role into this file, and the note says how many lines. Such a role is renamed in the base station. Deleting it here writes `name: null`, and **Settings** offers to bring it back.

## Compare stations

**Compare stations** is a table of every station's roles, side by side, with the current one highlighted. It shows each instrument's model, serial number, and the time left when its calibration runs out within 30 days. Pick a cell to open that station's role.

## Settings

What the station builds on, its name, location, computer name, time zone, maker, model, revision, description and file name. Renaming the file is refused while a fixture, a profile, a station asset, another station's `base:` or `default_station` names it.

A line at the top names each [copy of the station](../stations/assets.md#station-copies) whose saved asset file leaves out an address. An address that a copy doesn't have yet can stop a save: add the role without the address and save, give the copy its address in the [asset editor](asset-editor.md), then add the station's.

## Related pages

- [Stations](stations.md): the screen that lists them.
- [Set up a station](../stations/set-up-a-station.md): write one from the bench.
- [Editing files](editing.md): saving, undo and unsaved changes.
