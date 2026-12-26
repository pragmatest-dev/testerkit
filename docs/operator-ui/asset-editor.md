# Asset editor

The asset editor changes the files in `assets/`, one for each [physical item](../stations/assets.md): an instrument, a fixture or a station with its own serial number. Open it at `/assets/edit`, or with **Edit** on an asset's page or on the **Inventory** tab of [Instruments](instruments.md). [Editing files](editing.md) covers saving, undo and renaming.

## List

The item whose calibration ends soonest is on top, and items without a due date are last. Each row shows the serial number, what the item is a copy of, where it is, the last calibration period against today, and how long is left or overdue. Under 30 days the row is amber, and overdue is red.

The tabs narrow the list: **All**, **Due or overdue** (due within 30 days, or past), **Instruments**, **Fixtures** and **Stations**.

**New**, or **+ Add a physical item**, starts an item named `new_item` as a copy of the first instrument definition. It can't be saved until it has a serial number. **Drop this new file** takes it away again.

## Panel

| Tab | What you do there |
|---|---|
| Item | Say whether it is an instrument, a fixture or a station and which one, its serial number, where it is, a station's computer name or a fixture's unit address. |
| Calibration | Last done, due, lab and certificate. **6**, **12** or **24 months** sets the due date from the last calibration, at the month's last day when the month is shorter. Not for a station. |
| Used by | For an instrument, the station, fixture and asset roles that name its serial number. For a fixture or a station, how a run takes this copy. |
| YAML | The file as it will be saved. |

Changing what an item is removes the fields that the new kind has no place for, such as a station's calibration dates, and the note says so. The file name is the title of the panel.

When the `production` phase requires instruments in calibration, an item that is overdue or has no due date says that production runs stop.

Changing the serial number of an item, or deleting it, is allowed while a station names it. The note names the places that still do.

A file in `assets/` that isn't readable YAML is named above the list. Correct it in a text editor, then reload the page.

## Related pages

- [Assets](../stations/assets.md): what an asset file says.
- [Track calibration](../stations/track-calibration.md): keep the due dates current.
- [Editing files](editing.md): saving, undo and unsaved changes.
