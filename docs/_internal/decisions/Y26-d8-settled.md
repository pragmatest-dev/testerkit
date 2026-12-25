---
id: Y26
date: 2026-11-16
title: "D8 settled"
---

**D8 settled:** `phases:` policy block in `testerkit.yaml` keyed by phase (`guardband_pct`, `tur_min`); the run's phase (C6) selects it; profiles cannot loosen it; `--guardband` kept for one-off runs and may only tighten (lower than the phase value = error); `tur_min` checked at session-start matching (error in production, warning otherwise); TUR uses "the uncertainty model" — instrument-only (`AccuracySpec.total_uncertainty`) until the signal-path item lands. **New open design item: signal path and uncertainty** — owner points: uncertainty is static or calculated and belongs to the whole signal path; paired heads (power sensors, probes, remote preamps) change range and uncertainty. Working proposal (unverified, research first): layers instrument model (catalog) → head (own catalog model + asset, bound per station role) → asset calibration override → station wiring/switching → fixture connection per pin/site; each carries corrections + uncertainty contributions in the D2 band shape with D10 units; combination per GUM (to research; today's code sums linearly); recording totals/contributors per measurement = data-model owner call. Fixture remains a file kind and is the home of per-pin path data.
