---
id: Y98
date: 2026-11-21
title: "Phase policy `traceability: optional \\| required` (default `optional`); `--strict-traceability` retired"
---

**Phase policy `traceability: optional \| required` (default `optional`); `--strict-traceability` retired.** Names the "phase requires traceability" of Y32/Y61/Y67 and absorbs the flag (`execution/audit.py:30-56`, `pytest_plugin/hooks.py:1149`). `required`: unit serial + part number asked or reported (missing = run can't start); serialized fixture scanned; every measurement linked to the active part (`characteristic` or `uut_pin`) else that test FAILED naming the measurement. `optional`: serials asked only if configured; link not checked. Phase `phases:` keys now: `calibration` (Y44), `limits` (Y91), `traceability` (Y98); repo-wide (Y93).
