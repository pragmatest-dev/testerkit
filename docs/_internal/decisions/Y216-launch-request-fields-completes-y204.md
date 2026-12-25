---
id: Y216
date: 2026-12-04
title: "Launch request fields (completes Y204)"
---

**Launch request fields (completes Y204).** A field's name is the run column it fills (Y144, Y208); with no column, it mirrors the CLI flag. `uut_part_number`, `uut_revision`, `uut_serial_number`, `uut_serial_numbers` (site → serial, `--uut-serials`), `uut_lot_number`, `station_definition` (was `station_id`), `station_serial_number`, `fixture_definition`, `fixture_serial_number`, `site` (index or name, `--site`), `test_path`, `sequence`, `no_sequence: bool`, `test_profile`, `no_test_profile: bool`, `test_phase`, `operator_id` (was `operator`), `mock_instruments: bool` (always sent, Y203), `auto_confirm: bool`. Left out: `--data-dir` (infrastructure path, never on operator surfaces) and the hidden legacy `--part`. `station_hostname` is recorded by the run, never chosen at launch. HTTP, UI and MCP send the same fields. Owner adopted (2026-12-04).
