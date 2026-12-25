---
id: Y56
date: 2026-11-19
title: "Gate G-ST + one vocabulary for definitions, across every kind"
---

**Gate G-ST + one vocabulary for definitions, across every kind** (owner: "Not just for stations for everything"). **type** = a category only (instrument/role `type: dmm`, the `InstrumentType` classes). **family** = a definition others build on with `base:`; `base:` is available on every definition kind (parts, catalog instruments, stations, fixtures) with chains allowed (one level is typical). **id** = one concrete definition. No `abstract` marker: a family is simply a file others `base:` on; tools show it (`testerkit stations list` → `ft_bench (base of bench_07, bench_08)`); misuse fails loudly on its own (a family station's roles have no addresses; a family part has no `part_number` to match). Renames: profile `station_type:` → `station_family:`, fixture `station_types:` → `station_families:`, run column `station_type` → `station_family` (no older data to keep); fixture `part_family` already fits. Not applied to profiles (Y7 dropped profile `extends`) or sequences (they compose by calls). Merge grain on `base:` stays open as O3, now for all kinds. A missing `id:` key signifies nothing (ids come from filenames).
