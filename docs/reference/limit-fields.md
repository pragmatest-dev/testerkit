# Limit fields

Every key of a limit, in a file, a marker or `verify`.

<!-- GENERATED:limit-fields:start -->
See [Limits](../limits/limits.md).

In a sequence or profile, `low`, `high`, `nominal` and `characteristic` also take `{param: name}`.

## Bounds

See [Comparators](../limits/comparators.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="comparator"></a>`comparator` | text | `GELE`; `EQ` for `nominal` alone | `EQ`, `NE`, `LT`, `LE`, `GT`, `GE`, `GELE`, `GELT`, `GTLE`, `GTLT` | yes |  |
| <a id="high"></a>`high` | number |  |  | yes |  |
| <a id="low"></a>`low` | number |  |  | yes |  |
| <a id="nominal"></a>`nominal` | number or text |  |  | yes |  |
| <a id="unit"></a>`unit` | [unit symbol](units.md) |  |  | yes |  |

## Tolerance

See [Tolerances](../limits/tolerances.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="guardband_pct"></a>`guardband_pct` | number |  |  | no |  |
| <a id="tolerance_abs"></a>`tolerance_abs` | number |  |  | no |  |
| <a id="tolerance_pct"></a>`tolerance_pct` | number |  |  | no |  |

## Bands

See [Bands](../limits/bands.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="bands"></a>`bands` | list of [limit](limit-fields.md) | `[]` |  | no |  |
| <a id="when"></a>`when` | map of name to any value | `{}` |  | no |  |

## Spec link

See [Spec limits](../limits/spec-limits.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="characteristic"></a>`characteristic` | text |  |  | yes |  |
| <a id="spec_ref"></a>`spec_ref` | text |  |  | yes |  |

## Function

See [Limit functions](../limits/limit-functions.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="callable"></a>`callable` | text |  |  | no |  |
<!-- GENERATED:limit-fields:end -->
