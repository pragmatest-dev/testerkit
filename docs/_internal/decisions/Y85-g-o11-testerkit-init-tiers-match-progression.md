---
id: Y85
date: 2026-11-21
title: "G-O11: `testerkit init` tiers match the progression"
---

**G-O11: `testerkit init` tiers match the progression.** Keep `bringup` / `bench` / `factory` (`init.py:41-80`). `bringup`: `tests/test_example.py` with inline `@pytest.mark.testerkit_limits` (no sidecar), mock fixtures in `conftest.py`, `testerkit.yaml` `mock_instruments: true` (level 0; "Running without a sequence" tip). `bench`: + `stations/starter.yaml` (`instruments:` map: roles with `type`, `definition` → shipped definitions, `mock: true`), `parts/example_part.yaml`, `fixtures/example_fixture.yaml` (`parts:`, `connections:`), `sequences/example.yaml` (one-step sequence) + `default_sequence`, `default_fixture` (levels 1–4). `factory`: bench + `profiles/production.yaml`, `profiles/characterization.yaml` (`test_phase`), `phases:` block (`calibration: required` for production) (level 8). Nothing written to `assets/` (setup writes asset records once real hardware is connected, Y68); no project instrument definitions; old per-role `instruments/<role>.yaml` asset files and sidecars no longer written. Every tier passes `pytest` on a fresh clone with no hardware. Unblocks P12-1.
