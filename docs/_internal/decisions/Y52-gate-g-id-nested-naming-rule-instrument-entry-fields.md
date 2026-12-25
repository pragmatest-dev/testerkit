---
id: Y52
date: 2026-11-18
title: "Gate G-ID: nested naming rule + instrument entry fields"
---

**Gate G-ID: nested naming rule + instrument entry fields.** Rule (owner: "Nested has the context… we don't prefix any nested items"): a nested record's own fields are bare; only fields that point at a *different* entity carry that entity's prefix (as the measurement record already does: `limit_*`, `uut_pin`, `characteristic_id`, `fixture_connection`, `instrument_*`). Run `instruments[]` entry: `id` now holds the instrument definition (catalog id; today it duplicates the role), `name` → `role`, instance fields bare (`manufacturer`, `model`, `serial_number`, `firmware`, `cal_*`, `identity_source`, `cal_source`). Measurement record: `instrument_name` → `instrument_role` (matches the cloud files table's `instrument_role`). Same renames on the `InstrumentConnected` event. No read adapter — no older data to keep; schema stamp moves to the next pre-1.0 epoch. Supersedes Y43's `instrument_id` field name inside the entry (config keys on station roles keep `instrument_id:`).
