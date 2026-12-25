---
id: Y58
date: 2026-11-19
title: "Measurements carry references only, not instrument data"
---

**Measurements carry references only, not instrument data.** Measurement record keeps `instrument_role` (the link into the run's `instruments[]`) and `instrument_channel` (per-measurement), plus `uut_pin`, `fixture_connection`, `characteristic_id`, `limit_*`. The duplicated resource field is removed from measurements (`instrument_resource` today; would have been `instrument_resource_name`) — read it from `instruments[role]`. Everything about an instrument lives once per run in `instruments[]` (one-to-many; each site is its own run so role → entry is unambiguous). Amends Y57's sweep list and Y52 (`instrument_name` → `instrument_role` stands).
