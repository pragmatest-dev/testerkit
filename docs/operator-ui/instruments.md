# Instruments

The Instruments screen shows the instrument models the project knows and the physical instruments it keeps records of. Open it at `/instruments`.

![The Inventory tab with a multimeter and a power supply, each with its serial number, calibration due date and calibration lab](../_assets/operator-ui/instruments.png)

## Contents

**Catalog** lists the [definitions](../stations/instrument-definitions.md), the files in `instruments/` that describe a model. It has one row for each **Type**: when two files have the type `dmm`, only the first by file name is listed. `testerkit instrument list` prints all of them.

**Inventory** lists the [assets](../stations/assets.md), one for each physical instrument, with its serial number, **Cal Due**, **Cal Lab** and runs. [**Status**](tour.md#file-status) says whether it has a file in `assets/`; **Observed** is a serial number that a saved run used.

## Actions

- Click a type in the catalog to see its **Capabilities**, and click one of those, told apart by its **Channels**, for its signals, conditions, controls and attributes with their values, accuracy and units. Or see its [**Versions**](versions.md). The tabs **SCPI Commands** and **Simulation** are always empty.
- Click a configured asset to see its calibration. **Linked Stations** are the stations with a role that uses the asset's definition, so another instrument of the same model may be the one connected there.

- Click **New**, or **Edit** on a definition's page, to open the [instrument definition editor](instrument-editor.md).
- Click **Edit** on **Inventory** or on an asset's page to open the [asset editor](asset-editor.md).

**File to edit** names the file.

## Filters

On **Inventory**, **All**, **Configured** and **Observed** choose the rows. The choice is kept in the address, but the tab isn't: the address opens **Catalog**, and the choice applies when you click **Inventory**.

## Empty state

Each tab says how to add its first entry: "No instrument types defined." for the catalog, and "No instrument assets configured or observed." for the inventory.

## Related pages

- [Definitions and assets](../configuration/definitions-and-assets.md): the difference between the two.
- [Track calibration](../stations/track-calibration.md): keep the due dates current.
- `testerkit asset list` prints the assets.
