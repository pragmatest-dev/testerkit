# Step 8: Capability Matching

**Goal:** Understand how TesterKit matches parts to compatible stations.

## The Problem

You have:
- Multiple parts with different test requirements
- Multiple stations with different instruments

How do you know which station can test which part?

## The Solution: Capabilities

Every part characteristic implies a required capability:

```text
Part: output_voltage (function: dc_voltage, direction: OUTPUT)
         ↓
Required: dc_voltage measurement capability (direction: INPUT)
         ↓
Station: DMM provides dc_voltage INPUT
         ↓
Match!
```

## Direction Flip

The rule: **directions flip** between parts and instruments.

| Part Direction | Instrument Direction | Why |
|-------------------|---------------------|-----|
| OUTPUT (UUT provides) | INPUT (measure) | Need to measure what UUT outputs |
| INPUT (UUT receives) | OUTPUT (source) | Need to source what UUT needs |

### Example

A power converter:
- **input_voltage** (direction: INPUT) → UUT receives power → need PSU with dc_voltage OUTPUT
- **output_voltage** (direction: OUTPUT) → UUT provides voltage → need DMM with dc_voltage INPUT

## How Matching Works

**Part spec defines requirements** (excerpt — `characteristics:` only; the part file also needs `name:` and the `pins:` list from [Step 6](06-specifications.md)):
```yaml
# parts/power_board.yaml (under characteristics:)
characteristics:
  input_voltage:
    function: dc_voltage
    direction: input       # UUT needs input voltage
    unit: V
    pins: [VIN]

  output_voltage:
    function: dc_voltage
    direction: output      # UUT outputs voltage
    unit: V
    pins: [VOUT]
```

**Station provides capabilities** (excerpt — `instruments:` only; the station file also needs `name:`, and each instrument also needs one of `mock: true`, `resource_name:` or `driver:` besides `type:` and `definition:`). `definition` names an instrument definition — a file in your project's `instruments/` folder, file name = id — that declares this instrument model's full capability shape. Matching reads only the project's own definitions. The hands-on exercise below copies the ones it needs. See the [instrument definition schema](../reference/instruments/schema.md).
```yaml
# stations/bench_1.yaml (under instruments:)
instruments:
  psu:
    type: psu             # Provides dc_voltage OUTPUT
    mock: true
    definition: generic_psu
  dmm:
    type: dmm             # Provides dc_voltage INPUT
    mock: true
    definition: generic_dmm
```

**Match result:** bench_1 CAN test power_board ✓ (`input_voltage` is sourced by the PSU; `output_voltage` is measured by the PSU's voltage readback, the first instrument that fits, not the DMM)

## Tiered Matching

The matcher checks each requirement in tiers:

1. **Function match** — Same `MeasurementFunction` (e.g., `dc_voltage`)
2. **Direction match** — Directions pair (OUTPUT↔INPUT, BIDIR satisfies both)
3. **Parameter range** — Instrument's range contains the required value

The matcher functions and the `/api/match` endpoint check through range. Two finer tiers — **accuracy** (instrument accuracy ≤ required, checked per condition) and **resolution** (instrument resolution at least as fine as required: ≥ for bits or digits, ≤ for an absolute resolution) — are part of the capability model and come into play when recommending instruments from your project's instrument definitions.

## Try It: Using the Matcher

### Python API

```python
from testerkit.matching.service import (
    find_compatible_stations,
    check_station_compatibility,
)
from testerkit.store import get_part

# Load the power_board part spec
part = get_part("power_board")

# Find every station that can test it
matches = find_compatible_stations(part)

for match in matches:
    if match.compatible:
        print(f"✓ {match.station_id} can test {part.id}")
    else:
        missing = [r.characteristic_name for r in match.match_result.missing]
        print(f"✗ {match.station_id} missing: {missing}")
```

### HTTP API

```bash
# Every station in the project, grouped by coverage
curl "http://localhost:8000/api/match?part_definition=power_board"

# One station
curl "http://localhost:8000/api/match?part_definition=power_board&station_definition=bench_1"
```

Without `station_id` the response groups every station: `compatible` (100% of the part's requirements covered), `partial`, and `incompatible` (0%). Each row carries `id`, `name`, `location`, `coverage` (percent), `satisfied`, `total`, and `missing` (one `<function> <direction>` text per unmet requirement). The hands-on exercise below shows a real response.

With `station_id` the response is `{"part_id", "station_id", "compatible": <bool>, "problems": [<text>]}`. `problems` lists operating points the matched instruments leave [unspecified](../concepts/configuration/capabilities.md#unspecified-operating-points).

## Hands-On Exercise

Create files to see matching in action:

**1. Create a part spec:**
```yaml
# parts/my_part.yaml
name: "My Test Part"

pins:
  VOUT:
    designator: "J1.3"
    type: signal
  CLK:
    designator: "J1.5"
    type: signal

characteristics:
  output_voltage:
    function: dc_voltage
    direction: output
    unit: V
    pins: [VOUT]
    bands:
      - value: 3.3
        accuracy: {pct_reading: 5}

  clock_out:
    function: waveform
    direction: output
    unit: V
    pins: [CLK]
    bands:
      - value: 3.3
        accuracy: {pct_reading: 10}
```

**2. Copy the instrument definitions:**

`generic_dmm`, `generic_oscilloscope` and the other shipped `generic_*` definitions are templates. Stations read only the definitions in your project's `instruments/` folder, so copy the two this exercise uses:

```bash
testerkit instrument new --from generic_dmm
testerkit instrument new --from generic_oscilloscope
```

Each command prints `Created <path>`; the new file is `instruments/<template>.yaml` and its name is the definition id. A project made by `testerkit init --tier bench` already holds `instruments/generic_dmm.yaml` (and `generic_psu.yaml`); the DMM copy then stops with an error that the instrument definition already exists, and you copy only the oscilloscope. `testerkit instrument list` shows what the project has.

**3. Create two stations:**

```yaml
# stations/station_a.yaml — DMM only
name: "Station A - DMM only"
instruments:
  dmm:
    type: dmm
    mock: true
    definition: generic_dmm
```

```yaml
# stations/station_b.yaml — DMM + oscilloscope
name: "Station B - DMM + scope"
instruments:
  dmm:
    type: dmm
    mock: true
    definition: generic_dmm
  scope:
    type: oscilloscope
    mock: true
    definition: generic_oscilloscope
```

The DMM definition measures `dc_voltage`; the scope definition captures `waveform`; nothing in Station A captures `waveform`.

**4. Run the matcher** from the project directory:

```python
from testerkit.matching.service import check_station_compatibility

for station_id in ("station_a", "station_b"):
    result = check_station_compatibility("my_part", station_id)
    print(station_id, "compatible:", result.compatible)
```

```text
station_a compatible: False
station_b compatible: True
```

Station A has no `waveform` input for `clock_out` → missing capability. Station B has both → compatible.

**5. Ask the server for every station at once.** With `testerkit serve` running:

```bash
curl "http://localhost:8000/api/match?part_definition=my_part"
```

```json
{
  "part_id": "my_part",
  "stations": {
    "compatible": [
      {"id": "station_b", "name": "Station B - DMM + scope", "location": null,
       "coverage": 100, "satisfied": 2, "total": 2, "missing": []}
    ],
    "partial": [
      {"id": "station_a", "name": "Station A - DMM only", "location": null,
       "coverage": 50, "satisfied": 1, "total": 2, "missing": ["waveform output"]}
    ],
    "incompatible": []
  }
}
```

Any other station in the project (the `starter` station, which exists only in a project made with `testerkit init --tier bench`, `--tier factory` or `--starter`, for one) is listed in the bucket its coverage puts it in.

## Functions Are Specific

Each capability names a specific `function`, so similar-looking instruments don't get confused. A DMM declares `function: dc_voltage`; a scope declares `function: waveform`. Both are "voltage, input" instruments, but a precision DC-voltage requirement matches only the DMM — the scope's `waveform` function won't match a `dc_voltage` requirement, and vice versa.

## Handling Missing Capabilities

When matching fails, you get actionable information:

```python
result = check_station_compatibility("my_part", "station_a")

if result and not result.compatible:
    for missing in result.missing:
        print(f"Need: {missing}")
```

`check_station_compatibility(part_id, station_id)` takes the part and station IDs (not loaded objects) and returns the same object as `GET /api/match` for one station: that station's coverage row plus `compatible` and `matches`. If the station can't test the part, each entry under `missing` names the unmet requirement in words — its function and direction.

Output:
```text
Need: waveform output
```

The printed direction is the characteristic's own (`output`), not the instrument direction that would satisfy it. This tells you: add an instrument with a `waveform` input to test this part.

## Benefits of Capability Matching

1. **Up-front validation** — Check whether a station can test a part before you book it (matching is a separate check; it does not run during a test session)
2. **Station flexibility** — Tests portable between compatible stations
3. **Clear requirements** — Know exactly what instruments you need
4. **Planning support** — Design stations for new parts
5. **Fine-grained** — DMM vs. scope vs. SMU distinguished automatically

## What You Learned

- How `MeasurementFunction` provides fine-grained capability identification
- The direction flip between parts and instruments
- Tiered matching: function → direction → range; station matching stops at range
- Copying a shipped `generic_*` template into `instruments/` with `testerkit instrument new --from`
- Using the matcher API (Python, HTTP)
- Interpreting missing capability results

## Continue

Put it all together for production-ready testing.

← [Step 7: Real Instruments](07-real-instruments.md)  |  [Step 9: Production Ready →](09-production.md)
