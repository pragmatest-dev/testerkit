---
id: Y97
date: 2026-11-21
title: "`--no-test-profile` kept; `--no-sequence` added"
---

**`--no-test-profile` kept; `--no-sequence` added** (owner adopted the recommendation including the addition; corrected same day — an earlier version of this row misread "Keep as is" as rejecting it). `--no-test-profile` = off switch for `default_profile` (`pytest_plugin/hooks.py:1162`); `--no-sequence` = the same off switch for `default_sequence` (plain pytest run with the tip). Same flag-pair pattern as `--mock-instruments`/`--no-mock-instruments` (Y73).
