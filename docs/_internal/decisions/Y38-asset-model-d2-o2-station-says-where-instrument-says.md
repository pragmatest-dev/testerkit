---
id: Y38
date: 2026-11-17
title: "Asset model D2 (O2): the station says where, the instrument says who"
---

**Asset model D2 (O2): the station says where, the instrument says who.** Station roles are aliases (like NI MAX `Dev1` / IVI logical names) mapping role → address; no asset reference in the station. At connect, what answers at the address reports manufacturer/model/serial, which finds the asset record (key: model + serial). Asset records hold only class pointer (manufacturer + model → catalog), serial and unit facts (options, calibration) — `resource`, `driver`, `protocol`, `catalog_ref` leave the asset record. Role-name join removed everywhere (loader, `StationConnection`, `station init/validate/update`). Instruments without fixed addresses use an optional `serial:` pin on the role (decision 3). Two identical models with neither address nor serial pinned = session-start error. Asset records are optional (progression level 3).
