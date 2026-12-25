---
id: Y82
date: 2026-11-21
title: "Phase-level guardband dropped (amends Y26, Y28; closes O16)"
---

**Phase-level guardband dropped (amends Y26, Y28; closes O16).** Owner doubted a blanket per-phase % applies to all steps; metrology practice (ILAC-G8, Z540.3) sizes guardbands per measurement from its uncertainty, and the phase % only ever touched characteristic-derived limits. Removed: `phases.<phase>.guardband_pct`, `phases.<phase>.tur_min` (dead since Y28 removed automatic uncertainty), `--guardband`. Guardband lives on the limit (`guardband_pct`, `models/test_config.py:672`, applied in `execution/limits.py`); phase differences come from profiles overriding specific limits by key (Y79). With no phase floor there is nothing to loosen, so O16 and Y79's "tighter guardband wins" exception are moot. The `phases:` block keeps its other policy (calibration gate Y44, serial/traceability prompting Y32/Y61/Y67, demotion Y50).
