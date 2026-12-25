---
id: Y133
date: 2026-11-23
title: "Discovery plugins: two base classes, no attribute (amends Y70)"
---

**Discovery plugins: two base classes, no attribute (amends Y70).** `DiscoveryProtocol` → `InstrumentDiscovery`; new `FixtureDiscovery` (fixtures that identify themselves); same two methods (`discover() -> list[str]` resource names, `get_info(resource_name) -> InstrumentInfo | None`); a subclass setting `name` self-registers (`_base.py` `__init_subclass__`); base classes set no `name`; one registry, setup filters by class (`isinstance`); entry point group `testerkit.discovery` unchanged. Y70's `kind` attribute retired (every attribute name collided: `kind` vs Y60, `type` vs instrument `type: dmm`, `discovers` read as "discovers DMMs"). No `types = [...]` list now (setup learns the type from the reported model → definition; a list would be wrong for general plugins like `visa`); add only if setup needs to skip plugins before scanning. Y70 behaviour unchanged. Prior art: OpenTAP `Instrument`/`Dut` base classes. Source: `.tmp/yaml-sweep/fable-full-picture.md` §33.
