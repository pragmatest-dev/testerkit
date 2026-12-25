---
id: Y204
date: 2026-12-03
title: "One launch request for HTTP, UI and MCP (applies Y144/Y173 to launching; C S5c)"
---

**One launch request for HTTP, UI and MCP (applies Y144/Y173 to launching; C S5c).** HTTP, the operator UI and MCP `testerkit_run` take the same launch request with the same field names and every run-level choice the CLI has (part number, revision, serial(s), station / station serial, fixture / fixture serial, sequence / `--no-sequence`, profile, operator, explicit mock on/off), through one function. The MCP tool's hard-coded `--mock-instruments` (a pre-rename scaffolding shortcut with no recorded reason) is removed; no special MCP default — the same mock rules as every launcher (Y73 order, Y203). Owner ruled (2026-12-03).
