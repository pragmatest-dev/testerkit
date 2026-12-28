# Asset file

Every key of an asset file, `assets/<name>.yaml`.

<!-- GENERATED:asset-file-example:start -->
```yaml
# examples/06-station-instruments/assets/generic_psu_SIM-PSU-001.yaml
instrument: generic_psu
serial_number: SIM-PSU-001
cal_due: 2030-01-01
cal_last: 2026-01-01
cal_certificate: CAL-PSU-2026-001
cal_lab: In-house
location: Bay 3
```
<!-- GENERATED:asset-file-example:end -->

<!-- GENERATED:asset-file:start -->
## Instrument asset

See [Assets](../stations/assets.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="cal_certificate"></a>`cal_certificate` | text |  |  | Number or name of the calibration certificate. |
| <a id="cal_due"></a>`cal_due` | date |  |  | Date on which the calibration expires (`YYYY-MM-DD`). |
| <a id="cal_lab"></a>`cal_lab` | text |  |  | Laboratory that did the calibration. |
| <a id="cal_last"></a>`cal_last` | date |  |  | Date of the last calibration (`YYYY-MM-DD`). |
| <a id="instrument"></a>`instrument` | text | required |  | Instrument definition that this unit is a copy of: its file name in `instruments/` without `.yaml`. |
| <a id="location"></a>`location` | text |  |  | Where the item is, as free text such as a room or a shelf. |
| <a id="serial_number"></a>`serial_number` | text | required |  | Serial number on the item's label, as text; put a number in quotes. |

## Station asset

### Station asset keys

See [Assets](../stations/assets.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="hostname"></a>`hostname` | text |  |  | Network name of the station's computer; a run on that computer picks this station when no option names another. |
| <a id="instruments"></a>`instruments` | map of name to [role keys](#role-keys) | `{}` |  | This station's own values, by role: the address, for every role that has one in the station definition, and the serial number of the instrument. |
| <a id="station-asset-keys-location"></a>`location` | text |  |  | Where the item is, as free text such as a room or a shelf. |
| <a id="station-asset-keys-serial_number"></a>`serial_number` | text | required |  | Serial number on the item's label, as text; put a number in quotes. |
| <a id="station"></a>`station` | text | required |  | Station definition that this station is a copy of: its file name in `stations/` without `.yaml`. |

### Role keys

See [Assets](../stations/assets.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="resource_name"></a>`resource_name` | text |  |  | Address of this role's instrument on this item, used in place of the one in the definition. |
| <a id="role-keys-serial_number"></a>`serial_number` | text |  |  | Serial number of the unit that this role must find on this item, used in place of the one in the definition. |

## Fixture asset

### Fixture asset keys

See [Assets](../stations/assets.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="fixture-asset-keys-cal_certificate"></a>`cal_certificate` | text |  |  | Number or name of the calibration certificate. |
| <a id="fixture-asset-keys-cal_due"></a>`cal_due` | date |  |  | Date on which the calibration expires (`YYYY-MM-DD`). |
| <a id="fixture-asset-keys-cal_lab"></a>`cal_lab` | text |  |  | Laboratory that did the calibration. |
| <a id="fixture-asset-keys-cal_last"></a>`cal_last` | date |  |  | Date of the last calibration (`YYYY-MM-DD`). |
| <a id="fixture"></a>`fixture` | text | required |  | Fixture definition that this fixture is a copy of: its file name in `fixtures/` without `.yaml`. |
| <a id="fixture-asset-keys-instruments"></a>`instruments` | map of name to [role keys](#role-keys) | `{}` |  | Values of the built-in instruments that differ on this copy, by role: the address or the serial number. |
| <a id="fixture-asset-keys-location"></a>`location` | text |  |  | Where the item is, as free text such as a room or a shelf. |
| <a id="fixture-asset-keys-resource_name"></a>`resource_name` | text |  |  | Address of this copy's controller, for a fixture with a driver. |
| <a id="fixture-asset-keys-serial_number"></a>`serial_number` | text | required |  | Serial number on the item's label, as text; put a number in quotes. |
| <a id="sites"></a>`sites` | map of name to [fixture site keys](#fixture-site-keys) | `{}` |  | Values that differ on this copy, by the name of the site. |
| <a id="uut_resource_name"></a>`uut_resource_name` | text |  |  | Address of the unit on this copy, used in place of the one in the definition. |

### Fixture site keys

See [Assets](../stations/assets.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="fixture-site-keys-uut_resource_name"></a>`uut_resource_name` | text |  |  | Address of the unit at this site on this copy, used in place of the one in the definition. |
<!-- GENERATED:asset-file:end -->
