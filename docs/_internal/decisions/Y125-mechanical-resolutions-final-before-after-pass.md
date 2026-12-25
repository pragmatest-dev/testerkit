---
id: Y125
date: 2026-11-23
title: "Mechanical resolutions from the final before/after pass"
---

**Mechanical resolutions from the final before/after pass** (owner adopted). (1) `InstrumentReserved`/`InstrumentReleased` `instrument_id` → `role`, and `InstrumentSet`/`InstrumentConfigure` carry bare `resource_name` — an instrument event's own fields are bare and follow the run `instruments[]` entry (Y52, Y57, Y60, Y113). (4) `--no-sequence` with a profile bound to a sequence = error naming the profile (it cannot run without its sequence, Y118). (5) `profiles show <name>` takes no `--sequence`: a bound profile names its sequence (Y118/Y119); for a sequence-less profile it shows the plain-run matches and unmatched keys (Y120).
