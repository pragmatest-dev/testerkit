---
id: Y173
date: 2026-11-30
title: "Every API object for a definition carries `id`; MCP returns what HTTP returns (extends Y144)"
---

**Every API object for a definition carries `id`; MCP returns what HTTP returns (extends Y144).** Every API object for a definition carries `id` (list entries, single gets, save results); files never contain it (id = file name). MCP returns exactly what HTTP returns for the same request: no `{type, id, data}` wrapper; errors stay the shared problem object (422 on HTTP, tool error on MCP, Y144). Decision 25.
