---
id: Y199
date: 2026-12-03
title: "The instrument server protects the switches it serves (extends Y48 to served switches; triage O2, plan §20…"
---

**The instrument server protects the switches it serves (extends Y48 to served switches; triage O2, plan §20 risk 6).** For a switch served by the instrument server, the server owns the per-switch command gate and per-channel route ownership (same keys and rules as Y48: switch address + channel, sorted all-or-nothing, wait then error), so served routes are protected exactly like local ones — one rule: whoever talks to the switch protects it. Clients take no file locks for served switches. Owner ruled A (2026-12-03).
