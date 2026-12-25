---
id: Y84
date: 2026-11-21
title: "G-CALREAD: instrument-reported calibration date = optional driver attribute `cal_due`"
---

**G-CALREAD: instrument-reported calibration date = optional driver attribute `cal_due`.** Same mechanism as identity (driver `manufacturer`/`model`/`serial`/`firmware` attributes, `instruments/lifecycle.py` `get_instrument_info`). If the driver has it: read at connect, recorded with `cal_source: instrument` (Y43); disagreement with the asset record stops the run under the cal gate (Y44). If not (most drivers): nothing read; asset record used (`cal_source: config`) or none (`none`). No fallback query — no standard command (`*IDN?` doesn't carry it; vendor commands differ). TesterKit ships no vendor commands (users bring drivers).
