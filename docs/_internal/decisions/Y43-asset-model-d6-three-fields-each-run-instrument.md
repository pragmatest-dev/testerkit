---
id: Y43
date: 2026-11-17
title: "Asset model D6: three fields on each run instrument entry"
---

**Asset model D6: three fields on each run instrument entry**, named per the cloud vocabulary (`testerkit-server/docs/29-observed-instance-identity.md`: Part⇄Unit, Instrument (catalog def)⇄Asset): `instrument_id` = the definition (catalog id; today the field wrongly holds the role name — repurpose), `identity_source` and `cal_source`, both from one value set `instrument | config | none` (owner: "Could just say config?"; config = from configuration/records, wherever they live — local file or cloud table; location isn't meaning, owner: "couldn't instrument source declared be in the cloud?"). No `asset_id` (instance already identified by manufacturer+model+serial_number; cloud derives its own surrogate). Existing `manufacturer`, `model`, `serial_number`, `cal_*` stay. Identity-check detail goes in the existing, never-emitted `IdentityVerified` event. Config/data rename `catalog_ref` → `instrument_id` (station role key too, replacing Y39's `model:`). Additive within the schema epoch; nested-struct null-fill across old/new parquet to be verified before building. Open naming item: local `uut_*` vs cloud "unit"; local `instruments/` folder holds assets.
