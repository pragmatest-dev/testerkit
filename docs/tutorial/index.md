# Tutorials

```bash
pip install testerkit
testerkit init my_project --tier bringup && cd my_project
pytest
```

`testerkit init --tier bringup` writes one test with an inline limit, mock `dmm` and `psu` fixtures in `tests/conftest.py`, and a `testerkit.yaml`. `pytest` passes with no station, part or hardware, and records the run under `my_project/data/`. [Quick Start](quickstart.md) shows the exact output.

Each step below adds one thing to that project. Steps 1 to 4 stay inside the scaffold: you edit `tests/` and nothing else. Each later step is opt-in: stop at the step where the project is complete enough for your bench. [Tiers](../concepts/overview/tiers.md) lists what each `testerkit init --tier` adds.

| Step | Goal | What You'll Learn |
|------|------|-------------------|
| [1. First Test](01-first-test.md) | Run something | the bringup scaffold, `verify`, an inline limit |
| [2. Running Without Hardware](02-mock-instruments.md) | Use mock mode | `mock_instruments` (flag, environment variable, `testerkit.yaml`), `Mock(DriverClass, ...)` |
| [3. pytest-native tests](03-fixtures.md) | Log measurements | the core per-test [TesterKit fixtures](../reference/overview/pytest-native.md) — `context` is the ambient run/UUT/station/vector state (always available; carries sweep params when present, observations always), `verify` records the measurement row AND raises on FAIL, `measure` records the row without raising (plus 19 other public fixtures the plugin exposes — see [testerkit-fixtures](../reference/pytest/fixtures.md)) |
| [4. Add Limits](04-limits.md) | Pass/fail criteria | [Limit](../reference/data/models.md), Measurement, [Outcome](../reference/data/models.md#enum-outcome) |
| [5. Test Configuration](05-configuration.md) | Configure in YAML | [sequence](05-configuration.md) (`sequences/<id>.yaml`: the steps a run executes, with their vectors and limits) |
| [6. Part Specifications](06-specifications.md) | Define [parts](../concepts/configuration/parts.md) | parts/*.yaml, [characteristics](../concepts/configuration/capabilities.md) |
| [7. Real Instruments](07-real-instruments.md) | Talk to hardware | [stations/*.yaml](../concepts/configuration/stations.md), VISA, simulation |
| [8. Capability Matching](08-capabilities.md) | Find compatible [stations](../concepts/configuration/stations.md) | [direction flip, matching API](../concepts/configuration/capabilities.md) |
| [9. Production Ready](09-production.md) | Full [traceability](../how-to/execution/traceability.md) | [fixtures](../concepts/configuration/fixtures.md), [sequences](../concepts/execution/sequences.md) |
| [10. Live Monitoring](10-live-monitoring.md) | Monitor in real time | [sessions](../concepts/data/sessions.md), [events](../concepts/data/event-log.md), [channels](../concepts/data/data-stores.md) |
| [11. Waveforms and Evidence](11-waveforms-and-evidence.md) | Capture a scope waveform and judge derived scalars | [three verbs](../concepts/data/three-verbs.md), `observe`, ChannelStore |
| [12. Continuous Monitoring](12-continuous-monitoring.md) | Stream live DMM data from an interactive session into the operator UI | [three verbs](../concepts/data/three-verbs.md), `channels.stream`, interactive `connect` |
| [13. Parallel Testing](13-parallel-testing.md) | Run one bench against two UUTs at once | multi-UUT [sites](../concepts/configuration/fixtures.md#multi-uut-scaling-sites-shared-instruments-switching), `site_index` / `site_name`, `--uut-serials`, the orchestrator/worker split |

## Prerequisites

- Python 3.11 or later
- Basic familiarity with pytest
- TesterKit installed (`pip install testerkit`)

## Time Commitment

Each step takes 10-15 minutes. You can complete the entire tutorial in about 2 hours, or work through it over several sessions.

## What You'll Build

By the end of this tutorial, you'll have:

1. A working test suite for a voltage converter
2. YAML-based configuration for limits and test parameters
3. Tests that run with real instruments OR in simulation mode
4. Automatic station matching based on required capabilities
5. Full traceability from requirements to results
6. Live monitoring of test sessions with event queries

## Ready?

- See it working now → [Quick Start](quickstart.md)
- Walk through the files it wrote → [Step 1: First Test](01-first-test.md)
