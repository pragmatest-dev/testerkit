---
id: Y69
date: 2026-11-20
title: "Fixture fits + variants"
---

**Fixture fits + variants.** Fixture definition: `parts: [...]` and `stations: [...]` (plural lists, same shape); a family is just a definition id in the list (covers every definition that `base:`s on it, Y56 meaning); every `uut_pin` must exist on every listed part (load check; pins inherited through `base:`). Instruments a fixture needs are derived from its `connections:` roles + its own built-in instruments, checked at load against the station (no list; today's role check is dead code). Retired: `part_id`, `part_family` (last user-facing "family" key — word now prose only), `part_revision` (revision is checked on the part, Y66), `station_types`. Variants of fixtures/connections via `base:` (Y63); merge/removal grain is G-O3 (open). **Asset matching follows the `base:` chain, every kind:** a scanned/reported asset matches if its record names the chosen definition or any definition it builds on; a physically different variant sets its own `model` (Y66) and gets its own assets.
