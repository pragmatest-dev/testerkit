---
id: Y37
date: 2026-11-16
title: "Asset model D1 (O1): station types are station files that benches build on with `base:`"
---

**Asset model D1 (O1): station types are station files that benches build on with `base:`.** One station schema; a bench names its design with `base:` and adds only bench facts (addresses etc.); `stations/types/`, `StationType` and `validate_station_against_type` go; a station without `base:` is its own design (single bench = one file). Same `base:` inheritance as parts/catalog. Reverses the recorded O1 "label only" recommendation per owner framing "station type = repeatable design, bench = instance". Note: role `type:` is NOT just a label (`switch` changes behaviour; matching reads it) — it stays. Design source: `.tmp/yaml-sweep/fable-asset-model.md` (checked: `fable-asset-model-check.md`).
