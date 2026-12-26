# Assets

**URL:** `/assets/edit` (the asset editor)

An asset is one physical item: an instrument, a fixture or a station, with its own
serial number. The editor shows every file in `assets/` as a row and changes those
files, so you can use it or a text editor.

Open it with **Edit** on an asset's page, or on the Inventory tab of
[Instruments](instruments.md).

## The list

The item whose calibration ends soonest is on top, and items without a due date are
last. Each row shows the serial number, what the item is a copy of, where it is, the
last calibration period against today, and how long is left or how long it is
overdue. Under 30 days the row is marked amber, and overdue is red.

The tabs narrow the list: **All**, **Due or overdue** (due within 30 days, or past),
**Instruments**, **Fixtures** and **Stations**.

**New**, or **+ Add a physical item**, starts an item named `new_item` (then
`new_item_2`, and so on) as a copy of the first instrument definition. It cannot be
saved until it has a serial number. **Drop this new file** takes it away again.

## The panel

| Tab | What you do there |
|---|---|
| Item | Say whether it is an instrument, a fixture or a station and which one, its serial number, where it is, a station's computer name or a fixture's unit address. |
| Calibration | Last done, due, lab and certificate. **6**, **12** or **24 months** sets the due date from the last calibration, at the month's last day when the month is shorter. Not for a station. |
| Used by | For an instrument, the station, fixture and asset roles that name its serial number. For a fixture or a station, how a run takes this copy. |
| YAML | The file as it will be saved. |

Changing what an item is removes the fields its new kind has no place for, such as a
station's calibration dates or computer name, and the note says so.

The file name is the title of the panel. Type another to rename the file.

When the `production` phase requires instruments in calibration, an instrument that is
overdue or has no due date says that production runs stop.

Changing the serial number of an item, or deleting it, is allowed while a station
names it; the note names the places that still do.

## Saving

Changes are not written to the files as you type. **Save** shows what will change in
each file and writes only when you press Save again. Undo and Redo take back and
repeat one change at a time. Save is off while a change adds a problem that
`testerkit validate` would report, such as two assets of one definition with the
same serial number; the **left** button lists them. Saving, undo and unsaved changes
work as in the [part editor](parts.md#editor--partsidedit).

[Values that can never be right](../configuration.md#values-that-are-refused), such as a
calibration due before it was last done, are not taken.

## A file that does not load

A file in `assets/` that is not readable YAML is named above the list. Correct it in
a text editor, then reload the page.

## See also

- [Models → `AssetFile`](../data/models.md#assetfile)
- [Instruments](instruments.md)
