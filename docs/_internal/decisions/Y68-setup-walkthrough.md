---
id: Y68
date: 2026-11-20
title: "Setup walkthrough"
---

**Setup walkthrough.** `testerkit station setup` (replaces `station init` — VISA-only, writes `station:`/`resources:` keys `StationConfig` forbids — and `station update`; not `testerkit setup`, which is the AI-tools group). Scans every installed discovery plugin; asks only what a scan can't know (role names, which station, cal dates — skippable). Writes `stations/<id>.yaml` (roles: `type`, `definition`, `resource_name` defaults); `instruments/<id>.yaml` with `manufacturer`, `model`, `type` only when an answering model has no definition in the project or shipped library (no `scaffold:` flag); `assets/<any>.yaml` only for per-asset facts (cal date entered, serial pin for something that can't answer, a further bench's hostname / resource names). Re-run shows differences and writes only those after confirm; never rewrites whole files. `testerkit station check` = connect-time checks without tests (identity vs definition, pins, asset lookup). `testerkit fixture setup <id>` same for an active fixture + built-in instruments; passive fixture wiring typed by hand or by an AI agent.
