# TesterKit Architecture

## How TesterKit Works

> **Vocabulary primer.** This page packs several concepts into one diagram. If you haven't seen them yet: **[part](../configuration/parts.md)** and **[station](../configuration/stations.md)** are YAML definitions; **[sequence](../execution/sequences.md)** is the YAML file that lists the tests a run executes, with the limits / sweeps / mocks each one uses; **`verify` / `context` / `measure`** are three of the pytest fixtures TesterKit adds — the common per-test entry points (see [reference/testerkit-fixtures](../../reference/pytest/fixtures.md)); **[characteristic](../configuration/capabilities.md)** is a measurable property on a part; **[capability](../configuration/capabilities.md)** is what an instrument can do.

```mermaid
flowchart LR
    subgraph Inputs
        P[Part spec<br/>parts/*.yaml<br/>pins, chars, bands]
        S[Station YAML<br/>stations/*.yaml<br/>instruments, resources]
        SC[Sequence YAML<br/>sequences/*.yaml<br/>steps: limits, sweeps, mocks, retry, prompts]
        T[Test code<br/>tests/test_*.py<br/>verify / context / measure]
    end

    subgraph Plugin[TesterKit pytest plugin]
        L[Load specs] --> EX[Expand vectors]
        EX --> RUN[Run test code]
        RUN --> CHK[Check limits]
    end

    P --> Plugin
    S --> Plugin
    SC --> Plugin
    T --> Plugin

    Plugin --> O[event log<br/>→ results/*.parquet]
    O --> A[CLI / UI / Python API / MCP tools]
```

## Key Concepts

| Concept | What It Is | Example |
|---------|-----------|---------|
| **[Part](../configuration/parts.md)** | Spec defining what you're testing | TPS54302 DC-DC converter |
| **[Characteristic](../configuration/capabilities.md)** | Measurable property of part | output_voltage: 3.3V ±5% |
| **[Station](../configuration/stations.md)** | Physical test bench with instruments | Bench 1 with DMM, PSU, ELoad |
| **[Capability](../configuration/capabilities.md)** | What an instrument can do | DMM: measure DC voltage |
| **[Sequence](../execution/sequences.md)** | YAML listing the tests a run executes, each step with its limits, sweeps, mocks, retry, prompts | `sequences/power.yaml` |
| **[TestRun](../../reference/data/models.md)** | One execution of a sequence, or of the tests pytest collects | Run abc123 on SN001 |
| **Measurement** | Single data point with pass/fail | VOUT = 3.31V PASS |

## System Overview

```mermaid
flowchart LR
    subgraph Definitions["DEFINITIONS (YAML)"]
        PS["Part spec<br/>parts/*.yaml"]
        ST["Station definition<br/>stations/*.yaml"]
        TC["Test code + sequence<br/>tests/test_*.py + sequences/*.yaml"]
    end

    subgraph Runtime["RUNTIME"]
        UUT["UUT<br/>(serial)"]
        SI["Station chosen<br/>for the run"]
        TR["Test run"]
    end

    subgraph Storage["STORAGE"]
        TRR["TestRun results"]
        MD["Measurement data"]
    end

    PS -- "instantiated as" --> UUT
    UUT -- "tested in" --> TRR
    ST -- "chosen as" --> SI
    SI -- "produces" --> MD
    TC -- "executed as" --> TR
    TR --> TRR
    TR --> MD
```

## Entity Relationships

The platform's data model covers three concerns: **what you're testing** (parts and their specs), **how you test it** (stations, fixtures, capabilities), and **what gets executed and recorded** (sequences and runs). Each diagram below covers one concern. For the full per-model schema with every field, see [reference/models](../../reference/data/models.md) and [reference/instruments-schema](../../reference/instruments/schema.md). Click any diagram to expand.

### 1. Parts & Specs

What the UUT is, what its measurable characteristics are, and how spec bands attach.

```mermaid
erDiagram
    PartDefinition {
        id string PK
        name string
        revision string
        description string
    }
    Pin {
        name string PK
        net string
        role string
        description string
    }
    Characteristic {
        name string PK
        direction enum
        function enum
        unit string
        signals dict
        conditions dict
        controls dict
        attributes dict
    }
    SpecBand {
        when dict
        value float
        accuracy AccuracySpec
        resolution ResolutionSpec
    }

    PartDefinition ||--o{ Pin : "pins[]"
    PartDefinition ||--o{ Characteristic : "characteristics[]"
    Characteristic ||--o{ SpecBand : "bands[]"
```

### 2. Stations, Fixtures & Capability Matching

The bench side: physical stations, the instruments they hold, the capabilities those instruments expose, and the optional fixture layer that routes instrument channels to UUT pins.

```mermaid
erDiagram
    StationDefinition {
        id string PK
        base string FK
        hostname string
        location string
    }
    StationInstrumentConfig {
        type string
        driver string
        resource_name string
        definition string FK
        serial_number string
        mock bool
        mock_config dict
    }
    Capability {
        function enum
        direction enum
        signals dict
        conditions dict
        controls dict
        attributes dict
    }
    FixtureDefinition {
        id string PK
        part_id string FK
    }
    FixtureConnection {
        name string PK
        instrument string FK
        instrument_channel string
        instrument_terminal string
        uut_pin string FK
        net string
        function string
        route SwitchRoute
    }
    Characteristic {
        name string PK
        direction enum
        function enum
    }
    Pin {
        name string PK
        net string
        role string
    }

    StationDefinition }o--o| StationDefinition : "base"
    StationDefinition ||--o{ StationInstrumentConfig : "instruments{}"
    StationInstrumentConfig ||--o{ Capability : "definition → capabilities[]"
    FixtureDefinition ||--o{ FixtureConnection : "connections[]"
    FixtureConnection }o--|| Pin : "uut_pin →"
    FixtureConnection }o--|| StationInstrumentConfig : "instrument →"
    Characteristic ||--|| Capability : "matches (direction-flipped)"
```

### 3. Test Configuration & Execution

The sequence YAML on the left, the runtime objects it produces on the right. A sequence's top-level `limits`, `mocks`, `retry`, `prompts` are defaults; each step states its own on top. See [Concepts → Sequences](../execution/sequences.md).

```mermaid
erDiagram
    SequenceConfig {
        params dict
        sweeps list
        limits dict
        retry RetryConfig
        prompts dict
        mocks list
        auto_answers dict
        steps list
    }
    SequenceStep {
        name string
        test string
        limits dict
        params dict
        sweeps list
        mocks list
        retry RetryConfig
        prompts dict
        characteristics list
        connections any
        roles dict
        description string
    }
    UUT {
        serial string PK
        part_number string
    }
    TestRun {
        id uuid PK
        started_at datetime
        uut UUT
        station_definition string FK
        outcome enum
    }
    TestStep {
        id uuid PK
        name string
        outcome enum
    }
    TestVector {
        id uuid PK
        index int
        params dict
        outcome enum
    }
    Measurement {
        name string
        value float
        unit string
        outcome enum
    }
    PartDefinition {
        id string PK
    }
    StationDefinition {
        id string PK
    }

    SequenceConfig ||--o{ SequenceStep : "steps[]"
    UUT }o--|| PartDefinition : "instance of"
    TestRun }o--|| UUT : "for UUT"
    TestRun }o--|| StationDefinition : "on station"
    TestRun ||--o{ TestStep : "steps[]"
    TestStep ||--o{ TestVector : "vectors[]"
    TestVector ||--o{ Measurement : "measurements[]"
```

## Type vs Instance

In every `*Definition` entity below, `id` is the YAML file name; an `id:` key inside the file is an error.

| Concept | Type (YAML Definition) | Instance (Runtime) |
|---------|------------------------|-------------------|
| What to test | `PartDefinition` | `UUT` |
| Where to test | `StationDefinition` (a station design; `base:` builds one on another) | The station chosen for the run |
| What to run | `SequenceConfig` + pytest collection | `TestRun` |
| Single iteration | `SequenceStep` (one test, one configuration) | `TestVector` per swept row |
| Expected value | [`Limit`](../../reference/data/models.md#limit) / [`SpecBand`](../../reference/data/models.md#specband) | [`Measurement`](../../reference/data/models.md#measurement) |

## Core Flows

### 1. Spec → Config → Test Flow

**Limits can come from three places** — part spec, sequence limits, or inline in the test:

```mermaid
flowchart LR
    A["Part spec<br/>parts/*.yaml<br/>characteristic.bands"]
    B["Sequence limits<br/>sequences/*.yaml<br/>limits: {name: {...}}"]
    C["Inline limit<br/>measure(name, v, limit=Limit(...))"]
    R["Limit resolution<br/>(per measurement)"]
    A --> R
    B --> R
    C --> R
```

Part-spec bands derive a production limit by applying any configured guardband (tightening the spec for manufacturing margin). For example: `3.3V ± 5%` (3.135–3.465) with a 10% guardband becomes `3.152–3.449`.

**Full flow with conditions:**

```mermaid
flowchart LR
    PS["Part spec<br/>parts/tps54302.yaml<br/>characteristics.output_voltage.bands<br/>(N bands keyed by when:)"]
    SC["Sequence step<br/>sequences/*.yaml<br/>sweeps: [{temp:[25,85], load:[.5,3]}]<br/>characteristics: [output_voltage]"]
    TC["Test code<br/>tests/test_*.py<br/>verify('output_voltage', dmm.measure())"]

    subgraph Runtime["Runtime (per vector)"]
        V["Vector params<br/>{temp:25, load:0.5} ..."]
        CR["Resolve limit<br/>(match the spec band for temp + load)"]
        VR["verify / measure<br/>checks + records measurement row"]
    end

    PS -- "matched per vector" --> CR
    SC -- "drives sweep" --> V
    TC -- "calls verify" --> VR
    V --> CR
    CR --> VR
    VR --> M["Measurement row<br/>(parquet)"]
```

### 2. Capability Matching

```mermaid
flowchart LR
    PC["Part characteristic<br/>direction: OUTPUT<br/>function: dc_voltage<br/>(UUT outputs voltage)"]
    REQ["Required capability<br/>direction: INPUT<br/>function: dc_voltage<br/>(need to measure)"]
    SI["Station instrument<br/>provides: INPUT<br/>function: dc_voltage<br/>(DMM can measure)"]
    PC -- "direction-flip" --> REQ
    REQ -- "matches" --> SI
```

### 3. Test Execution

```mermaid
flowchart LR
    SC["SequenceConfig + test code<br/>(definition)"]
    TR["TestRun<br/>(instance)"]
    TV["TestVector<br/>(iteration)"]
    M["Measurement<br/>(data point)"]
    PQ["Parquet<br/>(storage)"]
    SC --> TR --> TV --> M --> PQ
```

## File Locations

| Entity | Location |
|--------|----------|
| Part specs | `parts/*.yaml` |
| Station configs | `stations/*.yaml` |
| Test code | `tests/test_*.py` |
| Sequences | `sequences/*.yaml` |
| Fixtures | `fixtures/*.yaml` |
| Instrument definitions | `instruments/**/*.yaml` |
| Instrument assets | `assets/**/*.yaml` |
| Test results (Parquet) | `<data_dir>/runs/runs/{date}/*.parquet` (pytest runs), `<data_dir>/runs/{date}/*.parquet` (`TesterKitClient` runs) |
| Event logs (Arrow IPC) | `<data_dir>/events/{date}/{session_id}-{pid}.arrow` |
| Channel data (Arrow IPC) | `<data_dir>/channels/{date}/{channel}_{session}.arrow` |

## Data Architecture

The storage layer uses four complementary stores:

| Store | Purpose | Format |
|-------|---------|--------|
| **EventStore** | All test activity as typed events | Arrow files (DuckDB-queryable) |
| **ChannelStore** | Time-series instrument data | Arrow segments |
| **FileStore** | Captured artifacts (images, video, vendor files) | files + index |
| **RunStore** | Flat test results, one row per measurement | Parquet files |

Events are the source of truth. The parquet run rows are built from the event stream by the runs daemon when a run ends. See [Data stores](../data/data-stores.md) and [Event Log Architecture](../data/event-log.md) for details.


## See also

**Related quadrants:**

- [How-to → Overview](../../how-to/overview/index.md) — how-to entry point for this category
- [Reference → Overview](../../reference/overview/index.md) — reference entry point for this category
- [Integration](../../integration/index.md) — integration entry point for this category
- [Tutorial](../../tutorial/index.md) — tutorial entry point for this category
