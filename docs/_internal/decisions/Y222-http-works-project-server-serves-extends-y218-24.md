---
id: Y222
date: 2026-12-22
title: "HTTP works on the project the server serves (extends Y218 (24))"
---

**HTTP works on the project the server serves (extends Y218 (24)).** The HTTP routes that take `project` (`/api/read`, `/api/validate`, `/api/save`, `/api/new`) use the project the server was started in: `project` can be left out, and naming another folder is a 422. MCP still takes its `project` argument, as Y218 (24) ruled for launching. The `--host` help and the HTTP API page say what listening on another address opens up (the server has no login). Owner ruled A (2026-12-22). Built on a local branch, not merged.
