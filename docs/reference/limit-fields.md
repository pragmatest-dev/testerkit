# Limit fields

Every key of a limit, in a file, a marker or `verify`.

<!-- GENERATED:limit-fields:start -->
See [Limits](../limits/limits.md).

In a sequence or profile, `low`, `high`, `nominal` and `characteristic` also take `{param: name}`. Each band under `bands` is a complete limit: of the keys beside `bands`, only `unit` holds for a band too. The others are the limit for conditions that no band fits, and have to be able to judge by themselves.

## Bounds

See [Comparators](../limits/comparators.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="comparator"></a>`comparator` | text | `GELE`; `EQ` for a text `nominal` alone | `EQ`, `NE`, `LT`, `LE`, `GT`, `GE`, `GELE`, `GELT`, `GTLE`, `GTLT` | yes | How the reading is compared with the limit; left out, both ends pass. |
| <a id="high"></a>`high` | number |  |  | yes | Highest value that passes. |
| <a id="low"></a>`low` | number |  |  | yes | Lowest value that passes. |
| <a id="nominal"></a>`nominal` | number or text |  |  | yes | Expected value: compared with `EQ` and `NE`, or the middle of a tolerance. |
| <a id="unit"></a>`unit` | [unit symbol](units.md) |  |  | yes | Unit of the limit. |

## Tolerance

See [Tolerances](../limits/tolerances.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="guardband_abs"></a>`guardband_abs` | number |  |  | no | How much each end of the limit is tightened, in the unit of the limit; not together with `guardband_pct`. |
| <a id="guardband_pct"></a>`guardband_pct` | number |  |  | no | How much the limit is tightened, in %: of the distance between two ends, half off each, or of the end itself when the limit has one end. |
| <a id="tolerance_abs"></a>`tolerance_abs` | number |  |  | no | Allowed distance from `nominal`, in the unit of the limit. |
| <a id="tolerance_pct"></a>`tolerance_pct` | number |  |  | no | Allowed distance from `nominal`, in % of it. |

## Bands

See [Bands](../limits/bands.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="bands"></a>`bands` | list of [limit](limit-fields.md) | `[]` |  | no | Limits that each hold under their own conditions (`when`); the narrowest one that fits is used. |
| <a id="when"></a>`when` | map of name to any value | `{}` |  | no | Conditions under which this limit applies: a value, a list or a range for each condition; left out, always. |

## Spec link

See [Spec limits](../limits/spec-limits.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="characteristic"></a>`characteristic` | text |  |  | yes | Characteristic of the part that the limit comes from, by its name in the part file. |
| <a id="spec_ref"></a>`spec_ref` | text |  |  | yes | Where the limit stands in the specification, saved with the reading. |

## Function

See [Limit functions](../limits/limit-functions.md).

| Key | Type | Default | Allowed | In `verify` | Meaning |
|---|---|---|---|---|---|
| <a id="callable"></a>`callable` | text |  |  | no | Python function that returns the limit, as an import path such as `limits.for_temperature`. |
<!-- GENERATED:limit-fields:end -->
