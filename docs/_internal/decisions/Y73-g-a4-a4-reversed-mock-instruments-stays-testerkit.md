---
id: Y73
date: 2026-11-20
title: "G-A4: A4 reversed — `mock_instruments` stays in `testerkit.yaml`; profiles may set it too"
---

**G-A4: A4 reversed — `mock_instruments` stays in `testerkit.yaml`; profiles may set it too.** Owner: `pytest.ini` `addopts` "has poor ergonomics". Whole-run mock order: `--mock-instruments`/`--no-mock-instruments` → `TESTERKIT_MOCK_INSTRUMENTS` → profile `mock_instruments:` (new) → `testerkit.yaml` default → off (same shape as fixture selection, Y67). Not in sequences: a sequence says what runs and must run unchanged on real and mocked hardware; steps keep per-test `mocks:` (patch one attribute, marker parity). Per-role station `mock: true` / `mock_config` unchanged. Recording/demotion unchanged (`instruments[].mocked`, Y50). Cancels card P12-3. Three mock levels confirmed (run / role / test); none depended on sidecars.
