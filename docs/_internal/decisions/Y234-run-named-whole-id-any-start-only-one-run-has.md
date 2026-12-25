---
id: Y234
date: 2026-12-23
title: "A run is named by its whole id, or by any start of it that only one run has"
---

**A run is named by its whole id, or by any start of it that only one run has.** A whole id matches exactly. A shorter one, of any length, finds the one run that starts with it; when several do it is an error, never a pick (HTTP and MCP 422 `request-not-valid`, as Y213; the CLI prints it), and when none does the run is not found. While a new index is still reading the run files, a short id waits until all are read. One rule for the HTTP API, MCP, the CLI and the Python queries. Lists and pages show 12 characters and their dash (`3f9a1c2b-4d5e`), which can be pasted back. Run file names, and the names of report and export files, keep 8. Owner approved 2026-12-23.
