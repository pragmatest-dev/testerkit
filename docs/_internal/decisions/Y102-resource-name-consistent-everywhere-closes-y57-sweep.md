---
id: Y102
date: 2026-11-21
title: "`resource_name` consistent everywhere (closes the Y57 sweep)"
---

**`resource_name` consistent everywhere (closes the Y57 sweep).** `ChannelStarted.resource` and `ChannelDescriptor.resource` (`data/events.py` ~790, `data/channels/models.py`) → `instrument_resource_name` (sits beside `instrument_role`, Y80 rule 4; null for non-instrument channels — `stream()`, `channels.write`, daemon writes carry no source fields; kept on the channel because channels can stream with no run, so no `instruments[]` to read through, unlike Y58). `ChannelStarted.method` → `source_method` (the word channel samples already use). Discovery plugin API `DiscoveryProtocol.get_info(resource)` → `get_info(resource_name)`; docstrings say "resource names". Internal models/error text follow the sweep. Inventory now: role `resource_name` (Y57), fixture/site `uut_resource_name` (Y101), run `instruments[].resource_name` (Y57), measurement — removed (Y58), instrument events `resource_name` (Y57), cloud files `resource_name` (Y57), channels `instrument_resource_name` (Y102). If the unit's driver is ever observed as a channel source, revisit the prefix. Source: `.tmp/yaml-sweep/fable-full-picture.md` §23.
