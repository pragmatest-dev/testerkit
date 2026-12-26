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
| <a id="cal_certificate"></a>`cal_certificate` | text |  |  |  |
| <a id="cal_due"></a>`cal_due` | date |  |  |  |
| <a id="cal_lab"></a>`cal_lab` | text |  |  |  |
| <a id="cal_last"></a>`cal_last` | date |  |  |  |
| <a id="instrument"></a>`instrument` | text | required |  |  |
| <a id="location"></a>`location` | text |  |  |  |
| <a id="serial_number"></a>`serial_number` | text | required |  |  |

## Station asset

### Station asset keys

See [Assets](../stations/assets.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="hostname"></a>`hostname` | text |  |  |  |
| <a id="instruments"></a>`instruments` | map of name to [role keys](#role-keys) | `{}` |  |  |
| <a id="station-asset-keys-location"></a>`location` | text |  |  |  |
| <a id="station-asset-keys-serial_number"></a>`serial_number` | text | required |  |  |
| <a id="station"></a>`station` | text | required |  |  |

### Role keys

See [Assets](../stations/assets.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="resource_name"></a>`resource_name` | text |  |  |  |
| <a id="role-keys-serial_number"></a>`serial_number` | text |  |  |  |

## Fixture asset

### Fixture asset keys

See [Assets](../stations/assets.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="fixture-asset-keys-cal_certificate"></a>`cal_certificate` | text |  |  |  |
| <a id="fixture-asset-keys-cal_due"></a>`cal_due` | date |  |  |  |
| <a id="fixture-asset-keys-cal_lab"></a>`cal_lab` | text |  |  |  |
| <a id="fixture-asset-keys-cal_last"></a>`cal_last` | date |  |  |  |
| <a id="fixture"></a>`fixture` | text | required |  |  |
| <a id="fixture-asset-keys-instruments"></a>`instruments` | map of name to [role keys](#role-keys) | `{}` |  |  |
| <a id="fixture-asset-keys-location"></a>`location` | text |  |  |  |
| <a id="fixture-asset-keys-resource_name"></a>`resource_name` | text |  |  |  |
| <a id="fixture-asset-keys-serial_number"></a>`serial_number` | text | required |  |  |
| <a id="sites"></a>`sites` | map of name to [fixture site keys](#fixture-site-keys) | `{}` |  |  |
| <a id="uut_resource_name"></a>`uut_resource_name` | text |  |  |  |

### Fixture site keys

See [Assets](../stations/assets.md).

| Key | Type | Default | Allowed | Meaning |
|---|---|---|---|---|
| <a id="fixture-site-keys-uut_resource_name"></a>`uut_resource_name` | text |  |  |  |
<!-- GENERATED:asset-file:end -->
