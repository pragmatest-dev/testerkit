---
id: Y83
date: 2026-11-21
title: "G-LATEST: the unit-result key"
---

**G-LATEST: the unit-result key.** First/latest run per `(uut_part_number, uut_serial_number, test_phase, sequence_id)`: first = earliest (first-pass yield), latest = newest (final yield, unit status). Replaces today's partition `(uut_serial_number, part, station, phase)` (`analysis/measurements_query.py:490-505`, and its twin at :631): adds sequence (a later sequence's failure no longer replaces an earlier sequence's pass) and removes station (a retest on another bench is a retest, not a second first-pass; per-bench yield filters runs to the bench first). Bare runs: empty `sequence_id` forms its own group, never hides a sequenced run (§3.8); UI groups by sequence. Part key = `uut_part_number` (cross-repo identity, Y66). Unblocks P9-2.
