---
id: Y211
date: 2026-12-04
title: "The metrics station filter is `station_hostname` (applies Y144)"
---

**The metrics station filter is `station_hostname` (applies Y144).** It already filters the physical bench (`station_hostname`); only its name changes, to the column's (HTTP query parameter, MCP argument, CLI `--station-hostname`; the UI page URL may stay short, Y208). Metrics filter on what the run recorded (`uut_part_number`, `uut_lot_number`, `test_phase`, `station_hostname`), not on design files. ROADMAP Later: metrics filters on the definition columns (`station_definition`, `part_definition`, `fixture_definition`), designed together. Owner ruled A (2026-12-04).
