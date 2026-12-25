---
id: Y209
date: 2026-12-04
title: "A profile's `on_fail` overrides like every other profile setting (settles Y187 vs Y193; as built)"
---

**A profile's `on_fail` overrides like every other profile setting (settles Y187 vs Y193; as built).** The profile's top-level `on_fail` replaces each sequence's own default — the top-level sequence and every callee alike — covering exactly what that level of setting covers; a step's own `on_fail` still wins (a setting, not a default); each level still decides from its own steps' results (Y187). The profile is run-level configuration from outside the sequence, not the "caller's defaults" Y187 bans. No new behaviour now (owner: "I don't want people setting a profile to wonder what the behavior is … override same as any other setting … Not new behaviors"). ROADMAP Later: a deep override — a new `on_fail` value or key a profile *or* a sequence can set to force one value through every level below, beside a plain default. Owner ruled (2026-12-04).
