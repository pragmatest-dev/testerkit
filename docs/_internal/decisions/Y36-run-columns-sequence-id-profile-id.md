---
id: Y36
date: 2026-11-16
title: "Run columns `sequence_id` and `profile_id`"
---

**Run columns `sequence_id` and `profile_id`** (owner: "We'd need to add sequence"), named like `fixture_id`/`station_id`, filled from `--sequence`/`default_sequence` and `--test-profile`/`default_profile`; empty on bare runs; Latest key gains `sequence_id` (Y29). Part of E3; the rest of E3 (step-instance id, plan fingerprint, stored resolved config) stays open. Flags use hyphens and columns underscores — fine as is (owner: "Hyphen differences fine"). CLI flags may be shortened forms of their column (owner: "Shortening for cli fine") — `--uut-serial` → `uut_serial_number`, `--operator` → `operator_id` stay as they are.
