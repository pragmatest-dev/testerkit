# Config redesign — execution plan

Turns the decided design into task cards for Sonnet and Haiku, with a
coordinator reviewing every phase.

- **Contract:** [`config-design.md`](config-design.md) (the design, Y1–Y142),
  [`config-before-after.md`](config-before-after.md) (rename table, before/after
  files), [`sequences-and-yaml.md`](sequences-and-yaml.md) (decision log; later
  rows win). `CLAUDE.md` is binding on every card.
- **This file** is the execution diary: cards are the contract, the progress
  log (§21) records what happened.
- **Status:** draft for owner approval. Nothing here is built.
- **Written:** 2026-11-23, revised 2026-11-24 against
  `design/sequences-and-yaml-sweep` at `947f3458` (decision log Y1–Y142);
  `testerkit-server` read at `312236a`. Replaces the 2026-11-18
  draft (written before Y57). Paths are relative to the repo root unless they
  start with `testerkit-server/`.
- **Marks:** ‡ = wording drafted here from the content a row requires; the
  coordinator shows ‡ texts to the owner at the phase review. "(create)" = a
  file the card adds. Line numbers are as of `947f3458`; find the function by
  name if they moved.

---

## 1. One screen

The spine is the user's progression. After each level phase the product works
end to end at that level, and that level's example, `testerkit init` tier,
user docs, AI skills and onboarding text are updated in the same phase.

| Phase | Level reached | What lands | Cards | Tier mix | Depends on |
|---|---|---|---|---|---|
| G | — | Gates and baselines: prototype spike, timings, merge characterization | 7 | sonnet 6, haiku 1 | — |
| F | — | Strict loader and known fixes (the validator-first release) | 11 | sonnet 8, haiku 3 | — |
| N | — | Names and layout: kind folders, id = file name, class names, shipped definitions | 6 | sonnet 3, haiku 3 | F |
| D | — | Data epoch: run / step / measurement / instrument / event / channel names, Latest key, golden corpus, daemon respawn, server pair, docs sweep for N + D | 11 | sonnet 8, haiku 3 | N |
| L0 | one pytest test | `init --tier bringup`, first-test docs | 4 | sonnet 3, haiku 1 | D |
| L1 | roles and a station | station definition, `base:` rule, station selection, session lines | 8 | sonnet 7, haiku 1 | L0 |
| L2 | a part | part definition, part identity, names and units, bands, limit forms | 9 | sonnet 8, haiku 1 | L1 |
| L3a | a sequence | sequence file, `--sequence`, steps, params, sweeps, generators, step identity, sidecars retire | 12 | sonnet 12 | G passed, L2 |
| L3b | a sequence with flow | `requires`, `on_fail`, prompt steps, stand-in answers, sub-sequences, `{output:}` | 7 | sonnet 7 | L3a |
| L4 | fixture wiring | fixture definition, connection rules, sites, fixture selection, switch protection | 11 | sonnet 11 | L3a |
| L5 | instrument definitions | definition shape, identity check stops the run, matching words, observer "driver library" rename (Y135) | 7 | sonnet 5, haiku 2 | L4 |
| L6 | assets | asset records, lookup by definition + serial, station/fixture copies, `station setup` / `check` | 10 | sonnet 10 | L5 |
| L7 | profiles | one profile = one sequence, step overrides by path, `profile list` / `show` (Y136) | 8 | sonnet 7, haiku 1 | L3b, L6 |
| L8 | phases and production | `phases.<phase>.require`, limit states, identity inputs, calibration gate, `init --tier factory` | 8 | sonnet 7, haiku 1 | L7 |
| L9 | server | `testerkit-server` reads the new config and shows the new columns; final gate | 6 | sonnet 5, haiku 1 | L8 |
| | | **Total** | **125** | | |

Two release boundaries: after **F** (validator-first release, §4.1) and after
**L9** (the first sequence release, Y86). Phases N–L9 merge to the build branch
without a release in between.

**Owner gates:** none. **Open gaps: none** (§19) — GAP-1 … GAP-5 were
resolved by Y133–Y137 and the cards below carry the answers.

**Out of scope (do not build):** everything in design §9 — the test-code pass
(Y49: Python generator helpers, typed connection values, new marker helpers,
`pins` / `routes` / `fixture_manager` changes) and every ROADMAP Later row.
Test code keeps today's API. The only test-code-visible additions are the two
markers the design names: `testerkit_params` (Y13) and
`testerkit_auto_answers` (Y112); the only removals are the flags in §5.2.

---

## 2. Rules for every card

For whoever executes a card (Sonnet or Haiku) and for the coordinator.

1. **Build only what the card says.** No extra keys, flags, env vars, model
   fields, events, columns, commands, fixtures, helpers or abstractions.
2. **STOP rule (every card).** If the design is silent, if two rows disagree,
   if the code is not as the card or §3 describes, or if a step cannot be done
   as written: stop, change nothing further, and report what you found with
   file and line. Do not substitute, do not pick between alternatives. The
   coordinator escalates to the owner.
3. **What the design does not mention stays exactly as it is today.**
4. **Names.** User-visible names (YAML keys, flags, env vars, columns, event
   fields, commands, error text) come only from the design, §5 of this plan, or
   a ‡ text in the card. Internal code names are fixed in the cards. Internal
   class and function names that users never type keep today's names unless a
   card renames them (Y87).
5. **No backward compatibility.** No aliases, no deprecation paths, no dual
   handling, no migration tool (Y71). A removed name errors with the
   replacement where the design says so (did-you-mean, P1); otherwise it is
   gone. No comments or doc text narrating a removal.
6. **Pydantic everywhere.** New shapes are Pydantic models in
   `src/testerkit/models/`. Functions take and return models. `model_dump()`
   only when writing YAML or a JSON response.
7. **All YAML through `src/testerkit/store.py`.** New file kinds get
   `load_*` / `get_*` / `list_*` there, an entry in `FILE_LOADERS`, a branch in
   `detect_file_type`, and entries in `SCHEMA_MAP` and `GLOB_MAP`
   (`src/testerkit/schema_export.py`).
8. **Top-level imports.** In-function imports only to break a real cycle or
   defer a heavy optional dependency.
9. **Errors.** Every new config failure is a `ConfigError` (card F-1) naming
   file, field and fix. Only the warnings the design names may warn (P1;
   six, after Y168 dropped the shipped condition-name synonym and near-name
   warnings): unbound param, instrument-type synonym (L5-1, Y60), uncovered
   range in matching outside production, a measurement with no limit set when
   the phase does not require `verify_limit_configured` (L8-2, Y124), a
   calibration problem when the phase does not require
   `instruments_in_calibration` (L8-6, Y124), and a `when:` name close to a
   name the project lists under `dimensions:` (L3c-19, decision 20; opt-in,
   owner ruling after the Round 5 STOP).
10. **Tests.** Write to the project data dir (`resolve_data_dir()`); isolate by
    identifier (`uuid4` `run_id` / `session_id`, unique `--uut-serial`). Never
    `RunStore(_data_dir=tmp_path)`, `EventStore(_data_dir=tmp_path)`,
    `ChannelStore(tmp_path, serve=True)`, `StationConnection(data_dir=tmp_path)`
    or `--data-dir=<tmp_path>` to a pytester run. Pytester tests follow
    `tests/test_execution/test_markers_sidecar.py` (renamed
    `test_sequence_markers.py` by L3a-9). `tests/test_conventions.py`
    stays green. No flaky or skip markers. Every behaviour in a card has a test
    that fails without the change.
11. **Commands.** Every command runs under `timeout 300`. Targeted tests only;
    the full suite runs once, at the final gate (L9-6), in the chunks G-1
    records. Before reporting a card done:
    `timeout 300 uv run ruff check .`, `timeout 300 uv run ruff format --check .`,
    `timeout 300 uv run pyright` (the hook's own invocation).
12. **Files.** Read, Write and Edit tools only — no `cat`, heredoc, `echo >`
    or `sed` for file content. No throwaway scripts that generate YAML: edit
    YAML directly. Delete with
    `uv run python -c "from pathlib import Path; Path('…').unlink()"`, never
    `rm`. Move tracked files with `git mv`. Never `pkill -f`; never kill or
    restart the local `--reload` server.
13. **Dependencies.** Before writing any version constraint run
    `timeout 300 uv run pip index versions <pkg>` and quote the output in the
    card report.
14. **Generated reference docs.** Never hand-edit between
    `<!-- GENERATED:…:start -->` / `:end` markers. After any change to a model
    in `src/testerkit/models/`, `src/testerkit/data/events.py`, a CLI command,
    a pytest option or an HTTP route run
    `timeout 300 uv run python scripts/generate_reference_docs.py --all` and
    include the diff.
15. **User docs** (anything under `docs/` outside `docs/_internal/`). Open the
    source and read it before writing a claim. No file:line citations, private
    attribute names, internal class names or implementation narration; the
    Pydantic class names users see in schema errors may appear. One page at a
    time: write (docs-writer agent, sonnet) → audit (audit-coordinator agent on
    that page; report in `.tmp/page-audits/<slug>.md`) → fix → re-audit until 0
    critical → next page. A mechanical token replacement counts as a rewrite
    and is re-audited. Say "vectors", never "points" (Y3). Lead with the
    simplest form; `marks:` appears only on the reference page under "escape
    hatches" (Y128).
16. **UI.** `page_layout()`, `page_header()`, `data_table()`,
    `format_datetime()` from `testerkit.ui.shared.components`; data through
    `RunsQuery` / `StepsQuery` / `MeasurementsQuery`; filters above content and
    mirrored into the URL; one-word sidebar labels; real empty states; no
    hard-coded or fake data; no new pages unless a card names one.
17. **Commits.** The coordinator commits, in the foreground, hooks on, never
    `--no-verify`. One card, one commit unless the card says otherwise. Agents
    stage nothing and commit nothing unless the coordinator says so. Commit
    trailers follow the session's attribution reminder.
18. **Concurrent agents** each work in their own git worktree. Cards in one
    phase run one at a time unless §4.4 lists them as parallel-safe.
19. **Server pairing.** A card whose "Server pair" line is not "none" is not
    committed until its paired `testerkit-server` change is ready (§4.3).

---

## 3. What exists today (checked in source on 2026-11-23)

Cards reuse these. If a card finds a row untrue, that is a STOP.

| Thing | Where | Fact |
|---|---|---|
| YAML reader | `src/testerkit/store.py` `_read_yaml` (line 175) | `yaml.safe_load` then `expand_ranges`; a duplicate map key keeps the last value silently |
| YAML writer | `store.py` `dump_yaml`, `_write_model`, `format_file_inplace` | ruamel-based formatter; `format_file_inplace` re-reads with `yaml.safe_load` (line 1422) |
| YAML read outside the store | `execution/sidecar.py:59`, `pytest_plugin/helpers.py:83` and `:166`, `ui/shared/services.py:890`, `ontology/__init__.py:38`; ruamel round-trip in `cli/data_cmd.py:306`; dumps in `ui/pages/designer/page.py:451,464`, `ui/pages/profiles/detail.py:81` | Bypass the store |
| id from file name | `store.py` `_validate_with_filename_id`, `_check_id_matches_filename` | Fills `id` from the stem; an `id:` key is allowed when it matches |
| Lookup and listing | `store.py` `_get_by_id`, `_list_all`, `get_part`, `list_parts`, `_iter_loaded_catalog_entries`, `load_catalog_from_directory`, `load_instrument_files` | A file that fails to load is skipped (some warn); a duplicate id keeps the first seen (`_list_all`) or the last (`load_catalog_from_directory`); project `catalog/` shadows the shipped one (`find_catalog_dirs`) |
| File-kind detection | `store.py` `detect_file_type` | By content (`capabilities`, `id` + `characteristics`, …), not by folder |
| `base:` loading | `store.py` `_load_with_inheritance`, `_merge_dicts_with_sections`, `_merge_part_data`, `_merge_catalog_data`, `_merge_capabilities`, `_deep_merge_cap` | Parts: a section present in the variant replaces the base section whole. Instrument definitions: capabilities merge field by field. Stations and fixtures: no `base:` |
| Search paths | `src/testerkit/utils/paths.py` `ResourceType`, `get_*_paths` | `INSTRUMENTS = "instruments"` is the asset folder today |
| Shipped definitions | `src/testerkit/catalog/generic/*.yaml` (6 files), found by `store.find_catalog_dirs` | Each has `id:`, `scaffold: true`; types `scope`, `fgen`, `eload` on three of them. `src/testerkit/catalog/__init__.py` is a docstring only |
| YAML generators | `store.py` `_RANGE_EXPANDERS`, `expand_ranges` | Positional lists: `{linspace: [a, b, n]}`, `arange`, `logspace`, `geomspace`, `repeat`, `range` |
| Inline generators | `src/testerkit/expand.py` | `linspace`, `arange`, `logspace`, `geomspace`, `repeat` — **not touched in this pass** (Y117) |
| Range strings | `src/testerkit/utils/ranges.py` `expand_numeric_range`, `generate_numeric_range`; used by `execution/vectors.py` `_expand_values` | `"start:stop:step"` sweep values |
| Channel / pin range strings | `utils/ranges.py` `expand_range` | `"CH[1:4]"` — a different feature; not touched |
| Marker-field models | `src/testerkit/models/test_config.py` | `SweepEntry`, `MockEntry`, `RetryConfig`, `TestEntry` (with `runner: dict`, `tests: dict`), `SidecarConfig`, `Limit`, `MeasurementLimitConfig` (has both `characteristic_id` and `characteristic`), `LimitLookupConfig`, `LimitStepConfig`, `PromptConfig` (`prompt_type` `confirm`/`choice`/`input`) |
| Limit check | `Limit.__contains__`, `_COMPARATOR_CHECKS` | A one-sided code ignores the other bound; `{low: 5, comparator: LT}` passes every value |
| Limit resolution | `src/testerkit/execution/sidecar.py` `resolve_limit`, `_resolve_single`; `execution/limits.py` `derive_limit`, `_apply_guardband` | Bands: first match wins. `expr`, `lookup`, `steps` are declared, not resolved |
| Spec bands | `src/testerkit/models/capability.py` `RangeSpec` (`min`/`max`), `PointSpec`, `ListSpec`, `SpecBand`, `band_matches`, `ConditionKey` | Inclusive both ends; first match |
| Unit table | `src/testerkit/ui/pages/designer/matching.py` `_BASE_UNITS`, `_SI_PREFIXES` | The only unit table; lives in a UI page |
| Sidecar | `execution/sidecar.py` `load_sidecar`, `merged_test_entry`; `execution/cascade.py` `cascade_for`, `find_unmatched_profile_keys` | Sidecar then profile, last wins |
| Markers from config | `src/testerkit/pytest_plugin/markers.py` `apply_entry_markers` | Turns a `TestEntry` into `testerkit_*` marks; `runner.markers` entries are added with `item.add_marker(...)` (default `append=True`, lines 87–100) |
| Sweep → parametrize | `pytest_plugin/sweeps.py`; `hooks.py` `pytest_generate_tests` | A test taking `vectors` runs once and walks the matrix; otherwise one item per vector |
| Class containers | `hooks.py` `_reorder_class_sweep_items`, `_ensure_class_container` | Class-level sweep runs the class once per outer value; a class is a group row |
| Step identity | `hooks.py` `_build_collected_items`, `_extract_code_identity`, `_find_step_for_nodeid`; `data/backends/_event_accumulator.py` (`_markers_by_node`, `executed_node_ids`); `data/models.py` retry rollup | `step_path` = `Class/function`; `node_id` is the internal join key for markers, retries and not-started steps |
| Step alias map | `src/testerkit/execution/accessors.py` `InstrumentAccessor`; `execution/_state.py` `get_current_step_aliases` | Read on every `instrument("…")`; nothing fills it |
| Profiles | `src/testerkit/models/project.py` `ProfileConfig(TestEntry)`; `src/testerkit/execution/profiles.py` | `facets`, `extends`, `station_type`, `fixture`, `verify_requires_limit`, `runner`; `store.load_project` merges `profiles/*.yaml` into `ProjectConfig.profiles` alongside inline `profiles:` |
| Profile addopts | `execution/profiles.py` `apply_profile_addopts_env` (line 443); called from `hooks.py` `pytest_load_initial_conftests` (lines 998–1031); header line `hooks.py:307–313` | Sets `PYTEST_ADDOPTS` too late; never takes effect |
| No profile selected | `execution/profiles.py` `resolve_default_profile` (lines 560–588) | Raises "Profiles are declared … but no profile was selected" |
| Phase | `execution/profiles.py` `resolve_test_phase`, `validate_phase_wiring` | Demotes to `development` on mocks or dirty git; wiring check uses `station_type` |
| Options | `hooks.py` `pytest_addoption` (line 1064) | `--uut-serial` (default `UUT001`, treated as "not given" at `hooks.py:449`), `--part`, `--guardband`, `--strict-traceability`, `--test-profile`, `--no-test-profile`, facet flags, `required_inputs` flags; `--operator` help "Operator name" |
| Station selection | `pytest_plugin/helpers.py` `find_station_file`, `_hostname_match_station` | `--station` → hostname on the station file → `default_station` → none. No "only one" step; no announcement |
| Fixture selection | `pytest_plugin/helpers.py` `find_fixture_file` | `--fixture` → profile → `default_fixture` → a lone file, without fit check or announcement |
| Part selection | `pytest_plugin/__init__.py` `part` fixture, `_autodiscover_part` | `--part` first, then part number; broken part files skipped |
| Fixture model | `models/test_config.py` `FixtureConfig`, `FixtureSite`, `FixtureConnection`, `SwitchRoute` | `part_id`, `part_family`, `part_revision`, `station_types`, `uut_resource`; connection `name` (required), `instrument`; route `switch`; `connections` XOR `sites` (`_validate_connections_or_sites`) |
| Connection pick | `src/testerkit/execution/connections.py` `_pick_connection_for_pin` (lines 164–196) | First function-less connection wins silently |
| Fixture manager pin map | `src/testerkit/fixtures/manager.py` (lines 71–80) | Last entry per pin wins |
| Fixture → station role check | `src/testerkit/execution/sites.py` `resolve_fixture_sites(fixture_config, station_instruments=None)`; callers `hooks.py:543`, `execution/site_runner.py:668` | Both callers omit `station_instruments`, so the check never runs |
| Station model | `src/testerkit/models/station.py` | `StationInstrumentConfig` (`type`, `driver`, `resource`, `catalog_ref`, `mock`, `channels`, `description`, `mock_config`); `StationConfig` (`id`, `station_type`, `hostname`, `location`, `supported_phases`); `InstrumentConfig`, `StationType`, `validate_station_against_type` |
| Asset model | `src/testerkit/models/instrument_asset.py` `InstrumentAssetFile` | `id`, `protocol`, `driver`, `resource`, `catalog_ref`, `info`, `calibration` |
| Role-name join | `src/testerkit/instruments/loader.py` `resolve_station_instruments` | `instrument_files.get(role)`; sets `instrument_id=role` |
| Driver resolution | `src/testerkit/instruments/pool.py` `_resolve_driver_class` | Role `driver` → definition `driver` |
| Identity and calibration | `src/testerkit/instruments/lifecycle.py` `verify_instrument_identity(..., strict=False)` (called at line 186), `check_calibration`, `get_instrument_info` | Both warn only |
| Instrument events | `src/testerkit/data/events.py` `InstrumentConnected`, `IdentityVerified` (never emitted), `CalibrationWarning`, `InstrumentDisconnected`, `InstrumentSet`, `InstrumentConfigure`, `InstrumentReserved`, `InstrumentReleased` | `InstrumentConnected` is emitted twice per role: `execution/instrument_events.py` at run start and `pool.py` `_emit_connected` |
| At-rest schema | `src/testerkit/data/schemas.py` `RUN_ROW_SCHEMA`, `_MEASUREMENT_STRUCT`, `_INSTRUMENT_STRUCT`; `data/backends/_row_helpers.py` `MEASUREMENT_STRUCT_FIELDS`, `INSTRUMENT_STRUCT_FIELDS`, `run_context_from_run_started` | Guarded by asserts between the two modules and by `tests/test_conventions.py::test_inflight_schemas_carry_materialized_data_columns` |
| Schema versions | `src/testerkit/data/schema_versions.py` `CURRENT_SCHEMA_VERSION` (all stores `"0.1"`), `_LEGACY_READABLE` (empty); `data/schema_dispatch.py`; `data/_index_epoch.py` | Pre-1.0 the minor is the epoch; an unknown stamp is refused ("regenerate"); the derived index file is named by projection fingerprint |
| First / latest run | `src/testerkit/analysis/measurements_query.py` lines 493, 501 (`PARTITION BY uut_serial_number, part, station, phase`) and 634, 642 (`PARTITION BY uut_serial_number`) | No sequence in the key |
| Channel and file records | `src/testerkit/data/channels/models.py` `ChannelDescriptor.resource` (line 61); `data/files/models.py` `FileArtifactMetadata.resource` (line 51); `events.py` `ChannelStarted.method`, `.resource` | |
| Prompts | `src/testerkit/prompts/core.py` `ask`, `set_prompt_handler`, `_auto_confirm` (line 104); `src/testerkit/api/dialogs/manager.py` (auto path at lines 162–181) | Auto mode takes the first choice / empty string |
| Serial prompt | `pytest_plugin/helpers.py` `prompt_for_serial` | Bare `input()` |
| Locks and routes | `src/testerkit/instruments/locks.py`; `instruments/route_manager.py` `RouteManager`; `pool.py` `reserve`, `release_reservation` | Switch lock keyed by role name; channel ownership in memory only |
| Discovery | `src/testerkit/instruments/discovery/_base.py` `DiscoveryProtocol.get_info(self, resource)`; module `get_info(protocol, resource)` | No `kind` attribute; one base class (renamed `InstrumentDiscovery`, plus new `FixtureDiscovery`, by Y133 in L6-8) |
| Observers | `src/testerkit/instruments/observer.py` (`DriverObserver`), `instruments/observers/_base.py` (`detect_protocol` line 57, `get_observer_class(protocol)` line 66), re-exported by `instruments/observers/__init__.py` (lines 25, 36) and used in `instruments/pool.py` (lines 38, 350–351); `instruments/observers/` plugins (`observer_protocols` attribute) | Keys on driver-library names but calls them "protocol" (renamed by Y135 in L5-7) |
| `testerkit init` | `src/testerkit/init.py` `init_project`, `_create_bringup_files`, `_create_starter_files`; `src/testerkit/cli/project.py` | `bringup` writes `tests/test_smoke.py` + sidecar; `bench` writes per-role asset files and `--station` / `--uut-serial` addopts; `factory` writes only the base scaffold |
| `station` commands | `src/testerkit/cli/station.py` `station_init` (line 23), `station_validate` (line 125), `station_update` (line 237) | `station init` writes `station:` / `resources:` keys the station model forbids |
| CLI groups | `src/testerkit/cli/` | `catalog datasheet`; `instrument list|show|cal` (asset files); `station init|validate|update`; `validate --type catalog|part|station|fixture|instrument_asset|project`; no `sequences`, `profiles`, `stations`, `fixture`, `assets` groups |
| MCP | `src/testerkit/mcp/tools.py` `ENTITY_TYPES`, `SAVEABLE_TYPES`, `_list_entities`, `_get_entity`, `_save_entity`; `mcp/server.py` `testerkit_project` | Types `station`, `part`, `fixture`, `catalog`, `instrument_asset`, `run` (+ `test` for save) |
| HTTP | `src/testerkit/api/app.py` | `/stations`, `/parts`, `/instruments/assets`, `/instruments/catalog/{entry_id}`, `/instruments/types`, `/save/{entity_type}/{entity_id}`, `/schema/{yaml_type}`; no `/sequences`, `/profiles` |
| UI runner | `src/testerkit/api/runner.py` (lines 60–82), `api/models.py` `LaunchRequest` | Passes `--part={req.part_id}`, `--station={req.station_id}` |
| Schema export | `src/testerkit/schema_export.py` `SCHEMA_MAP`, `GLOB_MAP` | Kinds `catalog`, `part`, `station`, `fixture`, `instrument_asset`, `project`, `profile`, `sidecar` |
| Docs in the wheel | `pyproject.toml` `[tool.hatch.build.targets.wheel.force-include]` | `docs/{tutorial,integration,concepts,how-to,reference,_assets}` ship as `testerkit/_docs/…`; skills point at them with `testerkit docs show <path>` |
| Skills | `src/testerkit/skills/testerkit-*/SKILL.md` (12), `templates/project-instructions.md`; guarded by `tests/test_ai_surfaces_accuracy.py`; eval goldens in `evals/golden/` | Projected into a project by `testerkit setup <tool>` |
| Examples | `examples/01-vanilla` … `12-parallel-sites`; run by `tests/test_e2e/test_examples.py` (`CHAPTERS`) | Sidecars in 04, 05, 06, 07, 12; `catalog/` in 06, 07; `stations/types/` in 07 |
| Pre-commit | `.pre-commit-config.yaml` | Hooks run `pyright`, the whole `pytest` suite, `reference-docs-drift`, and `server-compat` (`scripts/check-server-compat.sh`, gated by `scripts/server_compat_modules.txt`) |
| Server coupling | `testerkit-server/pyproject.toml` (editable `../testerkit`); `tests/test_server_contract.py` | The server imports `testerkit.store` (`find_catalog_dirs`, `load_catalog_from_directory`, `load_project`), `testerkit.data.schemas`, `read_models`, projections, accumulators, `ChannelDescriptor` |
| Reference branch | `feat/sequence-hierarchy` (local) | Predates the rename (`litmus/…`); read for ideas, merge nothing |
| The word "sidecar" in `src/testerkit/data/files/` | `FileArtifactMetadata` | The file-artifact metadata sidecar — unrelated to config sidecars; never touch it in a sidecar-retirement card |

**Where the design page and the log disagree — the later row wins, and the
cards follow it:**

1. Design §7.6 says one bench keeps `hostname` in the station definition; Y64
   and before/after §2.6 move `hostname` and `location` to the asset record
   only. Cards follow Y64 (card L6-5).
2. Design §10 lists a nested-struct null-fill check (Y43). Under Y52 no older
   data is kept and every struct field lands in one epoch (phase D), so the
   check becomes "old-epoch files are refused cleanly" (card D-6).

---

## 4. Build-process items (Y117)

### 4.1 Validator-first release (old O5 E1)

Phase F is that release. It changes how strictly files are read and fixes the
known wrong behaviours, without renaming a key or a folder: duplicate keys,
duplicate ids, broken files, wrong-side limit bounds, mismatched sweep lengths,
the profile `addopts` that never worked, config marks losing to decorators, and
the "no profile selected" error. `testerkit validate` (`src/testerkit/cli/validate.py`)
is the one validator; no new command. Phase F is cut as its own release — the
next contiguous version after the last published tag — before phase N starts
renaming anything, so a behaviour change can be attributed to strictness or to
a rename, never both.

### 4.2 YAML reader (old O5 E2)

- Reading stays on **PyYAML, YAML 1.1** (design §3.8 depends on it: bare
  `yes`/`no` are booleans and choices need quoting). One reader,
  `store.read_yaml`, built on a `yaml.SafeLoader` subclass that rejects a
  duplicate map key with file, line and key (card F-2).
- No source-text or round-trip reader. Where exact arithmetic is needed
  (generators Y11, band overlap Y34) values become `Decimal(str(value))` from
  the parsed number.
- Writing stays on the existing ruamel formatter (`store.dump_yaml`).
- `pyyaml` and `ruamel-yaml` constraints do not change.

### 4.3 Server pairing

`testerkit-server` must stay compatible with every testerkit commit; the
`server-compat` hook runs the server's suite against the staged tree and fails
the commit otherwise.

- **BLOCKED until the `testerkit-server` repository is repaired.** Its git
  object store is corrupt today (`git -C ../testerkit-server log -1` fails with
  "bad object HEAD"); the repair is being done outside this plan. Until it is
  done and the coordinator records it in the progress log, every S card
  (S-0 … S-5, L9-1, L9-2) and the `server-compat` hook gate cannot run, so no
  card with a server pair other than "none" can be committed (rule 19). G-1
  step 6 checks the repair.
- The server work happens in a `testerkit-server` worktree on a branch paired
  with the build branch. Export `TESTERKIT_SERVER_DIR=<that worktree>` in the
  shell that commits.
- Order for a card with a server pair: testerkit change ready and targeted
  tests green → paired server card (§17) ready and its targeted tests green →
  commit testerkit (hook passes) → commit server.
- When a card adds or removes a testerkit symbol the server imports, run
  `timeout 300 uv run python scripts/generate_server_compat_list.py` and update
  `_SERVER_IMPORTED_SYMBOLS` in `tests/test_server_contract.py`.
- `testerkit-server` is private: nothing from it is copied into this repo.
- **Release order (the server refuses other stamps).** The server's ingest
  refuses any parquet whose stamp differs from `testerkit.data.schemas.SCHEMA_VERSION`
  by exact equality (`testerkit_server/run_ingest.py`). The server built at
  S-2 … S-5 is therefore deployed (an owner-approved cloud operation, §20 risk
  12) **before** the post-L9 testerkit release is published; otherwise every
  forwarded run from an upgraded client is refused by the live server. Older
  clients' uploads are refused by the new server (Y52); the CHANGELOG entry for
  the release says so. The L9-6 release step checks this order.

### 4.4 Worktrees and parallel work

- Phase G runs in a throwaway worktree on `spike/sequence-prototype`; it never
  merges, except G-6, which runs in the build worktree and commits its two
  baseline test files (no source change) so L2-2 and L5-2 can edit them.
- Phases F–L9 run in one build worktree, one card at a time. Parallel-safe
  (each in its own worktree, merged by the coordinator): L4-7 … L4-11 (switch
  protection; touches only `instruments/locks.py`, `route_manager.py`,
  `switch.py`) and every server card once the server repository is repaired.
- **Docs cards are serial.** A phase's docs cards (`F-10`, `D-10`, `L0-3`,
  `L1-8`, …) never run at the same time as the next phase's code cards, and
  never at the same time as another docs card. They share pages (tutorial,
  `docs/reference/configuration.md`, `markers.md`), skills
  (`testerkit-tests`), `tests/test_e2e/test_examples.py` and generated blocks
  that code cards regenerate. The coordinator starts the next phase's first
  code card only after the previous phase's docs card is committed.
- No git surgery (rebase, reset, stash) in a worktree while an agent is live
  in it.

### 4.5 Commit cost

The pre-commit hook runs the whole suite. G-1 measures it. If it takes longer
than five minutes the coordinator asks the owner how commits are to be made
before the first commit of phase F; agents never bypass the hook.

---

## 5. Renamed commands, flags and tool kinds (Y87, Y117)

"Source" says where the name comes from: **design** = written in a row;
**folder rule** = Y87 "commands follow the folder renames" (`catalog` →
`instruments`, asset files → `assets`).

### 5.1 `testerkit` commands

| Today | After | Source | Card |
|---|---|---|---|
| `testerkit init --tier bringup\|bench\|factory` | unchanged names; new contents | Y85 | L0-1, L1-6, L2-8, L3a-11, L4-5, L7-7, L8-7 |
| `testerkit validate --type catalog\|part\|station\|fixture\|instrument_asset\|project` | `--type instrument\|part\|station\|fixture\|asset\|sequence\|profile\|project` | folder rule; kinds stay singular as today | N-4, L3a-2, L7-1 |
| `testerkit catalog datasheet <file>` | `testerkit instrument datasheet <file>` | folder rule; singular group (Y136) | N-5 |
| `testerkit instrument list` / `show` / `cal` (read asset files) | `testerkit asset list` / `show <serial>` / `cal` | folder rule; singular group (Y136) | N-5, L6-2 |
| — | `testerkit instrument list` / `show <name>` (definitions) | Y136 | L5-1 |
| `testerkit station init` | `testerkit station setup` | Y68 | L6-8 |
| `testerkit station update` | folded into `station setup` | Y68 | L6-8 |
| `testerkit station validate [--strict]` | `testerkit station check` (no `--strict`) | Y126 | L6-9 |
| — | `testerkit station list` / `show <name>` | Y56, Y136 | L1-4 |
| — | `testerkit fixture list` / `show <name>` | Y136 | L4-4 |
| — | `testerkit fixture setup <name>`, `testerkit fixture check <name>` | Y68, Y126, Y136 | L6-9 |
| — | `testerkit part list` / `show <name>` | Y136 | L2-1 |
| — | `testerkit sequence list` / `show <name>` | Y18, Y54, Y136 | L3a-10 |
| — | `testerkit profile list [--test-phase] [--sequence]`, `testerkit profile show <name>` | Y18, Y35, Y125, Y136 | L7-6 |
| `testerkit schema export` / `refresh` | same commands; kinds follow `SCHEMA_MAP` (`instrument`, `asset`, `sequence`, `profile`; `sidecar` gone) | folder rule | N-4, L3a-9 |
| `discover`, `runs`, `show`, `serve`, `mcp serve`, `data …`, `metrics …`, `docs …`, `daemon …`, `setup <tool>`, `connect`, `forward`, `benchmark`, `new-test` | unchanged | no row | — |

One singular group per kind, verbs as subcommands (Y136, resolves GAP-1):
`station list|show|setup|check`, `fixture list|show|setup|check`,
`instrument list|show` (+ `datasheet`), `asset list|show` (+ `cal`),
`part list|show`, `sequence list|show`, `profile list|show`. Folders stay
plural. The plural spellings `stations`, `sequences`, `profiles`, `assets`,
`instruments` appear nowhere as command groups.

### 5.2 pytest flags and environment variables

| Today | After | Row | Card |
|---|---|---|---|
| `--part` | removed; a hidden `--part` option is kept only so that using it raises an error naming `--uut-part-number` | Y31 | L2-3 |
| `--guardband` | removed | Y82 | L2-7 |
| `--strict-traceability` | removed | Y98, Y124 | L8-1 |
| facet flags (one per profile facet key) | removed | Y17, Y132 | L7-1 |
| — | `--sequence <id>`, `--no-sequence` | Y14, Y97, Y125 | L3a-3 |
| — | `--station-serial` | Y64 | L6-5 |
| — | `--fixture-serial`; env `TESTERKIT_FIXTURE_SERIAL` | Y45, Y87 | L6-6 |
| — | `--auto-confirm`; env `TESTERKIT_AUTO_CONFIRM` (exists) | Y112 | L3b-5 |
| env `TESTERKIT_UUT_RESOURCE` | `TESTERKIT_UUT_RESOURCE_NAME` | Y113 | L4-1 |
| `--operator` help "Operator name" | "Operator id (badge or login)" | Y80 | L0-1 |
| `--test-profile` help mentions inline profiles | names `profiles/` only | Y127 | L7-1 |
| `--uut-serial`, `--uut-serials`, `--site`, `--uut-part-number`, `--uut-revision`, `--uut-lot-number`, `--station`, `--fixture`, `--data-dir`, `--mock-instruments`, `--no-mock-instruments`, `--test-phase`, `--test-profile`, `--no-test-profile`, `required_inputs` flags | unchanged | Y36, Y97 | — |

No environment variable is added for `--sequence`, `--no-sequence` or
`--station-serial`: no row names one.

### 5.3 MCP

| Today | After | Source | Card |
|---|---|---|---|
| `testerkit_project` types `station`, `part`, `fixture`, `catalog`, `instrument_asset`, `run` (+ `test` on save) | `station`, `part`, `fixture`, `instrument`, `asset`, `sequence`, `profile`, `run` (+ `test` on save) | folder rule; Y18 | N-5, L3a-10, L7-6 |
| `testerkit_project(action="get", type="profile")` | returns the resolved view `profile show` prints | Y18, Y125 | L7-6 |
| `testerkit_schema` `yaml_type` values | follow `SCHEMA_MAP` | folder rule | N-4 |
| other tools (`testerkit_discover`, `_match`, `_run`, `_open`, `_events`, `_sessions`, `_channels`, `_files`, `_metrics`, `_runs`, `_steps`) | same names; arguments and result fields follow the data renames of phase D | Y87 | D-8 |

### 5.4 HTTP

| Today | After | Source | Card |
|---|---|---|---|
| — | `GET /sequences`, `GET /sequences/{name}`, `GET /profiles`, `GET /profiles/{name}` | Y18 ("with MCP tools and HTTP routes") | L3a-10, L7-6 |
| — | `GET /fixtures`, `GET /fixtures/{name}` | CLAUDE.md (every CLI/MCP read has an HTTP route); Y136 | L4-4 |
| — | `GET /instruments` (definitions list; `GET /instruments/{id}` comes from N-5) | CLAUDE.md; Y136 | L5-1 |
| `GET /stations`, `/stations/{station_id}`, `/parts`, `/parts/{part_id}`, `/assets/{asset_id}` | already exist; they back `station list|show`, `part list|show`, `asset show` — no new route | CLAUDE.md | L1-4, L2-1, L6-2 |
| `/save/{entity_type}/…`, `/schema/{yaml_type}` | same paths; type values as §5.3 | folder rule | N-5 |
| `/instruments/catalog/{entry_id}` | `/instruments/{id}` (definitions) | Y134 (1), Y59 | N-5 |
| `/instruments/assets`, `/instruments/assets/{asset_id}` | `/assets`, `/assets/{asset_id}` | Y134 (1), Y59 | N-5, L6-2 |
| `/instruments/types` | unchanged | Y134 (1) | — |
| every other route | same path; JSON field names follow phase D | Y87 | D-8 |

### 5.5 Python client (results API)

| Today | After | Source | Card |
|---|---|---|---|
| `TesterKitClient.start_run(station_id=…)` (`client.py`; `connect.py` line 147) | `station_definition=…`, following the run column (Y64); passing `station_id` raises an error naming `station_definition` | Y64, Y87 | D-8 |

---

## 6. Phase G — Gates and baselines

Nothing in this phase merges except the progress-log entries and G-6's two
baseline test files. G-2 … G-5 and
G-7 are the prototype gate of design §10 (Y14): phases L3a, L3b and L7 do not
start until it passes. Everything else in the plan is independent of it.

**Spike rules.** Worktree and branch `spike/sequence-prototype`, cut from the
design branch. The spike may edit anything under `src/` on that branch. Spike
tests live in `tests/test_spike_sequence/` (create). **No private pytest API:**
no attribute starting with `_` on a pytest object, no `import _pytest`.
Reference only: `git show feat/sequence-hierarchy:litmus/execution/plan.py`
and `…:litmus/execution/plugin.py`; copy nothing wholesale.

### G-1 · Baselines — haiku
- **Goal:** numbers the later cards rely on (§4.5; Y65, Y116 checks in design §10).
- **Steps:**
  1. For each directory directly under `tests/` and each top-level
     `tests/test_*.py`, run `timeout 300 uv run pytest <path> -q` and record
     wall time and pass/fail.
  2. Run the examples one chapter at a time:
     `timeout 300 uv run pytest tests/test_e2e/test_examples.py -q -o addopts="" -k "<chapter>"`.
     Record the exact command that collects (the default `addopts` ignores
     `tests/test_e2e`).
  3. Time `scripts/check-server-compat.sh` with one gated file staged, then
     unstage it.
  4. `timeout 300 uv run pip index versions pydantic` — record the available
     versions and the installed one.
  5. `timeout 300 uv build --wheel -o <scratch dir>` then list the wheel with
     `uv run python -m zipfile -l <wheel>`; record that
     `testerkit/catalog/generic/*.yaml` are inside.
  6. Record whether the server repository is usable:
     `git -C $TESTERKIT_SERVER_DIR status` must run and show a clean tree (§4.3
     says all S cards are blocked until it does). Step 3's timing needs it;
     if the repository is still corrupt, record "blocked" and skip step 3.
- **Do not:** change any file; fix any failing test.
- **Done when:** the progress log holds the chunk list (every chunk under 300 s),
  the hook timings (or "blocked"), the server repository status, the pydantic
  versions, and the wheel listing.
- **Depends on:** nothing.
- **STOP if:** a single test directory cannot finish in 300 s, or any test
  fails on the untouched tree — report which.

### G-2 · Spike: collect a two-step sequence file — sonnet
- **Goal:** a YAML file yields pytest items (design §3.1, Y14).
- **Steps:** on the spike branch add a `pytest_collect_file` hook in
  `src/testerkit/pytest_plugin/hooks.py` returning a `pytest.File` subclass for
  `sequences/*.yaml` when `--sequence <id>` is given. Its `collect()` reads the
  file through a spike-only `store.load_sequence` and yields one
  `pytest.Function.from_parent(parent, name=<step name>, callobj=<callable>)`
  per step, resolving `test: tests/test_rail.py::test_rail` with `importlib`
  (Route A). If Route A cannot get fixtures injected with public API, switch to
  Route B: pass the referenced node ids to pytest as ordinary arguments and
  distinguish instances with
  `metafunc.parametrize("_testerkit_step", [...], ids=[<step names>], indirect=True)`.
  Record the route.
- **Test:** a pytester test writes `tests/test_rail.py` (one test
  `test_rail(context, verify)` calling
  `verify("v_rail", 3.3, limit={"low": 3.2, "high": 3.4, "unit": "V"})`) and
  `sequences/buck.yaml` with steps `- name: rail_a` and `- name: rail_b`, both
  `test: tests/test_rail.py::test_rail`.
- **Run:** `timeout 300 uv run pytest tests/test_spike_sequence -q`
- **Done when:** `pytester.runpytest("--sequence", "buck", "-v")` reports 2
  passed and the item names contain `rail_a` and `rail_b`.
- **STOP if:** neither route yields two fixture-injected items with public API.

### G-3 · Spike criterion 1: two instances record as two steps — sonnet
- **Goal:** design §10 item 1; also the join key that replaces `node_id` (card D-2).
- **Steps:** make `_build_collected_items` and the step naming in
  `pytest_runtest_call` use the step name for `step_name` / `step_path` when the
  item came from a sequence. Then list every place that joins on `node_id`
  (`hooks.py` `_find_step_for_nodeid`, `data/backends/_event_accumulator.py`
  `_markers_by_node` and `executed_node_ids`, the retry rollup in
  `data/models.py`) and report which key each needs so two instances of one
  test stay apart.
- **Pass:** with a unique `--uut-serial`, `StepsQuery` returns exactly two step
  rows, `step_path` `rail_a` and `rail_b`, both `step_retry == 0`, distinct
  `step_index`, one `v_rail` measurement each.
- **Fail:** one row; or the second instance shows as `step_retry == 1` or as a
  vector of the first.
- **Run:** `timeout 300 uv run pytest tests/test_spike_sequence -q -k two_steps`
- **STOP if:** a join cannot be re-keyed without changing the unique key
  `(step_path, step_retry, vector_outer_index)` (Y76 says it is unchanged).

### G-4 · Spike criterion 2: `params` overrides a defaulted argument — sonnet
- **Goal:** design §10 item 2; the prototype item in §3.4.
- **Steps:** `def test_rail(context, verify, vin=5.0)` records
  `context.observe("vin", vin)`. Step `rail_a` has no params; `rail_b` has
  `params: {vin: 3.3}`. Deliver the value by wrapping: the item's `callobj` is
  a new function whose signature omits `vin` and which calls the original with
  `vin=3.3` (`inspect.signature(...).replace(...)`, set `__signature__`). Do
  not call `metafunc.parametrize` for `vin`. Also prove the marker form: a
  plain collected test decorated `@pytest.mark.testerkit_params(vin=3.3)`
  receives 3.3 through the public `pytest_pycollect_makeitem` hook.
- **Pass:** `rail_a` observes 5.0, `rail_b` 3.3, the marker test 3.3; other
  fixtures still inject; the private-API grep is clean.
- **Run:** `timeout 300 uv run pytest tests/test_spike_sequence -q -k params_default`
- **STOP if:** a private attribute is needed, or pytest raises on the defaulted argument.

### G-5 · Spike criterion 3: a step runs a test from an installed package — sonnet
- **Goal:** design §10 item 3; the `package.module::name` form in §3.2.
- **Steps:** in the pytester directory create package `spikelib/` with
  `spikelib/checks.py::test_rail`, `pytester.syspathinsert()`, reference it as
  `test: spikelib.checks::test_rail`, resolve with `importlib.import_module`. A
  reference containing `/` or ending `.py` before `::` is a path; otherwise a
  module.
- **Pass:** the step runs, records one step row, and fixtures from the
  project's `conftest.py` inject.
- **Run:** `timeout 300 uv run pytest tests/test_spike_sequence -q -k installed_package`
- **STOP if:** fixtures do not inject for a test defined outside the rootdir.

### G-6 · Characterize today's `base:` merge against Y78 — sonnet
- **Goal:** design §10 "today's part `base:` merge vs the Y78 rule, so existing
  variants don't change silently" (Y78); same question for instrument
  definitions.
- **Files:** `tests/test_parts/test_base_merge_today.py` (create),
  `tests/test_catalog/test_base_merge_today.py` (create). No source change.
  This card runs in the **build worktree**, not the spike worktree, and the
  coordinator commits exactly these two test files (they pass on today's code),
  so L1-2, L2-2 and L5-2 find them there and edit them.
- **Steps:** write tests that pass on today's code and pin: (a) a part variant
  that restates `characteristics:` drops base characteristics it does not
  restate (`_merge_dicts_with_sections`); (b) an instrument variant's
  capabilities merge field by field (`_merge_capabilities`, `_deep_merge_cap`).
  Then list every YAML file in `src/`, `examples/` and `tests/` that has a
  `base:` key (`timeout 300 grep -rln "^base:" src examples tests --include=*.yaml`)
  and, for each, state whether its loaded result would differ under Y78 (keyed
  maps merge by key, a named entry replaces whole, lists replace whole).
- **Do not:** change the merge.
- **Run:** `timeout 300 uv run pytest tests/test_parts/test_base_merge_today.py tests/test_catalog/test_base_merge_today.py -q`
- **Done when:** the progress log lists each `base:` file with "same" or the
  exact difference, and the two test files are committed in the build branch.
- **STOP if:** any in-repo file would load differently — the coordinator shows
  the list to the owner before L1-2 / L2-2 / L5-2 run.

### G-7 · Spike report and gate — sonnet
- **Steps:** append to the progress log: route used; pass/fail per criterion
  with the test name; the exact public pytest API relied on; the join-key table
  from G-3; what in `hooks.py` had to change and why; whether class containers,
  retry and the `vectors` fixture still work on sequence items
  (`timeout 300 uv run pytest tests/test_execution/test_class_step_containers.py tests/test_execution/test_vectors_fixture.py -q`
  on the spike branch).
- **Gate:** all three criteria pass → L3a may start and uses the proven route.
  Any fail → stop L3a, L3b and L7 and report to the owner (Y14: "re-plan before
  building"). The spike branch stays unmerged; delete its worktree after the
  report.

---

## 7. Phase F — Strict loader and known fixes (validator-first release)

No key or folder is renamed in this phase. Each card ships alone.

### F-1 · One error type for config mistakes — sonnet
- **Goal:** P1 "file, field and the fix"; Y71 did-you-mean.
- **Files:** `src/testerkit/config_errors.py` (create);
  `tests/test_config/test_config_errors.py` (create).
- **Steps:** `class ConfigError(ValueError)` with keyword arguments
  `file: Path | None`, `line: int | None`, `field: str | None`, `problem: str`,
  `fix: str | None`; `str()` renders `"<file>:<line>: <field>: <problem>\n  Fix: <fix>"`,
  omitting absent parts. `class ConfigWarning(UserWarning)`. One helper
  `did_you_mean(word, choices) -> str | None` built on
  `difflib.get_close_matches`.
- **Reuse:** `src/testerkit/validation.py` `_run_loader` already catches
  `ValueError`; `_format_validation_error` stays for Pydantic errors.
- **Do not:** change `validate_yaml`'s return type (`list[str]`).
- **Run:** `timeout 300 uv run pytest tests/test_config/test_config_errors.py -q`
- **Done when:** rendering with all parts / no fix / no file is tested, and
  `validate_yaml` returns the rendered text as one string.
- **Server pair:** none. **Depends on:** nothing.
- **STOP if:** another module already defines a config error type you would duplicate.

### F-2 · Strict YAML reader: duplicate keys are an error — sonnet
- **Goal:** P12, Y88, Y89; §4.2.
- **Files:** `src/testerkit/store.py`; `tests/test_config/test_yaml_reader.py` (create);
  `tests/test_config/test_expander_wiring.py` (it imports `_read_yaml`, lines 9–42).
- **Steps:**
  1. Add a `yaml.SafeLoader` subclass in `store.py` whose `construct_mapping`
     raises `ConfigError(file, line=<key node start_mark.line + 1>, field=<key>,
     problem="duplicate key", fix="keep one '<key>:' entry")` ‡ when a mapping
     repeats a key at one level.
  2. Rename `_read_yaml` to `read_yaml`, use the subclass, keep the
     `expand_ranges` call, add `"read_yaml"` to `__all__`. Update every caller
     in `store.py` and in `tests/test_config/test_expander_wiring.py`.
  3. `format_file_inplace` (line 1422) reads through `read_yaml`'s loader, not
     `yaml.safe_load`.
  4. **Line numbers for any key.** Add `store.read_yaml_line(path, key_path) -> int | None`:
     it composes the file with the same loader (`yaml.compose`, which returns
     the node tree without constructing values), walks `key_path` (a list of
     mapping keys and list indexes, e.g. `["phases", "production", "require", 2]`)
     through the `MappingNode` / `SequenceNode` children, and returns the
     target node's `start_mark.line + 1`, or `None` when the path is absent.
     This is not a source-text or round-trip reader (§4.2): it reads PyYAML's
     own nodes. L8-1 uses it for "the `testerkit.yaml` line that turned it on".
- **Do not:** switch to ruamel for reading; change YAML 1.1 scalar rules.
- **Tests:** duplicate top-level key; duplicate nested key (line number is the
  second occurrence); same key in two different mappings loads; an empty file
  still returns `{}`; `read_yaml_line` returns the line of a nested key and of
  a list entry, and `None` for an absent path.
- **Run:** `timeout 300 uv run pytest tests/test_config tests/test_cli -q`
- **Done when:** `testerkit validate` on a file with a duplicate key prints
  file, line and key; `read_yaml_line` is tested; `tests/test_config/test_expander_wiring.py` passes.
- **Server pair:** S-0 (run the server suite; `testerkit.store` is gated).
- **STOP if:** any YAML file in `src/`, `examples/` or `tests/` has a duplicate
  key today — list them; the coordinator decides which side to keep.

### F-3 · All YAML goes through the store — sonnet
- **Goal:** CLAUDE.md "All YAML through `store.py`"; makes F-2 cover every read.
- **Files:** `src/testerkit/pytest_plugin/helpers.py` (lines 83, 166),
  `src/testerkit/execution/sidecar.py` (line 59),
  `src/testerkit/ui/shared/services.py` (line 890),
  `src/testerkit/ontology/__init__.py` (line 38),
  `src/testerkit/cli/data_cmd.py` (lines 306–313),
  `src/testerkit/ui/pages/designer/page.py` (lines 451, 464),
  `src/testerkit/ui/pages/profiles/detail.py` (line 81),
  `tests/test_conventions.py`.
- **Steps:** replace each direct read with `store.read_yaml` (or the typed
  loader that already exists, e.g. `load_station` in `_hostname_match_station`);
  replace each direct dump with `store.dump_yaml`. For `cli/data_cmd.py` (it
  removes `data_dir` from `testerkit.yaml` keeping comments) add
  `store.remove_project_key(path, key)` that does the ruamel round-trip inside
  the store, and call it. Add a convention test: no `yaml.safe_load`,
  `yaml.load(`, `yaml.dump`, `yaml.safe_dump` or `YAML(` in `src/testerkit/`
  outside `store.py`.
- **Do not:** change what any caller does with the data.
- **Run:** `timeout 300 uv run pytest tests/test_conventions.py tests/test_pytest_plugin_helpers.py tests/test_ontology.py tests/test_cli -q`
- **Done when:** the new convention test passes.
- **Server pair:** S-0. **Depends on:** F-2.
- **STOP if:** routing `ontology/__init__.py` through the store creates an import cycle.

### F-4 · Duplicate ids and broken files fail — sonnet
- **Goal:** Y64 (duplicate id, including shadowing a shipped definition = load
  error naming both sources), Y31 (a broken part file is an error, not
  skipped), P1.
- **Files:** `src/testerkit/store.py` (`_get_by_id`, `_list_all`, `get_part`,
  `list_parts`, `_try_load_catalog_entry`, `_iter_loaded_catalog_entries`,
  `load_catalog_from_directory`, `find_catalog_dirs`, `load_instrument_files`);
  `tests/test_config/test_store_strict.py` (create).
- **Steps:**
  1. A file that fails to load raises `ConfigError` with the file path and the
     loader's message; nothing is skipped and nothing only warns.
  2. Two files that resolve to one id within a kind raise `ConfigError` naming
     both paths, fix ‡ "rename one file; to vary a shipped definition give it a
     new file name and `base: <id>`". This includes a project definition with
     the id of a shipped one.
  3. UI and MCP list callers do not swallow the error: they show its text in
     the page's existing error card / the tool's `error` field.
- **Do not:** add an "ignore" switch; change id rules (card N-2).
- **Tests:** two station files with one id; a project instrument definition
  named like a shipped one; a part file with a schema error makes `list_parts`
  raise; the UI services list function surfaces the text.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_store_strict.py tests/test_parts tests/test_catalog tests/test_ui -q`
- **Done when:** the tests pass and `examples/*` still validate
  (`timeout 300 uv run testerkit validate examples/07-profiles`).
- **Server pair:** S-0. **Depends on:** F-1.
- **STOP if:** an example or test fixture relies on shadowing or on a skipped
  broken file — list it.

### F-5 · Bound-shape checks on limits — sonnet
- **Goal:** design §5.1, Y22, Y24 (`{low: 5, comparator: LT}` passes every value today).
- **Files:** `src/testerkit/models/test_config.py`; `tests/test_config/test_models.py`.
- **Steps:** one module-level `check_bound_sides(low, high, comparator)` called
  from a `model_validator(mode="after")` on `Limit` and on
  `MeasurementLimitConfig` (only when its `comparator` is set); a
  `model_validator(mode="before")` on both that rejects `min`, `max`, `above`,
  `below`. `LT`/`LE` take only `high`; `GT`/`GE` take only `low`; wrong side
  present or own side missing = error. Two-sided codes, `EQ`, `NE` unchanged.
- **Errors (‡):** `comparator LT uses only 'high'; 'low' is not allowed.` Fix:
  `write {high: 5, comparator: LT}, or use GT/GE for a lower bound.` ·
  `'min' is not a limit key. Did you mean 'low'?` (`max` → `high`) ·
  `'above' is not a limit key. Did you mean {low: <value>, comparator: GT}?`
  (`below` → `{high: <value>, comparator: LT}`).
- **Do not:** touch `LimitLookupConfig` / `LimitStepConfig` (retired in L2-7).
- **Run:** `timeout 300 uv run pytest tests/test_config/test_models.py tests/test_execution/test_limits.py tests/test_execution/test_when_limits.py -q`
- **Done when:** each error is tested; valid one- and two-sided limits load;
  `Limit.from_row` with a one-sided code and only its own bound still works.
- **Server pair:** S-0 (`testerkit.models.test_config` is gated).
- **STOP if:** a stored-row fixture rebuilds a `Limit` with a wrong-side bound.

### F-6 · Same-layer sweep mismatch names both lengths — haiku
- **Goal:** design §3.5, Y6.
- **Files:** `src/testerkit/models/test_config.py`
  (`SweepEntry._validate_zip_dim_coherent`); `tests/test_config/test_models.py`.
- **Steps:** replace the message with (‡)
  `keys in one sweep layer step together and must have equal lengths: <a> has <n>, <b> has <m>. Put them in separate layers to multiply them.`
  naming the first two keys whose lengths differ.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_models.py -q`
- **Done when:** one test asserts both names and both lengths appear.
- **Server pair:** S-0.
- **STOP if:** the validator is not as §3 describes.

### F-7 · Remove the profile `addopts` injection — sonnet
- **Goal:** Y130 (profile addopts never take effect; remove
  `apply_profile_addopts_env` and its header line).
- **Files:** `src/testerkit/execution/profiles.py` (`apply_profile_addopts_env`,
  line 443; `PytestRunner.addopts`); `src/testerkit/pytest_plugin/hooks.py`
  (import at line 60, call at lines 1030–1031, header at lines 307–313);
  `tests/test_execution/test_profile_facets.py`.
- **Steps:**
  1. Delete `apply_profile_addopts_env` and its import.
  2. In `pytest_load_initial_conftests` delete only the two lines that call it;
     the assertion-pass hook lines stay exactly as they are.
  3. `pytest_report_header`: delete the `addopts=` branch; the line reads
     `testerkit: profile=<name>`.
  4. A profile that contains `addopts` (today under `runner:`) is a load error:
     `ConfigError(field="addopts", problem="a profile cannot carry pytest options", fix="project-wide options go in pytest.ini or pyproject.toml [tool.pytest.ini_options] addopts; per-run options (-m, -k, -n, -x, --junitxml) go on the command line")` ‡.
- **Do not:** touch the profile's other `runner` keys (`markexpr`, `keyword`,
  `markers`, …) — they go with the profile reshape (L7-1).
- **Tests:** a profile with addopts fails to load with that text; the header
  has no `addopts`; the assertion-pass hook still fires
  (`tests/test_execution/test_outcome_cascade.py` stays green).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_profile_facets.py tests/test_execution/test_outcome_cascade.py tests/test_execution/test_pytest_native_plugin.py -q`
- **Done when:** `timeout 300 grep -rn "apply_profile_addopts_env\|PYTEST_ADDOPTS" src/testerkit` returns nothing.
- **Server pair:** none.
- **STOP if:** an example or init template uses profile addopts — list it; do not rewrite it here.

### F-8 · Config marks are prepended — haiku
- **Goal:** Y131 (config marks must beat decorators for single-valued marks).
- **Files:** `src/testerkit/pytest_plugin/markers.py` (the `runner.markers`
  loop, lines 87–100 and the lines that follow it);
  `tests/test_execution/test_markers_sidecar.py`.
- **Steps:** every `item.add_marker(...)` inside that loop becomes
  `item.add_marker(..., append=False)`. Nothing else in the file changes.
- **Tests:** a test decorated `@pytest.mark.timeout(5)` with config mark
  `timeout: 60` → `item.get_closest_marker("timeout").args == (60,)`; with
  `usefixtures` on both sides, both fixtures are present. Register the mark in
  the pytester ini so `--strict-markers` passes; do not add a plugin dependency.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_markers_sidecar.py -q`
- **Done when:** both tests pass.
- **Server pair:** none.
- **STOP if:** the `testerkit_*` marks added earlier in `apply_entry_markers`
  would also need a new order — they do not change in this card.

### F-9 · Profiles present, none selected: run with no profile and a tip — sonnet
- **Goal:** Y132.
- **Files:** `src/testerkit/execution/profiles.py` (`resolve_default_profile`,
  lines 560–588); `src/testerkit/pytest_plugin/hooks.py`
  (`pytest_report_header`); `tests/test_execution/test_profile_facets.py`.
- **Steps:** `resolve_default_profile` returns `None` instead of raising when
  profiles exist, none is selected and `default_profile` is unset. In that case
  the header gets one line, exactly:
  `testerkit: no profile (available: <names, comma-separated, sorted> — use --test-profile <name>)`.
  No profile files → no line. `default_profile` and `--no-test-profile` behave
  as today.
- **Do not:** remove facet flags (L7-1).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_profile_facets.py -q`
- **Done when:** tests cover: tip shown; no tip without profiles; no tip when a
  profile is selected; no tip with `--no-test-profile`.
- **Server pair:** none.
- **STOP if:** another caller depends on the raised `ProfileError`.

### F-12 · Config errors at pytest startup print cleanly — sonnet (runs before F-10)
- **Goal:** owner 2026-11-24 ("every mistake fails loudly with file, field, fix"); P1. A `ConfigError` raised while pytest starts (profile resolution, project/profile load, F-2 duplicate keys, F-4 broken files, F-7 profile `addopts:`) shows today as an `INTERNALERROR` traceback, because pytest prints only its own `UsageError` cleanly.
- **Files:** `src/testerkit/pytest_plugin/hooks.py` (the startup hooks that load config: `pytest_load_initial_conftests`, `pytest_configure`, `pytest_sessionstart` — re-find by name); `tests/test_pytest_plugin/test_startup_config_errors.py` (create).
- **Steps:**
  1. In each startup hook that loads config, catch `ConfigError` and raise `pytest.UsageError(str(err))` from it — the same file, field, problem and fix text (F-1's rendering), no other wording.
  2. Nothing else changes: errors raised later (during a test) keep their normal reporting.
- **Do not:** catch broader exceptions; change `ConfigError`'s text; add a flag to show tracebacks.
- **Tests (pytester, project-local data per CLAUDE.md):** a profile with `addopts:`; a duplicate key in `testerkit.yaml`; a broken profile file. Each asserts exit code 4 (usage error), the output contains the file name and the `Fix:` line, and does NOT contain `Traceback` or `INTERNALERROR`.
- **Run:** `timeout 300 uv run pytest tests/test_pytest_plugin/test_startup_config_errors.py -q`
- **Done when:** the three tests pass.
- **Server pair:** none. **Depends on:** F-1, F-2, F-4, F-7.
- **STOP if:** a startup path raises `ConfigError` somewhere a `UsageError` cannot be raised (report the path).

### F-13 · Config limits keep their comparator — sonnet (runs before F-10's re-audit)
- **Goal:** owner 2026-11-24 (audit of `limits.md`); Y22, Y79. `MeasurementLimitConfig.to_limit()` (`models/test_config.py`, re-find by name) builds `Limit(...)` without `comparator`, so every marker/sidecar/profile limit is judged as `GELE`: `{high: 50, comparator: LT}` passes 50; `{nominal: 5, comparator: EQ}` passes every value.
- **Steps:** pass `comparator` through `to_limit()` (and any other config→`Limit` path in `execution/sidecar.py` `resolve_limit` / `_resolve_single`); nothing else.
- **Tests (create `tests/test_execution/test_config_limit_comparator.py`):** from a `testerkit_limits` marker and from a profile limit: LT fails at the bound, LE passes at it; GT/GE likewise on `low`; EQ passes only the nominal; NE fails only the nominal; a two-sided default still behaves as GELE.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_config_limit_comparator.py tests/test_execution -q -k "limit or comparator"`
- **Done when:** the tests pass. **Server pair:** none. **STOP if:** any example or test relies on the comparator being ignored — list it.

### F-14 · Config TesterKit markers beat the code's decorators — sonnet
- **Goal:** owner 2026-11-24 (audit of `markers.md`); Y79, Y131. Cascade-applied TesterKit markers are appended after a test's own decorators (`pytest_plugin/markers.py`), and `testerkit_retry` (`retry_markers[0]`), `testerkit_connections` and `testerkit_characteristics` (`next(iter_markers(...))`) read the FIRST marker — so a method decorator beats the sidecar and the profile for these three.
- **Steps:** add cascade (config) TesterKit markers with `append=False`, as F-8 did for plugin marks, so first-marker readers see config; last-wins readers (`limits`, `prompts`, `mocks`) keep their current result. Update the stale marker help text in `pytest_configure` (`hooks.py`, re-find by name): stacking is rejected (not concatenated), multiple characteristics are supported, and limit precedence is code < sidecar < profile.
- **Tests (create `tests/test_pytest_plugin/test_config_marker_precedence.py`):** for each of retry, connections, characteristics: method decorator + profile value → the profile value is used; same for sidecar; limits/prompts/mocks unchanged.
- **Run:** `timeout 300 uv run pytest tests/test_pytest_plugin/test_config_marker_precedence.py tests/test_pytest_plugin -q`
- **Done when:** the tests pass. **Server pair:** none. **STOP if:** a reader depends on the inline decorator winning.

### F-7b · Every profile file is checked, not only the selected one — sonnet
- **Goal:** owner 2026-11-24 (audit of `profiles.md`); Y130 ("a profile containing `addopts:` = load error"). Today the `addopts`, cycle and unknown-parent checks run only in `flatten_profile_chain` for the selected chain at `pytest_configure`.
- **Steps:** run those three checks for every profile at project load (`store.load_project`) and in `testerkit validate`, raising `ConfigError` with file, field and fix; the inline/file name-conflict error becomes a `ConfigError` too (it is a plain `ValueError` today and gets swallowed by `load_project_defaults`).
- **Tests (extend `tests/test_config/test_store_strict.py`):** an unselected profile with `addopts:`; a cycle between two unselected profiles; an unknown parent; an inline/file name conflict — each fails project load and `testerkit validate` with the file named.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_store_strict.py tests/test_execution -q -k profile`
- **Done when:** the tests pass. **Server pair:** S-0 (gated store). **STOP if:** an example has a profile that would now fail.

### F-15 · Explicit limit bounds are never overridden by the test-wide characteristic — sonnet — **DEFERRED: run in phase L2 (owner 2026-11-25, "we can wait for L2"); partial work saved in `.tmp/config-build/F-15-partial/` (sidecar.diff + test file)**
- **Goal:** owner 2026-11-25 ("Fix"); Y79 (what a step/profile states wins), P1. Today, when exactly one characteristic is in a test's scope, it becomes the test-wide default (`pytest_plugin/autouse.py`, `execution/sidecar.py` `resolve_limit` / `_resolve_single` — re-find by name) and every limit entry without `tolerance_*` resolves from it **even when the entry states `low` / `high` / `nominal`** — the stated numbers are ignored, and with no part selected the limit becomes no limit.
- **Rule:** a limit entry that states any of `low`, `high`, `nominal` is a direct limit and is judged by exactly those values (and its `comparator`, F-13). The test-wide characteristic is used only for an entry that states no bound itself (e.g. `tolerance_pct` / `tolerance_abs` alone). An entry's own `characteristic:` still wins over the test-wide one.
- **Tests (create `tests/test_execution/test_limit_explicit_bounds.py`):** one characteristic in scope + entry `{low: 3.2, high: 3.4}` → judged by 3.2–3.4 with and without a part; entry `{tolerance_pct: 2}` → derived from the test-wide characteristic; entry with its own `characteristic:` → that one; no part + explicit bounds → still a limit.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_limit_explicit_bounds.py tests/test_execution -q -k "limit or characteristic"`
- **Then:** update `docs/how-to/execution/limits.md` to the new rule (one paragraph; remove the "explicit bounds are ignored" description).
- **Done when:** the tests pass and the page states the rule. **Server pair:** none. **STOP if:** an example or test relies on explicit bounds being overridden — list it.

### F-18 · Config `usefixtures` is a load error, not a silent no-op — sonnet
- **Goal:** owner 2026-11-25 (adopt A; re-audit of `markers.md`); Y146 (amends Y131). Config marks (`runner.markers` today; step/sequence `marks:` from L3a-8) are attached in `pytest_collection_modifyitems`, after pytest has fixed each test's fixture closure, so a config `usefixtures` mark appears on the test but its fixtures never run (reproduced with plain pytest).
- **Steps:** a `usefixtures` entry in a profile's or sidecar's `runner.markers` raises `ConfigError` at load (sidecar load and `store.load_project` / `testerkit validate`), naming file and field, with the text: "`usefixtures` can't be added from config — pytest picks a test's fixtures before config marks apply. Fix: put `@pytest.mark.usefixtures(...)` on the test, or use an autouse fixture in conftest.py." Put the text in `config_errors.py` so L3a-8's `marks:` check reuses it. Nothing else.
- **Tests (extend `tests/test_config/test_store_strict.py`; add a sidecar case in `tests/test_pytest_plugin/test_config_marker_precedence.py`):** profile and sidecar `runner.markers: [usefixtures: ...]` each fail with the text; other marks (`timeout`, `skip`) still load.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_store_strict.py tests/test_pytest_plugin/test_config_marker_precedence.py -q`
- **Done when:** the tests pass. **Server pair:** none. **STOP if:** an example or test uses config `usefixtures` — list it.

### F-17 · `callable:` limits and per-limit `guardband_pct` apply on the pytest path — sonnet — **DEFERRED: run in phase L2 with F-15 (owner 2026-11-25, "Adopt the deferral to l2")**
- **Goal:** re-audit of `markers.md` (2026-11-25); Y81 (`callable` kept as wired), Y82 (per-limit `guardband_pct` is the guardband mechanism). On the pytest `verify` path, `resolve_limit` / `_resolve_single` (`execution/sidecar.py`, re-find by name) never evaluate `callable:` (resolves to no limit → `MissingLimitError`; only the programmatic harness handles it) and ignore a limit entry's own `guardband_pct` (only the profile-level one is applied).
- **Steps:** in L2's limit-resolution rebuild, evaluate `callable:` and apply per-limit `guardband_pct` on the pytest path, sharing the harness's evaluation (one implementation, not two); delete the dead profile-level guardband lookup in `resolve_limit` (`ProfileConfig` has no `guardband_pct`, so it is always 0.0).
- **Tests (create `tests/test_execution/test_limit_callable_guardband.py`):** a `callable:` limit from a marker and from a profile judges `verify`; `{low: 1, high: 3, guardband_pct: 50}` tightens the window; profile-level and per-limit guardband together behave as L2's band rules define.
- **Done when:** the tests pass and `markers.md` / `limits.md` drop the "not applied yet" notes. **STOP if:** L2's design leaves either rule undefined.

### F-16 · Retry works for anyone who installs TesterKit — sonnet
- **Goal:** owner 2026-11-25 (adopt; re-audit of `markers.md`). `pytest-rerunfailures` is only in the `dev` dependency group, so for a `pip install testerkit` user `retry:` / `testerkit_retry` adds a `flaky` mark nothing reads — retries silently never happen. TesterKit reads the plugin's per-item `execution_count` to stamp `step_retry` (`pytest_plugin/hooks.py`, re-find by name); that attribute is not a documented plugin interface.
- **Steps:** move `pytest-rerunfailures` from the dev group into `[project] dependencies` with a lower bound at the current PyPI version (check with `uv run pip index versions pytest-rerunfailures`); `uv lock`. Nothing else.
- **Tests (create `tests/test_pytest_plugin/test_retry_contract.py`):** (1) the installed distribution's requirements list `pytest-rerunfailures` (read via `importlib.metadata.requires("testerkit")`); (2) a pytester test with `testerkit_retry(max_retries=1)` that fails once then passes produces two step rows with `step_retry` 0 and 1 and a final PASSED outcome — the guard that catches a rename of `execution_count`. Follow the Test Storage Convention (no per-test data dirs).
- **Run:** `timeout 300 uv run pytest tests/test_pytest_plugin/test_retry_contract.py -q`
- **Done when:** the tests pass. **Server pair:** none. **STOP if:** the version bump changes any other locked package beyond pytest-rerunfailures itself.

### F-19 · One error path for broken config — sonnet
- **Goal:** phase-F reviews 2026-11-26 (conformance D1, D5, D6; quality #1, #6, #8); Y64, Y143, F-3, F-12. Today a profile or `testerkit.yaml` with a schema or YAML-syntax error is swallowed at pytest startup (`load_project_defaults` re-raises only `ConfigError`, returns `ProjectConfig(name="testerkit")`); the strict path flattens a Pydantic error into one `problem` string while the scan path extracts field + message; two `ConfigError` swallow sites remain in `pytest_plugin/helpers.py` (hostname match, `_read_id_from_yaml`); `ConfigError` raised inside `Limit` / `MeasurementLimitConfig` validators arrives wrapped as `ValidationError`; three lenient sibling scanners (`detect_file_type`, `load_part.find_base` fallback search, `_find_catalog_variants`) catch only `(yaml.YAMLError, OSError)`, so one unrelated broken sibling breaks a valid load.
- **Steps:**
  1. `store.load_project` (and every strict `store` loader) converts a Pydantic `ValidationError` into `ConfigError` with file, field and message, using the same extraction as `models/config_problem.py` (one helper, both paths). `load_project_defaults` no longer swallows: pytest exits 4 with the clean message (F-12 path).
  2. The two `helpers.py` sites stop swallowing `ConfigError` (F-4 step 1): a broken station file is an error, not a skip / warning.
  3. Where a `ConfigError` reaches a Pydantic validator, the caller unwraps it so callers catching `ConfigError` see it (one error type for config).
  4. The three lenient sibling searches skip a sibling that raises `ConfigError` (that file reports its own error when loaded or scanned).
- **Tests (extend `tests/test_config/test_store_strict.py`, `tests/test_pytest_plugin/test_startup_config_errors.py`):** `bogus_key: 1` in `profiles/prod.yaml` and in `testerkit.yaml` → pytest exit 4 naming file and field; same file via strict get and via scan → same field/message; duplicate-key station file → error, not skipped; a sidecar limit with a bad one-sided comparator → `ConfigError`; a valid part with a broken unrelated sibling loads.
- **Run:** `timeout 300 uv run pytest tests/test_config tests/test_pytest_plugin/test_startup_config_errors.py -q` + the N extra chunks.
- **STOP if:** an example or test relies on a broken file being skipped silently.

### F-20 · One implementation of the profile rules; the Profiles page shows them — sonnet
- **Goal:** reviews D3, quality #4, #5; Y130, Y143, Y146. `scan_profiles` skips `_check_profiles`, so `/profiles` shows a profile with `addopts:`, a cycle, an unknown parent or config `usefixtures` as OK; the addopts/cycle/unknown-parent rules exist twice (`store._check_profiles` and `execution/profiles.py` `validate_pytest_runner` / `flatten_profile_chain`) with different fields and texts.
- **Steps:** `scan_profiles` runs the same checks and reports failures as problem rows; `execution/profiles.py` calls the store's checks instead of its own (one implementation, one text, `field="runner.addopts"` with the Fix line).
- **Tests:** each of the four bad profiles appears as a problem row on `GET` of the profiles list and on the Profiles page; `flatten_profile_chain` raises the store's error text.
- **Run:** `timeout 300 uv run pytest tests/test_config tests/test_execution -q -k profile` and `tests/test_ui` profile tests.

### F-21 · `testerkit validate` checks the project, not only each file — sonnet
- **Goal:** review D2; Y64, Y143 ("validate stays strict"). `cli/validate.py` validates file by file, so duplicate ids, shipped-definition shadowing and profile-chain errors pass.
- **Steps:** after per-file checks, `testerkit validate` on a project runs the project-level checks the loaders already have (duplicate ids per kind, shadowing, `_check_profiles`) and reports each as a problem with file, field and fix. Sidecars are not added (they retire in L3).
- **Tests (`tests/test_cli`):** two station files with one id; a project file shadowing a shipped definition; an unselected bad profile — each fails `testerkit validate` with the file named. (Also the missing F-4 "two station files with one id" test.)

### F-22 · MCP and HTTP agree on broken definitions — sonnet
- **Goal:** reviews D12, quality #9; Y144. MCP `_get_part`, `_get_catalog_entry` and `discover_tool` let `ConfigError` escape; `_get_station` / `_get_fixture` bypass the store getters; `GET /api/instruments/types` is strict (422) while sibling list endpoints return 200 with `problems`.
- **Steps:** every MCP get returns the same problem object HTTP returns (422 body) as a normal tool result (coordinator ruling 2026-11-26: no tool-error marking), through the store getters; `instruments/types` follows the list convention (200 + `problems`).
- **Tests:** a broken part/station/fixture/catalog entry via MCP get and HTTP get → same problem object; `instruments/types` with one broken file → 200 + `problems`.

### F-23 · UI reads parts through the store — sonnet
- **Goal:** reviews D10, D11, quality #7 + nits; Y64, Y143. `services.discover_parts` is a second part loader (first-wins on duplicate ids; list pages parse parts twice; designer/launch/requirements never see duplicate-id errors); problem rows have no path cell; duplicate table row keys on the profiles list and instruments catalog tab.
- **Steps (coordinator rulings 2026-11-26, Y143/Y145):** `PartFolder` / manifest folders stay as they are. `discover_parts` no longer loads files or de-duplicates: part definitions and duplicate-id problems come from `scan_parts` (browsing pages: parts list, part detail, fixtures list/detail, profiles — each page scans once) or the strict `list_parts` (pages that use parts to do something: launch, designer, parts new/edit/requirements/stations, fixtures new/edit — they show the error card on `ConfigError`). No new column: on a problem row the Problem cell shows the file's project-relative path, then the one-line problem; with no problems there are still no Status/Problem columns. Row keys are the file's project-relative path (unique).
- **Tests (`tests/test_ui`):** duplicate part ids show as problems on the parts page and block launch with the error card; problem rows carry the path.

### F-24 · CHANGELOG for phase F — haiku
- **Goal:** review D8. Add entries for F-13 (config limits honour `comparator`), F-14 (config retry/connections/characteristics beat decorators), F-7b (every profile checked), F-16 (`pytest-rerunfailures` runtime dependency), F-18 (config `usefixtures` is a load error), and F-19 … F-23.

### Notes for later cards (from the phase-F reviews, 2026-11-26)
- **L3a-7 (from L2-6, coordinator ruling):** L2-6 checks at load only that every `when:` name in a band list is a known dimension (shipped + project) or, on an instrument capability, a sibling signal/condition/control. The full Y22 check — a param or sweep actually supplies every `when:` name of a band list — and the planned-vector gap check (Y23: a planned vector in a gap = load error) run where vectors are planned: add them with the vector preview.
- **N-3:** its Done grep also meets `_SHIPPED_CATALOG_DIR`, the `detect_file_type` folder test (review quality #3: the "`catalog` in any ancestor" check misreads parts — fix it there to the kind folder relative to the project root) and `_LIST_PAGE_BY_FOLDER` in `ui/shared/components.py`.
- **N-4:** the new profile loader must run `_check_profiles`.
- **N-5:** MCP list dispatch is now an if-chain plus a two-entry dict, not "three handler dicts"; MCP fixture/catalog list shape stays for L4/L5 (already planned).
- **§2 rules:** every new or changed list, get, page or MCP tool follows Y143–Y145 (scan + `problems`, 422 problem+json, error card) — conformance G2.
- **L2 (F-17):** the tolerance branch of `_resolve_single` still hard-codes `GELE` and `harness.py`'s comparator patch is now dead (review D7 / quality #10) — handled with the limit rebuild.
- **L2 (limit rebuild):** a one-sided comparator with `characteristic:` / `tolerance_*` (e.g. `{characteristic: vout, comparator: LE}`) is rejected today by F-5's "'high' is required" check, although the bound can come from the part spec — define it with the band/characteristic rules (phase-F review G6).
- **L7-3:** `check_no_config_usefixtures` and `_check_profiles` read `TestEntry.runner` / `.tests`; move them to the new shapes when those are deleted.
- **L8-1:** `read_yaml_line` returns the value node's line (one late for a mapping key) — fix before use.
- **D-10 (from the N reviews):** the sweep grep also covers `^id:` lines in user pages (19), old class names (9 pages) and `--type catalog` / `instrument_asset` (2) — conformance D8.
- **L1-2:** also remove the `stations/types/` skip in the one kind-walk helper (N-7).
- **L1-4:** "Do not: change `resolve_id_or_path`" is amended by N-7 step 3 (ids resolve through the store).
- **L3a-2:** add `sequences` to the kind-folder table (N-7) and the `validation.py` "could not determine file type" text.
- **L3a-6 (coordinator ruling at L3a-1):** generator mappings arrive as the L3a-1 `GeneratorCall` model (name + args); validate names/args and expand there. A whole-list `{param: name}` arrives as `ParamRef`.
- **L4-4 / L5-1:** MCP `fixture` / `instrument` list results move to the Y144 shape `{"<kind>": [...], "problems": [...]}` with their HTTP list routes (phase-F D4, still open).
- **L6:** assets use the N-7 recursive walk everywhere.
- **L4-4:** `_resolved_fixture_sites` (pytest hooks) calls `find_fixture_file` outside any handler, so a duplicate fixture id raises an unwrapped `ConfigError` at collection; route it through the F-12 clean exit when fixture selection is rebuilt.
- **L2-3 (from the L1 review):** session header lines print once in `pytest_report_header`, but the part is chosen later in a session fixture — a `part:` selection line added in L2-3 would never print; choose the part where the header can show it.
- **L1-6 (from L0-5):** tutorial step 2 tells the reader to add `pythonpath = ["."]` to the scaffold `pyproject.toml` so `tests/conftest.py` can import a root `drivers/` package; when bench adds `drivers/`, decide whether every scaffold ships that line.
- **L1-6 (from L0 reviews):** add the bench case to `tests/test_e2e/test_init_tiers.py` and add that file to the card's Run line.
- **L7-7:** the plan's premise that factory already writes `data_dir: data` is wrong — the factory scaffold writes `name:` only, no test, no `data_dir`; L7-7 builds it.
- **L9-3:** grow `docs/concepts/overview/tiers.md` from "what exists" into the full onboarding ladder as phases land.
- **L3a-12:** the "sidecar" Done grep misses the front-door skills (already edited in L0-4/L0-5); also re-check `evals/` tasks `r1_sidecar` / `guardband_sidecar` and gate `evals/check_grader.py`.
- **L2 (F-17, from the D-14 tutorial-06 re-audit):** besides the per-limit `guardband_pct` being ignored, the characteristic path passes an explicit `0.0` guardband to `PartContext.get_limit`, which also overrides `--guardband`; so in pytest no guardband applies to a characteristic-derived limit at all. Update docs/tutorial/06-specifications.md and docs/reference/pytest/markers.md when fixed.
- **L5-1 (from L1-1):** MCP `discover` output still uses the key `catalog_ref` (Y64 retired it for `definition`); rename with the instrument-definition keys.
- **L5-4 (from the D-14 tutorial-08 re-audit):** `GET /api/match?part_id=…` without `station_id` returns HTTP 500 — `find_all_station_matches` returns `{compatible, partial, incompatible}` but `MatchAllResponse.stations` is typed `list[dict]`. Fix with the Y144 response convention; restore the all-stations example in docs/tutorial/08-capabilities.md.
- **L5 (from the D-14 capabilities.md re-audit):** station matching (`find_compatible_stations`, `check_station_compatibility`, `/api/match`) runs `capability_satisfies` at the default RANGE depth only — accuracy and resolution tiers are never checked there, characteristic-level `bands` are never read (only per-signal accuracy), and `attributes` are never compared; also the part band `when:` validator skips characteristic-level bands. Decide in L5-4 whether station matching goes to accuracy depth; update docs/concepts/configuration/capabilities.md either way.
- **L6-10 (from L1-10):** `station init` writes one asset file per role; two discovered instruments given the same role overwrite one file — handle in `station setup`.
- **L3a-9 (from L2 reviews):** the one limit resolver now lives in `execution/sidecar.py` (`resolve_limit_config`, `_tolerance_limit`) — update the card's stay-list and Done grep.
- **L8-4 (from L2 reviews):** the part is chosen in `pytest_configure` (L2-3); unit-reported identity and prompt steps need it chosen later — redo the selection point there.
- **L8-2 (from L2 reviews):** `_resolve_single` used to return `None` for four causes; L2-10a reports them distinctly — reuse that for `verify_limit_configured`.
- **L7 (from the L2 page audit):** a profile `tests: TestRails.test_rail:` entry applies but still warns "keys that match no collected test" — false warning; profile `tests:` is retired for `steps:` in L7-1, make sure the replacement matcher has no such false warning.
- **D-7 (owner 2026-11-27):** the open yield question is split — the config redesign provides only the data foundation (`sequence_id` on every run; yield views can group by `sequence_id`); the yield metric definitions (product FPY with component → product genealogy, total yield, runs per component, windowed throughput yield) go to the metrics/server design — ROADMAP "Later" row. Add the `sequence_id` group dimension to the yield views when the views are next touched (L9 server pages), not new formulas.
- **L3b-2 / L3b-3 (from L3a-13 m1):** a step skipped without running (not selected by narrowing today; `requires:` unmet / `on_fail: stop` in L3b) must skip BEFORE any fixture runs — autouse fixtures can be DUT power-on — and still record a SKIPPED step row. L3a-13 could not do this without a new recording path; build that path in L3b-2 and use it for narrowed-away steps too.
- **L7-2 (from L3a-11):** example `07-profiles` stays bare pytest through L3a — its profiles' `tests:` entries are the chapter's subject and the profile cascade skips sequence steps until L7-2. When L7-2 makes profiles reach sequence steps, convert 07 to a sequence (`default_sequence`) with its per-phase limits and sweeps intact.
- **L7-3 (from L3a-9):** L3a-9 keeps `merged_test_entry`, `_merge_entry_into`, `_merge_marker_fields_into`, `_merge_runner_into` (execution/sidecar.py) and `cascade_for` (execution/cascade.py) because profile `tests:` / `runner.markers` still use them; delete them when L7 retires those profile keys.
- **L7-1 (from L3a-8):** the `parametrize` skip in `pytest_plugin/markers.py` stays until profile `runner.markers` are retired in L7-1 — delete it there.
- **L5 (from the L2 page audit):** `pct_range` on a part characteristic is computed against the band value (`total_uncertainty(val, val)`), so it behaves like `pct_reading`; a band's `range:` is ignored — define range-relative accuracy with the instrument-definition accuracy rules.
- **L5-4 (from L2-10a):** matching converts operating points to standard units, but requirement-vs-instrument range comparison is still raw (mA vs A mismatches) — convert both sides.
- **L5-4 (from L2 reviews):** `describe_bound`, the `range_min` / `range_max` MCP/HTTP keys follow the `low`/`high` bound shape.
- **L4 (from the D-14 fixtures.md re-audit, `.tmp/page-audits/`):** today's fixture wiring gaps to close with tests in L4: (1) the pytest plugin builds `PartContext` without the fixture, so the name-match path never fills `fixture_connection` / `instrument_channel` / `instrument_role`; (2) `PartContext.get_pin_info` matches `fc.net == pin.net` when both are `None`, picking the first connection; (3) `pins[...]` keeps the LAST connection per pin while the marker resolver keeps the FIRST — one rule; (4) multi-site flattening drops `station_types` (so the station-type check never fires for `sites:` fixtures) and replaces the fixture-level `uut_resource` with the site's (None when omitted); (5) `pins[...]` never passes the connection's channel to the driver; (6) a one-entry `sites:` list is not flattened, so `pins[...]` raises KeyError. Update docs/concepts/configuration/fixtures.md when fixed.
- **L2-3, L3a-3, L6-5, L6-6 (from the D reviews):** the new run columns these cards fill have no path from the plugin to `RunStarted` yet — each card also edits `TestRun` (data/models.py), `RunScope.__init__`, the run-metadata dict and the `RunStarted(...)` call in the pytest plugin.
- **L6-4:** `identity_source` / `cal_source` are added to `InstrumentConnected` (events.py) and carried by the D-12 derived fold — an additive nullable event field within epoch 0.2 (no stamp bump).
- **§9 / §18:** the data-epoch commit was D-1 … D-9 as one commit (b2ae968c), not D-1 … D-6.
- **L7-1:** edit the existing `store.load_profile` (N-4), do not create one.
- **L7-1 (end-of-L3 decision 8a, Y156):** the profile is the role adapter — `ProfileConfig` gains `roles: {<sequence role>: <station role>}` (add `roles` to step 1's key list and to the design §4 key table); roles bind by name when the profile has none; L3c-9 builds the step side and the unbound-role load error.
- **L3c-19 (end-of-L3 decision 20, Y168):** the names file keeps units and measurement functions only (condition names free, no synonyms). No open phase owns names / units work (L2 is closed), so the change is its own card in L3c.
- **L4-2 (end-of-L3 decision 21, Y169):** a stream from a wired port carries `instrument_role` + `instrument_channel` + `uut_pin`, like a measurement — fixture connections supply them; the station role `channels:` key stays removed.
- **L5-1 / L5-2 (end-of-L3 decision 23, Y171):** the six generic definitions ship as templates, not runtime dependencies. L5 owns instrument definitions and the `instrument` command group (L5-1 adds `instrument list` / `show`), so L5-1 adds `testerkit instrument new --from <generic>` and edits `init.py` (L1-6) so `testerkit init` copies the generics the starter station uses into `instruments/`; L5-2 makes `base:` resolve only inside the project and removes the shipped-root lookup (N-3 step 2) and its duplicate-id-across-roots case. Update examples 06 / 07, the four docs pages and three skills that `base:` on generics (find with `grep -rn "generic_" docs examples src/testerkit/skills`).
- **L9 (end-of-L3 decision 17 + 17b, Y165):** one small card with the L9 cleanup (before L9-5): rename the Python generator helpers to `linear(start=, stop=, step= | count=)`, `logarithmic(start=, stop=, count=)`, `repeat(value=, count=)`; `linspace` / `arange` / `logspace` / `geomspace` / positional `repeat` error with the replacement; the `testerkit_sweeps` marker stays one decorator holding a list of layers.
- **L9-5b (end-of-L3 decision 26, Y174):** its own card, placed before the final gate (it needs nothing from L4–L9 and may run earlier); the final gate L9-6 only checks that it exists.
- **Pre-L9 pause (end-of-L3 decision 29, Y174):** the coordinator writes one review page of every new or changed user-visible text (text, trigger, producing file, grouped by area) for a single owner pass; not a card.
- **L3c-23 (end-of-L3 decision 9, Y157):** the old-data notice goes in L3c, the phase that already edits the results pages; no other open phase touches `testerkit runs` or the results list.
- **Not a card (Y153):** an identity set after the run starts (e.g. a serial read from the DUT EEPROM) is a separate owner discussion; L3c-6 does not handle it.

### F-10 · Docs, skills and changelog for phase F — sonnet (docs-writer), then haiku
- **Pages (one at a time, audit each):** `docs/how-to/execution/profiles.md`
  (no profile addopts; no-selection tip), `docs/how-to/execution/limits.md`
  (one-sided limits), `docs/reference/pytest/markers.md` (the unequal-length
  example is an error, Y6; config marks beat decorators).
- **Also:** fix every fenced YAML snippet under `docs/` (outside `_internal/`)
  that repeats a key — find them by loading each fenced `yaml` block with
  `store.read_yaml` in a test added to `tests/test_ai_surfaces_accuracy.py`.
  A fenced block whose info string is `yaml invalid` (a page showing a
  deliberately broken file, e.g. an error example) is skipped by that test;
  mark such blocks that way and say in the page what is wrong with them.
- **Skills:** `src/testerkit/skills/testerkit-profiles/SKILL.md` — remove any
  profile-addopts advice.
- **Generated (haiku):** `timeout 300 uv run python scripts/generate_reference_docs.py --all`;
  add a `CHANGELOG.md` entry listing the eight behaviour changes of F-2 … F-9.
- **Run:** `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py -q`
- **Done when:** each page's audit shows 0 critical; the drift check passes.
- **STOP if:** a page describes profile addopts as a recommended workflow that
  has no command-line equivalent.

### F-11 · Phase gate — haiku
- **Steps:** run the G-1 chunks that cover `tests/test_config`,
  `tests/test_execution`, `tests/test_cli`, `tests/test_parts`,
  `tests/test_catalog`, `tests/test_ui`, `tests/test_conventions.py`,
  `tests/test_server_contract.py`, and the examples chapters. Record results in
  the progress log.
- **Done when:** all green; the coordinator's checklist (§18) is signed for F;
  the release is the owner's to tag (RELEASING.md).
- **STOP if:** any chunk fails — report; do not fix inside this card.

---

## 8. Phase N — Names and layout

Mechanical. Folders, ids and class names move to their final form before any
level phase changes a file's keys. User docs for N are swept together with D
(card D-10); examples, `init` and skills that tests execute are fixed in the
card that breaks them.

**N extra chunks.** Inline YAML with `id:` and `catalog` paths also lives in
`tests/test_execution`, `tests/test_data`, `tests/test_e2e` and the top-level
`tests/test_*.py`. Every Run line in N-1 … N-4 and the N-6 gate therefore adds
"the G-1 chunks for those four" (the "N extra chunks" below), so breakage shows
in the card that causes it.

### N-1 · Definition class names — haiku
- **Goal:** Y65: `InstrumentCatalogEntry` → `InstrumentDefinition`, `Part` →
  `PartDefinition`, `FixtureConfig` → `FixtureDefinition`, `StationConfig` →
  `StationDefinition`.
- **Files:** `src/testerkit/models/catalog.py`, `models/part.py`,
  `models/test_config.py`, `models/station.py`, `models/__init__.py`, and every
  importer (`timeout 300 grep -rln "InstrumentCatalogEntry\|FixtureConfig\|StationConfig\|\bPart\b" src tests scripts`).
- **Steps:** rename the four classes and every reference. Module file names,
  function names (`load_catalog_entry`, `find_catalog_dirs`, …) and other class
  names stay (Y87: internal names unchanged).
- **Do not:** rename `PartCharacteristic`, `PartManifest`, `FixtureConnection`,
  `FixtureSite`, `StationInstrumentConfig`; leave an alias behind.
- **Run:** `timeout 300 uv run pyright` then
  `timeout 300 uv run pytest tests/test_config tests/test_parts tests/test_catalog tests/test_fixtures tests/test_schemas.py -q`,
  the N extra chunks, then `timeout 300 uv run python scripts/generate_reference_docs.py --all`.
- **Done when:** `timeout 300 grep -rnw "InstrumentCatalogEntry\|FixtureConfig\|StationConfig" src tests scripts` returns nothing, and no bare class `Part` remains.
- **Server pair:** S-1. **Depends on:** F.
- **STOP if:** `\bPart\b` matches something that is not the model class and you cannot tell them apart.

### N-2 · File name is the id; an `id:` key is a load error — sonnet
- **Goal:** Y64, Y59 (id = file name, unique per kind, free subfolders).
- **Files:** `src/testerkit/store.py` (`_validate_with_filename_id`,
  `_check_id_matches_filename`, `_find_yaml_files`, `_load_with_inheritance`,
  `load_part` `find_base`, `_write_model` callers); the four definition models;
  every YAML file with a top-level `id:` in `src/`, `examples/`, `tests/`;
  `src/testerkit/init.py` templates; `tests/test_config/test_store_strict.py`;
  the skills that teach `id:` (list below).
- **Steps:**
  1. `_validate_with_filename_id`: an `id` key in the YAML data raises
     `ConfigError(field="id", problem="definitions have no id key; the file name is the id", fix="delete the 'id:' line — this file's id is '<stem>'")` ‡;
     otherwise validate `{"id": path.stem} | data`. Delete
     `_check_id_matches_filename`.
  2. On each definition model declare `id` so it is filled by the loader, left
     out of `model_dump()` and left out of the JSON Schema
     (`SkipJsonSchema[str]` with `Field(exclude=True)`); code keeps reading
     `.id`.
  3. `_find_yaml_files` walks subfolders (`rglob`) for every kind; the
     duplicate-id check of F-4 covers the whole tree. Remove the
     "scan for a file whose `id:` equals the base" fallbacks.
  4. Delete the `id:` line from every YAML file found by
     `timeout 300 grep -rln "^id:" src examples tests --include=*.yaml`
     (haiku sub-step; edit each file directly).
  5. Skills: remove the `id:` line from every definition example and the advice
     to write one in `src/testerkit/skills/testerkit-datasheets/SKILL.md`,
     `testerkit-datasheets/references/test-pipeline.md`, `references/scaffold.md`,
     `references/process-queue.md`, `testerkit-datasheets/agents/scaffold-writer.md`,
     `testerkit-stations/SKILL.md`, `testerkit-parts/SKILL.md`,
     `testerkit-debug/SKILL.md`, `src/testerkit/skills/templates/project-instructions.md`
     (find with `timeout 300 grep -rn "^id:\|id: " src/testerkit/skills`). Add a
     `_DEAD_TOKEN_PATTERNS` entry for a definition `id:` line to
     `tests/test_ai_surfaces_accuracy.py` (line 168).
- **Do not:** apply this to asset files — their schema changes in L6-1; until
  then `InstrumentAssetFile` keeps today's `id` handling.
- **Tests:** a file with `id:` fails with the text; a definition in
  `stations/line2/bench.yaml` is found as `bench`; dumping a loaded definition
  writes no `id`; the exported schema has no `id` property.
- **Run:** `timeout 300 uv run pytest tests/test_config tests/test_parts tests/test_catalog tests/test_fixtures tests/test_init.py tests/test_schemas.py tests/test_ai_surfaces_accuracy.py -q`, the N extra chunks, then the examples chapters.
- **Done when:** the grep in step 4 returns only asset fixtures; no skill teaches
  a definition `id:`.
- **Server pair:** S-1.
- **STOP if:** any code writes a definition and depends on `id` being in the dumped YAML.

### N-3 · Kind folders: `instruments/`, `assets/`, shipped definitions — sonnet
- **Goal:** Y59 (`catalog/` → `instruments/`; asset files → `assets/`), Y116
  (shipped definitions in `testerkit/instruments/`; definition roots; the
  loader does not descend into code subfolders; the wheel includes the YAML).
- **Files:** `src/testerkit/utils/paths.py` (`ResourceType`, `get_*_paths`);
  `src/testerkit/store.py` (`find_catalog_dirs`, `_iter_catalog_files`,
  asset loaders' search path); `git mv src/testerkit/catalog/generic/*.yaml src/testerkit/instruments/`;
  delete `src/testerkit/catalog/__init__.py`;
  `git mv examples/06-station-catalog/catalog examples/06-station-catalog/instruments`;
  `git mv examples/07-profiles/catalog examples/07-profiles/instruments`;
  `src/testerkit/init.py`; `tests/test_catalog/`, `tests/test_init.py`; the
  skills that teach `catalog/` (list in step 5).
- **Steps:**
  1. `ResourceType`: add `ASSETS = "assets"`; `INSTRUMENTS` keeps the value
     `"instruments"` and now means definitions. `get_instrument_paths` serves
     definitions; add `get_asset_paths`; the asset loaders
     (`get_instrument_asset`, `list_instrument_assets`, `save_instrument_asset`,
     `find_instruments_dir` in `instruments/loader.py`) use it.
  2. `find_catalog_dirs`: project `instruments/` plus the package root
     `Path(__file__).parent / "instruments"`. Lookup is a union; a duplicate id
     across roots is the F-4 error naming both sources.
  3. `_iter_catalog_files` skips any directory that contains `__init__.py`
     below the root it was given (so `discovery/` and `observers/` are never
     walked).
  4. `init.py`: the bench tier stops writing `instruments/psu.yaml` and
     `instruments/dmm.yaml` (Y85: nothing is written to `assets/`); it creates
     no `instruments/` or `assets/` folder.
  5. Skills: replace the `catalog/` folder with `instruments/` (and the asset
     folder with `assets/`) in `src/testerkit/skills/testerkit-datasheets/SKILL.md`,
     `references/test-pipeline.md`, `references/scaffold.md`,
     `references/process-queue.md`, `agents/scaffold-writer.md`,
     `testerkit-stations/SKILL.md`, `testerkit-parts/SKILL.md`,
     `testerkit-debug/SKILL.md` and `templates/project-instructions.md` (find
     with `timeout 300 grep -rn "catalog/" src/testerkit/skills`). Add a
     `_DEAD_TOKEN_PATTERNS` entry for `catalog/` to
     `tests/test_ai_surfaces_accuracy.py` (line 168). Later phases rewrite
     these skills' content (L1-8, L2-9, L5-5); this step only removes the dead
     folder name now.
- **Superseded by Y171 (L5-1 / L5-2 note):** shipped generic definitions are templates copied into the project, not a second lookup root; step 2's package-root lookup and its duplicate-across-roots case, and the "resolves from a project with no `instruments/` folder" test, go with L5-2.
- **Do not:** rename the Python package `testerkit.instruments` or any import
  (Y116); change the asset schema (L6-1).
- **Tests:** shipped `generic_dmm` resolves from a project with no
  `instruments/` folder; a project file `instruments/generic_dmm.yaml` is the
  duplicate-id error; a YAML file placed under a subfolder with `__init__.py`
  is not loaded; `Path(testerkit.__file__).parent / "instruments" / "generic_dmm.yaml"`
  exists.
- **Run:** `timeout 300 uv run pytest tests/test_catalog tests/test_instruments tests/test_init.py tests/test_matching tests/test_ai_surfaces_accuracy.py -q`,
  the N extra chunks;
  `timeout 300 uv build --wheel -o <scratch dir>` and list it — the six
  `testerkit/instruments/generic_*.yaml` are inside.
- **Done when:** `timeout 300 grep -rn "catalog/generic\|\"catalog\"" src/testerkit` shows no path use;
  `timeout 300 grep -rn "catalog/" src/testerkit/skills` returns nothing.
- **Server pair:** S-1 (`config_scan.py` reads `find_catalog_dirs`).
- **STOP if:** the role-name join stops finding assets after the path move, or
  the wheel lacks the YAML.

### N-4 · Kind by folder; kind names in loaders and schema export — sonnet
- **Goal:** P6 / Y10 (kind by folder, never by content or suffix); §5.1 kind names.
- **Files:** `src/testerkit/store.py` (`detect_file_type`, `FILE_LOADERS`);
  `src/testerkit/schema_export.py` (`FileType`, `SCHEMA_MAP`, `GLOB_MAP`);
  `src/testerkit/cli/validate.py`; `src/testerkit/cli/schema_cmd.py`;
  `src/testerkit/validation.py`; `tests/test_cli/`, `tests/test_schemas.py`.
- **Steps:** `detect_file_type(path)` decides from the nearest ancestor folder
  named `instruments`, `parts`, `stations`, `fixtures`, `assets`, `profiles`
  (and `testerkit.yaml` by file name); a file under none of them returns
  `None`. Kind keys: `catalog` → `instrument`, `instrument_asset` → `asset`;
  globs `instruments/**/*.yaml`, `assets/**/*.yaml`. `validate --type` choices
  follow. `sidecar` stays until L3a-9.
- **Do not:** add `sequence` yet (L3a-2).
- **Run:** `timeout 300 uv run pytest tests/test_cli tests/test_schemas.py tests/test_config -q`, the N extra chunks
- **Done when:** `testerkit validate examples/07-profiles` reports each file
  under its folder's kind; a station-shaped file placed in `parts/` fails as a
  part.
- **Server pair:** S-1.
- **STOP if:** a caller passes `detect_file_type` a path outside any kind
  folder and needs an answer.

### N-5 · Command and tool-kind names follow the folders — haiku
- **Goal:** §5.1, §5.3, §5.4 rows marked "folder rule" (Y87), plus the HTTP
  routes of Y134 (1) and the singular groups of Y136.
- **Files:** `src/testerkit/cli/catalog_cmd.py` (group `catalog` →
  `instrument`; keeps `datasheet`), `src/testerkit/cli/instrument.py` (group
  `instrument` → `asset`; keeps `list`, `show`, `cal`), `src/testerkit/cli/__init__.py`;
  `src/testerkit/mcp/tools.py`
  (`ENTITY_TYPES`, `SAVEABLE_TYPES`, the three handler dicts),
  `src/testerkit/mcp/server.py` (type lists in tool descriptions);
  `src/testerkit/api/app.py` (`/save/{entity_type}` and `/schema/{yaml_type}`
  accepted values; routes `/instruments/catalog/{entry_id}` →
  `/instruments/{id}`, `/instruments/assets` → `/assets`,
  `/instruments/assets/{asset_id}` → `/assets/{asset_id}`; `/instruments/types`
  stays); every caller of the old routes under `src/testerkit/` (found with
  `timeout 300 grep -rn "instruments/catalog\|instruments/assets" src/testerkit`);
  `tests/test_cli/test_kind_commands.py` (create: the two renamed groups and
  the unknown old names), `tests/test_api/test_kind_routes.py` (create: the
  three renamed routes and the 404 on the old ones).
- **Steps:** rename the two CLI groups, the two kind strings and the three
  routes exactly as §5 lists. Help text says "instrument definitions" and
  "assets" (before/after §5). Rename the asset group first, then the catalog
  group, so the name `instrument` is never held by two groups.
- **Do not:** add commands (the definition `list` / `show` come in L5-1).
- **Run:** `timeout 300 uv run pytest tests/test_cli tests/test_api tests/test_ai_surfaces_accuracy.py -q`;
  `timeout 300 uv run python scripts/generate_reference_docs.py --all`.
- **Done when:** `testerkit instrument datasheet --help` and
  `testerkit asset list --help` work; `testerkit catalog` is an unknown
  command and `testerkit instrument list` / `cal` no longer read asset files
  (`cal` lives only under `asset`); `GET /assets` answers and
  `GET /instruments/assets` is 404.
- **If** FastAPI matches `/instruments/types` as an `/instruments/{id}` value,
  **then** declare the `types` route first and say so in the report.
- **If** a skill, docs page or example invokes the old command names
  (`testerkit catalog datasheet`, `testerkit instrument list|cal` on assets),
  **then** fix the invocation in the same card (skills: the same files as N-3
  step 5) and say so in the report.
- **Server pair:** none.
- **STOP if:** the new group names collide with an existing command you were
  not told about — report it and change nothing further.

### N-7 · Phase-N review fixes: ids, discovery, errors — sonnet
- **Goal:** phase-N reviews 2026-11-26 (`.tmp/config-build/review-N-conformance.md` D1–D3, D5, D10–D12; `review-N-quality.md` Q2–Q5, Q7–Q10, Q12, Q13, Q19); Y64, Y80, Y143, Y144; N-2, N-3, N-4, F-19, F-22.
- **Steps:**
  1. **Ids on save (D2, Q2):** MCP and HTTP save reject a content `id` key with the N-2 `ConfigError` text (the file name is the id); the call's id is the only id. Asset and station-type files keep `id:` (N-2).
  2. **One file walk per kind (Q3, Q5, Q9, Q10, Q12, D11, D12):** one store helper lists a kind's YAML files (rglob, the `stations/types/` skip until L1-2, kind folder found relative to the project root, never above it). `detect_file_type`, `testerkit validate` (with or without a path; `validate <dir>` also runs the project checks), `load_instrument_files` (assets in subfolders reach test runs) and `asset show` / `asset cal` (via `store.get_instrument_asset`) use it. Delete the other walks and dead `get_instrument_paths`.
  3. **Runs find definitions in subfolders (D1):** `pytest --station <id>` (and `--fixture`, `--part`) resolve an id through the store getters (duplicate ids = load error), a path stays a path. L1-4's "Do not: change `resolve_id_or_path`" is amended to allow exactly this.
  4. **`base:` in subfolders (D5, Q8):** `base: <id>` resolves through the same id lookup as the getters.
  5. **Errors (D3, Q4, Q7, G2→Y144):** a YAML syntax error in `testerkit.yaml` or a profile at pytest startup = exit 4 with the file named (F-19 path); `validate profiles/<one>.yaml` reports only that file's problems; `testerkit.yaml` + `profiles/` merge is one function used by `load_project` and `scan_profiles`; an MCP failure returns the same problem object **marked as a tool error** (Y144; MCP `isError` with the object as structured content — the F-22 coordinator ruling that dropped the marking is withdrawn).
  6. **Links (D10, Q13):** `_LIST_PAGE_BY_FOLDER` gets `assets`; folder→kind mapping comes from the one table step 2 uses.
- **Tests:** a test for each step (reproduce each review case: content `{"id": "b"}` save rejected; `testerkit validate` green on `examples/07-profiles`; `tests/fixtures/specs/x.yaml` outside a project is not a `fixture`; `assets/psu/psu.yaml` reaches a run; `--station` finds `stations/lab/x.yaml`; nested `base:`; YAML syntax error at startup → exit 4 naming the file; one-profile validate; MCP failure has `isError`). Replace `test_shipped_package_subfolders_are_not_walked` and `test_detect_file_type_nearest_folder_beats_an_outer_one` with tests that fail when the behaviour regresses; asset CLI tests run the commands, not `--help`.
- **Run:** `timeout 300 uv run pytest tests/test_config tests/test_cli tests/test_api tests/test_mcp*.py tests/test_ui -q` + the N extra chunks + examples.
- **STOP if:** a step needs a choice not written here.

### N-8 · Phase-N review fixes: names people read — haiku
- **Goal:** reviews D4, D6, D9, Q15, Q16; Y60, Y65, Y136.
- **Steps:** `testerkit validate --type catalog` → `--type instrument` in the five skill files; `init.py` README text "PartDefinition specifications" → "part definitions"; MCP help "PartDefinition ID" → "part id"; `InstrumentAssetFile` docstring → `assets/*.yaml`; `scripts/generate_reference_docs.py` catalog path → `instruments/<vendor>/<model>.yaml` plus an `assets/` row (regenerate); `examples/06-station-catalog/README.md` and `scripts/fmt_yaml.py` `catalog/` → `instruments/`; the 404 text "Catalog entry not found" → "Instrument definition not found" (and its test). Grep `src scripts examples` for each old phrase after the change.
- **Run:** `timeout 300 uv run python scripts/generate_reference_docs.py --all`; `timeout 300 uv run pytest tests/test_cli tests/test_api tests/test_init.py tests/test_ai_surfaces_accuracy -q`.

### N-6 · Phase gate — haiku
- **Steps:** G-1 chunks for `tests/test_config`, `test_parts`, `test_catalog`,
  `test_fixtures`, `test_instruments`, `test_matching`, `test_cli`, `test_api`,
  `test_ui`, `test_init.py`, `test_schemas.py`, `test_ai_surfaces_accuracy.py`,
  `test_server_contract.py`, the N extra chunks (`tests/test_execution`,
  `tests/test_data`, `tests/test_e2e`, top-level `tests/test_*.py`), the
  examples chapters.
- **Done when:** all green and §18 is signed for N.
- **STOP if:** any chunk fails.

---

## 9. Phase D — Data epoch

The whole at-rest and event vocabulary moves once (Y52: no older data is kept,
no read adapter, next pre-1.0 epoch). Every renamed, removed and new field of
before/after §2.10 and §4 lands here. Later phases only *fill* fields that this
phase adds as nullable; they never change a schema. Each card has a server
pair (§17) and follows §4.3.

**D-1 … D-6 are one commit.** The cards run in order in the build worktree, but
the coordinator commits D-1 … D-6 together (with S-2 and S-3) after D-6, so the
data directory never holds new-shape files under the old `0.1` stamp, and
DuckDB's `union_by_name` (which null-fills renamed nested fields without
error) never reads a mix. Before the Run line of every D card run
`timeout 300 uv run testerkit daemon stop --all` in the build worktree. The
golden-corpus test (`tests/test_data/test_golden_corpus.py`) is expected red in
D-1 … D-5 and is left out of their Run lines; D-6 makes it green.

**Rename table for D-1 … D-5** (old → new; "—" = removed; "+" = new, nullable):

| Where | Old → New | Row |
|---|---|---|
| run columns, `RunStarted`, `SessionStarted` | `part_id` → `part_definition`; `station_id` → `station_definition`; `fixture_id` → `fixture_definition`; `station_type` → — | Y64, Y113 |
| run columns, `RunStarted` | + `station_serial_number`, `fixture_serial_number`, `station_manufacturer`, `station_model`, `fixture_manufacturer`, `fixture_model`, `sequence_id`, `profile_id`, `uut_identity_source` | Y45, Y64, Y66, Y36, Y108 |
| step columns | `step_node_id` → `step_target`; + `step_type`; `step_module`, `step_file`, `step_class`, `step_function` → — | Y76 |
| `StepStarted`, `StepEnded` | `node_id`, `file`, `module`, `class_name`, `function` → —; + `step_type`, `step_target` | Y113 |
| measurement struct, `MeasurementRecorded` | `characteristic_id` → `characteristic`; `instrument_name` → `instrument_role`; `instrument_resource` → — | Y77, Y52, Y58 |
| `instruments[]` entry | `name` → `role`; `id` → `definition`; `resource` → `resource_name`; + `identity_source`, `cal_source`, `connected` | Y52, Y60, Y57, Y108, Y109, Y115 |
| `InstrumentConnected` | `instrument_id` → `definition`; `resource` → `resource_name`; `serial` → `serial_number` | Y52, Y57, Y60, Y113 |
| `InstrumentDisconnected`, `CalibrationWarning` | `instrument_id` → `role`, `definition`, `serial_number` | Y113 |
| `InstrumentReserved`, `InstrumentReleased` | `instrument_id` → `role`; `resource` → `resource_name` | Y125 |
| `InstrumentSet`, `InstrumentConfigure` | `resource` → `resource_name` | Y125 |
| `ChannelStarted` | `resource` → `instrument_resource_name`; `method` → `source_method` | Y102 |
| `ChannelDescriptor` | `resource` → `instrument_resource_name` | Y102 |

Kept unchanged: every other column and field, including `step_name`,
`step_path`, `step_index`, `step_retry`, `step_markers`, `uut_*`, `part_name`,
`part_revision`, `station_name`, `station_hostname`, `station_location`,
`machine_id`, `operator_id`, `operator_name`, `test_phase`, `spec_ref`,
`limit_*`, `uut_pin`, `fixture_connection`, `instrument_channel`, `protocol`,
`driver`, `mocked`, `cal_*`.

### D-1 · Run columns and run/session start events — sonnet
- **Goal:** run rows of the table above (Y64, Y66, Y36, Y45, Y108, Y113).
- **Files:** `src/testerkit/data/events.py` (`RunStarted`, `SessionStarted`),
  `data/models.py`, `data/schemas.py` (`RUN_ROW_SCHEMA`),
  `data/backends/_row_helpers.py`, `data/backends/_event_accumulator.py`,
  `data/backends/parquet.py`, `data/_runs_duckdb_daemon.py`, `data/live_rows.py`,
  `data/read_models.py`, `data/run_projection.py`, `data/run_store.py`,
  `data/_event_reader.py`, `data/_accumulator_pool.py`,
  `src/testerkit/analysis/runs_query.py`, `execution/metadata.py`,
  `execution/run_scope.py`, `execution/session_scope.py`,
  `pytest_plugin/__init__.py` (`_build_run_metadata`, `_emit_run_start_events`).
  Find every site with
  `timeout 300 grep -rnw "part_id\|station_id\|fixture_id\|station_type" src/testerkit/data src/testerkit/analysis src/testerkit/execution src/testerkit/pytest_plugin`.
- **Steps:** rename the three columns and event fields; remove `station_type`
  from the data path (the *config* key `station_type` is untouched until L1-3);
  add the nine new nullable columns and event fields in schema order next to
  their kind. Fill `profile_id` now from the active profile name
  (`get_active_profile_name()`); the other eight stay null until the card that
  owns them (L1-4, L2-3, L3a-3, L6-5, L6-6).
- **Do not:** rename `station_name`, `station_hostname`, `uut_*`; keep an old
  column beside a new one.
- **Tests:** update `tests/test_data`, `tests/test_runs_query`,
  `tests/test_read_models.py`, `tests/test_schemas.py`; add one test that a run
  made with `--test-profile` reads back `profile_id` through `RunsQuery`.
- **Run:** `timeout 300 uv run pytest tests/test_schemas.py tests/test_read_models.py tests/test_runs_query tests/test_conventions.py -q`, then the G-1 chunk(s) for `tests/test_data`.
- **Done when:** the grep above (it searches `data`, `analysis`, `execution`
  and `pytest_plugin`; `models/` is not searched) returns only config-side hits
  in `execution/profiles.py`, `execution/sites.py` and `pytest_plugin/helpers.py`.
- **Server pair:** S-2.
- **STOP if:** a run column is read by name somewhere the grep did not show
  (dynamic SQL built from a list) — report the list.

### D-2 · Step columns and step events — sonnet
- **Goal:** step rows of the table (Y76, Y113, Y134 (3), (4)); the join key from G-3.
- **Files:** `data/events.py` (`StepStarted`, `StepEnded`, `VectorStarted`,
  `VectorEnded`, `StepsDiscovered`), `data/models.py`,
  `data/schemas.py`, `data/backends/_row_helpers.py`,
  `data/backends/_event_accumulator.py`, `data/backends/parquet.py`,
  `data/read_models.py`, `data/_runs_duckdb_daemon.py`, `data/live_rows.py`,
  `analysis/steps_query.py`, `execution/run_scope.py`, `execution/harness.py`,
  `pytest_plugin/hooks.py` (`_extract_code_identity`, `_build_collected_items`,
  `_find_step_for_nodeid`).
- **Steps:**
  1. Columns: `step_node_id` → `step_target`; add `step_type`; drop the four
     code-identity columns.
  2. Values for today's runs (no sequences yet): a test function's row has
     `step_type = "test"` and `step_target` = its pytest node id (before/after
     §4.2). A test class's own group row has `step_type = "sequence"` and
     `step_target` = the class's node id (Y134 (4), Y13, Y76).
  3. `StepStarted` / `StepEnded`: drop the five code-identity fields, add
     `step_type`, `step_target`.
  3a. `VectorStarted` / `VectorEnded`: `node_id` → `step_target`; the
     code-identity fields are dropped, none added. `StepsDiscovered.items`:
     each item's keys follow Y113 the same way — `step_target` replaces
     `node_id`; `file`, `module`, `class_name`, `function` are dropped
     (Y134 (3)); the other item keys (name, path, markers) are unchanged.
  4. Internal joins that used `node_id` use the key G-3 reported. The unique
     key `(step_path, step_retry, vector_outer_index)` does not change.
- **Do not:** change `step_name` / `step_path` values for plain pytest runs.
- **Tests:** update `tests/test_steps_query`, `tests/test_execution/test_class_step_containers.py`,
  `test_class_keying.py`, `test_vector_step_index_emit.py`, `test_outcome_cascade.py`;
  add: a parametrized test and a retried test still roll up exactly as before.
- **Run:** `timeout 300 uv run pytest tests/test_steps_query tests/test_execution/test_class_step_containers.py tests/test_execution/test_class_keying.py tests/test_execution/test_vector_step_index_emit.py tests/test_execution/test_outcome_cascade.py tests/test_conventions.py -q`
- **Done when:** `timeout 300 grep -rn "step_node_id\|step_module\|step_file\|step_class\|step_function" src/testerkit` returns nothing; a test class's group row reads `step_type == "sequence"` and the class node id; `VectorStarted` / `VectorEnded` / `StepsDiscovered` items carry `step_target` and no `node_id`.
- **Server pair:** S-2. **Depends on:** G-3's join-key table (the spike need not have passed all three criteria).
- **STOP if:** dropping `node_id` from the step events breaks not-started-step
  detection or retry rollup and the G-3 key does not cover it.

### D-3 · Measurement fields — sonnet
- **Goal:** measurement rows of the table (Y77, Y52, Y58).
- **Files:** `data/events.py` (`MeasurementRecorded`), `data/models.py`,
  `data/schemas.py` (`_MEASUREMENT_STRUCT`), `data/backends/_row_helpers.py`
  (`MEASUREMENT_STRUCT_FIELDS`), `data/measurement_projection.py`,
  `data/read_models.py`, `data/_runs_duckdb_daemon.py`, `data/live_rows.py`,
  `analysis/measurements_query.py`, `analysis/measurement_facets.py`,
  `execution/verify.py`, `execution/harness.py`, `execution/run_scope.py`,
  `execution/connections.py`, `execution/limits.py`; `models/test_config.py`
  (`Limit.characteristic_id` → `characteristic`; on `MeasurementLimitConfig`
  delete `characteristic_id`, keep `characteristic`).
- **Steps:** rename the two fields, drop `instrument_resource`. A reader that
  needs the resource name reads `instruments[role].resource_name` (D-4).
- **Do not:** rename `spec_ref`, `uut_pin`, `fixture_connection`, `instrument_channel`.
- **Tests:** update `tests/test_measurements_query`, `tests/test_execution/test_verify_cascade.py`,
  `test_connections_resolution.py`, `test_limits.py`; add: a measurement taken
  through a fixture connection reads back `instrument_role` and the run's
  `instruments[]` entry for that role holds the resource name.
- **Run:** `timeout 300 uv run pytest tests/test_measurements_query tests/test_execution/test_verify_cascade.py tests/test_execution/test_connections_resolution.py tests/test_execution/test_limits.py tests/test_conventions.py -q`
- **Done when:** `timeout 300 grep -rnw "characteristic_id\|instrument_name\|instrument_resource" src/testerkit` returns nothing.
- **Server pair:** S-2.
- **STOP if:** a YAML file uses the limit key `characteristic_id` — list them
  and change them to `characteristic` in this card.

### D-4 · Instrument entry and instrument events; one entry per role — sonnet
- **Goal:** instrument rows of the table (Y52, Y57, Y60, Y115, Y125) and Y42
  (one entry per role, each field takes its latest non-empty value).
- **Files:** `data/events.py` (the eight instrument events), `data/schemas.py`
  (`_INSTRUMENT_STRUCT`), `data/backends/_row_helpers.py`
  (`INSTRUMENT_STRUCT_FIELDS`), `data/backends/_event_accumulator.py`,
  `data/_runs_duckdb_daemon.py`, `data/live_rows.py`, `data/read_models.py`,
  `execution/instrument_events.py`, `instruments/pool.py` (`_emit_connected`,
  reservation events), `instruments/loader.py`, `instruments/lifecycle.py`,
  `instruments/observer.py`, `instruments/route_manager.py`.
- **Steps:**
  1. Rename fields per the table. `definition` holds the role's definition id
     (today's `catalog_ref`), null when the role has none — it no longer
     repeats the role.
  2. Projection: both `InstrumentConnected` events for a role (run start and
     connect) fold into one entry; for each field the latest non-empty value
     wins. `connected` is `false` after the run-start event and `true` after
     the connect event.
  3. Add `identity_source` and `cal_source` as nullable strings; they are
     filled in L6-4.
- **Do not:** remove either `InstrumentConnected` emission (both stay in the
  log, Y42); add an `asset_id` (Y43).
- **Tests:** a two-role run has exactly two `instruments[]` entries (today
  four); a run stopped before connect keeps both entries with
  `connected == false`; a field present only in the run-start event survives
  the connect event.
- **Run:** `timeout 300 uv run pytest tests/test_instruments tests/test_data -q -k "instrument"`, then `tests/test_conventions.py tests/test_read_models.py`.
- **Done when:** the three tests pass and the in-flight and materialized
  instrument tables carry the same columns.
- **Server pair:** S-2.
- **STOP if:** the in-flight (live) projection cannot apply "latest non-empty
  per field" the same way the at-rest one does.

### D-5 · Channel fields — haiku
- **Goal:** Y102, Y134 (2).
- **Files:** `data/events.py` (`ChannelStarted`), `data/channels/models.py`
  (`ChannelDescriptor`), `data/files/models.py` (`FileArtifactMetadata`),
  the files store and its readers
  (`timeout 300 grep -rn "\.resource\b\|\"resource\"" src/testerkit/data/files src/testerkit/files* src/testerkit/ui/pages/files src/testerkit/mcp/tools.py`),
  every reader found by
  `timeout 300 grep -rn "\.resource\b\|\"resource\"\|\.method\b" src/testerkit/data/channels src/testerkit/data/live_channels.py src/testerkit/channels.py src/testerkit/ui/pages/channels src/testerkit/mcp/tools.py`.
- **Steps:** `ChannelStarted.resource` and `ChannelDescriptor.resource` →
  `instrument_resource_name`; `ChannelStarted.method` → `source_method`. Null
  for channels with no instrument source. `FileArtifactMetadata.resource`
  (beside `instrument_role`) → `instrument_resource_name`, same shape and
  rule as channels (Y134 (2)).
- **Do not:** touch `InstrumentConfigure.method` (a different field).
- **Run:** `timeout 300 uv run pytest tests/test_data -q -k "channel"`, `tests/test_conventions.py`.
- **Done when:** channel and file-artifact tests pass and the channels UI page shows the value under the new name; `timeout 300 grep -rn "\.resource\b" src/testerkit/data/channels src/testerkit/data/files` returns nothing.
- **Server pair:** S-3.
- **STOP if:** the channel `.arrow` file stores the descriptor under a fixed
  key name that old readers of the same epoch would need.

### D-6 · Epoch bump — sonnet
- **Goal:** Y52 ("the schema stamp moves to the next pre-1.0 epoch"; no older data kept).
- **Files:** `src/testerkit/data/schema_versions.py`;
  the daemon identity checks (`src/testerkit/data/_daemon_lifecycle.py` lines
  300–311; `data/runs_duckdb_manager.py` lines 47–58; `data/duckdb_manager.py`
  lines 41–50; the channels and files daemon managers found with
  `timeout 300 grep -rn "_daemon_lifecycle" src/testerkit/data`);
  `tests/test_data/test_golden_corpus.py`, `tests/test_data/golden/schema_v0_2/` (create),
  `tests/test_data/golden/schema_v0_1/` (kept as is),
  `tests/test_data/test_daemon_respawn_on_epoch.py` (create),
  `tests/test_data/` (the schema-version tests);
  `docs/reference/data/parquet-schema.md`, `events-schema.md`, `channels-schema.md` (via D-10).
  Reference: `docs/_internal/explorations/pre-1.0-epoch-strategy.md` (each epoch
  bump freezes a new `golden/schema_v<epoch>/` and keeps the old one as the
  real refusal input).
- **Steps:**
  1. Set `CURRENT_SCHEMA_VERSION` to `"0.2"` for `RUNS`,
     `EVENT_CATALOG`, `CHANNELS` and `FILES` (the file record's `resource` field
     was renamed in D-5, Y134 (2); a changed shape moves the stamp, Y52 ‡).
     `EVENTS_ENVELOPE` stays `"0.1"` (its shape did not change).
     `_LEGACY_READABLE` stays empty.
  2. **Golden corpus.** Keep `golden/schema_v0_1/` and its dispatch test
     unchanged in content; they are now the real input to the "refused cleanly"
     tests (the 0.1 bytes are read from the corpus folder, never copied into
     the canonical data dir). Freeze `golden/schema_v0_2/` from a fresh run
     (runs parquet, event log, channel file, file record) the way the
     strategy doc describes. Update `test_golden_corpus.py`: the 0.2 corpus
     asserts `set(golden columns) <= RUN_ROW_SCHEMA`, stamp `0.2`, dispatch and
     a valid `FileArtifactMetadata` with `instrument_resource_name`; the 0.1
     corpus asserts each file is refused with the existing "unsupported schema
     version" path.
  3. **Every daemon is replaced across the bump.** The runs and events daemons
     respawn on a projection fingerprint; confirm that fingerprint includes the
     schema stamp. The channels and files daemons are reused whenever the
     running version is greater than or equal to ours, and the package version
     does not change between N and L9, so a daemon started before the bump
     would keep serving the old shape. Make their identity include the stamp
     the same way (a fingerprint compared on reuse, or the ratchet value
     raised) so a daemon from before the bump is stopped and replaced.
- **Tests:** a `0.1`-stamped runs parquet, event log and channel file from the
  golden corpus are each refused with the existing "unsupported schema version"
  path and do not crash the daemon (where a daemon must see the file, place one
  frozen file under a `uuid4` name in the project data dir and unlink it in the
  test's teardown); a fresh run writes `0.2`; the derived index
  opens under a new fingerprint file and the old index file is left alone;
  `test_daemon_respawn_on_epoch.py` calls each manager's reuse decision with the
  pre-bump identity and asserts "replace" (no extra daemon is spawned).
- **Run:** `timeout 300 uv run pytest tests/test_data/test_golden_corpus.py tests/test_data/test_schema_dispatch.py tests/test_data/test_daemon_respawn_on_epoch.py -q`, then `timeout 300 uv run pytest tests/test_data -q -k "schema_version or epoch or index"`
- **Done when:** the tests pass; the golden-corpus test is green; the
  respawn test shows a daemon whose identity predates the bump is replaced — and,
  with a daemon left running from the commit before D-1, the first
  `testerkit` command after D-6 replaces it (record this in the report).
- **Server pair:** S-2 (`EXPECTED_SCHEMA_VERSION` is imported, so it follows).
- **STOP if:** an old-epoch artifact crashes a daemon instead of being refused.

### D-7 · First / latest key — sonnet
- **Goal:** Y83, Y29: `(uut_part_number, uut_serial_number, test_phase, sequence_id)`.
- **Files:** `src/testerkit/analysis/measurements_query.py` (lines 493, 501,
  634, 642), `analysis/metrics.py` and any other first/latest partition
  (`timeout 300 grep -rn "PARTITION BY" src/testerkit/analysis src/testerkit/data`);
  the UI views that show first/latest (`ui/pages/uuts`, `ui/pages/metrics_page.py`).
- **Steps:** replace both partitions with the four-column key. A null
  `sequence_id` is its own group. The UI views that show first/latest group by
  sequence (a `sequence_id` column); no new filter is added (no row states one).
- **Do not:** keep station in the key; add a "sequence" page.
- **Tests:** a later run of another sequence does not replace an earlier
  sequence's result; a bare run (null `sequence_id`) does not hide a sequenced
  run; a retest on another station is a retest, not a second first-pass. (Set
  `sequence_id` directly on the emitted `RunStarted` in the test — `--sequence`
  does not exist yet.)
- **Run:** `timeout 300 uv run pytest tests/test_measurements_query tests/test_yield -q`
- **Done when:** the three tests pass.
- **Server pair:** S-2 (`metric_views.py`, `query_service.py` mirror the key).
- **STOP if:** more first/latest views exist than the two named — list them
  and apply the same key.

### D-8 · Readers: UI, exporters, reports, MCP, HTTP, client — sonnet
- **Goal:** every reader uses the new names (Y87).
- **Files:** found by
  `timeout 300 grep -rlw "part_id\|station_id\|fixture_id\|station_type\|characteristic_id\|instrument_name\|instrument_resource\|step_node_id" src/testerkit/ui src/testerkit/data/exporters src/testerkit/reports src/testerkit/grafana src/testerkit/mcp src/testerkit/api src/testerkit/client.py src/testerkit/connect.py src/testerkit/cli`.
- **Steps:** apply the rename table to each reader of *run data*. Config-side
  uses of the same words (a station file's id, `LaunchRequest.station_id`, a
  fixture's `part_id` key) are not run data: leave them for their level card.
  Column headers in tables follow before/after §5 words ("definition",
  "serial number").
  The Python results API writes run data, so it follows the column (§5.5):
  `TesterKitClient.start_run(station_id=…)` (`client.py` lines 287, 304,
  396–423; `connect.py` line 147) becomes `station_definition=…`; passing
  `station_id` raises an error naming `station_definition`. Add both cases to
  `tests/test_client.py`.
- **Do not:** change a page's layout; rename a route path.
- **Run:** `timeout 300 uv run pyright`; `timeout 300 uv run pytest tests/test_ui tests/test_api tests/test_exporters.py tests/test_reports.py tests/test_client.py -q`;
  `timeout 300 uv run python scripts/generate_reference_docs.py --all`.
- **Done when:** the tests pass, `start_run` accepts `station_definition` and
  rejects `station_id` with the named error, and each remaining grep hit is
  listed in the report with "config-side, card <id>".
- **Server pair:** none.
- **STOP if:** you cannot tell whether a hit is run data or config.

### D-9 · Examples, scripts and skills that read data — haiku
- **Files:** `examples/scripts/demo_queries.sql`, `examples/scripts/query_results.py`,
  `examples/scripts/demo_duckdb.py`, `examples/11-querying-data/scripts/`,
  `examples/07-profiles/scripts/`, `scripts/seed-demo-data.py`;
  `src/testerkit/skills/testerkit-data/SKILL.md`, `testerkit-analysis/SKILL.md`,
  `testerkit-debug/SKILL.md`; `evals/` tasks that name a column.
- **Steps:** apply the rename table.
- **Run:** `timeout 300 uv run pytest tests/test_e2e/test_example_scripts.py -q -o addopts=""`; `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py -q`
- **Done when:** both pass.
- **STOP if:** an example query has no equivalent after `instrument_resource` was removed.

### D-10 · Docs for N and D — sonnet (docs-writer), generated part haiku
- **Generated:** `timeout 300 uv run python scripts/generate_reference_docs.py --all`.
- **Hand-written reference (rewrite, one at a time):**
  `docs/reference/data/parquet-schema.md`, `events-schema.md`,
  `channels-schema.md`, `outputs.md`, `docs/concepts/execution/step-hierarchy.md`,
  `step-manifest.md`, `docs/concepts/data/event-log.md`.
- **Token sweep (one page at a time, `audit-accuracy` after each):** every
  other user page that names a folder, command, class, column or event field
  changed in N or D — list with
  `timeout 300 grep -rlw "catalog/\|testerkit catalog\|testerkit instrument\|part_id\|station_id\|fixture_id\|station_type\|characteristic_id\|instrument_name\|instrument_resource\|step_node_id" docs --include=*.md`
  minus `docs/_internal/`. Replace only those tokens; a page a level phase
  rewrites later (ownership table, §16) still gets the token fix now.
- **Also:** `README.md`, `examples/README.md`, `CONTRIBUTING.md` where they name `catalog/`.
- **Do not:** restructure a page; describe features of later phases.
- **Done when:** no run-data token remains in user docs (config-side names
  that still exist in code — `station_type` / `station_types` keys, fixture
  `part_id`, `testerkit_match` params, REST path params, `connect` / store
  getter params — stay, each listed with its owning level card in
  `D-progress.md`); each touched page has an audit report with 0 critical; the
  drift check passes.
  This card starts after D-9 is committed and runs alone (§4.4: docs cards are
  serial); no L0 card starts until it is committed.
- **If** `CLAUDE.md` needs the same token fix, **then** report the lines and
  leave it; the owner edits `CLAUDE.md`.

### D-12 · Phase-D review fixes: correctness — sonnet
- **Goal:** phase-D reviews 2026-11-27 (`.tmp/config-build/review-D-conformance.md`, `review-D-quality.md`); Y52, Y102, Y115, Y42, Y144.
- **Steps:**
  1. **Old-epoch readers refuse, not crash or mix (Y52):** `testerkit data promote` checks the stamp and refuses a 0.1 file with a clear message (no `ArrowInvalid`); Grafana reads only current-stamp files (no `union_by_name` mix). Reuse the existing stamp check — no second implementation.
  2. **Event envelope epoch (D-6 correction):** `TYPED_PAYLOAD_COLUMNS` changed in D-1 (`station_id`/`fixture_id` → `*_definition`), so `EVENTS_ENVELOPE` goes to `"0.2"`; drop the dead `node_id` / `instrument_id` typed columns; promote `step_target`, `definition`, `resource_name` where the old ones were. Old envelope files are refused like the other stores. (Replaces the D-10 ROADMAP "events envelope epoch" row — remove that row.)
  3. **Null, not empty (Y102, D-5):** `instrument_resource_name` is `None` when there is no instrument source in `ChannelDescriptor`, `FileArtifactMetadata` and `LiveChannelDescriptor`.
  4. **Outcome strings:** `_step_outcome_of` handles a step outcome that is not an `Outcome` value (e.g. pytest `xfail`) without raising — pass it through the way it was before d9a2fb33, ranked below FAILED.
  5. **HDF5 exporter:** one group per role (fold like D-4), no duplicate `create_group`.
  6. **Batch save path:** `build_run_metadata(TestRun)` sets `profile_id` from `TestRun.profile` (same value the event path writes).
  7. **Metrics Assets tab:** query `fixture.instrument_connected` / `fixture.instrument_disconnected` (the real types) and count only `connected=True` emissions.
  8. **Instrument fold field list** is derived from the instrument struct fields and the event's fields, not a hand list, so later fields (L6-4) are carried.
  9. **HTTP / MCP `InstrumentView`** exposes `connected`, `identity_source`, `cal_source` (Y144: the view is the model).
  10. **CHANGELOG:** a data-epoch 0.2 entry — what was renamed, that 0.1 data is refused (not migrated, Y52), and where the daemon logs the refusal.
- **Tests:** one per step (0.1 file → `data promote` refuses with the message; Grafana skips 0.1; envelope 0.1 events refused; `instrument_resource_name` null; xfail step survives projection; HDF5 two-event role → one group; batch save `profile_id`; Assets tab counts; fold carries a new field; `InstrumentView.connected`).
- **Server (S-2/S-3 follow-up, same card):** refuse 0.1 for files, events and channels the way runs are refused; `runs_backend` imports `RUNS_COLUMNS` instead of restating it; `firestore_serving._RUN_RESPONSE_FIELDS` gains the missing station-time fields (or derives from testerkit). Server tests for each.
- **STOP if:** a step needs a choice not written here.

### D-13 · Phase-D review fixes: tests and golden corpus — sonnet
- **Goal:** reviews (conformance D4, quality Q8, Q9); D-6.
- **Steps:** freeze the 0.2 golden runs, events, channels and files from a REAL run of an example chapter (measurements, instruments, steps, vectors present — not all-NULL); the drift check compares nested struct field names (measurement, instrument, IO structs) and event payload keys, not only top-level columns; replace the respawn test with one that fails when the events daemon's fingerprint does not fork on the event-catalog stamp; record which 0.1 goldens are frozen vs generated.
- **Run:** golden corpus + drift tests; the D-11 chunks touched.

### D-14 · D-10 doc pages audited — audit-accuracy (batches) + docs-writer fixes
- **Goal:** rule 15 / §18 line 8: every page D-10 changed gets an independent accuracy audit (the six rewritten pages are done, 0 critical). Batch the ~45 swept pages, one report per page, saved to `.tmp/page-audits/`; any critical → fix that page → re-audit, per page.

### D-11 · Phase gate — haiku
- **Steps:** G-1 chunks for `tests/test_data`, `test_runs_query`,
  `test_steps_query`, `test_measurements_query`, `test_yield`, `test_execution`,
  `test_instruments`, `test_ui`, `test_api`, `test_exporters.py`,
  `test_reports.py`, `test_read_models.py`, `test_conventions.py`,
  `test_server_contract.py`, `test_golden_corpus.py`, examples chapters; in
  the server worktree `timeout 300 uv run pytest -q` in the chunks S-0
  recorded (blocked until the server repository is repaired, §4.3).
- **Done when:** all green on both repos; §18 signed for D.
- **STOP if:** any chunk fails.

---

## 10. Phase L0 — One pytest test

After this phase: `testerkit init --tier bringup`, then `pytest`, passes on any
machine and the first-test docs describe exactly that.

### L0-1 · `init --tier bringup` — sonnet
- **Goal:** Y85 (bringup), Y80 (`--operator` help), design §7.14.
- **Files:** `src/testerkit/init.py` (`_create_bringup_files`, the bringup
  branches of `init_project`), `src/testerkit/cli/project.py` (the `--tier`
  help text), `src/testerkit/pytest_plugin/hooks.py` (line 1100),
  `tests/test_init.py`.
- **Steps:** bringup writes `tests/test_example.py` (one test with inline
  `@pytest.mark.testerkit_limits(...)`), `tests/conftest.py` with the mock
  `dmm` / `psu` fixtures as today, and `testerkit.yaml` with `name:` and
  `mock_instruments: true` and `data_dir: data` (Y140: first runs stay in
  `<project>/data/`; `testerkit data promote` moves them to the global store
  later). It writes no `tests/test_smoke.py` and no sidecar YAML. `--operator` help reads "Operator id (badge or login)". The `--tier`
  help describes the three tiers in the design's words (bringup: one test, mock
  fixtures; bench: + station, part, fixture, sequence; factory: + profiles and
  phase policy).
- **Do not:** change the bench or factory tier (L1-6, L2-8, L3a-11, L4-5, L7-7, L8-7);
  they already write `data_dir: data` (`init.py` lines 234–247).
- **Tests:** `tests/test_init.py` — a fresh bringup scaffold contains exactly
  the listed files. `tests/test_e2e/test_init_tiers.py` (create) — scaffold a
  tier, then run `pytest` in it as a subprocess the way
  `tests/test_e2e/test_examples.py` runs a chapter; exit code 0, and the run's
  files appear under `<scaffold>/data/` (the scaffold's own `data_dir`, so
  nothing reaches the global store). Later `init` cards add their tier's case
  to this file; every tier's scaffold carries `data_dir: data`.
- **Run:** `timeout 300 uv run pytest tests/test_init.py -q`;
  `timeout 300 uv run pytest tests/test_e2e/test_init_tiers.py -q -o addopts=""`
- **Done when:** both tests pass; a fresh bringup scaffold's `testerkit.yaml`
  has `data_dir: data`.
- **Server pair:** none. **Depends on:** D.
- **STOP if:** the bringup test cannot pass without a sidecar (a limit only the sidecar supplied).

### L0-2 · Examples 01–03 — haiku
- **Files:** `examples/01-vanilla`, `examples/02-verify`, `examples/03-inline-limits` (READMEs and `testerkit.yaml`).
- **Steps:** run each chapter; fix only what phases F–D made wrong in a README
  (command names, column names). No code change is expected.
- **Run:** `timeout 300 uv run pytest tests/test_e2e/test_examples.py -q -o addopts="" -k "01 or 02 or 03"`
- **Done when:** the three chapters pass.
- **STOP if:** a chapter fails — report; do not change the example's test code.

### L0-3 · First-test docs — sonnet (docs-writer)
- **Pages (one at a time, audit each):** `docs/tutorial/quickstart.md`,
  `docs/tutorial/01-first-test.md`, `02-mock-instruments.md`,
  `03-fixtures.md`, `04-limits.md`, `docs/tutorial/index.md`,
  `docs/concepts/overview/tiers.md` (the progression: one test → roles and a
  station → a part → a sequence → fixture wiring → instrument definitions →
  assets → profiles → phases → server; each step is opt-in, P4),
  `docs/overview.md`, the "getting started" part of `README.md`.
- **Content rule:** limits at this level are inline markers or the `limit=`
  argument. Do not present sidecars. Links to later levels' pages are added by
  those levels' docs cards.
- **Done when:** each page has 0 critical findings.
- **STOP if:** a page needs a feature that lands in a later phase to make sense.

### L0-4 · Skills front door — sonnet
- **Files:** `src/testerkit/skills/testerkit-tests/SKILL.md`,
  `testerkit-mocks/SKILL.md`, `testerkit-interactive/SKILL.md`,
  `templates/project-instructions.md`; `evals/golden/r0_verify`.
- **Steps:** the simplest path in each skill is one test with inline limits and
  mock fixtures; remove sidecar-first advice (a sequence replaces it in L3a-12).
  Cite only doc paths that exist.
- **Run:** `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py -q`
- **Done when:** the test passes.
- **If** the accuracy test's dead-token list needs a new entry, **then** add it
  and say so in the report.

---

## 11. Phase L1 — Roles and a station

After this phase: a project with one station file runs with role-named
arguments; the station is chosen by rule and announced.

### L0-5 · Phase-L0 review fixes — sonnet
- **Goal:** L0 reviews 2026-11-27 (`.tmp/config-build/review-L0-conformance.md`, `review-L0-quality.md`, the L0 page audit); Y80, Y85, Y140; CLAUDE.md folder convention (`drivers/` for driver code).
- **Code (`init.py`, `cli/project.py`, `tests/test_e2e/test_init_tiers.py`):**
  1. `init` no longer counts the `.vscode/` it just wrote as a detected AI tool: detect before writing (or ignore its own files), so a fresh `init` asks no AI question unless a tool was really there; test it.
  2. `--tier` help and the init docstrings say what each tier writes TODAY (bench: station, part, fixture, swept example; factory: the bare scaffold — profiles and phases arrive in L7/L8); no "Tier 0/1 … Graduate to Tier 2" wording in generated files.
  3. Generated README and `.gitignore` text match the tier: the `data/` line only where `testerkit.yaml` has `data_dir: data`; the folder table lists only folders that tier creates.
  4. `test_init_tiers.py`: docstring true (no "every tier has data_dir"), assert nothing reached the global store, reuse the shared scratch-daemon stop helper from `tests/conftest.py` (with its liveness check) instead of a copy.
- **Docs (each page then re-audited, per page):** tutorial 02 — the conftest listing keeps `psu`, and the driver class lives in `drivers/` (the documented folder) imported by the conftest; tutorial 03 — the "scaffold provides `psu` and `dmm`" line matches step 2, parametrize values are recorded without `context`; tutorial 04 — `measure` always records `done` (a passed limit is stored, not checked), ABORTED / TERMINATED meanings; `tiers.md` — `data_dir: data` only for bringup and bench, `data promote` skips starter-marked runs unless `--include-starter`; README — 13 chapters, real `data/runs/runs/<date>/` path; overview — 19 MCP tools, real `execution/` contents, sidecar loader in `execution/`; index — fixture count; `docs/concepts/overview/index.md` — no "Tier 0→4" ladder; quickstart — note `git init`, UTC date folder. Skills: `testerkit-tests` bare `limits:` block → say where it lives (sidecar until L3a, or inline marker); `testerkit-mocks` cascade says inline → sidecar → profile until L3a.
- **Run:** `timeout 300 uv run pytest tests/test_init.py tests/test_e2e/test_init_tiers.py -q -o addopts=""` + per-page re-audit.

### L1-1 · Station definition keys — sonnet
- **Goal:** Y57 (`resource_name`), Y60 (`definition`), Y39/Y61 (optional
  `serial_number` pin), Y105 (role `channels` retired, `description` kept),
  Y104 (`supported_phases` retired), Y103 (no `name:` inside a role entry).
- **Files:** `src/testerkit/models/station.py` (`StationInstrumentConfig`,
  `StationDefinition`); every reader of `.resource` / `.catalog_ref` on a role
  (`timeout 300 grep -rn "catalog_ref\|\.resource\b\|\"resource\"" src/testerkit/instruments src/testerkit/execution src/testerkit/pytest_plugin src/testerkit/ui src/testerkit/matching src/testerkit/mcp src/testerkit/cli src/testerkit/store.py`),
  including the internal `InstrumentRecord` fields and error texts (Y102:
  internal models follow the sweep); `ui/pages/stations/*`;
  `tests/test_config/test_models.py`, `tests/test_instruments/`.
- **Steps:** role entry: `resource` → `resource_name`; `catalog_ref` →
  `definition`; add `serial_number: str | None`; delete `channels`. Station:
  delete `supported_phases`. `extra="forbid"` on both models with a
  `model_validator(mode="before")` that turns each old key into a `ConfigError`
  naming the new key (`resource` → `resource_name`, `catalog_ref` →
  `definition`, `channels` → "fixture connection `instrument_channel`",
  `supported_phases` → "profile `stations:` / fixture `stations:`", `name`
  inside a role → "the key is the name").
- **Do not:** remove `hostname` / `location` yet (L6-5); make `type` optional
  yet (L5-1); enforce the `serial_number` pin yet (L5-3).
- **Tests:** each old key errors with its replacement; a role with
  `resource_name` reaches the driver unchanged; the stations UI detail page
  renders the new fields.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_models.py tests/test_instruments tests/test_ui -q -k "station or instrument"`
- **Done when:** `timeout 300 grep -rn "catalog_ref" src/testerkit` returns only `models/instrument_asset.py` and asset code (L6-1).
- **Server pair:** S-0.
- **STOP if:** `.resource` on a non-instrument object is caught by the sweep and you cannot tell them apart.

### L1-2 · One `base:` merge rule; station `base:`; station types removed — sonnet
- **Goal:** Y78 (one merge rule), Y37 / Y63 (`stations/types/`, `StationType`,
  `validate_station_against_type` go; a variant design is a station file with
  `base:`), Y56 (chains allowed, cycle = error), Y53 (`settings: dict` dies).
- **Files:** `src/testerkit/store.py` (new `merge_definition(base, variant, keyed_maps)`;
  `load_station`, `_load_with_inheritance`; delete `load_station_type`,
  `save_station_type`); `src/testerkit/models/station.py` (add `base`; delete
  `station_type`, `InstrumentConfig`, `StationType`,
  `validate_station_against_type`); `tests/test_config/test_station_compliance.py`
  (delete), `tests/test_config/test_base_merge.py` (create).
- **Steps:** `merge_definition`: for each key listed in `keyed_maps` merge by
  entry name — same name replaces the inherited entry whole, a new name adds,
  `name: null` removes (removing a name the base lacks = `ConfigError`); every
  other key (plain values, lists) replaces whole. Station keyed map:
  `instruments`. `load_station` resolves `base:` through
  `_load_with_inheritance` with it. `_MAX_INHERIT_DEPTH` stays as it is, a
  safety cap only; a cycle is the error (Y78), reported naming the chain.
- **Reuse:** `_load_with_inheritance` (depth check, cycle guard, recursion).
- **Do not:** switch parts or instrument definitions to the new rule here
  (L2-2, L5-2); use `base:` for a physical copy (Y63).
- **Tests:** replace-whole; add; `null` removes; `null` on a missing name
  errors; a three-file chain; a cycle errors naming the chain.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_base_merge.py tests/test_config tests/test_execution/test_phase_wiring.py -q`
- **Done when:** `timeout 300 grep -rn "StationType\|station_type\|stations/types" src/testerkit` returns only profile and fixture code handled in L1-3.
- **Server pair:** S-0. **Depends on:** G-6 result shown to the owner.
- **STOP if:** G-6 found an in-repo station file whose result would change.

### L1-3 · `stations:` lists on profile and fixture; the wiring check — sonnet
- **Goal:** Y90 (profile `stations: [...]`, a check not a selector, omitted =
  any, a `base:` child counts), Y69 / Y100 (fixture `stations: [...]`, omitted
  = any, `[]` = load error).
- **Files:** `src/testerkit/models/project.py` (`ProfileConfig.station_type` →
  `stations: list[str] | None`), `src/testerkit/models/test_config.py`
  (`FixtureDefinition.station_types` → `stations: list[str] | None`),
  `src/testerkit/execution/profiles.py` (`validate_phase_wiring`,
  `flatten_profile_chain`), `tests/test_execution/test_phase_wiring.py`.
- **Steps:** rewrite `validate_phase_wiring`: the chosen station definition (or
  any definition it builds on with `base:`) must appear in the profile's
  `stations:` when that list is given, and in the fixture's `stations:` when
  that list is given; otherwise `ConfigError` naming the station and the list.
  An empty list is a load error on either model. Old keys `station_type` /
  `station_types` error with the new key.
- **Do not:** make `stations:` select a station; touch other profile keys.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_phase_wiring.py tests/test_fixtures -q`
- **Done when:** tests cover listed / not listed / omitted / `[]` / `base:` child, for both profile and fixture.
- **Server pair:** S-0.
- **STOP if:** the check runs before the station is chosen.

### L1-4 · Station selection and the session lines — sonnet
- **Goal:** Y96 (station order; every choice announced; a second file never
  changes the answer silently), Y56 / Y136 (`testerkit station list` /
  `show`), Y113 (wording settled at build time).
- **Files:** `src/testerkit/pytest_plugin/helpers.py` (`find_station_file`),
  `src/testerkit/pytest_plugin/hooks.py` (`pytest_report_header`),
  `src/testerkit/cli/station.py` (the singular `station` group gains `list`
  and `show <name>`),
  `src/testerkit/execution/_state.py` (one ContextVar holding the selection
  lines, `_selection_lines_var` + `get_/add_selection_line`),
  `tests/test_pytest_plugin_helpers.py`,
  `tests/test_cli/test_station_list_show.py` (create). The HTTP reads for
  `station list|show` already exist (`GET /stations`, `GET /stations/{station_id}`).
- **Steps:**
  1. Order: `--station` → hostname match (today's behaviour, unchanged until
     L6-5) → `default_station` → the only station definition → several and
     nothing selects: `ConfigError` listing the files and the fix ‡
     (`pass --station <id>, or set default_station in testerkit.yaml`) → no
     station files: no station (the bringup case, Y85).
  2. Each kind's choice appends one line `"<kind>:  <id>   (<why>)"` ‡ — why is
     one of `--station`, `hostname <host>`, `default_station`,
     `the only station definition`. `pytest_report_header` prints the lines.
     Later cards add `part`, `fixture`, `sequence`, `profile` lines through the
     same function.
  3. `testerkit station list` prints each definition id and, for a definition
     others build on, `<id> (base of <a>, <b>)`. `station show <name>` prints
     the resolved definition (roles with `type`, `definition`, `resource_name`)
     (Y136).
  4. Fill run column `station_definition` from the chosen file.
- **Do not:** add `--station-serial` (L6-5); change `resolve_id_or_path`.
- **Superseded by Y167 (L3c-18):** a base-only station template is not selectable and not counted by "the only station definition"; a profile's `stations:` list is an error only when no station can be detected; station `name:` is optional.
- **Tests:** each step of the order; two station files and no selector errors
  listing both; zero files runs; the header shows the line; `station list`
  and `station show` output; `stations` is an unknown command.
- **Run:** `timeout 300 uv run pytest tests/test_pytest_plugin_helpers.py tests/test_cli/test_station_list_show.py tests/test_execution/test_pytest_native_plugin.py -q`
- **Done when:** the tests pass; `tests/test_cli/test_station_list_show.py` exists.
- **Server pair:** none.
- **STOP if:** multi-site child processes would print the lines once per site (they must print once per session).

### L1-5 · Station UI and API fields — sonnet
- **Files:** `src/testerkit/ui/pages/stations/` (list, detail, edit forms),
  `src/testerkit/ui/shared/services.py`, `src/testerkit/api/app.py`
  (`/stations` responses), `tests/test_ui/test_stations_provenance.py`
  (extend), `tests/test_api/test_stations_api.py` (create).
- **Steps:** the pages and responses show `definition`, `resource_name`,
  `serial_number`, `base`; they no longer show `catalog_ref`, `resource`,
  `channels`, `supported_phases`, station type. Dropdowns for `definition`
  (from `list_catalog_entries`) and `type` (from `InstrumentType`).
- **Run:** `timeout 300 uv run pytest tests/test_ui/test_stations_provenance.py tests/test_api/test_stations_api.py -q`
- **Done when:** tests pass; the page renders with a real empty state when no station exists.
- **STOP if:** a page has a station-type concept with nothing to map it to (other than `base:`).

### L1-6 · `init --tier bench`: station — sonnet
- **Goal:** Y85, Y113 (starter addopts).
- **Files:** `src/testerkit/init.py` (`_create_starter_files`), `tests/test_init.py`.
- **Steps:** bench writes `stations/starter.yaml` (no `id:`): `instruments:`
  with `psu` and `dmm`, each `type`, `definition: generic_psu` / `generic_dmm`,
  `mock: true`, and today's `mock_config`. `testerkit.yaml` has no
  `default_station`. The starter `pyproject.toml` `addopts` is
  `-v --mock-instruments` (drops `--station=…` and `--uut-serial=…`).
  `--tier factory` writes everything `--tier bench` writes (today it writes
  only the base scaffold); its own additions come in L7-7 and L8-7.
- **Superseded by Y171 (L5-1 note):** the bench scaffold copies the generic definitions it uses into `instruments/`; `definition: generic_psu` then resolves inside the project.
- **Run:** `timeout 300 uv run pytest tests/test_init.py -q`
- **Done when:** a fresh bench scaffold passes `pytest` and its header shows
  `station:  starter   (the only station definition)`.
- **STOP if:** the bench test needs a serial other than the default to pass.

### L1-7 · Examples with stations — haiku
- **Files:** `examples/06-station-catalog/stations/bench_01.yaml`,
  `examples/07-profiles/stations/bench_01.yaml`,
  `examples/07-profiles/stations/types/bench.yaml` (delete),
  `examples/07-profiles/profiles/*.yaml` (`station_type` → `stations`),
  `examples/09-instrument-streaming/stations/bench_01.yaml`,
  `examples/10-artifacts-and-byte-streams/stations/bench_01.yaml`,
  `examples/12-parallel-sites/stations/bench_dual.yaml`,
  `examples/06-station-catalog/fixtures/buck_3v3_bench.yaml`,
  `examples/07-profiles/fixtures/buck_3v3_bench.yaml`,
  `examples/12-parallel-sites/fixtures/dual_site_bench.yaml` (`station_types` → `stations` where present).
- **Steps:** apply before/after §3.5 to each file by hand.
- **Run:** the examples chapters 06, 07, 10, 12 with the G-1 command.
- **Done when:** they pass.
- **STOP if:** a file has a key before/after does not cover.

### L1-8 · Station docs and skill — sonnet (docs-writer)
- **Pages:** `docs/concepts/configuration/stations.md` (role, type, definition
  — the asset word is introduced, detail deferred to L6),
  `docs/how-to/configuration/mock-mode.md`,
  `docs/how-to/configuration/custom-drivers.md`,
  `docs/reference/operator-ui/stations.md`, the station part of
  `docs/tutorial/05-configuration.md`.
- **Skill:** `src/testerkit/skills/testerkit-stations/SKILL.md` (hand-written
  station file; `station list`). `evals/golden/stations_scaffold_bench`.
- **Run:** `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py -q`
- **Done when:** each page 0 critical; the test passes.
- **If** a page documents `station init`, **then** leave that section for
  L6-10 and say in the report that it is replaced in L6.

---

## 12. Phase L2 — A part

After this phase: limits come from a part file; the part is chosen by one
input; names and units are checked at load.

### L1-9 · Phase-L1 review fixes — sonnet
- **Goal:** L1 reviews 2026-11-27 (`.tmp/config-build/review-L1-quality.md`, the L1 page audit in the progress log, `review-L1-conformance.md` when done); Y46, Y63, Y64, Y78, Y96, Y105, Y143.
- **Code — each with a test that fails before the fix:**
  1. `testerkit station init` writes the current station format (`name`, `instruments: {role: {type, definition, resource_name, …}}`, no `id:` / `station:` / `resources:`) so the file loads; L6-10 still replaces the command with `station setup`.
  2. Station edit page keeps a `base:` child sparse (save only what the child file itself holds — never write inherited roles or empty `location`/`description`) and keeps `hostname` / `timezone`.
  3. `sites:` fixtures keep `stations:` through the per-site flatten, so the wiring check runs for every site.
  4. An error in a base file names the base file and its field path (not the child); `testerkit station list` lists every good station and shows broken files as problems (Y143), exit 0 unless asked to be strict.
  5. `--station` / `default_station` naming no file is an error naming the value and the available stations (Y96: an explicit choice that matches nothing never falls back to "none").
  6. The `stations:` wiring check runs once at session start and stops the run with one usage error (not one traceback per test).
  7. Station selection runs once per session and is stashed (one implementation; hooks, plugin and fixtures read the stash).
  8. The base-chain walk for the wiring check reads the station file's own folder (not the cwd project), so `--station <path>` into another project works.
  9. A `base:` cycle of any length is a `ConfigError` naming the chain (no "depth exceeds 5" `ValueError`).
  10. Hostname match uses loaded definitions (no raw-YAML `id:` read); a `hostname:` on a base file selects the child that inherits it only if exactly one does — otherwise the base itself is not a selectable station unless it is a complete definition. If this rule needs a choice beyond that, STOP.
  11. Remove the dead `yaml_overrides` parameter/branches (observer, observers, pymeasure channel map) left by L1-1.
  12. Station validator hint uses the dotted driver form `load_driver_class` accepts.
  13. `station_type:` on a station fails naming its replacement `base:`.
  14. A leftover `stations/types/` file gives one clear "station types were removed" error.
- **Text:** shipped AI files (`templates/project-instructions.md`, `testerkit-profiles`, `testerkit-datasheets` skills), `examples/07-profiles/pytest.ini`, `examples/06-station-catalog/README.md`, `cli/project.py` factory help + next step, `release.yml` upgrade comment — current keys and true statements.
- **Docs (each page then re-audited):** also every page / skill the conformance review lists with retired station keys (concepts/fixtures, how-to/profiles, operator-UI profiles/fixtures/designer (no Station Type tab), architecture, the ERD in reference/data/models, stream-live-channel, tutorial 09, integration/runtime/instruments, capabilities; skills testerkit-profiles, testerkit-datasheets, templates/project-instructions); the concepts/stations and configuring-stations `bench_02` examples stop using `base:` for a physical copy (Y63 — a second bench of the same design is an asset, L6); and the L1 page-audit criticals and warnings (tutorial 07 `station init` text after code fix 1 and asset files named by role; tutorial 13 stations check (true after fix 3); reference/configuration sidecar `retry: on:` quoted, `default_*` fallback; concepts/stations check timing (after fix 6); mock-mode: only the session-wide mock setting demotes the phase; configuring-stations: no part_id/part_family check; operator-ui/stations save behaviour (after fix 2) and the New-page role rule; examples/README profiles restrict, not select) plus the suggestions.

### L1-10 · UI saves and `station init` keep data — sonnet
- **Goal:** found by the L1-9 docs pass 2026-11-27; Y63, Y64, Y143; owner hard rule "no fake / hardcoded UI data".
- **Steps (failing test first for each):** (1) the fixture Edit page and the Designer save keep every field the file holds (`stations:`, `uut_resource:`, sites…), not only name/part/connections — save through the store with the loaded model, sparse for `base:` like the station page; (2) `testerkit station init` names each asset file after its role (`assets/<role>.yaml`, no mismatched `id:`) so it attaches; (3) the New-station page validates roles before creating the file — no empty station left behind on a failed role; (4) the station detail page shows no hard-coded "Online" badge — show a real status from a real source, or nothing.
- **Then:** update the tutorial-07 / stations-skill text that documented the asset-naming workaround and the operator-UI pages that describe these saves.

### L1-11 · Phase-L1 page-audit fixes — sonnet (code), then docs-writer
- **Goal:** L1 page audits 2026-11-27 (summaries in `.tmp/config-build/L1-progress.md`); Y63, Y79, Y143, the docs rules.
- **Code (failing test first for each):**
  1. Fixture Edit page: Add Connection keeps the required `name` (autosave stops failing); the page renders for a fixture with no part, a `part_family` that is not a part id, or a connection whose instrument is on no station (dropdown values outside their options are shown, not a crash).
  2. Designer: Add Instrument works with `InstrumentDefinition` models (no `t["type"]` on a model) and says plainly it changes the designer view only (or writes the station — STOP if that needs a choice); auto-save keeps each existing connection's `description`, `function`, `route` and the fixture `name`; a bookmarked URL restores the station it names.
  3. `context.get_limit("name")` in a pytest test returns the same `Limit` `verify` would resolve (marker / sidecar / profile / part spec), not `None` — reuse the run's resolver, one implementation.
- **Docs (fix, then re-audit each page with a critical):** every critical and warning in the three L1 page audits — tutorial 07 (real-hardware run needs `--no-mock-instruments` in a bench scaffold; sidecar keyed by measurement name and named after the test module; driver-import symptom), tutorial 09 (`record_type IN ('step','vector')`; `--part` when `parts/` holds two files), mock-mode (station `mock_config` takes no callables), how-to/profiles (first example works on the bench scaffold — no duplicate `vin` sweep; `profile_id` IS recorded), test-context (`get_limit` after code fix 3), reference/pytest/fixtures (role mappings, `mock_instruments` sources, `part` UsageError with several files), configuration.md (`data_dir` default, `--test-profile` selects any profile), integration/runtime/instruments (matcher reads the station `definition` only; `instrument_role` set only when iterating connections), architecture ERD `runner`, examples/README pytest.ini, examples/06 README sidecar under `tests:`, operator-UI fixtures / designer / stations / profiles (after code fixes 1–2; Resolved YAML is the profile's own, not merged), skills (`testerkit-profiles`: no `specs` key, no facet named `part`; `testerkit-mocks` inert-on-hardware and missing-fixture claims; project-instructions MCP types and `--json` list) — plus the suggestions where cheap.

### L2-1 · Part definition keys — sonnet
- **Goal:** Y114 (`designator`, `type`), Y103 (no `name:` inside a dict entry),
  Y87 / Y31 (`part_number` falls back to the file name), Y66 (natural key).
- **Files:** `src/testerkit/models/part.py` (`Pin`, `PartDefinition`; the enum
  class `PinRole` keeps its name, Y87), readers of `pin.name` / `pin.role`
  (`timeout 300 grep -rn "\.role\b\|PinRole\|pin\.name" src/testerkit`),
  `ui/pages/parts/*`, `tests/test_parts/`.
- **Steps:** `Pin.name` → `designator`; `Pin.role` → `type`; old keys error
  with the new key. `PartDefinition.part_number` defaults to the file name
  when absent. A `name:` inside a `characteristics:` entry is a load error
  naming the key.
  New commands (Y136): `testerkit part list` and `part show <name>` in a new
  `src/testerkit/cli/part.py` (registered in `cli/__init__.py`), `--json` like
  the other list commands; `part show` prints the resolved definition. Tests
  in `tests/test_cli/test_part_cmd.py` (create). The HTTP reads already exist
  (`GET /parts`, `GET /parts/{part_id}`).
- **Do not:** rename `BusSignal.role` (a signal's role in a bus, not a pin
  category); change the characteristic body.
- **Run:** `timeout 300 uv run pytest tests/test_parts tests/test_ui tests/test_cli/test_part_cmd.py -q -k part`
- **Done when:** old keys error; the parts UI page shows designator and type;
  `part list` and `part show` print in a test.
- **Server pair:** S-0.
- **STOP if:** `PinRole` values are used for routing decisions under the name "role" in fixture code.

### L2-2 · Part `base:` follows the one merge rule — sonnet
- **Goal:** Y78, Y56.
- **Files:** `src/testerkit/store.py` (`load_part`, delete `_merge_part_data`,
  `_PART_SCALAR_KEYS`, `_PART_SECTION_KEYS`; `_merge_dicts_with_sections` goes
  when L5-2 removes its last user), `tests/test_parts/test_base_merge_today.py`
  (replace with Y78 cases).
- **Steps:** `load_part` uses `merge_definition` (L1-2) with keyed maps `pins`,
  `signal_groups`, `characteristics`.
- **Run:** `timeout 300 uv run pytest tests/test_parts -q`
- **Done when:** a variant that restates one characteristic keeps the base's others.
- **Depends on:** L1-2; G-6 list shown to the owner.
- **STOP if:** an in-repo part variant changes meaning (G-6 list) and the owner has not said to proceed.

### L2-3 · Part identity: one input — sonnet
- **Goal:** Y31, Y96 (part order), Y66, Y108 (`uut_identity_source`).
- **Files:** `src/testerkit/pytest_plugin/hooks.py` (`pytest_addoption`: replace
  `--part` with a hidden option, see step 6), `src/testerkit/store.py` (`find_part(part_number, revision)`),
  `src/testerkit/skills/testerkit-profiles/SKILL.md` and any other skill line
  that shows `--part` (`timeout 300 grep -rn -- "--part" src/testerkit/skills`),
  `src/testerkit/pytest_plugin/__init__.py` (`part` fixture,
  `_autodiscover_part`), `src/testerkit/execution/metadata.py`,
  `src/testerkit/execution/connections.py` (the message naming `--part`),
  `src/testerkit/api/runner.py`, `src/testerkit/api/models.py`
  (`LaunchRequest.part_id` → `uut_part_number`), `src/testerkit/ui/pages/launch.py`,
  `tests/test_execution/test_part_resolution.py`, `tests/test_uut_options.py`,
  `tests/test_api/`.
- **Steps:**
  1. `find_part`: part number match is case-insensitive, then revision; a file
     with `revision:` serves only that revision, without it all revisions; two
     files claiming one (part number, revision) = `ConfigError` naming both.
  2. Order: `--uut-part-number` (+ `--uut-revision`) → the only part file →
     several and nothing given: `ConfigError` listing the part numbers and the
     fix. No default key. (The unit-reported step and the prompt arrive in L8-3.)
  3. Session line `part:  <id>   (<why>)` through L1-4's function.
  4. `uut_part_number` is recorded in the part file's spelling;
     `part_definition` = the file name; `uut_identity_source` = `entered` when
     the flag gave the part number, `config` when it was copied from the only
     part file.
  5. The UI runner passes `--uut-part-number=<part number>`.
  6. `--part` is kept as a hidden option (`help=argparse.SUPPRESS`) whose only
     job is the error: if it is given, raise `pytest.UsageError` (this is
     an option-parsing boundary, so pytest's own usage error is the right
     carrier) with the text `--part was removed; use --uut-part-number
     <number> (and --uut-revision <rev>)` ‡. It has no default, no env var and
     no other reader (Y31).
  7. Skills: replace `--part` with `--uut-part-number` in the skill lines found
     above, so `testerkit-profiles` does not teach a flag that errors.
- **Do not:** touch `testerkit metrics --part` (a different command's filter).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_part_resolution.py tests/test_uut_options.py tests/test_api tests/test_ai_surfaces_accuracy.py -q`
- **Done when:** tests cover each rule above; `--part` on the command line
  fails with the error naming `--uut-part-number` (tested in
  `tests/test_uut_options.py`); `--help` does not list `--part`.
- **Server pair:** none.
- **STOP if:** multi-site runs resolve the part per site (it must be once per session).

### L2-4 · Shipped names-and-units file — sonnet
- **Goal:** Y24, Y25, Y99 prerequisite ("a shipped names-and-units file exists
  before the dimension/unit checks"), design §5.4.
- **Files:** `src/testerkit/models/names_and_units.yaml` (create),
  `src/testerkit/models/names_and_units.py` (create: `Dimension`, `Unit`,
  `NamesAndUnits` models, pure resolvers that take a `NamesAndUnits`, and one
  accessor `get_names_and_units()` that caches the loaded model),
  `src/testerkit/store.py` (`load_names_and_units()` — the loader lives in the
  store like every other YAML loader, rule 7, and reads through `read_yaml`),
  `src/testerkit/models/capability.py` (`ConditionKey`
  members between generator markers), `scripts/generate_reference_docs.py`
  (generate the `ConditionKey` block and a dimensions/units table in
  `docs/reference/configuration.md`), `tests/test_config/test_names_and_units.py` (create).
- **Steps:**
  0. **Import cycle.** `store.py` imports `models`, so a model cannot import
     `store` at module level. `get_names_and_units()` imports `store` inside
     the function body and caches the result; model validators for unit fields
     call that accessor. This is the cycle-breaking exception CLAUDE.md allows
     for in-function imports, and it is the only one in this card.
  1. The file uses the same shapes as the project's `testerkit.yaml`
     `dimensions:` / `units:` (Y99): `dimensions:` is a dict keyed by name;
     each has exactly one of `unit:` or `values:`, and an optional `synonyms:`
     list; `units:` is a dict keyed by symbol; each has `quantity:`. The shipped
     file adds only: `si_prefix: true` on each SI unit that takes prefixes; a
     `removed_after: <date>` on each shipped synonym (Y25: the synonym is
     dropped after that date); a top-level closed `quantities:` list; and a
     top-level `typographic:` mapping (‡) of the closed typographic variants to
     the standard symbol (`Ω` → `ohm`, `°C` → `degC`, `µ` → `u`, `l`/`L`).
     Conversion rule (the only one): two shipped units convert only when they
     have the same `quantity`, by their SI prefixes (`mV` ↔ `V` is ×10⁻³) — and
     only a unit marked `si_prefix: true` takes a prefix; `dB` and `dBm` carry
     no `si_prefix` and never convert to or from anything; a request between
     different quantities is a `ConfigError`. L2-6 uses that conversion to put
     a value in the dimension's standard unit.
  2. Seed dimensions from every `ConditionKey` member, then add the condition
     names used in `src/testerkit/instruments/*.yaml`, `examples/**/*.yaml` and
     the 102-name list in the main checkout's `.tmp/yaml-sweep/spec-audit.md`
     if that file is present. ‡ The contents are data the owner reviews.
  3. `ConditionKey` is generated from the file (same marker and `--check`
     drift mechanism as the reference docs); the JSON Schema enum follows from
     the enum.
  4. Move the unit knowledge out of `ui/pages/designer/matching.py`
     (`_BASE_UNITS`, `_SI_PREFIXES`) to read from this file; `C` and `K` are
     not accepted as aliases (Y25).
- **Do not:** add pint; add conversion factors for project units; add synonym autofix (Y86).
- **Superseded by Y168 (L3c-19):** the shipped condition-name list and its synonyms (steps 1–3 `dimensions` / `synonyms`, `removed_after`, `ConditionKey` seeding) are dropped; the file keeps units and measurement functions.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_names_and_units.py tests/test_matching tests/test_ui -q -k "unit or dimension or matching"`; `timeout 300 uv run python scripts/generate_reference_docs.py --all --check`
- **Done when:** every dimension has exactly one of unit/values; every synonym
  is unique across the file and carries `removed_after`; conversion is tested
  (`mV` → `V`; `dBm` refuses; different quantities error); the drift check passes.
- **Server pair:** none.
- **If** the 102-name source is missing, **then** seed from `ConditionKey` and
  in-repo YAML only and say so in the report.
- **STOP if:** the generator cannot write between markers in a `.py` file.

### L2-5 · Project `dimensions:` / `units:`; unknown names and units — sonnet
- **Goal:** Y99, Y72 (unknown unit = load error), Y24 / Y25 (near-name
  warning, synonym warning, standard name stored).
- **Files:** `src/testerkit/models/project.py` (`ProjectConfig.dimensions`,
  `.units`), `src/testerkit/models/names_and_units.py`
  (`resolve_dimension`, `resolve_unit`, `convert`; pure functions over a loaded
  `NamesAndUnits` merged with the project's entries), the unit fields of
  `models/test_config.py`, `models/capability.py`, `models/part.py`;
  `tests/test_config/test_names_and_units.py`.
- **Steps:** load checks, each a `ConfigError` naming file, field and fix: a
  project name or synonym colliding with any shipped or project name; a project
  unit equal to a shipped unit or reading as prefix + shipped unit (`mV`); a
  dimension whose `unit:` does not exist; an unknown unit anywhere in config
  (did-you-mean, or "add it under `units:` in testerkit.yaml"); comparing two
  different project units. Warnings (`ConfigWarning`): a synonym in a file; a
  name near a shipped name. `when:` keys match on the standard name after
  synonyms apply.
- **Do not:** check units passed from test code (`verify(..., unit=)`, Y72 → test-code pass).
- **Superseded by Y168 (L3c-19):** the synonym warning, the near-name warning and `when:` matching "after synonyms apply" are dropped; condition names are matched exactly.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_names_and_units.py tests/test_parts tests/test_catalog -q`
- **Done when:** each check has a test; shipped definitions and examples load without a warning.
- **Server pair:** S-0.
- **If** a shipped definition or example uses a unit or name the file lacks,
  **then** add it to the data file in this card and list it in the report.

### L2-6 · Bound shape in `when:`; bands as covered subsets — sonnet
- **Goal:** Y22 / Y24 (`{low, high, comparator, unit}` in `when:`; `min`/`max`
  error with did-you-mean), Y34 (boxes; nested overlap, innermost wins; partial
  or identical overlap = load error; order meaningless), Y23 (gaps).
- **Files:** `src/testerkit/models/capability.py` (`RangeSpec`, `SpecBand`,
  `band_matches`, `Capability._validate_band_when_keys`),
  `src/testerkit/models/part.py` (`PartCharacteristic.get_spec_at`),
  `src/testerkit/models/test_config.py` (`MeasurementLimitConfig.bands`),
  `src/testerkit/execution/sidecar.py` (`_resolve_single`),
  `src/testerkit/execution/limits.py`; every YAML with `min:` / `max:` in a
  `when:` (`timeout 300 grep -rln "min:\|max:" src/testerkit/instruments examples tests --include=*.yaml`);
  `tests/test_execution/test_when_limits.py`, `tests/test_parts/`.
- **Steps:**
  1. `RangeSpec`: `min`/`max` → `low`/`high` + `comparator` (default `GELE`),
     reusing `check_bound_sides` (F-5) and `_COMPARATOR_CHECKS`.
  2. One function `select_band(bands, values)`: the innermost box containing
     the values; used by part characteristics and by limit bands (no second
     copy). Pairwise load check with `Decimal(str(value))` in the dimension's
     standard unit: overlapping rows must be nested; a partial overlap or two
     identical rows = `ConfigError` naming the region and the two fixes.
  3. Every `when:` name used anywhere in a band list needs a value source
     (load error otherwise).
  4. A value in a gap at run time = step ERRORED, never "no limit".
- **Do not:** add all-of or absent forms (Y22, ROADMAP); warn instead of error.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_when_limits.py tests/test_execution/test_limits.py tests/test_parts tests/test_matching -q`
- **Done when:** nested / partial / identical / gap cases are tested; shipped definitions load.
- **Server pair:** S-0. **Depends on:** L2-5 (standard units).
- **STOP if:** an in-repo band list has a partial overlap — list the file and rows; do not reorder them yourself.

### L2-7 · Limit forms and guardband — sonnet
- **Goal:** Y81 (`lookup`, `steps` retired; `expr` deferred; `callable`
  stays), Y82 (`--guardband` removed; guardband is per limit), Y77
  (`characteristic:` reference).
- **Files:** `src/testerkit/models/test_config.py` (delete `LimitLookupConfig`,
  `LimitStepConfig`, fields `lookup`, `steps`, `expr`),
  `src/testerkit/execution/sidecar.py`, `src/testerkit/execution/limits.py`
  (`_apply_guardband` reads only the limit's `guardband_pct`),
  `src/testerkit/pytest_plugin/hooks.py` (`--guardband`),
  `tests/test_execution/test_limits.py`.
- **Steps:** the three keys become load errors: `lookup` and `steps` point to
  bands ‡ ("use `bands:` with a `when:` per row"), `expr` says ‡ "formula
  limits are not supported". Remove `--guardband` and every read of it.
- **Do not:** remove `callable`; add a phase-level guardband.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_limits.py tests/test_config/test_models.py -q`
- **Done when:** the three keys error; a limit's own `guardband_pct` still tightens.
- **Server pair:** S-0.
- **STOP if:** any in-repo YAML uses `lookup`, `steps` or `expr`.

### L2-8 · `init --tier bench`: part; example 05 — haiku
- **Files:** `src/testerkit/init.py` (`parts/example_part.yaml` per
  before/after §3.10: no `id:`, `designator`, `type`),
  `examples/05-part-spec/parts/buck_3v3.yaml`,
  `examples/06-station-catalog/parts/buck_3v3.yaml`,
  `examples/07-profiles/parts/buck_3v3.yaml`, `tests/test_init.py`.
- **Run:** `timeout 300 uv run pytest tests/test_init.py -q`; examples chapters 05, 06, 07.
- **Done when:** all pass and the header shows `part:  …   (the only part file)`.
- **If** an example passes `--part` in its `pytest.ini`, **then** replace it
  with `--uut-part-number` and say so in the report.

### L2-9 · Part docs and skill — sonnet (docs-writer)
- **Pages:** `docs/concepts/configuration/parts.md`,
  `docs/tutorial/06-specifications.md`,
  `docs/how-to/execution/spec-driven-testing.md`,
  `docs/how-to/execution/limits.md` (bound shape, bands, guardband on a limit),
  `docs/reference/operator-ui/parts.md`, the hand-written part of
  `docs/reference/configuration.md` on `dimensions:` / `units:`.
- **Skill:** `src/testerkit/skills/testerkit-parts/SKILL.md`; `evals/golden/parts_spec_buck`.
- **Run:** `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py -q`
- **Done when:** each page 0 critical; the test passes.
- **If** a page still needs sidecars to show a part-driven limit, **then**
  write it with the inline `characteristic` form and leave the sequence form
  to L3a-12.

---

### L2-10a · Phase-L2 review fixes: limits, bands, units — sonnet
- **Goal:** L2 reviews 2026-11-27 (`.tmp/config-build/review-L2-quality.md`, `review-L2-conformance.md`); Y22, Y23, Y24, Y34, Y79, Y82, Y99; design §5.3, §5.4. Coordinator corrections: the earlier L2-6 ruling "every `when:` name must be a known dimension" was too strict (design §5.4: params may use any names) — replaced below; F-15's "states `nominal` = direct" is narrowed to keep Y22's tolerance shape.
- **Steps (failing test first for each):**
  1. Explicit vs tolerance (Y22, F-15): an entry with `low` or `high` is judged by exactly those (+ comparator); `nominal` with `tolerance_*` is a tolerance window around that nominal; `characteristic` with `tolerance_*` (no `nominal`) is a window around the spec nominal; `nominal` alone (no tolerance, no low/high) is judged as stated. No combination drops a stated tolerance or produces a bound-less limit that passes everything.
  2. A band row states only what differs (design §5.3): a row inherits its entry's `characteristic:`, `unit:`, `comparator:` and tolerance fields unless it states its own.
  3. `when:` names (§5.4): any name is accepted at load; a name that is a known dimension is compared in its standard unit, an unknown name compares raw values with no unit. The "a planned vector supplies every name" check stays with L3a-7 (note already in the plan).
  4. Project `dimensions:` / `units:` are read from the project root the store and pytest use (not `Path.cwd()`); a prefixed form of a declared or shipped unit (e.g. `mV` for `V`) needs no declaration (Y99).
  5. The part-spec fallback passes the current vector's values (no "No spec band matches: ." for swept tests); the harness path records a band gap as ERRORED exactly like pytest (one shared fallback, not only one shared entry resolver).
  6. Matching (`matching/service.py`) converts operating points to the same standard units the bands use.
  7. A misspelled `characteristic:` (not on the part) is a load/run error naming the available characteristics, not a silent unchecked step; `_resolve_single`'s distinct "no limit" causes are reported distinctly.
  8. Error text: `min`/`max` in any `when:` (part or sidecar) gives one did-you-mean error (Y24), not a Pydantic dump; gap errors print YAML-like bounds and name the file, characteristic or measurement; a shared edge names the point and suggests `comparator: GELT`; "overlap on every condition" only when they truly share all; a bad project dimension is reported on the project file; a synonym and its standard name in one limit-band `when:` is an error (as `SpecBand` does); a near-miss name gives one error, not warning-then-error.
  9. Y82: no context-wide guardband — remove `PartContext(guardband_pct=)` and fix the two user pages that still describe it.
  10. `CONDITION_KEY_META` (served over MCP) is derived from the names-and-units file (one source); `capability.py` stops importing the private `_COMPARATOR_CHECKS` (move the shared table to a module both import).
- **Tests:** replace the tests the review says pass with the change reverted (`test_harness_shares_the_resolver_callable`, `test_entry_characteristic_wins_over_test_wide`, `test_explicit_bounds_with_no_part`) with ones that fail on the old behaviour.
- **STOP if:** a step needs a choice not written here.

### L2-10b · Phase-L2 review fixes: parts, UI, docs — sonnet
- **Goal:** same reviews; Y31, Y66, Y96, Y143.
- **Steps (failing test first for each code step):**
  1. Part selection (Y31): a `base:` variant that states its own `revision:` is selectable by `--uut-part-number` + `--uut-revision` even when it inherits its base's part number; an exact part-number + revision match wins; two revisions with only `--uut-part-number` → error whose fix is `--uut-revision`; an unknown revision → error naming the part number and the revisions found; `--uut-revision` alone does not silently pick a part of a different revision. Choosing a part reads part files once.
  2. UI: `_format_range` reads `low`/`high` (ranges show again); the Launch page and `LaunchRequest` send the revision; the part edit-page save writes only what the file held or the user changed (no frozen `part_number` default, no empty sections, no `comparator: GELE, unit: ""` injected).
  3. Docs and skills: `limits.md` (`unit: MOhm` example loads; band-row inheritance and tolerance shapes after L2-10a), datasheets skill `scaffold-writer.md` (`unit: min` → a unit that loads), `parts.md` / `fixtures.md` removal narration (rule 5), the generated pytest reference stops listing hidden options (generator skips suppressed options; regenerate), the ontology / `section-writer.md` text left as "min/high" / "first matching" by the bulk rename, a user note that sweep values for a known dimension are read in its standard unit.
- **Then:** per-page re-audit of every page L2-9 and L2-10 changed (rule 15), saved to `.tmp/page-audits/`.

## 13. Phase L3 — A sequence

Gated on G-7. Every card here uses the collection route and the join key the
spike proved; where a card says "the proven route", read the G-7 report.

### 13.1 Phase L3a — sequence file, steps, params, sweeps

After this phase: `sequences/<id>.yaml` lists test steps with their own
limits, params and sweeps; `pytest --sequence <id>` runs it; sidecars are gone.

#### L3a-1 · Sequence models — sonnet
- **Goal:** design §3.1–3.6; Y14, Y51, Y76, Y12, Y13, Y54, Y110, Y111, Y128–Y130.
- **Files:** `src/testerkit/models/sequence.py` (create), `models/__init__.py`,
  `tests/test_config/test_sequence_models.py` (create).
- **Steps:**
  1. `SequenceStep` (a test step): `name`, `test`, `limits`, `params`,
     `sweeps`, `mocks`, `retry`, `prompts`, `characteristics`, `connections`,
     `requires`, `on_fail`, `roles`, `description`, `auto_answers`, `marks`.
     `extra="forbid"`.
  2. `SequenceConfig`: `id` (from the file name, as N-2), `params`, `sweeps`,
     `limits`, `retry`, `prompts`, `mocks`, `marks`, `auto_answers`, `on_fail`,
     `steps: list[SequenceStep]`. `extra="forbid"`.
  3. Field types are the existing models: `MeasurementLimitConfig`,
     `SweepEntry`, `MockEntry`, `RetryConfig`, `PromptConfig`.
  4. Validators: `name` is identifier-style (`[A-Za-z_][A-Za-z0-9_]*`), unique
     among the sequence's top-level steps, no `/`; a step key `id` errors with
     "use `name:`"; `marks` is a list of single-key mappings, and a key starting
     `testerkit_` errors pointing to the real key, `parametrize` errors
     pointing to `sweeps:`; same name in `params` and `sweeps` at one level =
     error; a `{param: …}` anywhere under `limits` = error; `gate`, `expect`,
     `confirm`, `aliases`, `runner` error with their replacement (`prompt:`
     step, `limit:`, `prompt:` step, `roles:`, `marks:`).
- **Reuse:** the marker-field models in `models/test_config.py`.
- **Do not:** add call or prompt steps (L3b-1); add a `loop:` key (Y47); add a
  sequence-level `description` or `test_phase` (sequences carry no phase, Y18).
- **Superseded by Y166 and Y161 (L3c-17, L3c-10):** the same name in `params` and `sweeps` is allowed; a sequence-level `description:` is allowed; `{param:}` is allowed in limit bounds and in `characteristic:`.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_sequence_models.py -q`
- **Done when:** each validator has a passing and a failing case; the design
  §1.6 example file validates.
- **Server pair:** none. **Depends on:** G-7 passed.
- **STOP if:** a field the design lists for a step has no existing model to reuse.

#### L3a-2 · Sequence file kind in the store — sonnet
- **Goal:** rule 7; Y14; P6.
- **Files:** `src/testerkit/store.py` (`load_sequence`, `get_sequence`,
  `list_sequences`, `FILE_LOADERS`, `detect_file_type`, `__all__`),
  `src/testerkit/utils/paths.py` (`ResourceType.SEQUENCES`, `get_sequence_paths`),
  `src/testerkit/schema_export.py` (`sequence` in `FileType`, `SCHEMA_MAP`,
  `GLOB_MAP` `sequences/**/*.yaml`), `src/testerkit/cli/validate.py`,
  `tests/test_config/test_sequence_store.py` (create).
- **Steps:** as the station loaders do it. `load_sequence` keeps generator
  mappings whose arguments contain a `{param:}` reference unexpanded (L3a-6
  expands them after references resolve).
- **Run:** `timeout 300 uv run pytest tests/test_config/test_sequence_store.py tests/test_cli tests/test_schemas.py -q`
- **Done when:** `testerkit validate sequences/` reports model errors with file and field.
- **Server pair:** S-0.
- **STOP if:** `detect_file_type` (N-4) cannot place a file under `sequences/`.

#### L3a-3 · Selecting a sequence; the bare-run tip — sonnet
- **Goal:** Y96 / Y119 (order), Y97 / Y125 (`--no-sequence`), Y21 (applies with
  `--sequence`, or with no test paths and `default_sequence`), Y137
  (`--sequence` with test paths / `-k` / `-m` narrows), Y29 / Y30 (tip),
  Y36 (`sequence_id`).
- **Files:** `src/testerkit/pytest_plugin/hooks.py` (`pytest_addoption`,
  `pytest_report_header`), `src/testerkit/models/project.py`
  (`ProjectConfig.default_sequence`), `src/testerkit/pytest_plugin/helpers.py`
  (`find_sequence(config)`), `src/testerkit/execution/metadata.py`,
  `tests/test_execution/test_sequence_selection.py` (create).
- **Steps:**
  1. Order: `--sequence <id>` → `default_sequence` when the command line has
     no test paths → no sequence. (The profile step is added in L7-2.) Never
     automatic: one sequence file alone is not picked.
  2. `--no-sequence` turns `default_sequence` off for the run.
  3. An unknown id = `ConfigError` listing the available ids.
  4. Session line `sequence:  <id>   (--sequence | default_sequence)` or, with
     no sequence, exactly one tip line per session:
     `Running without a sequence.` when the project has none, else
     `Running without a sequence. Available: <ids> — use pytest --sequence <name>`.
  5. Fill run column `sequence_id` (empty on bare runs).
  6. Narrowing (Y137): `--sequence <id>` together with test paths, `-k` or
     `-m` keeps only the sequence's steps whose `test:` is in the given paths
     (or that match `-k` / `-m`), plus every step they `requires:` (Y8).
     Narrowing only removes steps: the sequence still decides order, params,
     limits and which steps exist. Steps not run are recorded as not
     selected (Y137): each appears as a step row with outcome `SKIPPED`
     and reason `not selected (narrowed by <what>)` — no new outcome, no
     new column (Y138; amended by Y147 / Y149 — the reason is `step_message`,
     decided at collection, the item deselected, the row derived from the plan,
     L3c-3); the `requires:` closure comes from L3b-2, so until
     L3b-2 lands the narrowed run keeps only the matching steps. The
     session line becomes `sequence:  <id>   (--sequence, narrowed by <paths | -k expr | -m expr>)` ‡
     (e.g. `sequence buck, narrowed by tests/test_rail.py`). Phase rules unchanged.
- **Do not:** add an env var for the flag; let narrowing add a step, change a
  step's params or limits, or error on explicit paths (they narrow, never redefine).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_selection.py -q`
- **Done when:** each rule is tested; the tip prints once per session, including a multi-site session; tests: `--sequence buck tests/test_rail.py` runs only matching steps plus their `requires:`, the others are recorded not selected, and the session line says narrowed; the same for `-k` and `-m`.
- **Server pair:** none.
- **STOP if:** pytest's public API cannot tell "no test paths were given".

#### L3a-4 · Collect a sequence; apply step fields; step identity — sonnet
- **Goal:** design §3.2, §3.6, §1.5 (code default < sequence default < step),
  Y79 (keyed maps merge by key, a named entry replaces whole, `null` removes),
  Y76 (step identity), Y111.
- **Files:** `src/testerkit/pytest_plugin/hooks.py`,
  `src/testerkit/pytest_plugin/markers.py` (`apply_entry_markers`),
  `src/testerkit/execution/cascade.py` (`cascade_for`),
  `src/testerkit/execution/sequence.py` (create: resolve a `SequenceConfig`
  into per-step effective entries), `tests/test_execution/test_sequence_run.py` (create).
- **Steps:**
  1. Collect the selected sequence's steps in file order by the proven route;
     one pytest item per step instance (before sweep expansion).
  2. Effective config per step = code markers, then the sequence's top-level
     defaults, then the step, merged with one function that follows Y79:
     `limits`, `params`, `prompts`, `auto_answers` merge by key (entry replaces
     whole; `null` removes; a removed limit = measurement recorded, not judged,
     DONE); `sweeps`, `mocks`, `marks`, `retry`, `characteristics`,
     `connections`, `roles` replace whole. Reuse `merge_definition`'s
     entry-merge (L1-2) — do not write a second merge.
  3. Apply the effective entry with `apply_entry_markers`.
  4. Data: `step_name` = the step's name, `step_path` = the name (top level),
     `step_type = "test"`, `step_target` = the `test:` value.
  5. A step whose `test:` does not resolve = `ConfigError` naming the step and
     the target, before any step runs.
- **Do not:** generate a pytest module at run time (Y14); let a value flow by
  name between steps (P8).
- **Tests:** two instances of one test are two step rows; a step limit replaces
  the sequence default for that name and keeps the others; `v_rail: null`
  leaves the measurement recorded and DONE; class containers, retry and the
  `vectors` fixture still work for plain pytest runs.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_run.py tests/test_execution/test_class_step_containers.py tests/test_execution/test_vectors_fixture.py tests/test_execution/test_verify_cascade.py -q`
- **Done when:** the tests pass and read back through `StepsQuery` / `MeasurementsQuery`.
- **Server pair:** S-0 (if a gated module changed).
- **STOP if:** the proven route cannot keep written order, or needs a private pytest attribute.

#### L3a-5 · `params`, `{param:}`, and the `testerkit_params` marker — sonnet
- **Goal:** design §3.4; Y13, Y21, Y54, Y55, Y53.
- **Files:** `src/testerkit/execution/sequence.py`,
  `src/testerkit/pytest_plugin/hooks.py`, `src/testerkit/pytest_plugin/markers.py`
  (register `testerkit_params`), `tests/test_execution/test_sequence_params.py` (create).
- **Steps:**
  1. A sequence's top-level `params:` is its interface: names with defaults.
     Its own sweeps and its steps may reference only declared names; an
     undeclared name = `ConfigError` listing the declared names.
  2. A step's `params:` assigns each test argument a constant or
     `{param: name}`. References resolve before anything expands and the
     result is type-checked against the default's type.
  3. Deliver values by the route G-4 proved, including an argument that has a
     code default.
  4. After collection: a test argument that is not a fixture, has no code
     default and gets no value from its step = `ConfigError`; a declared
     sequence param no step uses = `ConfigWarning`.
  5. `@pytest.mark.testerkit_params(name=value, …)` is the code form with the
     same meaning (P5).
  6. Params are recorded as the step's `inputs` (Y53).
- **Do not:** allow `{param:}` in limits; pass a param to a test by matching names (P8).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_params.py tests/test_config/test_markers.py -q`
- **Done when:** each rule has a test, including the five `{param:}` positions
  that exist in this phase (test argument, list element, whole list, generator
  argument; the sub-sequence argument comes in L3b-6).
- **STOP if:** G-4's route does not carry over to items built from a sequence.

#### L3a-6 · YAML generators with named arguments; old forms error — sonnet
- **Goal:** design §3.5; Y11, Y55, Y117 (YAML only).
- **Files:** `src/testerkit/utils/generators.py` (create: `linear`,
  `logarithmic`, `repeat` — internal, not exported from `testerkit`),
  `src/testerkit/store.py` (`_RANGE_EXPANDERS`, `expand_ranges`),
  `src/testerkit/execution/vectors.py` (`_expand_values`),
  `src/testerkit/utils/ranges.py` (delete `expand_numeric_range`,
  `generate_numeric_range`, `_generate_float_range`), `src/testerkit/utils/__init__.py`,
  `tests/test_config/test_expander_wiring.py`, `tests/test_execution/test_vectors.py`,
  `tests/test_utils/`.
- **Steps:**
  1. `{linear: {start, stop, step | count}}`: exactly one of `step` / `count`;
     both ends included; `count` ≥ 2 is the total; `step` is a positive size,
     direction from start/stop; a step that does not land on stop = error.
     `{logarithmic: {start, stop, count}}`: real values, both > 0, both ends.
     `{repeat: {value, count}}`. Arithmetic in `Decimal(str(value))`; results
     returned as `float` (or `int` when all values are integral ints).
  2. `expand_ranges` expands a single-key mapping whose key is one of the three
     and whose value is a mapping; if any argument is a `{param:}` reference it
     is left for L3a-5's resolver, which expands it after substitution.
  3. Errors (‡): an old name (`linspace`, `arange`, `logspace`, `geomspace`,
     `range`) or a list value → `'<old>' was removed. Fix: use {linear: {start, stop, count}}`
     (`linspace`), `{linear: {start, stop, step}}` (`arange`, `range`),
     `{logarithmic: {start, stop, count}}` (`logspace`, `geomspace`);
     `linear step 0.3 does not land on stop 1 (last value 0.9). Fix: use step 0.25, or count, or stop 0.9`;
     a `"a:b:c"` string sweep value → `range strings were removed. Fix: use {linear: {start, stop, step}} or a list`.
- **Do not:** change `src/testerkit/expand.py` or its exports (Y117); touch
  `expand_range` (channel and pin lists).
- **Run:** `timeout 300 uv run pytest tests/test_config tests/test_execution/test_vectors.py tests/test_utils -q`
- **Done when:** `timeout 300 grep -rn "linspace\|arange\|logspace\|geomspace" src/testerkit --include=*.py` shows only `expand.py`, `__init__.py` and numpy's own calls; no YAML in `src/`, `examples/` or `tests/` uses an old form.
- **Server pair:** S-0.
- **STOP if:** `tests/test_server_contract.py` pins one of the deleted names.

#### L3a-7 · Sweeps on a step and on a whole sequence; vector preview — sonnet
- **Goal:** design §3.5; Y3, Y6, Y12, Y21, Y47 (existing behaviour).
- **Files:** `src/testerkit/execution/sequence.py`,
  `src/testerkit/pytest_plugin/hooks.py` (`pytest_generate_tests`),
  `src/testerkit/pytest_plugin/sweeps.py`, `src/testerkit/cli/validate.py`,
  `tests/test_execution/test_sequence_sweeps.py` (create).
- **Steps:**
  1. Step `sweeps:` behave as today's marker (layers; keys in one layer step
     together; layers multiply outer to inner). A test that takes `vectors`
     walks them; otherwise one item per vector.
  2. Sequence-level `sweeps:` loop the whole sequence, outermost, the way a
     class-level sweep loops its methods today — reuse
     `_reorder_class_sweep_items` and the class-container mechanism; keys must
     be declared sequence params.
  3. After references and generators resolve: the equal-length check, then a
     one-line vector preview per step,
     `vin(3) × load(2) = 6 vectors, outer: vin` — printed by
     `testerkit validate <sequence file>` ‡.
  4. Retry applies per pass. Sweep values are recorded as `inputs`.
- **Do not:** add a `loop:` key; print the walking mode or retry grain (Y47 → test-code pass).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_sweeps.py tests/test_execution/test_vectors_fixture.py tests/test_execution/test_class_step_containers.py -q`
- **Done when:** a sequence-level sweep runs every step once per outer value in
  order; `vector_outer_index` distinguishes the passes; the preview matches the expansion.
- **STOP if:** the class-container mechanism cannot host a sequence-level loop without a second copy.

#### L3a-8 · Step `roles:`, `marks:` and `description` — sonnet
- **Goal:** Y46 (re-point a role per step), Y128–Y131 (`marks:`), Y110.
- **Files:** `src/testerkit/execution/_state.py`
  (`set_current_step_aliases`), `src/testerkit/pytest_plugin/hooks.py`
  (`pytest_runtest_setup`, role fixtures in `pytest_configure`),
  `src/testerkit/pytest_plugin/markers.py` (the marks loop also reads a
  sequence step's `marks`; delete the `parametrize` skip),
  `tests/test_execution/test_sequence_roles.py` (create). `TestEntry.runner`
  stays in this card: `ProfileConfig(TestEntry)` still reads `profile.runner`
  (`execution/profiles.py` lines 200–234, 424) until L7-1, so the
  `runner.markers` read stays for profiles and is removed with the field in
  L7-3 (order: L3a-8 adds `marks`; L7-1 reshapes `ProfileConfig`; L7-3 deletes
  `TestEntry.runner` and `TestEntry.tests`).
- **Steps:**
  1. `roles: {<test role name>: <station role>}` fills the existing alias map
     for that step; both the role fixture and `instrument("…")` honour it.
     Load checks: the target role exists on the station; the test uses the
     name.
  2. `marks:` entries are applied prepended (F-8). Config vs config: the list
     replaces whole across sequence default → step. `usefixtures` in `marks:`
     is a load error with F-18's text (Y146).
  3. `description:` is read from the sequence file as of the version being
     viewed (Y142) and shown only where config is viewed: `testerkit sequence
     show`, MCP `get` and `GET /sequences/{name}` (L3a-10) print it beside the
     step name. It is never written to run data and never shown on a results
     or live page, in a report or in an export — those show only `step_name`.
     (The run's `git_commit` leads to the sequence file as it was.) No
     lookup from a stored run to its sequence file is built.
- **Superseded by Y156, Y163, Y155 (L3c-9, L3c-8):** step 1's target is the sequence's own role name, never a station role; the re-point applies to every request for the role in the step; the Done-when's per-measurement `instrument_role` for re-pointed roles is not built (the step row's `instruments` list records it).
- **Do not:** add a `testerkit_roles` marker (test-code pass); add a
  `step_description` column (ROADMAP); show `description:` on a results page,
  live page, report or export.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_roles.py tests/test_execution/test_markers_sidecar.py tests/test_ui -q -k "role or mark or step"`
- **Done when:** one test runs against two roles as two steps and each
  measurement records its own `instrument_role`.
- **STOP if:** the session-scoped role fixtures cannot be re-pointed per step.

#### L3a-9 · Sidecars retire — sonnet
- **Goal:** Y15; design §3.13.
- **Files:** `src/testerkit/execution/sidecar.py` (delete `load_sidecar`,
  `merged_test_entry` and the sidecar merge helpers; `resolve_limit` and
  `_resolve_single` stay), `src/testerkit/execution/cascade.py`,
  `src/testerkit/models/test_config.py` (delete `SidecarConfig`; `TestEntry.tests`
  stays until L7-3, because `execution/cascade.py` lines 75–80 still read
  `profile.tests` and all four example-07 profiles use `tests:`),
  `src/testerkit/schema_export.py` (`sidecar` kind),
  `src/testerkit/cli/schema_cmd.py`, `src/testerkit/pytest_plugin/hooks.py`,
  `pytest_plugin/autouse.py` and `pytest_plugin/retry.py` (docstrings),
  `execution/verify.py` (the message
  at line 304), `src/testerkit/ui/pages/tests/detail.py` and `list.py` (remove
  the sidecar badge, tab and column), `src/testerkit/ui/shared/services.py`,
  `git mv tests/test_execution/test_markers_sidecar.py tests/test_execution/test_sequence_markers.py`.
- **Steps:** remove sidecar loading and every reference. A `tests/test_*.yaml`
  file beside a test module is no longer read. Rewrite the moved test file's
  cases as one-step sequences.
- **Do not:** touch the file-artifact "sidecar" in `src/testerkit/data/files/`;
  write a migration.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_markers.py tests/test_execution tests/test_ui -q -k "marker or cascade or tests_page"`
- **Done when:** `timeout 300 grep -rni "sidecar" src/testerkit --include=*.py` shows only `src/testerkit/data/`, `files.py`, `replication.py`, `benchmark/`, `cli/forward_cmd.py` (file-artifact meaning).
- **Server pair:** S-0.
- **STOP if:** `testerkit new-test` or any other command writes a sidecar.

#### L3a-10 · `testerkit sequence list` / `show`; MCP and HTTP — sonnet
- **Goal:** Y18, Y54, Y136; CLAUDE.md "MCP tools have HTTP equivalents".
- **Files:** `src/testerkit/cli/sequence.py` (create; group `sequence`),
  `src/testerkit/cli/__init__.py`, `src/testerkit/mcp/tools.py` (type
  `sequence` in list / get / save), `src/testerkit/mcp/server.py`,
  `src/testerkit/api/app.py` (`GET /sequences`, `GET /sequences/{name}`; the
  save path is the existing `/save/{entity_type}`),
  `tests/test_cli/test_sequence_cmd.py` (create),
  `tests/test_api/test_sequences_api.py` (create).
- **Steps:** `sequence list` prints each id with its interface, e.g.
  `buck(temp=25, vin=5.0)`; `--json` like the other list commands.
  `sequence show <name>` prints the sequence's steps (each with its
  `description:` when it has one, Y142) and params. MCP list / get and the two
  HTTP routes return the same data from one service function.
- **Do not:** add a `--phase` filter (sequences carry no phase, Y18); add a UI page.
- **Run:** `timeout 300 uv run pytest tests/test_cli/test_sequence_cmd.py tests/test_api/test_sequences_api.py -q`; regenerate reference docs.
- **Done when:** CLI, MCP and HTTP agree in a test, including a step's description.
- **STOP if:** the HTTP app has no shared service layer to reuse for the listing.

#### L3a-11 · `init --tier bench`: sequence; examples — sonnet
- **Files:** `src/testerkit/init.py` (`sequences/example.yaml` with one step
  `- name: output_voltage` / `test: tests/test_example.py::test_output_voltage`;
  `default_sequence: example` in `testerkit.yaml`), `tests/test_init.py`;
  `git mv examples/04-sidecar-markers examples/04-sequence`;
  sidecars → sequences by hand per before/after §3.7:
  `examples/04-sequence/tests/test_rail.yaml`,
  `examples/05-part-spec/tests/test_rail.yaml`,
  `examples/06-station-catalog/tests/test_rail.yaml`,
  `examples/07-profiles/tests/test_rail.yaml`,
  `examples/12-parallel-sites/tests/test_dual_rail.yaml` — each becomes
  `sequences/<id>.yaml` plus `default_sequence` in that example's
  `testerkit.yaml`; `tests/test_e2e/test_examples.py` (`CHAPTERS`).
- **Run:** `timeout 300 uv run pytest tests/test_init.py -q`; examples chapters 04, 05, 06, 07; chapter 12 by its README command.
- **Done when:** all pass; a bench scaffold's header shows `sequence:  example   (default_sequence)`.
- **STOP if:** a sidecar holds something a sequence step cannot express.

#### L3a-12 · Sequence docs and skills — sonnet (docs-writer)
- **New pages:** `docs/how-to/execution/sequences.md` (create; write a
  sequence, run it, params, sweeps, generators, roles),
  `docs/concepts/execution/sequences.md` (create; step = one of test /
  sequence / prompt, the override order, classes are sequences written in
  code, bare runs).
- **Rewrite:** `docs/tutorial/05-configuration.md` (YAML limits for one test =
  a one-step sequence), `docs/how-to/execution/vector-expansion.md`,
  `writing-tests.md`, `test-context.md`, `docs/how-to/configuration/mock-mode.md`,
  `docs/reference/pytest/markers.md` (`testerkit_params`), the hand-written
  parts of `docs/reference/configuration.md` (sequence file; an "escape
  hatches" section that is the only place `marks:` appears),
  `docs/reference/operator-ui/tests.md`, `docs/how-to/execution/index.md`,
  `docs/concepts/execution/index.md`, `examples/README.md`, `examples/04-sequence/README.md`.
- **Add links** from the L0–L2 pages to the sequence pages (one line each; re-run `audit-crosslinks` only).
- **Skills:** `testerkit-tests`, `testerkit-mocks`, `testerkit-interactive`;
  eval tasks and goldens `evals/golden/r1_sidecar`, `guardband_sidecar`
  (rename to the sequence form; update `evals/tasks.py`, `grader.py`).
- **Run:** `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py -q`; `timeout 300 uv run python evals/check_grader.py`
- **Done when:** `timeout 300 grep -rli "sidecar" docs src/testerkit/skills examples --include=*.md` shows only `docs/_internal/` and file-artifact pages; each page 0 critical.
- **If** a page needs flow control or prompts to make sense, **then** leave
  that section to L3b-7.

#### L3a-13 · Phase-L3a review fixes, code — sonnet
From `.tmp/config-build/review-L3a-{conformance,quality}.md` and `.tmp/page-audits/L3a-pages.md`.
Failing test first for each; one commit per item or tight group.
- **D1 (critical):** vectors with identical condition values (`repeat`, `[25, 25]`) must not collapse as
  retries: retry collapse keys on the vector's identity (index), never its values; distinct node ids per vector.
  A failing repeat → run FAILED.
- **D3:** a step's `test:` may be a class method (`path.py::TestC::test_m`, design §3.2, before/after §3.7)
  with the class's fixtures and markers; restore examples 04/05/06/12's test classes (before/after §3.7:
  "the test file is untouched"; old text at 486a0c1b) where they were flattened only to fit.
- **D4 / G8 (coordinator ruling reversed):** pytest internals are allowed where no public API exists, each use
  in ONE small helper module with a test pinning it. Use pytest's fixture lookup at collection so "a test
  argument with no value" is a load error before any step runs (Y21), naming file, step and argument.
- **D5:** `@pytest.mark.parametrize` on a step's test is the code layer (Y79): honour it when the step states
  no `params:`/`sweeps:` for those names; if it cannot be honoured, a load error with the fix — never silent.
- **D6:** `step_path` stays the step name at top level (Y76) whether or not the sequence has `sweeps:`.
- **D7:** module `pytestmark` TesterKit markers join the code layer of the merge (stating a field replaces it;
  `null` removal works); `EffectiveStep.params` is the single source (drop the second merge); merge errors name the step.
- **D8:** `testerkit_params` on a bare test supplies an argument with no default.
- **D9:** inline markers and profiles keep the old sweep value type; a generator/`{param:}` mapping there is a
  load error (Y117 defers Python generators). JSON Schema shows generators as `{linear: {…}}`.
- **D10:** conftest.py at every folder level from root to the test's folder reaches the step; dotted refs too or a load error.
- **D11:** range strings in `sweeps:` give the ‡ text; the text fires only for range-shaped strings.
- **D12:** a `when:` name supplied by the step's `params:` is a valid source, and band selection reads it.
- **D13:** the vector preview includes the code-layer sweeps; `testerkit validate` reports unresolvable
  `test:`, `requires:` naming no step, a param with no test argument, a bad `roles:` target, unknown `default_sequence`.
- **D2:** operator UI / HTTP launch and MCP `testerkit_run` run `default_sequence` when no test path is given,
  and take an optional `sequence` input (= CLI `--sequence`; MCP ⇔ HTTP ⇔ CLI parity).
- **G3 (stopgap until L7-2):** `--test-profile` with a sequence prints one warning line that profile limits
  and markers don't reach sequence steps yet; `testerkit_limits` help text worded for today.
- **G6:** `--sequence X <missing path>` errors like pytest; `--sequence X --no-sequence` is a usage error.
- **Quality minors/nits** in `review-L3a-quality.md` that are not DESIGN; N7 stale comment; `expand.py`
  docstrings stop naming `{linspace: …}`.

#### L3a-14 · Phase-L3a review fixes, docs and skills — sonnet (docs-writer)
After L3a-13. Page-audit criticals/warnings (`.tmp/page-audits/L3a-pages.md`) and D14 a–h, D15: the
reference sequence example validates; no sidecar in mock-mode.md; `auto_answers`/`requires`/`on_fail` not
documented as working until L3b; "eight markers"; class-method steps and parametrize per L3a-13; test-pipeline
skill runnable end to end. **Per-page loop (CLAUDE.md): fix one page → re-audit → 0 critical → next.**

### 13.2 Phase L3b — flow control, prompt steps, sub-sequences

#### L3b-1 · Call and prompt step models; one dialog shape — sonnet
- **Goal:** design §3.2, §3.8; Y75, Y112, Y113, Y65 (pydantic check).
- **Files:** `pyproject.toml` (pydantic constraint), `src/testerkit/models/sequence.py`
  (`CallStep`, `PromptStep`, the step union), `src/testerkit/models/test_config.py`
  (`PromptConfig`, `Limit`), `tests/test_config/test_sequence_models.py`.
- **Steps:**
  1. Rule 13 for pydantic: run `timeout 300 uv run pip index versions pydantic`,
     quote its output, then raise the constraint in `pyproject.toml` (line 42,
     `pydantic>=2.0`) to `>=2.5`, unconditionally — callable discriminators
     need 2.5, and L6-1 (asset kinds) relies on them too. STOP only if the
     output shows no 2.5 or later release.
  2. A step is exactly one of `test:` / `sequence:` / `prompt:`, chosen by a
     callable discriminator on which key is present; none or more than one =
     `ConfigError` naming the step.
  3. `CallStep` carries the same fields as a test step with `sequence` in
     place of `test`. `PromptStep` accepts exactly `name`, `prompt`, `params`,
     `sweeps`, `requires`, `on_fail`, `description`, `auto_answer`.
  4. `PromptConfig`: `prompt_type` = `confirm | choice | text | number`
     (`input` errors with "use `text`"); add `unit`, `limit` (one limit entry;
     its `unit` defaults to the prompt's). A one-line string = a confirm
     prompt. A text answer's limit uses `EQ` / `NE` with a text `nominal` that
     must be one of `choices` — `Limit.nominal` accepts text for those two
     comparators only.
  5. Load errors: a `limit:` in a `prompts:` entry plus the same name in the
     step's `limits:`; an unknown `{name}` placeholder in a message; an
     `auto_answers:` key naming no prompt of that step; a choice stand-in not
     in `choices`.
- **Do not:** add `auto_answer` to `PromptConfig` (it is a step key, Y112).
- **Superseded by Y161 (L3c-10):** step 3's "`CallStep` carries the same fields as a test step" — a call step carries only `params`, `sweeps` and call-own fields.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_sequence_models.py tests/test_config/test_models.py tests/test_execution/test_prompt_fixture.py -q`
- **Done when:** the design §3.8 example validates; each error has a test.
- **Server pair:** S-0 (`models/test_config.py`).
- **STOP if:** text `nominal` cannot be added without changing how numeric limits are stored.

#### L3b-2 · `requires:` — sonnet
- **Goal:** design §3.7; Y8, Y19, Y88.
- **Files:** `src/testerkit/execution/sequence.py`,
  `src/testerkit/pytest_plugin/hooks.py` (`pytest_collection_modifyitems`,
  `pytest_runtest_setup`), `tests/test_execution/test_sequence_requires.py` (create).
- **Steps:** names resolve at the step's own level, then outward. Load errors:
  unknown name; a later step; a cycle. Selecting X (`-k`, a node id) also runs
  everything X requires, transitively, in sequence order, in this run. A failed
  or errored requirement → X is SKIPPED with the reason naming the step. A
  required call step must pass whole.
- **Do not:** count passes from an earlier run; use a third-party dependency plugin.
- **Superseded by Y162 (L3c-15, tests only):** a requirement is met only by PASSED or DONE; SKIPPED, FAILED and ERRORED all make the dependent SKIPPED with a message naming the requirement and how it ended.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_requires.py -q`
- **Done when:** each rule is tested, including `-k` pulling in a requirement
  and `--sequence <id>` with test paths / `-k` / `-m` pulling in the
  requirements of the steps that match (Y137, L3a-3 step 6).
- **STOP if:** deselected items cannot be restored with public pytest API.

#### L3b-3 · `on_fail` — sonnet
- **Goal:** design §3.7; Y20, Y75.
- **Files:** `src/testerkit/execution/sequence.py`, `src/testerkit/pytest_plugin/hooks.py`
  (`pytest_runtest_makereport`), `tests/test_execution/test_sequence_on_fail.py` (create).
- **Steps:** `on_fail: continue` (default, every step type) | `stop`, at
  sequence or step level. `stop` acts after retries are exhausted and behaves
  like `-x`: the current step finishes, teardown runs, unstarted steps are
  recorded not-started through the existing manifest.
- **Do not:** add `always:` cleanup steps (ROADMAP).
- **Superseded by Y158 (L3c-11):** a calling step's `on_fail` default is `propagate`; "inside a loop or call it ends the run unless the calling step says `continue`" is now `propagate` / `continue` / `stop` on the calling step.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_on_fail.py tests/test_execution/test_outcome_cascade.py -q`
- **Done when:** stop-after-retries and continue are both tested; not-started steps appear in `StepsQuery`.
- **STOP if:** a retried step triggers stop before its last attempt.

#### L3b-4 · Prompt steps and judged prompts — sonnet
- **Goal:** design §3.8; Y75, Y87 (`step_target` = message text).
- **Files:** `src/testerkit/execution/sequence.py`, `src/testerkit/prompts/core.py`,
  `src/testerkit/pytest_plugin/__init__.py` (`prompt` fixture),
  `src/testerkit/pytest_plugin/hooks.py`, `src/testerkit/api/dialogs/manager.py`,
  `tests/test_execution/test_sequence_prompts.py` (create).
- **Steps:**
  1. A prompt step asks through `prompts.ask` (terminal or UI dialog). Message
     placeholders `{name}` fill from the step's own params; the filled message
     is recorded in the dialog event.
  2. Outcome: no limit → DONE; meets → PASSED; misses → FAILED; operator
     Stop / cancel / timeout → run TERMINATED with cleanup.
  3. Record every answer as a typed output on the step; a judged number is
     also a measurement named by the step name (or the `prompts:` key); text
     answers are not measurements.
  4. Step row: `step_type = "prompt"`, `step_target` = the message text.
  5. A prompt step may take `sweeps:` (one ask and one vector row per vector).
  6. A test-asked prompt (`prompt("key")`) with a `limit:` is judged by the
     same resolver as `verify`; a miss fails the test.
  7. Multi-site: each site's run asks, titled with the site.
- **Reuse:** `resolve_limit`, the `Limit` check, the dialog manager.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_prompts.py tests/test_execution/test_prompt_fixture.py tests/test_dialogs -q`
- **Done when:** the four outcomes and both placements are tested.
- **STOP if:** the measurement record cannot be written from a prompt step without a test function.

#### L3b-5 · Stand-in answers for CI — sonnet
- **Goal:** design §3.9; Y112, Y75(10).
- **Files:** `src/testerkit/prompts/core.py` (`_auto_confirm`),
  `src/testerkit/api/dialogs/manager.py` (lines 162–181),
  `src/testerkit/pytest_plugin/hooks.py` (`--auto-confirm`),
  `src/testerkit/pytest_plugin/markers.py` (`testerkit_auto_answers`),
  `src/testerkit/execution/profiles.py` (`resolve_test_phase`),
  `tests/test_execution/test_auto_answers.py` (create).
- **Steps:** switch order `--auto-confirm` → `TESTERKIT_AUTO_CONFIRM` (the
  profile key comes in L7-5); off = stand-ins ignored, the operator is asked.
  On: a confirm is pressed Continue; any other prompt uses its stand-in
  (`auto_answer` on a prompt step, `auto_answers[<name>]` on a test step or as
  a sequence default; a value may be `{param: name}` from the step's own
  params); no stand-in = `ConfigError` naming the step. Stand-ins are judged
  like real answers. Any run that used an automatic answer is stamped
  `development`. Both auto paths change the same way.
- **Do not:** fall back to the limit's nominal (ROADMAP); supply an identity value automatically.
- **Superseded by Y152 (L3c-12):** "any run that used an automatic answer is stamped `development`" — the switch alone demotes at run start, like mocks.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_auto_answers.py tests/test_dialogs tests/test_execution/test_phase_and_mocks.py -q`
- **Done when:** first-choice / empty-string behaviour is gone from both paths and tested.
- **STOP if:** an example relies on the old first-choice behaviour — list it.

#### L3b-6 · Sub-sequences and `{output:}` — sonnet
- **Goal:** design §3.11, §3.6, §1.5 (calling-step tier); Y21, Y88, Y111, Y75(7).
- **Files:** `src/testerkit/execution/sequence.py`, `src/testerkit/pytest_plugin/hooks.py`,
  `tests/test_execution/test_sequence_calls.py` (create).
- **Steps:**
  1. A call step passes `params:` (declared names of the callee only) and
     optional `sweeps:` (keys must be the callee's declared params). The call
     is a group row: `step_type = "sequence"`, `step_target` = the called
     sequence id; children have `step_path = "<call>/<child>"`. Reuse the
     class-container mechanism for the group row.
  2. Tier order: code default < callee's sequence default < calling step <
     step. The caller's own sequence-level defaults do not flow into the
     callee. A caller never addresses a step inside the callee.
  3. Child step names are unique per level; `requires:` never reaches into
     another group's children; a group can be required whole.
  4. `{output: step_name}` in a step's `params:` takes an earlier prompt
     step's answer and implies `requires:`. Referencing a prompt step that has
     its own `sweeps:` = load error.
  5. A sequence that calls itself, directly or through others = load error
     naming the chain.
- **Do not:** add inline loop steps or a YAML step that calls a class (ROADMAP).
- **Superseded by Y161 (L3c-10):** step 2's "calling step" tier is gone; a caller sets only the callee's declared `params:` (and role names).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_calls.py tests/test_steps_query -q`
- **Done when:** the before/after §3.8 `buck` + `temp_points` pair runs and its
  step rows match before/after §4.2.
- **STOP if:** the unique key `(step_path, step_retry, vector_outer_index)` collides for a looped call.

#### L3b-8 · Phase-L3b review fixes, code — sonnet
From `.tmp/config-build/review-L3b-{conformance,quality}.md`. Failing test first (reuse each repro); one
commit per item or tight group. Every DEFECT in the conformance review and every CRITICAL/MAJOR/MINOR in the
quality review that is not DESIGN, first the false passes and operator-safety ones: a judged prompt compares
its answer (numeric `limit:` on text/choice/confirm = load error; int answer to number prompt judged);
operator Stop/cancel is never retried (`rerun_except`); sequence-level `on_fail: stop` honoured for a failing
call; group row `step_index` = its position at its level (tree correct); `-k`/`-m` pull in a required call;
`{output:}` from an unanswered prompt → SKIPPED, and rejected at load where it can't work; stand-in precedence
function > class > module on every route; `auto_answer: {param:}` checked at load; JSON Schema accepts the
one-line `prompt:`; prompt `limit:` + `limits:` rejected across layers and markers; `--auto-confirm` restores
`os.environ`; `validate` covers prompt and call steps; narrowed-away prompt step keeps `step_type: prompt`;
auto path emits dialog events. Plus coordinator rulings: **G1(3)** a callee sequence's own `on_fail` default
loses to the calling step (Y111 tier order; a callee *step's* own `on_fail` still wins); **G4** sequence-level
`auto_answers:` are defaults for prompt steps too (before/after §3.8); **G8** with the switch on, a prompt step
with no stand-in is a load error at collection (test-asked prompts stay a run-time error); **G9** a mistyped
number in the operator UI re-asks, as the terminal does.

#### L3b-9 · Phase-L3b review fixes, docs — sonnet (docs-writer)
After L3b-8: D15 (`prompt_type: input` example in reference/configuration.md) and every docs finding in both
reviews; pages describe L3b-8's behaviour. Per-page loop with the re-audit report SAVED to
`.tmp/page-audits/L3b9-<page>.md`.

#### L3b-7 · Flow docs, example and skill — sonnet (docs-writer)
- **Pages:** `docs/how-to/execution/operator-prompts.md`,
  `docs/how-to/execution/sequences.md` (add requires, on_fail, prompt steps,
  stand-ins, sub-sequences), `docs/concepts/execution/outcomes.md`,
  `docs/concepts/execution/sequences.md`, `docs/reference/pytest/markers.md`
  (`testerkit_auto_answers`), `docs/reference/operator-ui/live.md`.
- **Example:** `examples/04-sequence/sequences/flow.yaml` (create) with a
  prompt step, `requires:`, `on_fail: stop` and a call; add a second case to
  `tests/test_e2e/test_examples.py` running it with `--sequence flow --auto-confirm`.
- **Skill:** `testerkit-tests` (flow section, pointing at the pages).
- **Run:** examples chapter 04; `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py -q`
- **Done when:** each page 0 critical; the example passes.
- **STOP if:** a YAML choice value in an example is a bare `yes` / `no` (it must be quoted, design §3.8).

### 13.3 Phase L3c — end-of-L3 owner decisions

From the owner's end-of-L3 pause (2026-11-30), recorded as Y147–Y175
(`sequences-and-yaml.md`; decision text in `.tmp/config-build/L3-pause-decisions.md`).
Every card here changes code built in phases D–L3b, so the rows are the
contract: a card builds exactly its Y rows. As-built facts (file:line) are in
`.tmp/config-build/recording-model-map.md`; the "Files" lines name functions to
find by name if lines moved. Data-model cards come first, UI and API next,
docs last. Cards run one at a time in the order shown (rule 18); L3c-1 → L3c-5
are a chain. A "Server pair" line below is a §17 item: the coordinator confirms
the pair before the commit (rule 19); a card never invents a column, event field
or key that its Y row does not name. Every card writes its failing tests first
(rule 10), and a Run line names test files, never a `-k` filter that could
select nothing.

**Coordinator rulings on the recording agent's ambiguities (2026-12-01; consistency calls, not new design).** Each is folded into its card body below; the list is the record, and the card text is what a builder follows:
- **L3c-10 call-own fields:** a call step keeps `name`, `description`, `on_fail`, `requires`, `params`, `sweeps` (keyed by the callee's params) and `roles` (the callee's declared role names, Y156); it loses every field that addresses the callee's insides by name (Y161), `marks` and `auto_answers` included.
- **L3c-3 unrun call:** gets a group record with its not-started message.
- **L3c-6 harness:** one context object for every level, no root / child API (decision 5, Y153); `harness.run_context` is removed like the fixture; a removed name errors with the replacement.
- **L3c-19 names file:** the generated `ConditionKey` enum goes; the optional project names file is a map of names with optional `description:`, opt-in, used for typo warnings and shared analytics names only; it declares no units (Y168: a unit comes from where the value is declared).
- **L3c-24 Show filter:** URL values `all` (default), `ran`, `not_run`.
- **L3c-11 `propagate`:** calling steps only, as decided.
- **L3c-12 `auto_answered` at rest:** answered by Y175 (decision 30): the at-rest mark is `source_method: stand_in` on the answer's input / output entry.
- **L3c-4 run-level values:** answered by Y175: `RunEnded` carries the run's `inputs` / `outputs` (like `StepEnded`), so run-level values ride on the run's own end event; every recorded value carries `source_method`.
- **L3c-18 / Y90:** a station that is detected but is not in the profile's `stations:` list is still an error (Y90); only "no station detectable" changes (Y167).
- **L3c-8:** the reservation is attributed through the event fields that exist (`step_index`, `step_retry`); no new field.
- **L3c-9:** a step's `roles:` target is checked against the sequence's declared roles only when the sequence declares `roles:`; otherwise it is checked against the station's role names (names match, the simple path).

#### L3c-1 · A message on run, step and vector rows — sonnet
- **Goal:** Y147 (amends Y138's "no new column"), Y175 (the field on all three
  end events), Y176 (any stated reason on any outcome; the run row too;
  names); design §8.2.
- **Files:** every place that enumerates the step columns (find them with
  `timeout 300 grep -rln "step_target" src`): `src/testerkit/data/schemas.py`
  (`RUN_ROW_SCHEMA`), `src/testerkit/data/backends/_row_helpers.py`
  (`RunParquetRow`, `build_step_row`, `build_vector_row`),
  `src/testerkit/data/backends/_event_accumulator.py`,
  `src/testerkit/data/backends/parquet.py`, `src/testerkit/data/_accumulator_pool.py`,
  `src/testerkit/data/_runs_duckdb_daemon.py`, `src/testerkit/data/run_store.py`,
  `src/testerkit/data/live_projection.py`,
  `src/testerkit/data/measurement_projection.py`,
  `src/testerkit/data/read_models.py`, `src/testerkit/analysis/steps_query.py`
  (`StepsQuery`), `src/testerkit/ontology/testerkit.yaml`;
  `src/testerkit/data/events.py` (`StepEnded`, `VectorEnded`, `RunEnded`);
  `src/testerkit/data/models.py` (`error_message` on the step and vector
  models), `src/testerkit/execution/run_scope.py`, `src/testerkit/execution/harness.py`,
  `src/testerkit/client.py` (today's `error_message` writers),
  `src/testerkit/pytest_plugin/hooks.py` (skip reasons), `tests/test_data/`,
  `tests/test_execution/test_step_message.py` (create).
- **Steps:**
  1. Add one nullable string column per level, named like the outcome
     columns: `step_message` on step rows, `vector_message` on vector rows,
     `run_message` on the run row (Y176). A record's message is why it ended
     as it did, and any explicitly stated reason is kept on ANY outcome. None
     is synthesized for a failure judged by limits; a record with no stated
     reason has none.
  2. Fill it with: the skip reason (narrowed away — Y138's text "not selected
     (narrowed by <what>)" — unmet `requires:`, `pytest.skip` text); the
     explicit text of `fail("…")` on a step or vector and an AssertionError's
     text; the error text, `ExcType: message` (never the traceback); the
     termination cause (a prompt cancel carries its own text); on the run row,
     only when the run ends abnormally (operator Stop, Ctrl-C, a crash outside
     any step). Setup-phase skips (profile `skip: true`, `skipif`) have no
     step row until L3c-3 and are not built here.
  3. The in-memory `error_message` on the step and vector models carries the
     value; rename it to `message` on those two models (like `outcome`) and in
     the harness and the client (settled here; `SiteCompleted.error_message`
     and the site runner's own `error_message` are site fields and stay).
  4. Carry it from the producer to the row on every path that writes error
     text today (pytest plugin, `TestHarness`, results client). `StepEnded`,
     `VectorEnded` and `RunEnded` have no text field today, so the carrier is
     one nullable `message` field added to each of those three end events
     (owner-approved, Y175, Y176; named like `outcome`), additive inside the
     0.2 stamp (no other event field); the accumulator folds it into
     `step_message` / `vector_message` / `run_message`, one route, no second
     store.
  5. Regenerate the reference docs (rule 14).
- **Do not:** add a separate skip-reason or error column; store a traceback;
  add a description column (Y110, Y142); fill the message of not-started rows
  here (L3c-3); synthesize a message for a limit failure.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_step_message.py tests/test_data tests/test_steps_query -q`
- **Done when:** a skipped step, an errored step, an operator-stopped step, a
  step ended by `fail("why")` and an assertion failure each show their text at
  rest and in `StepsQuery`; a limit failure and a PASSED row have none; an
  abnormally ended run has `run_message`, a normal run has none; the grep for
  the old `error_message` writers shows one route.
- **Server pair:** S-2 (three new columns and the three event fields) — §17.
- **STOP if:** carrying the text needs any event change other than the one
  additive nullable `message` on `StepEnded`, `VectorEnded` and `RunEnded`
  inside the 0.2 stamp (D-6; Y174 (28c); Y175, Y176).

#### L3c-2 · Plan entries stored pre-expansion; `step_type` and `vector_outer_index` in the plan — sonnet
- **Goal:** Y148 (first part), Y149 (6c).
- **Files:** `src/testerkit/data/models.py` (`CollectedItem`),
  `src/testerkit/data/events.py` (`StepsDiscovered`),
  `src/testerkit/pytest_plugin/hooks.py` (where the plan items are built),
  `src/testerkit/execution/sequence.py` (effective `sweeps:` per step),
  `src/testerkit/data/backends/_row_helpers.py` (`_append_not_started`),
  `src/testerkit/data/backends/_event_accumulator.py`,
  `tests/test_execution/test_plan_entries.py` (create).
- **Steps:**
  1. Each plan (manifest) entry carries `step_type` and `vector_outer_index`,
     so a not-started row has the right type and there is one row per planned
     pass. `_append_not_started` stops hard-coding `"test"`. With step 2 the
     two fit together as follows: a step inside an outer pass loop (a
     sequence-level or call sweep, or a class-level sweep) still has ONE plan
     entry; the entry carries the outer sweep definition, and the planned
     passes (each with its `vector_outer_index`) are expanded from it at
     materialization, never stored one per pass.
  2. The plan is stored pre-expansion: one entry per step carrying its vector
     definitions — the effective `sweeps:` / `testerkit_sweeps` with
     `{param:}` resolved, the `parametrize` argument lists, and the sources of
     the in-body `vectors` matrix — plus `vector_count_planned`. The plan
     event is bounded by the number of steps, not the number of vectors.
     `StepsDiscovered.items` is typed `list[dict[str, str | int | None]]`
     today; the item value type widens to hold the vector definitions (nested
     lists), and the docstring's 4K indexed-JSON cap is re-checked for it.
  3. Placeholder vectors for unrun points are expanded from those definitions
     at materialization with the existing generators (L3a-6), never a second
     expander.
- **Do not:** emit per-point events; add a plan field not named in steps 1–2;
  fill `step_message` (L3c-3).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_plan_entries.py tests/test_execution/test_sequence_sweeps.py tests/test_steps_query -q`
- **Done when:** a 1000-point sweep adds one plan entry, and its plan event
  size does not grow with the vector count; the same holds for a step inside a
  1000-pass sequence-level sweep; an unrun prompt step has `step_type: prompt`.
- **Server pair:** S-2 (`StepsDiscovered` item shape) — §17.
- **STOP if:** the in-body `vectors` matrix's sources cannot be recorded
  without evaluating the test body.

#### L3c-3 · Not-started, skipped and unrun-sweep records derived from the plan — sonnet
- **Goal:** Y148 (messages), Y149 (6, 6b), Y147.
- **Files:** `src/testerkit/pytest_plugin/hooks.py`
  (`pytest_collection_modifyitems`: narrowing, deselect),
  `src/testerkit/execution/sequence.py`,
  `src/testerkit/data/backends/_row_helpers.py` (`_append_not_started`),
  `src/testerkit/data/backends/_event_accumulator.py`,
  `src/testerkit/data/read_models.py` and `src/testerkit/analysis/steps_query.py`
  (`StepsQuery`; the `steps` view that folds placeholders),
  `tests/test_execution/test_not_started_records.py` (create).
- **Steps:**
  1. A sweep point that never ran is a VECTOR placeholder under its step: no
     outcome, its sweep values as `inputs`, a not-started `step_message`. Not
     a step placeholder that the `steps` view folds away. Same derived path as
     the other not-started records: from the plan event, no per-point events.
  2. Narrowed-away steps are decided at collection: the skip reason goes in the
     item's plan entry, the item is deselected (it does not run through
     pytest), and its SKIPPED row is derived from the plan like a
     not-started row — zero events per skipped item. Unmet `requires:`
     (run-time) keeps the per-item path.
  3. Not-started rows carry `step_message` saying why, e.g. "not started: run
     stopped after `wiring` failed (on_fail: stop)", "not started: operator
     pressed Stop at `confirm_load`" ‡ (the owner's examples; the coordinator
     shows the final texts at the phase review).
  4. An unrun call (a call step that never started) gets a group record with
     its own not-started message, like every other planned record; its
     children follow under it.
- **Reuse:** L3c-1's field; L3c-2's plan entries; L3b-3's not-started manifest.
- **Do not:** run a deselected item to record it; add per-point events; change
  the `requires:` run-time path.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_not_started_records.py tests/test_execution/test_sequence_on_fail.py tests/test_execution/test_sequence_requires.py tests/test_steps_query -q`
- **Done when:** a stopped run with a 3-point swept step after the stop shows 3
  vector placeholders under one step row; a narrowed-away step has a SKIPPED row
  and zero events; both carry text.
- **Server pair:** S-2 (derived rows) — §17.
- **STOP if:** a deselected item breaks `-k` pulling in a requirement (L3b-2).

#### L3c-4 · Run row `inputs` / `outputs` filled; the parquet file-level `custom_metadata` copy removed — sonnet
- **Goal:** Y153 (data half), Y175 (run-level values ride on `RunEnded`).
- **Files:** `src/testerkit/data/events.py` (`RunEnded`: gains `inputs`,
  `outputs` and the unit / pin maps, shaped like `StepEnded`'s),
  `src/testerkit/execution/run_scope.py` (the `RunEnded` emission in
  `finalize`), `src/testerkit/data/backends/_event_accumulator.py` (the
  `RunEnded` fold), `src/testerkit/data/backends/_row_helpers.py`
  (`build_run_row`), `src/testerkit/data/backends/parquet.py` (the file-level
  `custom_metadata` write, batch and streaming, and its read near
  `file_meta["custom_metadata"]`), `src/testerkit/data/exporters/json_exporter.py`,
  `csv_exporter.py`, `hdf5.py` (their reads of that copy),
  `src/testerkit/pytest_plugin/__init__.py` (the `custom_metadata=` argument at
  run start), `tests/test_data/`.
- **Steps:**
  1. Run row `inputs` / `outputs` are filled instead of the hard-coded `{}` in
     `build_run_row`. `RunEnded` gains the run's `inputs` / `outputs` (and
     the unit / pin maps) exactly as `StepEnded` carries a step's (owner
     approved, Y175); no new event type. The run's inputs (L3c-5's
     top-sequence params, `configure(..., level="run")`) and outputs
     (`observe(..., level="run")`, a `prompt: level: run` answer) are held
     on the run's context while the run is open and emitted on `RunEnded`;
     the accumulator folds them into the run row. No other event carries a
     run-level value.
  2. Remove the parquet file-level `custom_metadata` copy (batch and
     streaming) and the exporter / reader lines that read it. Decision 5
     removes the copy and the `RunContext` API (L3c-6); it does not name the
     `custom_metadata` field on `RunStarted` or `TestRun`, so those fields stay
     unless L3c-6 shows nothing writes them (then report; do not delete on your
     own). `environment_json` stays.
  3. Regenerate the reference docs (rule 14).
- **Do not:** add an event type or any event field beyond the `RunEnded`
  fields above; keep a file-level `custom_metadata` alias.
- **Run:** `timeout 300 uv run pytest tests/test_data tests/test_data/test_golden_corpus.py tests/test_server_contract.py -q`
- **Done when:** a run-level `observe(..., level="run")` value is in the run
  row's `outputs` at rest (carried on `RunEnded`); no code path writes the
  parquet file-level `custom_metadata`.
- **Server pair:** S-2 (run row `inputs` / `outputs` now filled; `RunEnded`
  gains `inputs` / `outputs`; the parquet file-level copy gone) — §17.
- **STOP if:** the golden corpus or the server contract needs a stamp bump
  beyond 0.2 (Y174 (28c)), or a reader of the removed copy exists outside the
  files above.

#### L3c-5 · Parameters recorded at the level they are declared — sonnet
- **Goal:** Y151 (not a new design; fixes the L3b-8 D12 gap and the hard-coded
  `inputs {}` of the run row).
- **Files:** `src/testerkit/pytest_plugin/hooks.py` (`_ensure_class_container`,
  the group row's `start_step`), `src/testerkit/execution/run_scope.py`,
  `src/testerkit/execution/sequence.py`,
  `src/testerkit/data/backends/_row_helpers.py` (`build_run_row`),
  `tests/test_execution/test_sequence_calls.py`,
  `tests/test_execution/test_sequence_params.py`.
- **Steps:**
  1. A call's `params:` are recorded as `inputs` on the call's group row, like
     every other level.
  2. The run row's `inputs` are the top sequence's params, with the final
     values after defaults, profile and command line, carried on `RunEnded`
     (L3c-4, Y175).
- **Do not:** change step or vector inputs; record undeclared names.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_calls.py tests/test_execution/test_sequence_params.py tests/test_steps_query -q`
- **Done when:** the `sub` group row of the before/after §3.8 pair has the
  call's params in `inputs`, and the run row has the top sequence's params.
- **Server pair:** none beyond L3c-4.
- **STOP if:** two levels disagree about one name (report the case; do not
  choose).

#### L3c-6 · One `context` for every level; `run_context` and `RunContext` removed — sonnet
- **Goal:** Y153 (API half).
- **Files:** `src/testerkit/pytest_plugin/__init__.py` (the `context` and
  `run_context` fixtures), `src/testerkit/execution/harness.py` (`Context`,
  `configure`, `observe`), `src/testerkit/execution/run_scope.py` (`RunContext`),
  `src/testerkit/models/sequence.py` (`PromptStep`: `level`),
  `src/testerkit/execution/sequence.py`, `src/testerkit/prompts/core.py`
  (`record_answer`), `src/testerkit/pytest_plugin/hooks.py`,
  `src/testerkit/execution/harness.py` (`TestHarness.run_context`),
  `tests/test_execution/test_context_levels.py` (create),
  `docs/reference/pytest/fixtures.md` (docs card).
- **Steps:**
  1. Default: `configure` writes inputs and `observe` writes outputs of the
     record you are in when you call it — the run record in a session fixture
     or conftest before the first step; the step or vector record in a test.
  2. `level="run"` keyword on `configure` and `observe`: the only non-default
     value; it names the root, never an arbitrary ancestor; any other value is
     a `pytest.UsageError` naming the allowed value.
  3. YAML parity: `level: run` on a prompt step; the answer lands on the run
     record; the observation event still carries the emitting step's path.
  4. One context object for every level (decision 5, Y153): the harness
     exposes the same single context, and `harness.run_context` is removed
     like the fixture; no root / child API is left for users. Remove the
     `run_context` fixture, the `RunContext` class (`set` / `get` / `update` /
     `as_dict`) and its uses. A removed name errors with the replacement: a
     registered stub fixture for `run_context` and an attribute for
     `harness.run_context` that raise `pytest.UsageError` naming `context`
     and `level="run"`.
  5. Regenerate the reference docs (rule 14).
- **Do not:** add levels other than `run`; handle an identity set after the run
  starts (separate owner discussion, Y153); add a second context type.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_context_levels.py tests/test_execution/test_prompt_fixture.py tests/test_execution/test_sequence_prompts.py -q`
- **Done when:** a session autouse fixture calling
  `context.configure("x", 1, level="run")` puts `x` in the run row's `inputs` at
  rest; a prompt step with `level: run` puts its answer in the run row's
  `outputs`; `run_context` is gone.
- **Server pair:** none beyond L3c-4.
- **STOP if:** the harness path cannot work with the single context without a new public
  name.

#### L3c-7 · A swept step's row carries the variant-less `step_target` — sonnet
- **Goal:** Y154 (extends Y76, Y113, Y134).
- **Files:** `src/testerkit/data/backends/_event_accumulator.py` (step key; the
  last `StepStarted` wins), `src/testerkit/pytest_plugin/hooks.py` (where
  `step_target` is set), `tests/test_steps_query/`.
- **Steps:** the step row of a swept or parametrized step has
  `step_target` = the `test:` value / node id without the variant id
  (`tests/test_rail.py::test_rail`), the same rule as a sequence step's `test:`
  value (Y76); each variant's id stays on its vector row.
- **Do not:** add a column; change vector rows.
- **Run:** `timeout 300 uv run pytest tests/test_steps_query tests/test_execution/test_sequence_sweeps.py -q`
- **Done when:** a step swept over `vin` has `step_target` without `[…]`, its
  vector rows keep their ids.
- **Server pair:** none (value of an existing column) — §17.
- **STOP if:** the variant-less value cannot be taken from the collected item
  without parsing the id string.

#### L3c-8 · The step row's `instruments` list at every tier — sonnet
- **Goal:** Y155 (supersedes L3a-8's per-measurement `instrument_role` for
  re-pointed roles).
- **Files:** `src/testerkit/data/backends/_event_accumulator.py` (the
  per-step reservation fold), `src/testerkit/pytest_plugin/hooks.py` (role
  fixtures and reservations), `tests/test_execution/test_step_instruments.py`
  (create).
- **Steps:** the step row's existing `instruments` list holds role +
  definition + resource that filled each role the step used, filled by the
  per-step reservation at every tier, with or without fixture connections. A
  measurement carries its own `instrument_role` / `uut_pin` only when taken
  through a fixture connection. `InstrumentReserved` carries only `step_index`
  and `step_retry` (the map's G7: `step_index` repeats), so attribute each
  reservation to the OPEN step — the latest `StepStarted` with that
  `step_index` / `step_retry` that has no `StepEnded` yet, in event order — not
  to every step row with that index.
- **Do not:** stamp `instrument_role` on a measurement for a re-pointed role;
  add a field to any event.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_step_instruments.py tests/test_execution/test_sequence_roles.py -q`
- **Done when:** two steps running one test on two meters each list their own
  meter; two steps that share a `step_index` do not share lists.
- **Server pair:** none (existing field, derived rows) — §17.
- **STOP if:** the open-step attribution still cannot tell two steps apart
  without a new event field — report with the repro (the map's G7).

#### L3c-9 · Roles: the sequence's own vocabulary; the re-point reaches every request — sonnet
- **Goal:** Y156 (step side; the profile `roles:` adapter is L7-1), Y163.
- **Files:** `src/testerkit/models/sequence.py` (`SequenceConfig.roles`,
  `SequenceStep.roles`), `src/testerkit/execution/_state.py`
  (`set_current_step_aliases`), `src/testerkit/execution/accessors.py`,
  `src/testerkit/pytest_plugin/hooks.py` (role fixtures,
  `pytest_runtest_setup`), `src/testerkit/execution/sequence.py` (load
  checks), `tests/test_execution/test_sequence_roles.py`.
- **Steps:**
  1. Roles bind automatically by name: the sequence role name is the station
     role name; no mapping anywhere by default.
  2. A sequence may declare its roles: `roles: [meter_a, meter_b]`. A sequence
     names only its own roles.
  3. A step's `roles: {dmm: meter_b}`: the key is the reused test's argument
     name, the value is a role of the sequence — never a station's role name.
     The target is checked against the sequence's declared `roles:` when the
     sequence declares them; a sequence that declares none is not required to
     (the simple path: names match), and the target is then checked against
     the role names the station binds. Declaring `roles:` is never needed for
     the two-meter case.
  4. The re-point applies to every request for `dmm` within that step: the
     test's arguments, `instrument("dmm")` and any function-scoped
     fixture or helper the test uses (e.g. `settled_dmm(dmm)`); the YAML never
     names helpers. A session-scoped fixture that requests a re-pointed role is
     a load error for that step. The load check "test does not use the role
     name" becomes "something in the step requests the role".
  5. An unbound role at load is an error naming the sequence role and the
     station.
- **Do not:** add a profile `roles:` (L7-1), a `--role` flag or capability
  matching (not adopted, Y156); let the station file name a sequence role.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_roles.py tests/test_execution/test_sequence_markers.py -q`
- **Done when:** one test runs against two roles as two steps with no
  `roles:` declared on the sequence; a helper fixture that takes `dmm` follows
  the re-point; the session-scoped case and the unbound case each error as
  written.
- **Server pair:** none (load checks only) — §17.
- **STOP if:** the requests a step makes cannot be listed at load without
  running fixtures; role fixtures are session-scoped today (`hooks.py`: "cannot
  change per step"), so a function-scoped re-point that a helper requesting
  `dmm` follows needs a mechanism the decision does not name: report the
  options.

#### L3c-10 · Call steps carry only params; `{param:}` in limit bounds and `characteristic:` — sonnet
- **Goal:** Y161 (13b, 13c; amends Y111, Y21, Y55).
- **Files:** `src/testerkit/models/sequence.py` (`CallStep`),
  `src/testerkit/models/test_config.py` (limit bounds, `characteristic:`),
  `src/testerkit/execution/sequence.py` (the calling-step tier),
  `src/testerkit/pytest_plugin/hooks.py`, `src/testerkit/cli/validate.py`,
  `tests/test_config/test_sequence_models.py`,
  `tests/test_execution/test_sequence_calls.py`.
- **Steps:**
  1. A call step sets only what the callee declares in its `params:` (and
     the role names it declares, Y156). A call step keeps `name`,
     `description`, `on_fail`, `requires`, `params`, `sweeps` (keyed by the
     callee's params) and `roles` (the callee's declared role names). Remove
     every other field from `CallStep`: `limits`, `retry`, `prompts`, `mocks`,
     `characteristics`, `connections`, `marks` and `auto_answers` (an old key
     errors naming the field and the fix ‡); remove the calling-step tier
     from the cascade.
  2. `{param: name}` is allowed in a limit's bound values (extends Y55); it is
     resolved and type-checked before anything expands. Elsewhere under
     `limits:` it stays an error (L3a-1).
  3. `characteristic:` on a limit entry may take `{param: name}`, so a
     reusable sequence takes the characteristic name through its interface.
  4. Limits per call: with a part spec, the callee's `characteristic:` with
     `when:` bands keyed on conditions the caller passes as params (recorded as
     inputs, L3c-5); with no spec, the callee's own limits use `{param: name}`
     in bounds.
- **Do not:** add any aliasing feature (Y161); let a call reach inside the
  callee by name.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_sequence_models.py tests/test_execution/test_sequence_calls.py tests/test_execution/test_sequence_params.py -q`
- **Done when:** the before/after §3.8 pair runs with limits coming from spec
  bands keyed on the call's param, and a no-spec callee with `{param: vmin}`
  bounds also runs.
- **Server pair:** S-0 (sequence model: call-step fields removed) — §17.
- **STOP if:** `CallStep` has a field today that is neither in the kept list
  nor in the removed list in step 1 — report it; do not choose.

#### L3c-11 · A calling step's `on_fail` default is `propagate` — sonnet
- **Goal:** Y158 (amends Y20, Y75, Y111; a calling step's default only — every other step type keeps Y75 (5)'s `continue`).
- **Files:** `src/testerkit/models/sequence.py` (`CallStep.on_fail`),
  `src/testerkit/execution/sequence.py`, `src/testerkit/pytest_plugin/hooks.py`
  (`pytest_runtest_makereport`), `tests/test_execution/test_sequence_on_fail.py`.
- **Steps:** on a calling step: `propagate` (unset = this) — a stop inside the
  call passes up to the caller; `continue` — the call ends and the caller
  carries on; `stop` — the run stops if the call fails for any reason. A callee
  step's own `on_fail` decides whether it stops; the calling step decides how
  far the stop reaches; Y111 precedence is unchanged. A contained stop ends the
  whole call including its remaining sweep passes, recorded not-started with
  the reason (L3c-3).
- **Do not:** make `propagate` a value on a non-call step (the decision names
  calling steps).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_on_fail.py tests/test_execution/test_sequence_calls.py -q`
- **Done when:** each of the three values is tested with a callee step set to
  `stop`, including a swept call.
- **Server pair:** S-0 (sequence model: the `propagate` value) — §17.
- **STOP if:** the existing "inside a call `stop` ends the run unless the
  calling step says `continue`" behaviour differs from `propagate` for a callee
  failure that is not a `stop` step.

#### L3c-12 · The auto-answer switch demotes `test_phase` at run start — sonnet
- **Goal:** Y152 (amends Y75, Y112, Y124).
- **Files:** `src/testerkit/execution/profiles.py` (`resolve_test_phase`),
  `src/testerkit/pytest_plugin/__init__.py`, `src/testerkit/pytest_plugin/hooks.py`
  (both call sites: the serial-prompt gate and the stamp),
  `src/testerkit/api/dialogs/manager.py`, `src/testerkit/prompts/core.py`
  (`auto_confirm_mode`, `auto_confirm_active`),
  `tests/test_execution/test_phase_and_mocks.py`,
  `tests/test_execution/test_auto_answers.py`.
- **Steps:**
  1. `resolve_test_phase` demotes to `development` when the auto-answer switch
     is on, the same way it does for `--mock-instruments` and a dirty git tree,
     decided at run start from the switch alone — whether or not a prompt is
     planned, reached or asked from code. Both call sites pass the same input.
  2. An explicit production phase plus the switch is demoted, not an error.
  3. Profile selection still uses the raw requested phase.
  4. Every automatic answer is marked `response_type: auto_answered` on its
     `DialogResponded` event (both auto paths); no new field.
  5. The mark at rest (Y175, decision 30): every recorded input / output
     value carries `source_method` (`operator`, `stand_in`, `code`, …; the
     "how captured" concept of the channel store), so an automatic answer's
     input / output entry carries `source_method: stand_in`. The at-rest IO
     entry struct gains `source_method`; the accumulator still ignores
     `DialogResponded`, the mark rides on the answer's entry on the existing
     end event. Name the set of values by reading the channel store's
     existing `source_method` values; do not invent others.
- **Do not:** predict whether a prompt will be asked; add a field.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_phase_and_mocks.py tests/test_execution/test_auto_answers.py tests/test_dialogs -q`
- **Done when:** steps 1–5 are tested, including a run with the switch on and no
  prompt, and an automatic answer shows `source_method: stand_in` at rest.
- **Server pair:** S-0 (a new `response_type` value on `DialogResponded`) and
  S-2 (the at-rest input / output entry struct gains `source_method`) — §17.
- **STOP if:** the serial-prompt gate and the stamp cannot share one phase
  input.

#### L3c-13 · No default prompt timeout — sonnet
- **Goal:** Y159 (amends Y75).
- **Files:** `src/testerkit/api/dialogs/manager.py` (the `or 300` default),
  `src/testerkit/prompts/core.py`, `tests/test_dialogs/`.
- **Steps:** remove the default; the operator UI / HTTP path waits like the
  terminal; a timeout applies only when the prompt sets `timeout_seconds`, and
  then a timeout terminates the run (Y75).
- **Do not:** add a project-level timeout key.
- **Run:** `timeout 300 uv run pytest tests/test_dialogs tests/test_execution/test_sequence_prompts.py -q`
- **Done when:** a prompt with no `timeout_seconds` is still open after the old
  300 s (the test fakes the clock); one with `timeout_seconds` terminates the run.
- **Server pair:** none — §17.
- **STOP if:** an example relies on the 300 s default — list it.

#### L3c-14 · A test path selects into calls — sonnet
- **Goal:** Y160 (extends Y137, Y138).
- **Files:** `src/testerkit/pytest_plugin/hooks.py` (path narrowing from
  L3a-3), `src/testerkit/execution/sequence.py`,
  `tests/test_execution/test_sequence_narrowing.py` (create or extend the L3a-3
  tests).
- **Steps:** a test path selects the call(s) containing a matching step,
  narrowed to that step with the call's params / sweeps and its `requires:`,
  consistent with `-k`. A path matching nothing anywhere stays an error. The
  rest is recorded by L3c-3.
- **Do not:** select by the callee's file alone; change `-k` / `-m`.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_narrowing.py tests/test_execution/test_sequence_calls.py -q`
- **Done when:** `pytest --sequence buck tests/test_rail.py` runs the call
  step that contains the matching step, with the call's params.
- **Server pair:** none — §17.
- **STOP if:** a path matches steps in two calls of one sequence and the
  behaviour differs from `-k`.

#### L3c-15 · `requires:` is met only by PASSED or DONE — confirm by test only — sonnet
- **Goal:** Y162 (amends Y19). Already built; this card adds tests.
- **Files:** `tests/test_execution/test_sequence_requires.py`.
- **Steps:** add one test per outcome: PASSED and DONE satisfy a requirement;
  SKIPPED, FAILED and ERRORED do not, and the dependent is SKIPPED with a
  `step_message` naming the requirement and how it ended.
- **Do not:** change source.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_requires.py -q`
- **Done when:** the five tests pass on today's code.
- **Server pair:** none (tests only) — §17.
- **STOP if:** any of them fails — report; do not fix inside this card.

#### L3c-16 · One-sided comparator on a spec limit uses the matching window edge — sonnet
- **Goal:** Y164 (extends Y24).
- **Files:** `src/testerkit/execution/sidecar.py` (`resolve_limit_config`,
  `_tolerance_limit`, `_resolve_single`), `src/testerkit/models/test_config.py`
  (bound-shape check), `tests/test_config/`, `tests/test_execution/`.
- **Steps:** a limit with `characteristic:` or `tolerance_*` and a one-sided
  comparator takes the top edge for LE / LT and the bottom edge for GE / GT of
  the spec or tolerance window (`{characteristic: vout, comparator: LE}` with
  vout 3.3 V ±2 % → `vout ≤ 3.366`); a spec that already has the one bound uses
  it. The bound-shape check does not reject this form for a missing bound.
- **Do not:** change two-sided comparators; add a key.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_limit_comparator_edge.py tests/test_config -q` (the first file is created by this card)
- **Done when:** the example resolves to 3.366, and GE gives 3.234.
- **Server pair:** none — §17.
- **STOP if:** `GE` / `GT` vs `LE` / `LT` edge choice disagrees with a test the
  suite already has.

#### L3c-17 · A name in `params:` and `sweeps:`; sequence `description:` — sonnet
- **Goal:** Y166 (extends Y21, Y110, Y142).
- **Files:** `src/testerkit/models/sequence.py` (the validator "same name in
  `params` and `sweeps` at one level", and `SequenceConfig`), the sequence JSON
  Schema (`schema_export.py` / `schemas/`), `src/testerkit/cli/sequence.py`,
  the sequence MCP / HTTP get, `tests/test_config/test_sequence_models.py`,
  `tests/test_execution/test_sequence_sweeps.py`.
- **Steps:**
  1. A name in both a sequence's `params:` and its `sweeps:` is allowed; the
     sweep overrides the default and the loop value reaches steps through the
     declaration.
  2. `description:` is allowed at the top of a sequence file as optional text,
     shown where config is viewed (`sequence show`, MCP get, HTTP get), never in
     run data — the same as a step's.
- **Do not:** add a run column; show the description on a results page.
- **Server pair:** S-0 (sequence model: top-level `description`) — §17.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_sequence_models.py tests/test_execution/test_sequence_sweeps.py tests/test_cli/test_sequence_cmd.py -q`
- **Done when:** the old error is gone and a test shows the loop value in a
  step's inputs; `sequence show` prints the description.
- **STOP if:** the sweep value does not reach a step when the same name is also
  a param.

#### L3c-18 · Station templates; profile `stations:` detection; optional `name:` — sonnet
- **Goal:** Y167 (amends Y96, Y104; keeps Y90's check).
- **Files:** `src/testerkit/pytest_plugin/helpers.py` (`find_station_file`),
  `src/testerkit/store.py` (station list / selection), `src/testerkit/models/station.py`
  (`StationDefinition.name`), `src/testerkit/execution/profiles.py` (the
  profile `stations:` check), `src/testerkit/cli/station.py`,
  `src/testerkit/ui/pages/stations/`, the other kind models with a required
  readable `name`, `tests/test_pytest_plugin_helpers.py`,
  `tests/test_cli/test_station_list_show.py`.
- **Steps:**
  1. A station file with no instance facts (no `hostname`, no `resource_name`s;
     until L6 adds assets the check is these two, and when L6 adds assets,
     also no asset records naming it) that another station file uses as `base:`
     is a template: not selectable, not counted by the "only one" pick (Y96). A
     design with instance facts stays selectable even if it is also a base.
  2. When a profile lists `stations:`, the run first tries normal detection
     (`--station` / `--station-serial` → hostname → `default_station` → only
     one selectable); only if none can be detected is it an error naming the
     profile's list. Y90's check stays: a station that IS detected but is not
     in the profile's `stations:` is still an error naming the station and
     the list. Profiles without `stations:` and projects without profiles
     are unchanged.
  3. A station's `name:` is optional and defaults to its id (the file name).
     Apply the same "label optional, defaults to id" rule to every other kind
     that has a required readable name: list each in the report.
- **Do not:** change how `station list` prints bases; add a flag.
- **Run:** `timeout 300 uv run pytest tests/test_pytest_plugin_helpers.py tests/test_cli/test_station_list_show.py tests/test_config/test_station_templates.py tests/test_config/test_optional_names.py tests/test_ui/test_station_pages.py -q` (the two `tests/test_config` files are created by this card)
- **Done when:** a project with a base-only template and one real station
  selects the real one with no flag; a profile with a `stations:` list runs when
  hostname detection finds a listed station, errors naming the list when no
  station is found, and errors naming station and list when the detected
  station is not in the list (a test for each).
- **Server pair:** S-0 (`StationDefinition.name` optional; the config pages
  read stations, S-4) — §17.
- **STOP if:** a kind's required `name:` is read by code as a key (not a label).

#### L3c-19 · Names file keeps units and measurement functions only — sonnet
- **Goal:** Y168 (replaces the condition-name list of Y24 and the synonyms of
  Y25; amends L2-4, L2-5, design §5.4).
- **Files:** `src/testerkit/models/names_and_units.yaml`,
  `src/testerkit/models/names_and_units.py`, `src/testerkit/store.py`
  (`load_names_and_units`), `src/testerkit/models/capability.py`
  (`ConditionKey` between generator markers), `src/testerkit/models/project.py`
  (`dimensions`, `units`), `scripts/generate_reference_docs.py`, the band unit
  conversion and `when:` name checks (L2-6), the L3b `lx` unit,
  `src/testerkit/ui/pages/designer/matching.py`,
  `tests/test_config/test_names_and_units.py`.
- **Steps:**
  1. First map what the names file drives today: band unit conversion, the L2
     synonym and near-name warnings, the `ConditionKey` enum and JSON Schema
     enum, project `dimensions:`, the `lx` unit added in L3b, every `when:`
     name check. Write the map into the report before any edit.
  2. Keep the standard UNITS list (conversion, comparison) and the standard
     MEASUREMENT FUNCTIONS (catalog `MeasurementFunction`, for capability
     matching).
  3. Remove the shipped condition / parameter-name list and its synonyms.
     Condition names are free and matched exactly: a part's `when:` and a
     test's sweep or param use the same name. A condition's unit and allowed
     values come from where the value is declared (band bound `unit:`,
     param / sweep declaration), not a name table. The generated
     `ConditionKey` enum and its JSON Schema enum go (condition names are free
     strings). Remove the warnings that only existed for the name list (the
     condition-name synonym and near-name warnings); the instrument-type
     synonym warning (L5-1, Y60) is a different mechanism and stays.
  4. The optional project names file is opt-in, for typo warnings and shared
     analytics names ONLY, and it declares no units (Y168: a unit comes from
     where the value is declared). Its shape: a map of names, each with an
     optional `description:`; no `unit:`, `values:`, `synonyms:` or removal
     dates. It replaces what `testerkit.yaml` `dimensions:` holds today (Y99);
     report what `dimensions:` / `units:` hold today before the edit, and keep
     `units:` as it is.
- **Do not:** add pint; add a name table elsewhere; give the names file a
  unit, a value list, synonyms or a removal date.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_names_and_units.py tests/test_parts tests/test_catalog tests/test_matching -q`; `timeout 300 uv run python scripts/generate_reference_docs.py --all --check`
- **Done when:** `vin` and `input_voltage` are two unrelated names; no synonym
  or near-name warning remains for condition names; the instrument-type
  synonym warning still fires (L5-1's test); units still convert (`mV` → `V`);
  the drift check passes.
- **Server pair:** S-0 (the `ConditionKey` enum is exported in the generated
  schema; the names-file shape) — §17.
- **STOP if:** code outside the files above reads `ConditionKey` members, or the
  names file cannot be split into units / functions / names — report the map.

#### L3c-20 · Delete the part-folder workflow — sonnet
- **Goal:** Y170.
- **Files:** `src/testerkit/parts/folder.py`, `src/testerkit/parts/__init__.py`,
  `src/testerkit/models/part_manifest.py`, `src/testerkit/store.py`
  (`load_manifest`, `save_manifest`, the `manifest.yaml` exclusion),
  `src/testerkit/ontology/testerkit.yaml` (entries naming them),
  `docs/reference/data/models.md` (generated entry), tests of the removed
  behaviour.
- **Steps:** delete `PartFolder`, `PartManifest`, `load_manifest` /
  `save_manifest` and the `manifest.yaml` exclusion; regenerate the reference
  docs (rule 14). A part is a file (`parts/<id>.yaml`).
- **Do not:** add a replacement; keep a stub.
- **Run:** `timeout 300 uv run pytest tests/test_parts tests/test_config tests/test_schemas.py -q`; `timeout 300 uv run python scripts/generate_reference_docs.py --all --check`
- **Done when:** `timeout 300 grep -rn "PartFolder\|PartManifest\|load_manifest\|save_manifest" src tests docs examples scripts` finds nothing outside `docs/_internal`.
- **Server pair:** S-0 (the generated models entry for `PartManifest` goes) — §17.
- **STOP if:** something other than the removed tests uses these names.

#### L3c-21 · The duplicate-id check at every entry point — sonnet
- **Goal:** Y172 (extends Y64).
- **Files:** `src/testerkit/store.py` (F-4's duplicate-id check),
  `src/testerkit/pytest_plugin/__init__.py` / `hooks.py` (session start),
  `tests/test_execution/test_duplicate_ids_pytest.py` (create).
- **Steps:** pytest runs F-4's duplicate-id check, with F-4's error text, at
  session start for each kind it resolves — station, part, fixture, sequence,
  profile, instrument definitions — through F-12's clean exit. `validate`, the
  list APIs and the strict loaders already do; add a test per entry point that
  fails if one drifts.
- **Do not:** write a second check or a second text.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_duplicate_ids_pytest.py -q`
- **Done when:** two files with one id fail a pytest session start with the F-4
  text for each of the six kinds.
- **Server pair:** none (pytest start only; silent and cheap when a project has
  no definition folders) — §17.
- **STOP if:** the check is per-kind code that cannot be called from the plugin
  without a copy.

#### L3c-22 · Every API object for a definition carries `id`; MCP returns what HTTP returns — sonnet
- **Goal:** Y173 (extends Y144).
- **Files:** `src/testerkit/api/` routes for stations, parts, fixtures,
  sequences, profiles and instruments, `src/testerkit/mcp/tools.py`,
  `src/testerkit/mcp/server.py`, response models in `src/testerkit/models/`,
  `tests/test_api`, `tests/test_mcp*`, `tests/test_server_contract.py`.
- **Steps:** every API object for a definition has `id` — list entries, single
  gets, save results; files never contain it. MCP returns exactly what HTTP
  returns for the same request (the same service function, no
  `{type, id, data}` wrapper); errors stay the shared problem object (422 on
  HTTP, tool error on MCP). Regenerate the reference docs (rule 14).
- **Do not:** change list or paging shape (Y144); add an `id:` key to any file.
- **Run:** `timeout 300 uv run pytest tests/test_api tests/test_server_contract.py tests/test_ai_surfaces_accuracy.py -q`; `timeout 300 uv run python scripts/generate_reference_docs.py --all --check`
- **Done when:** for each kind a test compares the HTTP body and the MCP result
  for list, get and save, and they are equal.
- **Server pair:** S-0 (response models) — §17.
- **STOP if:** an MCP tool has no HTTP equivalent to compare with.

#### L3c-23 · Notice for runs written by an older TesterKit — sonnet
- **Goal:** Y157.
- **Files:** `src/testerkit/cli/runs.py`, `src/testerkit/ui/pages/results/list.py`,
  the runs index (the code that refuses a 0.1 file, D-6), `tests/test_cli/`,
  `tests/test_ui/`.
- **Steps:** wherever runs are listed — `testerkit runs`, the results page's
  empty state, and a banner above the table when newer runs exist — one
  notice: "N runs in <dir> were written by an older TesterKit (data format 0.1)
  and are not shown. They are still on disk. See the upgrade notes." N counts
  the files the index refused. No conversion tool. Card details for the phase
  review ‡ (not in the decision): `<dir>` is the resolved data dir shown as a
  relative project path, never an admin path (CLAUDE.md UI rules); the
  "upgrade notes" point at the data-epoch CHANGELOG entry (D-10 step 10).
- **Do not:** convert or delete old files; show the notice when N is 0.
- **Run:** `timeout 300 uv run pytest tests/test_cli/test_runs_old_data_notice.py tests/test_ui/test_results_old_data_notice.py tests/test_runs_query -q` (the first two files are created by this card)
- **Done when:** a data dir with one 0.1 file and one 0.2 run shows the banner on
  the results page and the notice from `testerkit runs`; a dir with only 0.1
  files shows it as the empty state.
- **Server pair:** none (local notice only) — §17.
- **STOP if:** the index does not expose how many files it refused, or the
  count cannot reach the results page through the public Query API
  (`RunsQuery`, CLAUDE.md data path) without reading files directly.

#### L3c-24 · Run detail "Show" filter — sonnet
- **Goal:** Y150.
- **Files:** `src/testerkit/ui/pages/results/detail.py`, the read model behind
  it (`StepsQuery`), `tests/test_ui/`.
- **Steps:** one "Show" dropdown — All · Ran · Didn't run — above the steps,
  mirrored in the URL (`?show=ran` is the owner's example; the other two
  spellings ‡ are shown to the owner at the phase review), applied to steps and
  vectors. Consecutive unrun points collapse into one expandable summary row
  ("997 points not started: vin 3.3…12.0"). The record message (`step_message`)
  is a column.
- **Do not:** add other filters; read parquet directly (CLAUDE.md); use `No data`.
- **Run:** `timeout 300 uv run pytest tests/test_ui/test_run_detail_show_filter.py tests/test_ui/test_run_detail_service.py -q` (the first file is created by this card)
- **Done when:** a stopped run shows its unrun points collapsed under "Didn't
  run", and `?show=ran` reloads with only run records.
- **Server pair:** none (local page) — §17.
- **STOP if:** the summary row cannot be built from `StepsQuery` rows without a
  new query.

#### L3c-25 · Docs, skills and changelog for L3c — sonnet (docs-writer), then haiku
- **Pages (one at a time, rule 15; re-audit report SAVED to
  `.tmp/page-audits/L3c-<slug>.md`):** `docs/how-to/execution/test-context.md`
  and `docs/reference/pytest/fixtures.md` (one `context`, `level="run"`,
  `run_context` gone), `docs/integration/runtime/harness.md`,
  `docs/reference/data/parquet-schema.md` (`step_message`, run row inputs and
  outputs), `docs/concepts/execution/step-hierarchy.md`,
  `docs/concepts/execution/step-manifest.md`, `docs/concepts/execution/outcomes.md`
  (not-started and skipped records, vector placeholders),
  `docs/how-to/execution/sequences.md` and `docs/concepts/execution/sequences.md`
  (call-step interfaces, `propagate`, `{param:}` in limit bounds, roles,
  `description:`, params + sweeps), `docs/how-to/execution/operator-prompts.md`
  (no default timeout, auto-answer demotion), `docs/how-to/execution/limits.md`
  (one-sided comparators, `characteristic: {param:}`, free condition names),
  `docs/reference/configuration.md` (hand-written text only),
  `docs/concepts/configuration/parts.md`, `docs/concepts/configuration/capabilities.md`,
  `docs/concepts/configuration/stations.md`, `docs/reference/operator-ui/stations.md`
  and `docs/reference/operator-ui/profiles.md` (station templates, a profile's
  `stations:` detection, optional `name:`), the results reference pages under
  `docs/reference/operator-ui/results/` (Show filter, old-data notice).
- **Skills:** `testerkit-tests`, `testerkit-stations`, `testerkit-parts`
  (find others with `timeout 300 grep -rln "run_context\|synonym\|dimensions:\|catalog_ref\|PartFolder" src/testerkit/skills`).
- **Steps:** before writing each page read the source it describes (rule 15;
  CLAUDE.md "Verify every claim"). Update every example that uses a removed
  key (`timeout 300 grep -rn "run_context\|synonyms:\|limits:" examples --include=*.yaml --include=*.py` on call steps).
  Add the CHANGELOG entry for L3c (haiku). Regenerate reference docs.
- **Run:** examples chapter 04; `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py tests/test_e2e/test_examples.py -q -o addopts=""`; `timeout 300 uv run python scripts/generate_reference_docs.py --all --check`
- **Done when:** each page has 0 critical in a saved re-audit; examples and the
  accuracy test pass; no page narrates a removal.
- **STOP if:** a page claim cannot be checked in source.

#### L3c-26 · Phase gate — haiku
- **Steps:** G-1 chunks for `tests/test_execution`, `test_data`,
  `test_steps_query`, `test_runs_query`, `test_config`, `test_parts`,
  `test_catalog`, `test_matching`, `test_cli`, `test_api`, `test_dialogs`,
  `test_ui`, `test_server_contract.py`, `test_data/test_golden_corpus.py`,
  `test_conventions.py`, `test_ai_surfaces_accuracy.py`, the examples chapters;
  in the server worktree `timeout 300 uv run pytest -q` in S-0's chunks (when the
  server repository allows, §4.3).
- **Done when:** all green; §18 is signed for L3c.
- **STOP if:** any chunk fails.

---

## 14. Phases L4–L6 — Fixture wiring, instrument definitions, assets

### 14.1 Phase L4 — Fixture wiring

After this phase: a fixture file maps part pins to station roles, is chosen by
rule before the run starts, and shared switches are protected across
processes.

#### L4-1 · Fixture definition keys — sonnet
- **Goal:** Y69 (`parts:`; `part_family`, `part_revision` retired), Y60
  (`instrument_role`, `switch_role`), Y101 / Y113 (`uut_resource_name`,
  `TESTERKIT_UUT_RESOURCE_NAME`), Y103 (no `name:` in a connection), Y45 / Y67
  (`serialized`), Y66 (optional `manufacturer`, `model`, `revision`), Y56 / Y78
  (`base:`).
- **Files:** `src/testerkit/models/test_config.py` (`FixtureDefinition`,
  `FixtureSite`, `FixtureConnection`, `SwitchRoute`), `src/testerkit/store.py`
  (`load_fixture` with `merge_definition`, keyed map `connections`),
  readers found by `timeout 300 grep -rn "part_id\|part_family\|part_revision\|uut_resource\b\|\.instrument\b\|\.switch\b\|TESTERKIT_UUT_RESOURCE" src/testerkit`
  (`execution/sites.py`, `execution/site_runner.py`, `execution/connections.py`,
  `fixtures/manager.py`, `instruments/route_manager.py`,
  `instruments/routed_proxy.py`, `pytest_plugin/__init__.py`, `ui/pages/fixtures/*`,
  `matching/service.py`, `mcp/tools.py`), `tests/test_fixtures/`,
  `tests/test_config/test_switch_route.py`, `tests/test_execution/test_sites.py`.
- **Steps:** rename per before/after §2.7; each old key errors with the new
  one; `parts: []` = load error (Y100); add `serialized: bool = False`,
  `manufacturer`, `model`, `revision`, `base`.
- **Do not:** add `driver`, `resource_name` or `instruments:` on a fixture (L6-7).
- **Run:** `timeout 300 uv run pytest tests/test_fixtures tests/test_config/test_switch_route.py tests/test_execution/test_sites.py tests/test_execution/test_site_runner.py -q`
- **Done when:** old keys error; `timeout 300 grep -rn "uut_resource\b" src/testerkit` returns nothing.
- **Server pair:** S-0.
- **STOP if:** `fixture.part_id` is used to pick the part (part selection is L2-3's rule only).

#### L4-2 · Connections and sites: one per (pin, function); sites state what differs — sonnet
- **Goal:** Y121, Y122.
- **Files:** `src/testerkit/models/test_config.py`
  (`_validate_connections_or_sites`), `src/testerkit/execution/sites.py`
  (`resolve_fixture_sites`, `_build_resolved_site`),
  `src/testerkit/execution/connections.py` (`_pick_connection_for_pin`, lines
  164–196), `src/testerkit/fixtures/manager.py` (lines 71–80),
  `tests/test_execution/test_connections_resolution.py`,
  `tests/test_fixtures/test_manager.py`, `tests/test_execution/test_sites.py`.
- **Steps:**
  1. A fixture may have top-level `connections:` and `sites:` together. A
     site's connection entry overrides only the fields it names on the shared
     entry of the same key; a site key absent from the shared map adds a
     site-only connection and must be complete (`uut_pin` or `net`, and
     `instrument_role`), else `ConfigError` naming it.
  2. After merging, per site: two connections on one pin with the same
     `function` (or both without) = `ConfigError` naming both, fix "add
     `function:`".
  3. `_pick_connection_for_pin`: when more than one connection could serve a
     characteristic's pin = `ConfigError` naming the candidates. Entry order
     never decides.
  4. `FixtureManager`'s pin and net maps are built from the same rule; a
     lookup that is ambiguous raises the same error.
- **Do not:** add the two-drivers-on-one-net check (Y27, ROADMAP); make `sites` a dict (Y89).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_connections_resolution.py tests/test_fixtures tests/test_execution/test_sites.py tests/test_execution/test_multi_uut_e2e.py -q`
- **Done when:** shared + per-site override, site-only, duplicate, and ambiguous cases are tested.
- **Server pair:** S-0.
- **STOP if:** a site override needs to remove a shared connection — no row says how.

#### L4-3 · Fit checks: pins on the part, roles on the station — sonnet
- **Goal:** Y69, Y100; the dead role check.
- **Files:** `src/testerkit/execution/sites.py`,
  `src/testerkit/pytest_plugin/hooks.py` (line 543),
  `src/testerkit/execution/site_runner.py` (line 668),
  `src/testerkit/store.py` (`check_fixture_fit(fixture, parts, station)`),
  `tests/test_fixtures/test_fit.py` (create).
- **Steps:** both callers pass the station's role names to
  `resolve_fixture_sites` so its existing check runs. `check_fixture_fit`:
  every `uut_pin` exists on every part in `parts:` (pins inherited through
  `base:`), or on the selected part when `parts:` is omitted; every
  `instrument_role` and `switch_role` exists on the station; a part or station
  outside a given list does not fit (a `base:` child of a listed definition
  does). Errors name the fixture, the connection and the missing pin or role.
- **Run:** `timeout 300 uv run pytest tests/test_fixtures tests/test_execution/test_sites.py tests/test_execution/test_site_runner.py -q`
- **Done when:** each rule is tested; the two callers are covered by a test that fails if the argument is dropped again.
- **Server pair:** S-0.
- **STOP if:** a shared multi-site role makes the per-site role check ambiguous.

#### L4-4 · Fixture selection before the run starts — sonnet
- **Goal:** Y67, Y96 (fixture order; a scan never selects a definition).
- **Files:** `src/testerkit/pytest_plugin/helpers.py` (`find_fixture_file`),
  `src/testerkit/pytest_plugin/__init__.py` (`_require_fixture_and_instruments`,
  lines 137–143; `fixture_config`), `src/testerkit/pytest_plugin/hooks.py`,
  `src/testerkit/execution/metadata.py`, `src/testerkit/api/app.py`
  (`GET /fixtures`, `GET /fixtures/{name}`), `src/testerkit/cli/fixture.py` (create),
  `tests/test_execution/test_fixture_selection.py` (create),
  `tests/test_cli/test_fixture_cmd.py` (create),
  `tests/test_api/test_fixtures_api.py` (create).
- **Steps:**
  1. After collection, decide whether any selected step needs a fixture (Y139):
     only when its test takes the `pins` or `fixture_manager` fixture, or
     carries the `testerkit_connections` marker in a form that needs a
     fixture today — `connections=[names]`, or `instrument_channels` with
     `"all"` (`execution/connections.py:295-298, 335-339`; a sequence
     step's `connections:` is that marker). `instrument_channels` with
     explicit channels and the `routes` / `connections` fixtures yield
     stubs or `None` without a fixture today and stay that way. A limit that names a `characteristic`
     never needs a fixture, even when the characteristic has a `pin:` — its
     numbers come from the part, and a pin on a characteristic is a product
     fact, not a wiring demand. Nothing else triggers it.
  2. Order: `--fixture` → profile `fixture:` → `default_fixture` → no step
     needs one: none → the only definition that fits the part and station
     (L4-3) → several fit: in `development`, `ConfigError` listing them and
     the fix (before/after §3.11 case 2); in other phases ask through
     `prompts.ask` (choice; terminal or UI dialog, Y32), and headless is the
     same error → none fits: `ConfigError` naming the step that needs one.
  3. Session line `fixture:  <id>   (<why>)`; fill `fixture_definition`.
  4. This check replaces the mid-run failure in `_require_fixture_and_instruments`.
  5. New commands (Y136): `testerkit fixture list` and `fixture show <name>`
     in `src/testerkit/cli/fixture.py` (L6-9 adds `setup` and `check` to the
     same group), with the HTTP equivalents `GET /fixtures` and
     `GET /fixtures/{name}` from the same service function.
- **Do not:** add a `requires_fixture` key; pick by scanned serial.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_fixture_selection.py tests/test_pytest_plugin_helpers.py tests/test_cli/test_fixture_cmd.py tests/test_api/test_fixtures_api.py -q`; examples chapters 05 and 06 with the G-1 command.
- **Done when:** the before/after §3.11 cases 1 and 2 are tests; a step whose
  limit names a pinned characteristic runs with no fixture selected; example 05
  (a part with pins, no fixture) still runs with no fixture; `fixture list` /
  `show` and both HTTP routes answer in a test.
- **STOP if:** "needs a fixture" cannot be derived before the first step runs for a test that asks for a connection by a computed name.

#### L4-5 · `init` bench fixture, examples, fixtures UI — sonnet
- **Files:** `src/testerkit/init.py` (`fixtures/example_fixture.yaml` per
  before/after §3.10; `default_fixture`), `tests/test_init.py`;
  `examples/06-station-catalog/fixtures/buck_3v3_bench.yaml`,
  `examples/07-profiles/fixtures/buck_3v3_bench.yaml`,
  `examples/12-parallel-sites/fixtures/dual_site_bench.yaml` (shared
  `connections:` + per-site overrides, before/after §3.6);
  `src/testerkit/ui/pages/fixtures/*`.
- **Run:** `timeout 300 uv run pytest tests/test_init.py tests/test_ui -q -k "init or fixture"`; examples chapters 06, 07; chapter 12 by its README command.
- **Done when:** all pass; the fixtures page shows parts, stations and connections by key.
- **STOP if:** the dual-site example cannot be written as shared + overrides.

#### L4-6 · Fixture docs and skill — sonnet (docs-writer)
- **Pages:** `docs/concepts/configuration/fixtures.md` (wiring per pin and
  site; fit; a wiring check is an ordinary step protected with `on_fail: stop`
  and `requires:`, Y123; the switch rule and its three limits, after L4-11),
  `docs/how-to/execution/multi-uut-testing.md`,
  `docs/tutorial/13-parallel-testing.md`, `docs/reference/operator-ui/fixtures.md`,
  `docs/how-to/execution/traceability.md` (the pin / connection / role columns).
- **Skill:** `src/testerkit/skills/testerkit-sites/SKILL.md`.
- **Done when:** each page 0 critical; `tests/test_ai_surfaces_accuracy.py` passes.
- **If** L4-11 is not merged yet, **then** write everything except the switch
  section and hold that section until it is.

**Switch protection (Y48, design §7.13) — L4-7 … L4-11.** Parallel-safe with
the cards above. Tests are written before the code in each card. Multi-process
tests spawn children with `multiprocessing` (spawn context) that take keys
through `locks.py`, use a fake switch driver that appends each call with a
timestamp to a file, and isolate by unique fake resource names
(`f"FAKE::{uuid4().hex}::INSTR"`), never by moving `TESTERKIT_HOME`.

#### L4-7 · Characterize today (tests 1–5) — sonnet
- **Files:** `tests/test_instruments/test_switch_protection_today.py` (create).
- **Steps:** five tests that pass on today's code: (1) the switch lock is
  released at each test's teardown, not at session end; (2) two processes
  sharing a switch: the second waits and fails with `ResourceInUse` (short
  `lock_timeout`); (3) two processes calling `close_channels` on one switch
  reach the driver interleaved; (4) two processes can each close the same
  channel with no error; (5) a process killed with a route closed leaves the
  relay closed and nothing another process acts on.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_switch_protection_today.py -q`
- **Done when:** the five tests exist and pass on today's code.
- **STOP if:** any of the five does not hold today — report what happens instead.

#### L4-8 · Per-channel ownership and the command gate — sonnet
- **Goal:** §7.13 bullets 1–3 and 7; tests 6, 7, 8, 13, 14, 16.
- **Files:** `src/testerkit/instruments/locks.py`, `instruments/route_manager.py`,
  `instruments/pool.py`, `pytest_plugin/__init__.py` (`_route_manager`),
  `tests/test_instruments/test_switch_protection.py` (create).
- **Steps:**
  1. `locks.py`: `ResourceMeta` gains `site` and `connection`; add
     `clear_holder(resource)`, `owned_keys(prefix)`, `orphaned_keys(prefix)`.
  2. `RouteManager.__init__` takes `switch_resource_names: dict[str, str]`
     (role → `resource_name`) and the `InstrumentPool`. Keys:
     `f"{resource_name}#ch#{channel}"` per channel, `f"{resource_name}#gate"`
     per switch — never the role name.
  3. `activate`: take the gate; take all the route's channel keys in sorted
     order, all or nothing; `close_channels`; release the gate. A conflict
     waits up to `lock_timeout`, then raises `RouteConflictError` with text (a).
  4. `deactivate`: gate; `open_channels`; `clear_holder` and release each key;
     release the gate.
  5. A route may close only while this step holds the routed instrument's
     reservation: `InstrumentPool.holds_reservation(role) -> bool`; otherwise
     `RouteConflictError` (‡ `cannot close route '<connection>': this step does not hold instrument '<role>'.`).
  6. A mocked switch takes no keys. Lock order: reservation → gate → channels sorted.
- **Error (a), copy exactly (values filled in):**
  ```
  step 'rails' (site right): cannot close route 'rail_3v3' — switch channel 101 on TCPIP::10.0.0.20::INSTR is owned by
  pid 4812 (station bench_07, site left, connection 'rail_5v0', since 14:02:11Z). Waited 30 s.
  Fix: wait for that step to finish, or wire the two connections to different channels (fixtures/buck_mux.yaml).
  ```
- **Tests:** 6 (B waits then fails with text (a) naming A), 7 (different
  channels close in parallel), 8 (the driver log shows no overlapping
  commands), 13 and 14 (two resource names under one role name do not block;
  one resource name under two role names does), 16.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_switch_protection.py tests/test_instruments/test_route_manager.py tests/test_instruments/test_locks.py tests/test_config/test_switch_route.py -q`
- **Done when:** tests 6, 7, 8, 13, 14 and 16 exist in
  `test_switch_protection.py` and pass, and the existing route-manager, lock
  and switch-route tests still pass.
- **STOP if:** the switch is served to site workers by the instrument server
  (`instruments/server.py`) — how the gate travels through the remote proxy was
  not designed; build the local path, prove tests 6–8, report the gap.

#### L4-9 · Whole-switch use — sonnet
- **Goal:** §7.13 bullet 4; tests 9, 10.
- **Files:** `src/testerkit/instruments/switch.py`, `route_manager.py`,
  `pytest_plugin/__init__.py` (`instruments` fixture), the test file of L4-8.
- **Steps:** `SwitchGuard` wraps a non-mocked switch driver, forwards
  everything, and intercepts `open_all`: under the gate, refuse when
  `owned_keys(resource_name)` shows another process owns a channel —
  `RouteConflictError` with text (b). A step whose test takes the switch's role
  fixture takes a whole-switch key `f"{resource_name}#all"` at setup and
  releases it at teardown; while held, other processes' `activate` waits and
  fails with text (a); taking it fails with text (b) when others own channels.
- **Error (b), copy exactly:**
  ```
  open_all on switch TCPIP::10.0.0.20::INSTR (role 'mux') refused: 2 routes are owned by other processes:
    channel 102 — pid 4812 (station bench_07, site left, connection 'rail_5v0', since 14:02:11Z)
    channel 201 — pid 4815 (station bench_07, site right, connection 'rail_3v3', since 14:02:12Z)
  Fix: run it when those steps have finished. To open only your own routes, no call is needed: they open at step end.
  ```
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_switch_protection.py -q -k "open_all or whole_switch"`
- **Done when:** tests 9 and 10 exist and pass, with error texts (a) and (b) asserted verbatim (values filled in).
- **STOP if:** wrapping the switch breaks `RouteManager._is_switch` or the observer / proxy wrapping in `verify_and_wrap`.

#### L4-10 · Teardown and crash recovery — sonnet
- **Goal:** §7.13 bullets 5, 6; tests 11, 12.
- **Files:** `src/testerkit/instruments/route_manager.py`, the test file of L4-8.
- **Steps:** `deactivate_all` opens only this process's own routes with
  `open_channels`, never `open_all`. On `activate`, a channel key that is free
  but still holds details is orphaned: `open_channels([channel])` first,
  `clear_holder`, then proceed. At `RouteManager` construction do the same for
  every orphaned channel on each switch this session uses. Emit the existing
  `RouteOpened` event for each recovered channel.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_switch_protection.py -q -k "teardown or orphan"`
- **Done when:** tests 11 and 12 exist and pass; a recovered channel emits `RouteOpened`.
- **STOP if:** a killed child's key file is not readable after its lock frees.

#### L4-11 · Close out switch protection — sonnet
- **Steps:** delete cases 2–5 of `test_switch_protection_today.py` (case 1
  moves into the new file). Test 15 of the research list (`switching: step`)
  belongs to the test-code pass (Y49): do not write the key or the test.
- **Run:** `timeout 300 uv run pytest tests/test_instruments tests/test_execution/test_multi_uut_e2e.py tests/test_execution/test_site_runner.py -q`
- **Done when:** 15 of the 16 tests exist and pass; the three stated limits are handed to L4-6.
- **STOP if:** a multi-site example slows or deadlocks under the new locks.

### 14.2 Phase L5 — Instrument definitions

After this phase: a role names a definition; what answers on the bench is
checked against it and a mismatch stops the run.

#### L5-1 · Instrument definition keys — sonnet
- **Goal:** Y106 (`scaffold` retired, optional `datasheet:`), Y66 (`revision`),
  Y60 (canonical `type`; role `type` may be omitted when `definition` gives it),
  Y40 (`driver` optional on definition and role).
- **Files:** `src/testerkit/models/catalog.py` (`InstrumentDefinition`),
  `src/testerkit/models/station.py` (`StationInstrumentConfig.type` optional),
  `src/testerkit/store.py` (`load_station` fills a role's `type` from its
  definition; `normalize_and_check_instrument_types`),
  `src/testerkit/instruments/generic_*.yaml` (drop `scaffold`; `scope` →
  `oscilloscope`, `fgen` → `function_generator`, `eload` → `electronic_load`),
  `examples/*/instruments/*.yaml`, `tests/test_catalog/`.
- **Steps:** `scaffold` errors with "delete it; add `datasheet:` when the
  definition was checked against one". Type synonyms in a file load with the
  synonym warning and are stored canonical (Y60, Y25). A role with neither
  `type` nor a `definition` that gives one = `ConfigError`.
  New commands (Y136): `testerkit instrument list` and `instrument show <name>`
  print definitions (not assets) in `src/testerkit/cli/catalog_cmd.py`
  (the group N-5 renamed to `instrument`); `--json` like the other list commands.
  HTTP equivalents: `GET /instruments` (the list) in `src/testerkit/api/app.py`
  beside `GET /instruments/{id}` (N-5), from the same service function. Tests:
  `tests/test_cli/test_instrument_definitions_cmd.py` (create),
  `tests/test_api/test_instruments_api.py` (create).
- **Do not:** rename the `generic_` files; make `type` enforced (it is advisory).
- **Run:** `timeout 300 uv run pytest tests/test_catalog tests/test_matching tests/test_config tests/test_cli/test_instrument_definitions_cmd.py tests/test_api/test_instruments_api.py -q`
- **Superseded by Y171 (note above):** the six generic definitions are
  templates, not runtime dependencies. Add `testerkit instrument new --from
  <generic>` (copies on demand) and edit `init.py` so `testerkit init` copies
  the generics the starter station uses into `instruments/`; one command, no
  other new surface.
- **Done when:** the generic templates and example definitions load with no
  warning (the templates as copies in a project); `instrument list` / `show`
  and `GET /instruments` answer in a test; `instrument new --from generic_dmm`
  writes a loadable project file.
- **Server pair:** S-0.
- **STOP if:** something in Python reads `scaffold` (Y106 says nothing does).

#### L5-2 · Instrument `base:` follows the one merge rule — sonnet
- **Goal:** Y78, Y56.
- **Files:** `src/testerkit/store.py` (`load_catalog_entry`; delete
  `_merge_catalog_data`, `_merge_capabilities`, `_deep_merge_cap`, `_cap_key`,
  `_merge_dicts_with_sections`, `_CATALOG_SCALAR_KEYS`, `_CATALOG_SECTION_KEYS`),
  `tests/test_catalog/test_base_merge_today.py` (replace with Y78 cases).
- **Steps:** `merge_definition` with keyed maps `channels`, `attributes`;
  `capabilities` is a list and replaces whole.
- **Superseded by Y171 (note above):** `base:` resolves only within the
  project; remove the shipped-root lookup (N-3 step 2) and its
  duplicate-id-across-roots case; a `base:`-only variant file under
  `instruments/` counts as a definition (Y171 mechanism 2). Examples 06 / 07,
  the four docs pages and three skills that `base:` on a generic are updated
  (find with `grep -rn "generic_" docs examples src/testerkit/skills`).
- **Run:** `timeout 300 uv run pytest tests/test_catalog tests/test_matching -q`
- **Done when:** the Run line passes; `test_base_merge_today.py` (committed by
  G-6) is replaced by Y78 cases; none of the deleted merge helpers remains.
- **Depends on:** L1-2; G-6 list shown to the owner.
- **STOP if:** an in-repo variant definition relied on field-level capability merging.

#### L5-3 · Identity mismatch stops the run — sonnet
- **Goal:** Y41, Y38 (two identical models unpinned), Y43 (`IdentityVerified`), design §7.5 step 1.
- **Files:** `src/testerkit/instruments/lifecycle.py`
  (`verify_instrument_identity`, `verify_and_wrap` line 186),
  `src/testerkit/instruments/pool.py`, `src/testerkit/data/events.py`
  (`IdentityVerified` is emitted; no field change),
  `tests/test_instruments/test_lifecycle.py`.
- **Steps:** at connect compare the reported model with the role's
  definition's `model`, and the reported serial with the role's
  `serial_number` pin when set. Manufacturer is recorded, never compared. A
  mismatch raises in every phase; the error names role, expected, found,
  resource name and the fix ‡. Remove the `strict` parameter. Nothing declared
  (no definition, no pin) → recorded as unchecked in `IdentityVerified`, no
  warning. Two roles with the same definition and neither `resource_name` nor
  `serial_number` = session-start `ConfigError`. Mocked roles are not checked.
- **Do not:** look up assets (L6-2); compare manufacturer.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_lifecycle.py tests/test_instruments/test_pool.py -q`
- **Done when:** mismatch in `development` also stops; the event is emitted once per role.
- **Server pair:** S-0 if `events.py` changed.
- **STOP if:** a driver in `examples/` reports a model that differs from its definition.

#### L5-4 · Role words in tool output; unspecified ranges in matching — sonnet
- **Goal:** design §5.1 ("tool output words each role"), Y23 / Y34 (matching:
  a gap is "unspecified" — warning outside production, error in production).
- **Files:** `src/testerkit/models/test_config.py` (`describe_bound(low, high, comparator, unit, role)`),
  `src/testerkit/execution/verify.py` (the failure text),
  `src/testerkit/matching/service.py`, `tests/test_matching/`, `tests/test_config/test_models.py`.
- **Steps:** output forms, copied from the design: `limit 3.20 ≤ x ≤ 3.45 V`,
  `applies when …`, `range 1 mV to 750 V`; `≤` for inclusive, `<` for exclusive
  edges. Use it in the verify failure text and the match report. A condition
  value that falls in a band gap during matching is reported "unspecified".
- **Do not:** add automatic uncertainty, TUR or range logic (P9).
- **Run:** `timeout 300 uv run pytest tests/test_matching tests/test_config/test_models.py tests/test_execution/test_verify_cascade.py -q`
- **Done when:** the Run line passes; tests exist for each of the three output
  forms, for `<` vs `≤` edges, and for a gap reported "unspecified" (warning
  outside production, error in production).
- **STOP if:** matching has no notion of the run's phase to choose warning vs error.

#### L5-5 · Examples, datasheets skill, docs folders — haiku
- **Files:** `git mv examples/06-station-catalog examples/06-station-instruments`
  (and `CHAPTERS`, READMEs, links);
  `git mv docs/reference/catalog docs/reference/instruments`;
  `git mv docs/how-to/catalog docs/how-to/instruments`;
  `src/testerkit/skills/testerkit-datasheets/` (`SKILL.md`, `references/`,
  `agents/`: folder `instruments/`, key names, the fast path is called "quick
  entry", never "scaffold", Y106).
- **Run:** examples chapter 06; `timeout 300 uv run pytest tests/test_ai_surfaces_accuracy.py tests/test_datasheet.py -q`; `timeout 300 grep -rn "reference/catalog\|how-to/catalog\|06-station-catalog" docs src examples tests README.md`
- **Done when:** the grep returns only `docs/_internal/`.
- **If** `CLAUDE.md` names a moved path, **then** report the line for the owner
  and do not edit it.

#### L5-6 · Instrument-definition docs — sonnet (docs-writer)
- **Pages:** `docs/reference/instruments/schema.md`, `cookbook.md`, `index.md`,
  `docs/how-to/instruments/datasheet-to-test.md`, `index.md`,
  `docs/concepts/configuration/capabilities.md`,
  `docs/tutorial/08-capabilities.md`, `docs/reference/operator-ui/designer.md`.
- **Done when:** each page 0 critical; no page says "catalog" for a definition.
- **STOP if:** a page documents option codes on an asset (Y107: not built).

#### L5-7 · Observers: "protocol" → "driver library" — haiku
- **Goal:** Y135. Run it before L5-6 so the docs card describes the final names.
- **Files:** `src/testerkit/instruments/observers/_base.py` (`detect_protocol`
  line 57 → `detect_driver_library`; `get_observer_class(protocol)` line 66 →
  `get_observer_class(driver_library)`; docstrings and comments "observer
  protocol name" → "driver library name"), its re-exports in
  `src/testerkit/instruments/observers/__init__.py` (lines 25, 36),
  `src/testerkit/instruments/pool.py` (lines 38, 350–351),
  `src/testerkit/instruments/observer.py` (docstrings only), every plugin in
  `src/testerkit/instruments/observers/` (`observer_protocols` attribute →
  `driver_libraries`; same docstring wording), every other caller (find with
  `timeout 300 grep -rn "observer_protocols\|detect_protocol\|get_observer_class\|observer protocol" src tests docs examples`),
  `tests/test_instruments/` (observer tests).
- **Steps:** rename exactly the three identifiers and the phrase above. The
  word "observer", `DriverObserver`, the `testerkit.observers` entry point and
  all behaviour stay.
- **Do not:** rename `DriverObserver`; change the entry point group; touch
  discovery plugins (`DiscoveryProtocol` is a different thing, renamed in L6-8);
  edit a page under `docs/` other than a literal rename of these names (L5-6 /
  L6-10 own the prose).
- **Run:** `timeout 300 uv run pytest tests/test_instruments -q -k "observer"`, then `tests/test_conventions.py`.
- **Done when:** `timeout 300 grep -rn "observer_protocols\|detect_protocol\|observer protocol" src tests docs examples` returns nothing outside `docs/_internal/`; observer tests pass unchanged apart from the names.
- **Server pair:** none.
- **STOP if:** a published third-party observer plugin sets `observer_protocols` — report it (Y135 gives no alias).

### 14.3 Phase L6 — Assets

After this phase: one physical copy of an instrument, fixture or station is an
asset record, found at connect by definition + serial; `station setup` writes
the files.

#### L6-1 · Asset records — sonnet
- **Goal:** Y59, Y65, Y101, Y107; design §7.4.
- **Files:** `src/testerkit/models/asset.py` (create: `InstrumentAsset`,
  `FixtureAsset`, `StationAsset`, the union), delete
  `src/testerkit/models/instrument_asset.py`; `src/testerkit/store.py`
  (`load_asset`, `list_assets`, `save_asset` replace the instrument-asset
  functions; cross-file checks), `src/testerkit/schema_export.py`,
  `tests/test_config/test_assets.py` (create).
- **Steps:**
  1. Kind is chosen by which key is present — exactly one of `instrument:`,
     `fixture:`, `station:` (callable discriminator); no `type` field. Each
     model `extra="forbid"`; an error names the kind and where the field
     belongs (e.g. "`resource_name` belongs to the station role, not an
     instrument asset").
  2. Fields: all — `serial_number` (required, free text), `location`.
     Instrument and fixture — `cal_due`, `cal_last`, `cal_certificate`,
     `cal_lab`. Station — `hostname`, `instruments.<role>.{resource_name, serial_number}`.
     Fixture — `instruments.<role>.{resource_name, serial_number}`,
     `resource_name`, `uut_resource_name`, per-site `uut_resource_name`.
  3. The file name is free; identity = definition + serial.
  4. Cross-file checks at load: the definition exists; definition + serial is
     unique; `instruments:` keys are roles of that definition; `resource_name`
     only on a fixture whose definition has `driver:`.
- **Do not:** add `options` (Y107); give an instrument asset `resource_name` or `driver`.
- **Run:** `timeout 300 uv run pytest tests/test_config/test_assets.py tests/test_cli tests/test_schemas.py -q`
- **Done when:** the three before/after §3.4 files validate; each wrong-kind field errors with its home.
- **Server pair:** S-0.
- **STOP if:** assets are optional (Y38) but some code path requires one.

#### L6-2 · Find the asset by definition + serial; the role-name join goes — sonnet
- **Goal:** Y38, Y61, Y69 (asset matching follows the `base:` chain); design §7.5 step 2.
- **Files:** `src/testerkit/instruments/loader.py`
  (`resolve_station_instruments`, `find_instruments_dir`),
  `src/testerkit/instruments/lifecycle.py`, `instruments/pool.py`,
  `src/testerkit/cli/instrument.py` (the `asset` group reads the new models;
  `asset show <serial>`, Y136; its HTTP read is the existing `GET /assets/{asset_id}`),
  `src/testerkit/ui/pages/instruments/*`, `src/testerkit/mcp/tools.py`
  (type `asset`), `src/testerkit/api/app.py` (asset responses on `/assets`,
  Y134 (1)),
  `tests/test_instruments/test_loader.py`.
- **Steps:** at connect, after L5-3's check, look up the asset whose
  `instrument:` is the role's definition or a definition it builds on, and
  whose `serial_number` equals the reported (or pinned) serial; record its
  calibration facts. No asset → none recorded. Delete the lookup by role name.
- **Run:** `timeout 300 uv run pytest tests/test_instruments tests/test_cli tests/test_ui -q -k "loader or asset or instrument"`
- **Done when:** an asset file named anything is found by serial; renaming a role no longer changes which asset is used.
- **Server pair:** S-0.
- **STOP if:** a mocked instrument must find an asset (mocks report no serial).

#### L6-3 · Driver-reported calibration date — sonnet
- **Goal:** Y84.
- **Files:** `src/testerkit/instruments/lifecycle.py` (`get_instrument_info`), `tests/test_instruments/test_lifecycle.py`.
- **Steps:** if the driver has an attribute `cal_due`, read it at connect like
  the identity attributes. No attribute → nothing is read; no fallback query.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_lifecycle.py -q`
- **Done when:** tests cover a driver with `cal_due` (read) and one without
  (nothing read, no query); the Run line passes.
- **STOP if:** reading the attribute triggers instrument I/O in a mock.

#### L6-4 · `identity_source` and `cal_source` — sonnet
- **Goal:** Y61, Y108, Y109, Y115; design §8.4.
- **Files:** `src/testerkit/instruments/pool.py` (`_emit_connected`),
  `src/testerkit/execution/instrument_events.py`, `tests/test_instruments/test_pool.py`.
- **Steps:** `identity_source`: `reported` (the driver reported identity),
  `config` (no report, a `serial_number` pin exists), `none`. `cal_source`:
  `reported` (driver `cal_due`), `config` (asset record), `none`. Both events
  carry the values; D-4's projection keeps the latest non-empty.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_pool.py tests/test_data -q -k instrument`
- **Done when:** every combination of the three `identity_source` and three
  `cal_source` words is tested and read back through the run's `instruments[]`.
- **Server pair:** S-0.
- **STOP if:** a value other than the three words is needed.

#### L6-5 · Station copies: hostname, `--station-serial`, overlay — sonnet
- **Goal:** Y62, Y64, Y96 (station order), Y66; design §7.6.
- **Files:** `src/testerkit/models/station.py` (`hostname`, `location` kept per
  decision 19a/19b (ruling 3), not deleted; add optional `manufacturer`, `model`, `revision`),
  `src/testerkit/pytest_plugin/helpers.py` (`find_station_file`,
  `_hostname_match_station`), `src/testerkit/pytest_plugin/hooks.py`
  (`--station-serial`), `src/testerkit/pytest_plugin/__init__.py`
  (`station_config`), `src/testerkit/execution/metadata.py`,
  `tests/test_pytest_plugin_helpers.py`.
- **Steps:** order `--station` / `--station-serial` → hostname match against
  station **asset** records → `default_station` → the only station definition
  → error. Two asset files naming one hostname = load error. The chosen
  asset's `instruments.<role>` entries override only `resource_name` and
  `serial_number` of the definition's roles. Run columns: `station_definition`,
  `station_serial_number`, `station_hostname`, `station_location`,
  `station_manufacturer`, `station_model`. Session line names the asset
  (`station:  bench   (hostname FT-PC-02, asset bench_02)` ‡).
- **Superseded by Y167 (L3c-18):** "the only station definition" means the only selectable one (a base-only template is not counted; when L6 adds assets, "instance facts" also includes the asset records naming the station); a detected station that is not in a profile's `stations:` stays an error (Y90).
- **Do not:** read any machine-wide station file (Y62); let an asset add or remove a role (Y63).
- **Run:** `timeout 300 uv run pytest tests/test_pytest_plugin_helpers.py tests/test_execution/test_pytest_native_plugin.py tests/test_runs_query -q`
- **Done when:** before/after §3.11 case 3's station line is a test.
- **STOP if:** `station_hostname` today comes from the station file rather than the machine and the two can disagree.

#### L6-6 · Fixture copies: `--fixture-serial`, overlay — sonnet
- **Goal:** Y45, Y67 (step 2), Y66, Y101.
- **Files:** `src/testerkit/pytest_plugin/hooks.py` (`--fixture-serial`; env
  `TESTERKIT_FIXTURE_SERIAL`), `src/testerkit/pytest_plugin/__init__.py`
  (`fixture_config`), `src/testerkit/execution/metadata.py`,
  `tests/test_execution/test_fixture_serial.py` (create).
- **Steps:** a given fixture serial must belong to an asset of the selected
  definition (or of one it builds on), or be new; a serial that belongs to an
  asset of another definition = error naming both. The asset overrides
  `uut_resource_name` (and per-site values). Fill `fixture_serial_number`,
  `fixture_manufacturer`, `fixture_model`.
- **Do not:** prompt (L8-4 decides when a serial is asked); offer recent values; select the definition from the serial.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_fixture_serial.py tests/test_runs_query -q`
- **STOP if:** an unserialized fixture is given a serial — no row says whether that is an error.

#### L6-7 · Active fixtures — sonnet
- **Goal:** Y70, Y66, Y41; design §7.8 last bullets.
- **Files:** `src/testerkit/models/test_config.py` (`FixtureDefinition.driver`,
  `.resource_name`, `.instruments`), `src/testerkit/pytest_plugin/__init__.py`
  (`instruments`, `instrument_records`), `src/testerkit/store.py`
  (`check_fixture_fit`), `tests/test_fixtures/test_active_fixture.py` (create).
- **Steps:** a fixture's `instruments:` uses the same role-entry model as a
  station; station and fixture roles share one namespace (a duplicate = load
  error naming both files). The roles a fixture needs are derived from its
  connections; each must exist on the station or the fixture. A fixture with
  `driver:` is connected like an instrument; its reported model and serial are
  checked (L5-3) and recorded; no serial prompt.
- **Do not:** add a `unit` discovery kind.
- **Run:** `timeout 300 uv run pytest tests/test_fixtures tests/test_execution/test_sites.py -q`
- **STOP if:** multi-site workers need the fixture's own instruments shared across sites.

#### L6-8 · `testerkit station setup`; discovery base classes — sonnet
- **Goal:** Y68, Y70 (behaviour), Y133 (two base classes, no `kind`), Y102; the `station init` forbidden-shape fix.
- **Files:** `src/testerkit/cli/station.py` (replace `station_init` and
  `station_update` with `setup`), `src/testerkit/instruments/discovery/_base.py`
  (`DiscoveryProtocol` → `InstrumentDiscovery`; new `FixtureDiscovery`; same
  two methods `discover() -> list[str]` and `get_info(self, resource_name)
  -> InstrumentInfo | None`; no `kind` attribute and no `types` list;
  `__init_subclass__` registers a subclass that sets `name`, the base classes
  set none; one registry; module `get_info(protocol, resource_name)`),
  `instruments/discovery/visa.py`, `lxi.py`, `ni.py`, `serial.py`,
  `src/testerkit/cli/discover_cmd.py`, `src/testerkit/mcp/tools.py`
  (`discover_tool`), `tests/test_cli/test_station_setup.py` (create),
  `tests/test_discovery/`.
- **Steps:** `station setup` scans every registered discovery plugin that is
  an `InstrumentDiscovery` subclass (`isinstance` filter; entry point group
  `testerkit.discovery` unchanged); the type of each answering model comes
  from its definition (no `types` list); asks only what a scan cannot know (role names, which station,
  calibration dates — each skippable). It writes through the store:
  `stations/<id>.yaml` (roles with `type`, `definition`, `resource_name`);
  `instruments/<id>.yaml` with `manufacturer`, `model`, `type` only when an
  answering model has no definition in the project (Y171: shipped generics are
  copy templates, not a lookup root); an
  `assets/<any>.yaml` only for per-copy facts. A re-run shows the differences
  and writes only those after confirmation; it never rewrites a whole file.
- **Do not:** write `station:` / `resources:` wrapper keys; write a `scaffold` flag; name the command `testerkit setup`; add a `kind`, `type`, `discovers` or `types` attribute to a plugin.
- **Run:** `timeout 300 uv run pytest tests/test_cli/test_station_setup.py tests/test_discovery tests/test_instruments/test_discovery.py -q`
- **Done when:** every file `station setup` writes passes `testerkit validate`; `station init` and `station update` are unknown commands; a plugin subclassing `InstrumentDiscovery` with a `name` appears in `testerkit discover`; `DiscoveryProtocol` and `.kind` appear nowhere in `src/`.
- **STOP if:** a third-party discovery plugin signature is part of a published entry-point contract with keyword use of `resource=`.

#### L6-9 · `station check`, `fixture setup`, `fixture check` — sonnet
- **Goal:** Y126, Y68.
- **Files:** `src/testerkit/cli/station.py` (`station_validate` → `check`; no
  `--strict`), `src/testerkit/cli/fixture.py` (exists from L4-4; add `setup`
  and `check` to group `fixture`), `tests/test_cli/test_station_check.py` (create),
  `tests/test_cli/test_fixture_setup_check.py` (create).
- **Steps:** `station check` runs the connect-time checks without tests:
  identity vs definition, pins, asset lookup, calibration facts. `fixture setup <name>`
  does for an active fixture what `station setup` does (the `FixtureDiscovery`
  plugins, then the `InstrumentDiscovery` plugins for its built-in
  instruments; Y133). `fixture check <name>` is the fixture's `station check`.
  All four are subcommands of the singular groups (Y136).
- **Run:** `timeout 300 uv run pytest tests/test_cli/test_station_check.py tests/test_cli/test_fixture_setup_check.py -q`; regenerate reference docs.
- **Done when:** `station check`, `fixture setup` and `fixture check` each have
  a passing test with a mock instrument; `station validate` is an unknown
  command and `station check --strict` is rejected.
- **STOP if:** `fixture check` needs behaviour no row describes beyond "the hardware is what the files say".

#### L6-10 · Asset docs, example and skill — sonnet (docs-writer)
- **Pages:** `docs/how-to/configuration/configuring-stations.md` (`station setup`,
  `station check`), `docs/tutorial/07-real-instruments.md`,
  `docs/concepts/configuration/stations.md` (definition vs asset; where an
  instrument belongs), `docs/concepts/configuration/fixtures.md` (serialized
  and active fixtures — the advanced tier, after the wiring content),
  `docs/integration/runtime/instruments.md` (the two discovery base classes,
  Y133; observers say "driver library", Y135),
  `docs/reference/operator-ui/instruments.md`.
- **Example:** `examples/06-station-instruments/assets/generic_psu_SIM-PSU-001.yaml`
  (create, as before/after §3.4); it must pass `testerkit validate`.
- **Skill:** `src/testerkit/skills/testerkit-stations/SKILL.md`.
- **Done when:** each page 0 critical; `tests/test_ai_surfaces_accuracy.py` passes; examples chapter 06 passes.
  The L6 code cards are committed before this card starts (§4.4).
- **STOP if:** the example's mock run tries to match the asset and fails.

---

## 15. Phases L7–L9 — Profiles, phases and production, server

### 15.1 Phase L7 — Profiles

After this phase: a profile is one flat file that picks the run's phase,
fixture and sequence and overrides that sequence's steps by path.

#### L7-1 · Profile shape; retired keys and flags — sonnet
- **Goal:** design §4 key table; Y7, Y16, Y17, Y35, Y118, Y127, Y129, Y130, Y132.
- **Files:** `src/testerkit/models/project.py` (`ProfileConfig`,
  `ProjectConfig.profiles`, `.runner`), `src/testerkit/store.py`
  (`load_project`, `load_profile`, `list_profiles`, `FILE_LOADERS`),
  `src/testerkit/execution/profiles.py` (delete `PytestRunner`,
  `validate_pytest_runner`, `collect_profile_facet_keys`,
  `facet_key_to_cli_flag`, `flatten_profile_chain`,
  `collect_facet_flags_from_config`, `compose_filter_expr`; simplify
  `resolve_active_profile`, `resolve_default_profile`),
  `src/testerkit/pytest_plugin/hooks.py` (`pytest_addoption` facet-flag loop;
  `--test-profile` help; the `markexpr` / `keyword` pass in
  `pytest_collection_modifyitems`), `tests/test_execution/test_profile_facets.py`
  (rename to `test_profiles.py` with `git mv`).
- **Steps:**
  1. `ProfileConfig` is its own model (no longer a `TestEntry`), `extra="forbid"`:
     `test_phase`, `sequence`, `params`, `steps`, `fixture`, `stations`,
     `mock_instruments`, `auto_confirm`, `on_fail`, `description`. This
     removes `ProfileConfig`'s use of `TestEntry.runner`; the `runner.markers`
     read in `pytest_plugin/markers.py` is deleted here, so the marks loop reads
     only `marks`. `TestEntry.tests` is still read by `execution/cascade.py`
     until L7-3.
  2. Load errors naming the new home: `facets` (→ `test_phase:`), `extends`
     (→ "put the shared part in the sequence"), `phase` (→ `test_phase`),
     `tests` (→ `steps:`), `sequences` (→ `sequence:`), `station_type`
     (→ `stations:`), `verify_requires_limit` (→ `phases.<phase>.require` in
     `testerkit.yaml`), `runner`, `markexpr`, `keyword`, `addopts` (→ F-7's
     text; timeout → a step's `marks:`).
  3. `testerkit.yaml`: inline `profiles:` and top-level `runner:` are load
     errors naming `profiles/<name>.yaml` and `pytest.ini` / `pyproject.toml`.
     `ProjectConfig.profiles` is filled only from `profiles/`.
  4. Remove the generated facet flags. A profile is picked only by
     `--test-profile` or `default_profile`; none selected = F-9's tip.
  5. `params:` without `sequence:` = load error.
- **Do not:** add profile inheritance of any kind; let a profile carry pytest selection.
- **Superseded by Y156:** step 1's key list gains `roles` (`{<sequence role>: <station role>}`, the role adapter).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_profiles.py tests/test_config tests/test_cli -q`
- **Done when:** each retired key errors with its home; the design §4 examples validate.
- **Server pair:** S-4 (the server reads `project.profiles`).
- **STOP if:** an operator-UI page depends on facets to list or group profiles.

#### L7-2 · A profile's `sequence:` selects it; profile `params:` — sonnet
- **Goal:** Y118, Y119, Y125, Y74, Y94(2).
- **Files:** `src/testerkit/pytest_plugin/helpers.py` (`find_sequence`),
  `src/testerkit/execution/sequence.py`, `tests/test_execution/test_sequence_selection.py`.
- **Steps:** sequence order becomes `--sequence` → the profile's `sequence:` →
  `default_sequence` → none. `--sequence X` with a profile bound to another
  sequence = `ConfigError` naming both. `--no-sequence` with a profile bound to
  a sequence = `ConfigError` naming the profile. Session line
  `sequence:  buck   (from profile buck_characterization)`. Profile `params:`
  set the bound sequence's interface defaults — the lowest tier: a call site's
  value or a sweep over that param still wins; an undeclared name = load error
  naming profile and sequence.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_sequence_selection.py tests/test_execution/test_sequence_params.py -q`
- **Done when:** each rule is tested.
- **STOP if:** the profile is resolved after the sequence is chosen (the order must be profile first).

#### L7-3 · Profile `steps:` override by step path — sonnet
- **Goal:** Y118, Y94(1), Y95, Y79, Y18 (may / may not), Y113(4), Y131.
- **Files:** `src/testerkit/execution/sequence.py` (the profile tier of the
  merge in L3a-4), `src/testerkit/execution/cascade.py`
  (`find_unmatched_profile_keys`), `tests/test_execution/test_profile_steps.py` (create).
- **Steps:**
  1. Every key is a `step_path` in the profile's sequence: a bare name is a
     one-segment path from its top; `call/child` reaches inside a call. A key
     that resolves to no step = load error naming where it stopped. No nested
     `steps:`.
  2. An entry may change any step field; keyed maps merge by key with whole
     entry replace and `null` removal (the L3a-4 function, profile as the next
     tier); lists replace whole. `skip: true` → the step is SKIPPED with the
     reason; skipping a step another selected step `requires:` = load error.
     `on_fail` may be overridden. A prompt step's `prompt:` is replaced whole;
     `auto_answer` / `auto_answers` are overridden as plain values.
  3. A profile may not add or reorder steps.
  4. Delete `TestEntry.runner` and `TestEntry.tests` from
     `src/testerkit/models/test_config.py` (and `TestEntry` itself if nothing
     else uses it). Order: L7-1 removed the last use of `runner` (profile
     reshape) and this card removes the last use of `tests`
     (`cascade.py` lines 58–80 read profile steps by path instead), so the
     deletion belongs here and nowhere earlier (L3a-8 and L3a-9 leave both
     fields in place).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_profile_steps.py tests/test_execution/test_sequence_calls.py tests/test_config/test_models.py -q`; examples chapter 07.
- **Done when:** the design §4 `production.yaml` example runs as written (`lid` skipped; `temp_points/rail` limit removed → DONE); `timeout 300 grep -rn "\.runner\b\|TestEntry" src/testerkit` shows no use of the deleted fields.
- **STOP if:** a looped call makes one path mean several step rows in a way an override cannot address.

#### L7-4 · Profiles without a sequence: settings for discovered tests — sonnet
- **Goal:** Y120 (as amended by Y130).
- **Files:** `src/testerkit/execution/cascade.py`, `src/testerkit/pytest_plugin/hooks.py`
  (`_warn_unmatched_profile_keys`), `tests/test_execution/test_profile_steps.py`.
- **Steps:** a profile with no `sequence:` may have `steps:` whose keys are the
  plain run's step paths (test name, `Class/method`) or pytest node ids. A name
  matching more than one collected test = load error naming the node ids to
  use. A key matching nothing = load error — except a test excluded by this
  run's own selection (`-k`, `-m`, paths), which is simply unmatched.
- **Do not:** let such a profile select tests.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_profile_steps.py -q -k discovered`
- **Done when:** tests cover a matching name, an ambiguous name (error naming
  the node ids), a key matching nothing (error) and a key excluded only by
  this run's `-k` (unmatched, no error).
- **STOP if:** "excluded by selection" cannot be told apart from "does not exist" after collection.

#### L7-5 · Run settings from a profile — sonnet
- **Goal:** design §4 "Phase of a run"; Y18 (C6), Y73, Y112, Y36.
- **Files:** `src/testerkit/execution/profiles.py` (`resolve_test_phase`,
  `install_active_profile`), `src/testerkit/pytest_plugin/helpers.py`
  (`mocks_active`), `src/testerkit/prompts/core.py`, `tests/test_execution/test_phase_and_mocks.py`.
- **Steps:** phase = profile `test_phase:` → else `--test-phase` /
  `TESTERKIT_TEST_PHASE` → else `development`; a profile plus a different flag
  = error. Mock order: `--mock-instruments` / `--no-mock-instruments` →
  `TESTERKIT_MOCK_INSTRUMENTS` → profile `mock_instruments:` → `testerkit.yaml`
  → off. Auto-confirm order: `--auto-confirm` → `TESTERKIT_AUTO_CONFIRM` →
  profile `auto_confirm:`. Profile `on_fail:` is the run's default. Session
  line `profile:  <name>   (--test-profile | default_profile)`; with no
  profile, F-9's tip when profile files exist, and no profile line at all when
  no profile files exist (Y132: no profile files, no tip — a project without
  profiles, bringup included, prints nothing about profiles); `profile_id` filled.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_phase_and_mocks.py tests/test_execution/test_auto_answers.py tests/test_execution/test_profiles.py -q`
- **Done when:** the Run line passes; tests cover: the profile line with
  `--test-profile` and with `default_profile`; F-9's tip with profile files and
  no selection; no profile line in a project with no profile files; and the
  phase, mock and auto-confirm orders above, including the
  profile-plus-different-flag error.
- **STOP if:** demotion to `development` would let a profile's stricter settings be skipped silently.

#### L7-6 · `profile list` / `show`; MCP, HTTP, UI — sonnet
- **Goal:** Y18, Y35, Y125, Y131 (effective marks listed), Y94 (what each key matched), Y136 (singular group).
- **Files:** `src/testerkit/cli/profile.py` (create; group `profile`), `src/testerkit/cli/__init__.py`,
  `src/testerkit/mcp/tools.py` (type `profile`), `src/testerkit/api/app.py`
  (`GET /profiles`, `GET /profiles/{name}`), `src/testerkit/ui/pages/profiles/*`,
  `tests/test_cli/test_profile_cmd.py` (create), `tests/test_api/test_profiles_api.py`
  (create), `tests/test_ui/test_profile_detail.py` (create).
- **Steps:** `profile list [--test-phase] [--sequence]`. `profile show <name>`
  takes no `--sequence`: for a bound profile it prints the sequence, each
  step's resolved values with their origin (code / sequence default / calling
  step / step / profile), the effective marks per test, and what each `steps:`
  key matched; for a sequence-less profile, the plain-run matches and the
  unmatched keys. One service function feeds CLI, MCP, HTTP and the UI detail
  page.
- **Do not:** print the walking mode or retry grain (Y47).
- **Run:** `timeout 300 uv run pytest tests/test_cli/test_profile_cmd.py tests/test_api/test_profiles_api.py tests/test_ui/test_profile_detail.py -q`; regenerate reference docs.
- **Done when:** the Run line passes; CLI, MCP, `GET /profiles`,
  `GET /profiles/{name}` and the UI detail page agree in a test.
- **If** the UI profile page shows an inheritance chain view with nothing to
  replace it, **then** remove it (Y7 accepts its loss) and say so in the report.

#### L7-7 · `init --tier factory` profiles; example 07 — haiku
- **Files:** `src/testerkit/init.py` (factory = bench +
  `profiles/production.yaml` with `test_phase: production` and
  `profiles/characterization.yaml` with `test_phase: characterization`),
  `src/testerkit/cli/project.py`, `tests/test_init.py`;
  `examples/07-profiles/profiles/*.yaml` per before/after §3.9 (delete
  `rail_family.yaml`), `examples/07-profiles/testerkit.yaml`, its README.
- **Run:** `timeout 300 uv run pytest tests/test_init.py -q`; examples chapter 07.
- **Done when:** `init --tier factory` writes the two profiles and `pytest` passes in the scaffold with the F-9 tip.
- **STOP if:** the factory scaffold fails under a non-development profile for a reason L8 fixes — leave the scaffold running without a selected profile and report.

#### L7-8 · Profile docs and skill — sonnet (docs-writer)
- **Pages:** `docs/how-to/execution/profiles.md` (rewrite),
  `docs/reference/operator-ui/profiles.md`, the hand-written profile part of
  `docs/reference/configuration.md`, `docs/concepts/execution/sequences.md`
  (override order with the profile tier).
- **Skill:** `src/testerkit/skills/testerkit-profiles/SKILL.md`; `evals/` tasks that use profiles.
- **Done when:** each page 0 critical; no page mentions facets, `extends`, profile `runner` or `addopts` except as "removed" in the changelog.

### 15.2 Phase L8 — Phases and production

After this phase: `testerkit.yaml` states once what each phase requires; a
production run cannot start without what it lists.

#### L8-1 · Phase policy model, shipped defaults, banner — sonnet
- **Goal:** Y124, Y93; design §6.
- **Files:** `src/testerkit/models/project.py` (`ProjectConfig.phases`:
  `dict[str, PhasePolicy]`, `PhasePolicy.require: list[Requirement]`),
  `src/testerkit/execution/phase_policy.py` (create: the five requirement
  names, the shipped defaults, `requirements_for(phase, project)`),
  `src/testerkit/pytest_plugin/hooks.py` (`pytest_report_header`; remove
  `--strict-traceability`), `tests/test_execution/test_phase_policy.py` (create).
- **Steps:** requirements: `unit_serial_recorded`, `fixture_serial_recorded`,
  `instruments_in_calibration`, `measurements_linked_to_spec`,
  `verify_limit_configured`; an unknown entry = load error. Shipped defaults:
  `development: [verify_limit_configured]`; `characterization: [unit_serial_recorded]`;
  any other name: `[unit_serial_recorded, verify_limit_configured]`. A written
  list replaces the built-in one for that phase. Requirements follow the
  *stamped* phase (after demotion). Banner: one line per requirement in force
  with the `testerkit.yaml` line that turned it on (or "built in"), and a line
  naming any built-in requirement a written list leaves out. Old phase keys
  `calibration`, `limits`, `traceability`, `guardband_pct`, `tur_min` error
  with the `require:` form.
- **Reuse:** `store.read_yaml_line(path, key_path)` from F-2 step 4 for "the
  file line that turned it on" (e.g. `["phases", "production", "require", 2]`
  in `testerkit.yaml`); the banner and every error of L8-2, L8-3, L8-4 and L8-6
  name `testerkit.yaml:<line>` from it. A built-in requirement has no line and
  says "built in".
- **Do not:** add per-part, per-sequence or per-profile policy.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_phase_policy.py tests/test_execution/test_phase_and_mocks.py -q`
- **Done when:** defaults, replacement, unknown entry and banner (with line
  numbers from `read_yaml_line`) are tested.
- **Server pair:** S-0.
- **STOP if:** `read_yaml_line` cannot return the line of a list entry.

#### L8-2 · Three limit states; `verify_limit_configured` — sonnet
- **Goal:** Y124 (limit states), Y91.
- **Files:** `src/testerkit/execution/verify.py`, `src/testerkit/execution/sidecar.py`
  (`resolve_limit`), `src/testerkit/models/project.py`
  (`verify_requires_limit` already gone in L7-1), `tests/test_execution/test_verify_cascade.py`.
- **Steps:** configured → judged. Explicit `null` → recorded, DONE, never an
  error, in any phase. Nothing set → if the stamped phase requires
  `verify_limit_configured`: step ERRORED (not counted against yield), the
  message names the requirement, the line that turned it on, the measurement
  and the fix; otherwise DONE plus one warning per name. `measure()` always
  records. A run where nothing was judged rolls up DONE.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_verify_cascade.py tests/test_execution/test_verify_polymorphic.py tests/test_execution/test_outcome_cascade.py tests/test_execution/test_limit_states.py -q`
- **Done when:** `tests/test_execution/test_limit_states.py` (create) covers
  configured, explicit `null`, and nothing-set with and without the
  requirement (ERRORED with the named message vs DONE plus exactly one
  warning), and a run where nothing was judged rolls up DONE.
- **STOP if:** ERRORED and FAILED roll up the same way in yield metrics today.

#### L8-3 · `measurements_linked_to_spec` — sonnet
- **Goal:** Y98, Y124.
- **Files:** `src/testerkit/execution/audit.py` (`audit_traceability`),
  `src/testerkit/pytest_plugin/hooks.py` (`_audit_traceability`),
  `tests/test_execution/test_traceability_requirement.py` (create; no
  traceability test file exists today).
- **Steps:** when required and a part is in use, at the end of each step every
  measurement must name a `characteristic` or a `uut_pin`; else that test is
  FAILED naming the measurement, the requirement and its line. Not required =
  not checked. The `strict` parameter goes.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_traceability_requirement.py -q`
- **Done when:** the Run line passes with tests for required (a measurement
  with neither `characteristic` nor `uut_pin` FAILS the test, naming the
  measurement, the requirement and its line), not required (not checked), and
  no part in use (not checked); `--strict-traceability` and the `strict`
  parameter are gone.
- **STOP if:** today's audit checks more fields than these two — list them; do not drop a check silently.

#### L8-4 · Identity inputs resolve once — sonnet
- **Goal:** Y32, Y61, Y45 / Y67 (fixture serial by phase), Y96 (part order's
  unit-reported step and prompt), Y108; design §7.12.
- **Files:** `src/testerkit/execution/profiles.py` (`resolve_required_inputs`,
  `install_session_inputs` → one `resolve_identity_inputs`),
  `src/testerkit/pytest_plugin/hooks.py` (`pytest_configure`,
  `pytest_sessionstart`, the `UUT001` check at line 449),
  `src/testerkit/pytest_plugin/helpers.py` (delete `prompt_for_serial`),
  `src/testerkit/pytest_plugin/__init__.py` (`uut`),
  `tests/test_execution/test_required_inputs.py`, `tests/test_uut_options.py`.
- **Steps:**
  1. Resolve once at session start, after the UI prompt handler is registered:
     flag → env → prompt through `prompts.ask`.
  2. `development` never prompts; a missing required value = error listing the
     choices. Other phases prompt for: the unit serial when the phase requires
     `unit_serial_recorded` (one per site); part number / revision only when
     ambiguous; the fixture serial only when the selected fixture is
     `serialized: true` and the phase requires `fixture_serial_recorded`;
     everything in `required_inputs` always.
  3. Order: operator, part number, revision, lot, other inputs, serial last.
     Headless: error naming the flag and the env var. Auto-confirm never
     supplies an identity value.
  4. When the part's `driver:` reports a serial (or part number / revision),
     there is no prompt; if a value was also given, both must match or the run
     stops; a reported revision that differs from the part file stops the run.
     `uut_identity_source` = `reported` / `entered` / `config`.
  5. A required serial that is still unknown before step 1 = the run does not
     start, naming the requirement and its line.
- **Reuse:** `required_input_key_to_cli_flag`, `required_input_key_to_env_var`, `prompts.ask`, `PromptConfig`.
- **Do not:** change the `--uut-serial` default; treat `UUT001` as a real serial for `unit_serial_recorded`.
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_required_inputs.py tests/test_uut_options.py tests/test_execution/test_prompt_fixture.py tests/test_dialogs -q`
- **STOP if:** the unit's driver is only connected after session start, so "reported" cannot be known when prompts are decided — report the ordering; do not move the connect.

#### L8-5 · Recent inputs — sonnet
- **Goal:** Y33, Y141; design §6 `.testerkit/`, §7.12.
- **Files:** `src/testerkit/models/local_state.py` (create: `LocalState` with
  one field, `recent`), `src/testerkit/store.py` (`load_local_state`,
  `save_local_state` for `.testerkit/local.yaml`), `src/testerkit/prompts/core.py`,
  `src/testerkit/api/dialogs/` (the dialog offers the list as a dropdown),
  `src/testerkit/init.py` (`.gitignore` has `.testerkit/`), `tests/test_execution/test_recent_inputs.py` (create).
- **Steps:** a prompt offers the last 3 values for its field, newest first,
  plus "Enter new"; never for a serial. The file is read only when a prompt is
  shown and written only after an answer. No expiry key. Nothing in it changes
  a verdict.
- **Do not:** store which-station or resource names there (Y62); add a
  `data_dir` field or any data-location override — there is none (Y141; the
  data location order is `--data-dir` → `testerkit.yaml` `data_dir:` →
  `TESTERKIT_HOME` → user-data default, unchanged).
- **Run:** `timeout 300 uv run pytest tests/test_execution/test_recent_inputs.py tests/test_dialogs -q`
- **Done when:** the Run line passes; tests cover the last-3 list newest
  first, "Enter new", never offered for a serial, read only when a prompt is
  shown and written only after an answer.

#### L8-6 · Calibration gate — sonnet
- **Goal:** Y44, Y84, Y124; design §7.10.
- **Files:** `src/testerkit/instruments/lifecycle.py` (`check_calibration`),
  `src/testerkit/pytest_plugin/__init__.py` (`instruments`),
  `tests/test_instruments/test_lifecycle.py`.
- **Steps:** when the stamped phase requires `instruments_in_calibration`:
  connect every non-mocked declared instrument (station roles and fixture
  `instruments:`, shared multi-site roles included) before step 1; stop the
  run when any has no calibration record, a past due date, an
  instrument-reported date that conflicts with the record, or
  `identity_source: none`; the error lists each role with the reason, the
  requirement and its line. Not required = a warning only (`ConfigWarning`;
  one of the five allowed warnings, rule 9).
- **Do not:** add a CLI override; let a profile loosen it.
- **Run:** `timeout 300 uv run pytest tests/test_instruments/test_lifecycle.py tests/test_execution/test_phase_policy.py -q`
- **STOP if:** connecting all instruments before step 1 conflicts with lazy connection in multi-site workers.

#### L8-7 · `init --tier factory` phase policy; example 07 — haiku
- **Files:** `src/testerkit/init.py` (factory `testerkit.yaml` gets the
  `phases: production: require:` block with all five entries, one comment per
  line, exactly as before/after §3.10), `tests/test_init.py`;
  `examples/07-profiles/testerkit.yaml` (before/after §3.1).
- **Run:** `timeout 300 uv run pytest tests/test_init.py -q`; examples chapter 07.
- **Done when:** each tier's scaffold passes `pytest` with no hardware.

#### L8-8 · Production docs and skills — sonnet (docs-writer)
- **Pages:** `docs/tutorial/09-production.md` (rewrite),
  `docs/how-to/execution/traceability.md`,
  the hand-written `testerkit.yaml` part of `docs/reference/configuration.md`
  (`phases:`, `required_inputs`, defaults), `docs/concepts/execution/outcomes.md`
  (three limit states), `docs/reference/operator-ui/launch.md`.
- **Skills:** `testerkit-profiles`, `testerkit-debug` (reading a requirement failure).
- **Done when:** each page 0 critical; `tests/test_ai_surfaces_accuracy.py` passes.

### 15.3 Phase L9 — Server, and the final gate

#### L9-1 · Server reads the new config — sonnet — see S-4
#### L9-2 · Server shows the new columns — sonnet — see S-5

#### L9-3 · Onboarding pass — sonnet (docs-writer)
- **Pages:** `docs/concepts/overview/tiers.md` (final, with links to every
  level), `docs/tutorial/index.md`, `docs/how-to/index.md`,
  `docs/concepts/configuration/index.md`, `docs/reference/index.md`,
  `docs/reference/overview/skills.md`, `docs/reference/runtime/connect.md`,
  `README.md`, `examples/README.md`, `src/testerkit/skills/README.md`,
  `src/testerkit/skills/templates/project-instructions.md`.
- **Also:** `ROADMAP.md` — move "Sequences for fine-grained execution control"
  to Completed (no strikethroughs); `CHANGELOG.md` entry for the release.
- **Done when:** each page 0 critical; a reader following `tiers.md` reaches every level's page.
- **If** `CLAUDE.md` still names `catalog/`, sidecars or
  `docs/reference/catalog/schema.md`, **then** report the lines and leave the
  file alone; the owner edits it.

#### L9-4 · Whole-site read — sonnet
- **Steps:** run the `docs-reader` agent over the rendered docs and the
  `audit-coverage` agent over the corpus; file each finding against the page's
  owner card; fix one page at a time with re-audit.
- **Done when:** no critical finding remains; a flat "looks fine" report is re-run.

#### L9-5 · Dead-code sweep — sonnet
- **Steps:** for each retired name in design §11.1 run a grep over `src/`,
  `tests/`, `examples/`, `scripts/`, `evals/` and delete what nothing uses
  (models, helpers, tests of removed behaviour, schema files under any
  generated `schemas/` folder). No behaviour change.
- **Run:** `timeout 300 uv run pyright`; `timeout 300 uv run ruff check .`
- **Done when:** the report lists every §11.1 row with "gone" or the file that still legitimately uses the word.
- **STOP if:** removing something changes a test's outcome.

#### L9-5b · Required CI job for the example chapters — sonnet
- **Goal:** Y174 (26).
- **Files:** `.github/workflows/ci.yml`, `tests/test_e2e/test_examples.py`
  (read only).
- **Steps:** add a separate job that runs
  `pytest tests/test_e2e/test_examples.py -o addopts=""`; it is a required
  check (Y174 (26)); the main suite job is unchanged.
- **Do not:** change the main suite job; add a second runner or a matrix.
- **Run:** `timeout 300 uv run pytest tests/test_e2e/test_examples.py -q -o addopts=""` and the workflow's own syntax check.
- **Done when:** the job exists beside the main job in `ci.yml` and runs that
  command.
- **Server pair:** none.
- **STOP if:** required checks are set outside the repository (branch
  protection) so the workflow cannot mark the job required — report; the
  owner sets it.

#### L9-6 · Final gate — haiku
- **Steps:** (1) the full suite in the G-1 chunks; (2) every examples chapter;
  (3) for each tier: `testerkit init <scratch dir> --tier <tier>` then `pytest`
  in it — exit 0, no hardware, and the run's files are under that scaffold's
  `data/` folder (every tier writes `data_dir: data`, Y140; the bringup
  scaffold included); (4)
  `timeout 300 uv run python scripts/generate_reference_docs.py --all --check`;
  (5) `timeout 300 uv run testerkit validate` in each example; (6) the server
  suite in its chunks; (7) `timeout 300 uv build --wheel` and confirm the
  shipped YAML and docs are inside; (8) release order (§4.3): record that the
  server built at S-2 … S-5 has been deployed by the owner **before** the
  post-L9 testerkit release is tagged, and that the CHANGELOG says older
  clients' uploads are refused. If the server is not deployed, the release does
  not proceed.
- **Done when:** everything is green and recorded in the progress log; §18 is signed for every phase; step (8) is recorded.
- **STOP if:** anything fails — report; do not fix inside this card.

---

## 16. Verification plan

| What | When | How |
|---|---|---|
| Targeted tests | every card | the card's **Run** line, under `timeout 300` |
| Lint and types | every card | `ruff check`, `ruff format --check`, `pyright` |
| Convention tests | every card that adds a test or touches `data/` | `tests/test_conventions.py` |
| Server compatibility | every card with a server pair | §4.3; `tests/test_server_contract.py` |
| Reference docs | every card touching models, events, CLI, options, routes | `scripts/generate_reference_docs.py --all`, then `--all --check` |
| Skills | every card touching a skill, a doc path a skill cites, or a marker | `tests/test_ai_surfaces_accuracy.py`; `evals/check_grader.py` when a golden changes |
| Examples | every card touching an example, `init`, or a loader | the chapter(s) through `tests/test_e2e/test_examples.py` |
| `init` tiers | L0-1, L1-6, L2-8, L3a-11, L4-5, L7-7, L8-7 | `tests/test_init.py` (what is written) and `tests/test_e2e/test_init_tiers.py` (scaffold, then `pytest` in it; run with `-o addopts=""`) |
| User docs | every docs card | per page: docs-writer → audit-coordinator → fix → re-audit to 0 critical |
| Phase gate | end of each phase | the gate card, or the phase's listed chunks, plus the §18 checklist |
| Independent check | end of each phase | a separate reviewer agent re-runs the phase's Run lines and reads each diff against its card |
| Full suite | once, L9-6 | G-1 chunks, both repos |

**Page ownership** — each user page is rewritten by exactly one card (N/D
token fixes aside), so no page is audited from scratch twice:

| Card | Pages |
|---|---|
| F-10 | how-to `profiles.md` (addopts, tip only), `limits.md` (one-sided), reference `markers.md` (lengths, marks order) |
| D-10 | reference `data/parquet-schema.md`, `events-schema.md`, `channels-schema.md`, `outputs.md`; concepts `step-hierarchy.md`, `step-manifest.md`, `data/event-log.md` |
| L0-3 | tutorial `quickstart`, `01`, `02`, `03`, `04`, `index`; concepts `overview/tiers.md`; `overview.md` |
| L1-8 | concepts `stations.md`; how-to `mock-mode.md`, `custom-drivers.md`; reference `operator-ui/stations.md` |
| L2-9 | concepts `parts.md`; tutorial `06`; how-to `spec-driven-testing.md`, `limits.md`; reference `operator-ui/parts.md` |
| L3a-12 | how-to `sequences.md` (new), `vector-expansion.md`, `writing-tests.md`, `test-context.md`; concepts `execution/sequences.md` (new); tutorial `05`; reference `markers.md`, `configuration.md` (hand-written), `operator-ui/tests.md` |
| L3b-7 | how-to `operator-prompts.md`; concepts `outcomes.md`; reference `operator-ui/live.md` |
| L4-6 | concepts `fixtures.md`; how-to `multi-uut-testing.md`, `traceability.md` (columns); tutorial `13`; reference `operator-ui/fixtures.md` |
| L5-6 | reference `instruments/*`; how-to `instruments/*`; concepts `capabilities.md`; tutorial `08`; reference `operator-ui/designer.md` |
| L6-10 | how-to `configuring-stations.md`; tutorial `07`; integration `runtime/instruments.md`; reference `operator-ui/instruments.md` |
| L7-8 | how-to `profiles.md`; reference `operator-ui/profiles.md` |
| L8-8 | tutorial `09`; reference `operator-ui/launch.md` |
| L9-3 | index pages, `README.md`, `examples/README.md`, skills README |

A page listed under two cards is extended by the later one (a new section),
not rewritten; the later card re-audits the whole page.

---

## 17. `testerkit-server` hand-off

The server repo is private; these cards run in its own worktree and follow its
own `CLAUDE.md` (the server mirrors the local data story; grain and identity
are imported from testerkit, never restated). **Every S card below, and the
`server-compat` hook gate, is BLOCKED until the `testerkit-server` repository
is repaired** (its git object store is corrupt; another agent is repairing it;
§4.3). The coordinator records the repair in the progress log before any S card
or any commit with a server pair starts. No card deploys anything, runs a
billed BigQuery job, or changes a Firestore index in a live project — those
are owner-approved cloud operations outside this plan.

| Card | Paired with | Files (in `testerkit-server/`) | Work |
|---|---|---|---|
| S-0 | every card whose pair says S-0 (L3c: L3c-10, -11, -12 (new `DialogResponded.response_type` value), -17, -18 (`StationDefinition.name` optional), -19, -20, -22) | — | Run the server's targeted suite against the staged testerkit tree (what the hook runs). No change expected; a failure is a STOP on the testerkit card. First use: record the server suite's chunk list and timings. |
| S-1 | N-1 … N-4 | `testerkit_server/config_scan.py`, `tests/` for it | The scan reads project `instruments/` through `find_catalog_dirs` and still skips the bundled root; definitions carry no `id` key in their dump (use the returned id); kind names `instrument` / `asset`. |
| S-2 | D-1 … D-4, D-6, D-7, L3c-1 … L3c-4 | `testerkit_server/runs_backend.py`, `firestore_serving.py`, `firestore_store.py`, `firestore_indexes.py`, `metric_views.py`, `metrics_views_parity.py`, `query_service.py`, `menus_serving.py`, `bq_loader.py`, `bq_schema.py`, `saas_app.py`, `app.py`, `run_ingest.py`, `steps_backend.py`, `measurements_backend.py`, `facts_derive.py`, `test_scan.py`; `web/lib/server-data.ts`, `web/lib/run-detail-map.ts`, `web/lib/demo-data.ts`, `web/lib/live/live-rows.ts`, `web/lib/live/live-list.ts`, `web/app/runs/`, `web/app/page.tsx`, `web/app/measurements/`, `web/app/tests/`, `web/components/`; `tests/` | Apply the phase-D rename table wherever the server names a column or field itself (most shapes are imported and follow). First/latest key = `(uut_part_number, uut_serial_number, test_phase, sequence_id)`. Old-epoch objects are refused the same way the local store refuses them. `test_scan.py` keeps `step_path` as the join. L3c additions (the server restates none of these; it imports them): nullable `step_message` / `vector_message` / `run_message` on step, vector and run rows and a nullable `message` on `StepEnded` / `VectorEnded` / `RunEnded` (L3c-1, Y176); `source_method` on the at-rest input / output entry struct (L3c-12, Y175); the widened `StepsDiscovered` item shape with `step_type`, `vector_outer_index`, vector definitions and `vector_count_planned` (L3c-2); derived not-started and skipped step and vector rows (L3c-3); run row `inputs` / `outputs` now filled, carried on `RunEnded` (which gains `inputs` / `outputs`), and the parquet file-level `custom_metadata` copy gone (L3c-4). |
| S-3 | D-5 | `testerkit_server/channels_backend.py`, `channels_firestore.py`, `live_channels.py`, `channels_display.py`; the files-table modules `testerkit_server/files_backend.py` (lines 63, 104), `files_firestore.py` (lines 30, 323, 364), `live_files.py` (lines 20, 131), `object_ingest.py` (lines 160–235); `web/lib/live/live-channels.ts`, `web/lib/live/live-files.ts`, `web/app/channels/` | Channel column `resource` → `instrument_resource_name`; the files table's `resource` column → `instrument_resource_name` too (Y134 (2)), and the files store follows `FILES` `"0.2"` (D-6). |
| S-4 | L7-1, L9-1 | `testerkit_server/config_scan.py`, `config_cache_firestore.py`, `saas_app.py` (`/config/*`); `web/app/profiles/`, `web/app/instruments/`, `web/app/fixtures/`, `web/components/ConfigDetailTabs.tsx` | Config pages read the new shapes: profiles (flat keys, `sequence`, `steps` by path), instrument definitions, fixtures; add sequences to the scan only if the existing config model has a kind for them — otherwise STOP and report. |
| S-5 | L9-2 | `web/app/runs/`, `web/app/runs/[runId]/page.tsx`, `web/lib/server-data.ts` | Show `sequence_id`, `profile_id`, `*_definition` + `*_serial_number`, `uut_identity_source`, `step_type`; group first/latest by sequence. |

Every S card: targeted tests with `timeout 300`; STOP if the server would have
to restate a key or shape that testerkit should export instead — report it and
add the export on the testerkit side under the paired card.

**Deploy order.** The server built by S-2 … S-5 is deployed by the owner before
the post-L9 testerkit release is published (§4.3); the server refuses any
stamp other than the one in `testerkit.data.schemas.SCHEMA_VERSION`. L9-6
step (8) checks this.

---

## 18. Coordinator review checklist

Read every diff. A "no" on any line sends the card back. Any deviation goes to
the owner before anything else.

**Every phase**

1. **Plan adherence.** The diff holds only what its card lists: no extra YAML
   keys, flags, env vars, model fields, events, columns, commands, fixtures,
   pages or helpers. Nothing from design §9 crept in. Each GAP line is still
   untouched.
2. **Names.** Every user-visible name is in the design, §5, or a ‡ text; each ‡
   text was shown to the owner.
3. **No reinvention.** The named helper was reused, with no second copy:
   - reading / writing YAML → `store.read_yaml`, `store.dump_yaml`, `_write_model`
   - errors → `ConfigError`, `did_you_mean`, `validation._format_validation_error`
   - `base:` and every keyed-map override → `merge_definition`, `_load_with_inheritance`
   - bounds → `check_bound_sides`, `_COMPARATOR_CHECKS`, `describe_bound`
   - bands → `select_band`
   - config → marks → `apply_entry_markers`
   - group rows and outer loops → the class-container mechanism (`_ensure_class_container`, `_reorder_class_sweep_items`)
   - prompts → `prompts.ask`, `PromptConfig`, the dialog manager
   - limits → `resolve_limit`, `derive_limit`
   - selection announcements → `add_selection_line`
   - locks → `instruments/locks.py`
   - generated text → `scripts/generate_reference_docs.py` markers
   - queries → `RunsQuery`, `StepsQuery`, `MeasurementsQuery`
4. **CLAUDE.md.** Pydantic models across function boundaries; `model_dump()`
   only at write boundaries; all YAML through the store; top-level imports; no
   per-test daemon; no hard-coded `platformdirs`; UI primitives and rules;
   generated blocks not hand-edited.
5. **Errors.** Each new failure names file, field and fix; nothing the design
   calls an error only warns; only the five named warnings warn (rule 9: unbound
   param, instrument-type synonym, unspecified range in matching outside
   production, no-limit-set when not required, calibration when not required).
6. **Tests.** Each behaviour has a test that fails without the change; unique
   identifiers; no `tmp_path` daemon; no skip / flaky; conventions green.
7. **No compatibility residue.** No alias, dual key, deprecation path or
   comment narrating a removal.
8. **Docs.** The card's pages were written one at a time with an audit report
   at 0 critical each; examples run; skills pass the accuracy test.
9. **Process.** Commands under five minutes; commit made in the foreground
   with hooks; server pair committed; no `rm`, no `pkill -f`, no ad-hoc script.
10. **Independent check.** A reviewer agent that did not build the phase re-ran
    the Run lines and read the diffs against the cards.

**Per phase — also check**

| Phase | Check |
|---|---|
| G | Nothing merged except G-6's two baseline test files (committed in the build branch, no source change); the spike used no private pytest API; G-6's list was shown to the owner; G-1 recorded the server repository status. |
| F | No key or folder was renamed; the assertion-pass hook still fires; profile `markexpr` / `keyword` untouched. |
| N | Python imports of `testerkit.instruments.*` unchanged; the wheel holds the shipped YAML; asset schema untouched. |
| D | Schema is final — every column of before/after §2.10 exists; in-flight and materialized columns match; both `InstrumentConnected` emissions remain; stamps `0.2` on runs, event catalog, channels **and files** (`EVENTS_ENVELOPE` stays `0.1`); D-1 … D-6 are one commit; `golden/schema_v0_1/` kept and `golden/schema_v0_2/` frozen; a daemon from before the bump is replaced (respawn test); `TesterKitClient.start_run` takes `station_definition`. |
| L0 | Bringup writes no sidecar and no station and writes `data_dir: data`; `pytest` passes in a fresh scaffold and its runs land in `<scaffold>/data/`. |
| L1 | `hostname` / `location` still on the station (they move in L6-5); `merge_definition` is the only merge added. |
| L2 | `expand.py` untouched; no pint; band checks error rather than warn; G-6 differences approved. |
| L3a | The proven route only; no generated modules; no by-name value flow; `marks:` absent from examples, `init`, tutorial and skills. |
| L3b | One default `on_fail` for every step type; stand-ins are judged; no nominal fallback. |
| L3c | Every card builds only its Y147–Y175 rows; no new event type, column or key beyond `step_message` / `vector_message` / `run_message` (row columns, plus the one nullable `message` field on `StepEnded` / `VectorEnded` / `RunEnded`), `RunEnded.inputs` / `outputs` (Y175), `source_method` on the at-rest input / output entry, the plan-entry fields of Y148 / Y149 and the new `auto_answered` value of `DialogResponded.response_type`; run-level values travel on `RunEnded`; call steps carry only `params`, `sweeps`, `name`, `description`, `on_fail`, `requires`, `roles`; no `run_context` / `RunContext` / parquet file-level `custom_metadata` copy left; Y90's wrong-station error still fires; an automatic answer is visible at rest as `source_method: stand_in` (Y175). |
| L4 | No `requires_fixture` key; no auto-pick among several fitting fixtures; a fixture is needed only when a test uses `pins`, `fixture_manager` or `testerkit_connections` (Y139) and example 05 still runs with no fixture; switch keys use the resource name, never the role. |
| L5 | Identity mismatch stops in `development` too; manufacturer never compared; no uncertainty logic. |
| L6 | No role-name join anywhere; assets optional; `init` writes none; `station setup` writes no wrapper keys. |
| L7 | One profile, one sequence; no nested `steps:`; nothing pytest-related in a profile or `testerkit.yaml`. |
| L8 | Policy is repo-wide only; requirements follow the stamped phase; auto-confirm supplies no identity value; `.testerkit/local.yaml` holds only recent inputs (no `data_dir`, Y141). |
| L9 | Server repo holds no restated key or shape; no cloud operation was run; the server deploy precedes the testerkit release (L9-6 step 8). |

---

## 19. Owner gates and gaps

**Owner gates:** none for design (every design decision is made, design §10);
two review pauses remain from the end-of-L3 decisions: the L3c phase review of
the ‡ texts, and the pre-L9 pause with one review page of every new or changed
user-visible text (Y174 (29)).

**Open gaps: none.** GAP-1 … GAP-5 were found while writing this plan and
resolved by the owner on 2026-11-23 (decision-log rows Y133–Y137); each card
named in the "Applied in" column carries the answer. The original gap text
is kept below as the record.

| # | Gap | Evidence | Blocks (before) | Resolved by | Applied in |
|---|---|---|---|---|---|
| GAP-1 | **Command and route spelling.** The design writes `testerkit station setup` / `station check` / `fixture setup` / `fixture check` (singular group, Y68, Y126) and `testerkit stations list`, `sequences list`, `profiles list` (plural group, Y56, Y18). Following both literally gives two groups, `station` and `stations`. Separately, no row names the HTTP paths that today sit under `/instruments/catalog/…` and `/instruments/assets…` (Y87 covers CLI commands and MCP kinds only), and the folder rule would put definitions at `/instruments/{id}` beside the existing `/instruments/types`. | Y56, Y68, Y126, Y18, Y87, Y117(8); `src/testerkit/api/app.py` | The plural/singular choice in L1-4, L6-8, L6-9 (cards use the design's literal names meanwhile); the four HTTP paths in §5.4 (unchanged meanwhile). | **Resolved.** Y136 (one singular group per kind, verbs as subcommands), Y134 (1) (routes follow the folders) | §5.1, §5.4, N-5, L1-4, L2-1, L3a-10, L4-4, L5-1, L6-2, L6-9, L7-6 |
| GAP-2 | **File-artifact `resource` field.** Y57 lists "cloud files column" under `resource_name`; Y102 names the identically shaped channel field `instrument_resource_name` because it sits beside `instrument_role`. The local file record (`FileArtifactMetadata.resource`, beside `instrument_role`) is named by neither row. | Y57, Y102; `src/testerkit/data/files/models.py:50-51`; `testerkit-server/testerkit_server/files_backend.py` | The file-record rename in D-5 / S-3 and whether `FILES` joins the epoch bump in D-6. | **Resolved.** Y134 (2): `instrument_resource_name` (the `FILES` stamp move is ‡, from Y52) | D-5, D-6, S-3 |
| GAP-3 | **Vector events and the discovered-steps list.** Y113 says step events drop the code-identity fields (`node_id`, `file`, `module`, `class_name`, `function`). `VectorStarted.node_id`, `VectorEnded.node_id` and the per-item keys of `StepsDiscovered.items` (the same five names plus markers) are not step events and are not named. | Y113, Y76; `src/testerkit/data/events.py:654-726` | Those three shapes in D-2. | **Resolved.** Y134 (3): `step_target`, code-identity fields dropped | D-2 |
| GAP-4 | **A class's group row.** Y76 adds `step_type` (`test` / `sequence` / `prompt`) and `step_target`; before/after §4.2 gives values for a class *method* in a plain pytest run but not for the class's own group row. Y13 ("a class is a sequence written in code") suggests `sequence` with the class's node id, but no row says so. | Y13, Y76; before/after §4.2 | `step_type` / `step_target` on class container rows in D-2 (null meanwhile). | **Resolved.** Y134 (4): `step_type: sequence`, `step_target` = the class's node id | D-2 |
| GAP-5 | **`--sequence` together with explicit test paths.** Y21 says a sequence applies with `--sequence`, or with no test paths and `default_sequence`. It does not say what `pytest --sequence buck tests/test_x.py` does (error, ignore the paths, or run both). `-k` with a sequence is covered (Y8). | Y21, Y8, Y119 | One rule and its test in L3a-3. | **Resolved.** Y137: paths / `-k` / `-m` narrow the sequence | L3a-3, L3b-2 |

---

## 20. Risks, open-for-build, not planned

**Prototype and verify-during-build items** (design §10, each placed):

| Item | Card |
|---|---|
| Prototype gate: two instances = two steps; `params` over a code default; installed-package step | G-2 … G-7 |
| Today's `base:` merge vs Y78 (parts and instrument definitions) | G-6, then L1-2, L2-2, L5-2 |
| Duplicate-key check before profiles rely on dict keys | F-2 |
| Shipped names-and-units file before the checks | L2-4 before L2-5, L2-6 |
| `pydantic>=2.5` on PyPI before bumping | G-1, L3b-1 |
| Wheel includes the shipped YAML; loader skips code subfolders | G-1, N-3, L9-6 |
| Old data across the epoch | D-6 (refused cleanly; no adapter) |
| Switch protection: tests first | L4-7 |
| Fixture `pins` through `base:` for the fit check | L4-3 |
| Fixture selection and the station single-file step | L4-4, L1-4 |
| Canonical types, `scaffold`, datasheets skill fast path | L5-1, L5-5 |
| Session-line wording | L1-4 and the later selection cards (‡) |
| Both auto-answer paths | L3b-5 |

**Risks**

1. **Commit cost.** The pre-commit hook runs the whole suite and the server
   gate; if G-1 shows more than five minutes the owner decides how commits are
   made (§4.5).
2. **The `node_id` join.** Markers, retry rollup and not-started detection key
   on it today. D-2 depends on G-3's table; if no key covers all three, D-2
   stops.
3. **Deselected requirements.** L3b-2 needs to restore items pytest deselected;
   unproven with public API.
4. **"No test paths were given."** L3a-3 needs it from pytest's public config.
5. **Unit-reported identity timing.** L8-4: the unit's driver may connect after
   prompts are decided.
6. **Served switches.** L4-8: how the command gate travels through the
   instrument server's remote proxy was never designed.
7. **Names-and-units contents.** L2-4 authors data (‡); the 102-name source is
   a git-ignored research note in the main checkout.
8. **Where the vector preview prints.** L3a-7 puts it in `testerkit validate`
   output and L7-6 in `profile show`; the design fixes the content, not the
   place (‡).
9. **Example and docs folder names.** `04-sequence`, `06-station-instruments`,
   `docs/reference/instruments/`, `docs/how-to/instruments/` are chosen here
   because the old names use retired words; the coordinator may change them
   before L3a-11 / L5-5 run.
10. **Config outside this repo.** `testerkit-sample-monorepo`, `litmus-internal`
    and any starter repo hold old-shape files that will fail to load. There is
    no migration tool (Y71); migrating them is not in this plan.
11. **`CLAUDE.md`** names `catalog/`, `docs/reference/catalog/schema.md`,
    sidecars and a three-tier examples layout. Agents report the lines (D-10,
    L5-5, L9-3); only the owner edits it.
12. **Cloud operations.** BigQuery tables, Firestore indexes and deploys for
    the server side are owner-approved operations after L9; the plan stops at
    green suites. The server deploy comes **before** the testerkit release
    (§4.3), because the server refuses any other stamp.
14. **Server repository.** `testerkit-server` has a corrupt git object store
    today; every S card and the `server-compat` hook gate are blocked until it
    is repaired (§4.3, §17).
13. **Design page vs log.** Two places where the design page lags the log are
    resolved by the later-row rule (§3, end); if the owner prefers the page's
    wording, L6-5 and D-6 change.

**Not planned, and why**

| Item | Reason |
|---|---|
| Everything in design §9 (test-code pass; ROADMAP Later rows) | Deferred by Y49, Y86 and the rows cited there |
| Python generator helpers (`linear()` in test code); changes to `src/testerkit/expand.py` | Y117 |
| Internal renames with no user-visible effect (`models/catalog.py`, `load_catalog_entry`, `find_catalog_dirs`, `execution/sidecar.py`, `PinRole`) | Y87: internal names unchanged unless user-facing |
| A sequences page or a sequence / profile picker in the operator UI | No row; `default_sequence` and `default_profile` cover operator runs; `LaunchRequest.test_profile` stays |
| `LaunchRequest.station_id` rename | No row names it |
| Env vars for `--sequence`, `--no-sequence`, `--station-serial` | No row names one |
| A config migration tool | Y71 |
| Asset `options`; `expr` limits; pint; synonym autofix; driver-contention check; inline loop steps; YAML step calling a class; `always:` cleanup; `step_description` column; `testerkit.definitions` entry point | ROADMAP Later (Y107, Y81, Y86, Y88, Y20, Y110, Y116) |
| Step-instance fingerprint or stored resolved config on the run | Old E3 remainder; no row adopts it |

---

## 21. Progress log

| Date | Card | Who | Result |
|---|---|---|---|
| 2026-11-23 | — | planner | Plan rewritten against Y1–Y132; awaiting owner approval. 5 gaps listed in §19. |
| 2026-11-24 | — | planner | Plan revised against Y1–Y142 at `947f3458` after the one-pass review (35 findings): Y139 (fixture needed only for `pins` / `fixture_manager` / `testerkit_connections`, L4-4), Y140 (bringup `data_dir: data`, L0-1, L9-6), Y141 (no `local.yaml` `data_dir`, L8-5), Y142 (step `description` only on config pages, L3a-8, L3a-10); hidden `--part` error (L2-3); `TestEntry.runner` / `.tests` deleted in L7-3; G-6 files committed; golden corpus, daemon respawn and one-commit D-1 … D-6; server BLOCKED note and release order; tiers of D-8, L1-5, L3a-11, L4-5 now sonnet. |
| 2026-11-23 | — | planner | Owner resolved GAP-1 … GAP-5 (Y133–Y137). Cards updated: §5.1, §5.4, N-5, D-2, D-5, D-6, S-3, L1-4, L2-1, L3a-3, L3a-10, L3b-2, L4-4, L5-1, L6-2, L6-8, L6-9, L6-10, L7-6; new card L5-7 (observer rename, Y135; total 125). No open gaps. Y133 (discovery base classes) is in L6-8. |
| 2026-11-24 | G-1 | haiku | All 43 test paths pass on the untouched tree, each < 300 s (longest test_data 72 s, test_e2e 64 s). Examples: chapters 01–08 and 10 pass; **09, 11, 12 are not in `tests/test_e2e/test_examples.py` `CHAPTERS`** (collect nothing) — every "examples run green" check must add them. Command: `timeout 300 uv run pytest tests/test_e2e/test_examples.py -q -o addopts="" -k "<chapter>"`. Pydantic installed 2.12.5, latest 2.14.4. Wheel 0.6.0 contains `testerkit/catalog/generic/*.yaml` (6). Server repo: `git status` runs (repaired), not clean (~200 untracked, 207 ahead on cloud-alignment-foundation) — S cards still need a clean worktree; hook timing not measured. Report: `.tmp/config-build/G-1-baselines.md`. |
| 2026-11-24 | G-2…G-5, G-7 | sonnet | **Gate PASSED — L3a may start on Route A** (`pytest.Function.from_parent` from a `pytest.File` subclass; `importlib` resolves the test reference). Criteria: two instances → two step rows (`rail_a`, `rail_b`, step_retry 0, distinct step_index); `params` overrides a defaulted argument (5.0 / 3.3, marker form 3.3), private-API grep clean; installed-package test runs with conftest fixtures. No join needed re-keying (sequence nodeid `sequences/buck.yaml::<step>` is unique); three hooks.py spots must use the step name (assign_indices key, step_path, start_step name); L3a must reject duplicate step names. **Not in the cards (for L3a):** a `pytest_ignore_collect` hook skipping `.py` files under `--sequence` (else the referenced test also runs as a plain item) — must be reconciled with Y137 narrowing; `item.module` is None for sequence items; `params` wrapping proven only for module-level functions; class containers / retry / `vectors` not exercised on sequence items. Spike staged, uncommitted (server-compat hook needs `TESTERKIT_SERVER_DIR`). Report: `.tmp/config-build/G-spike-report.md`. |
| 2026-11-24 | G-6 | sonnet + coordinator | Committed `8016d040`: `tests/test_parts/test_base_merge_today.py`, `tests/test_catalog/test_base_merge_today.py` (6 pass; coordinator fixed pyright optional-access errors). Six `base:` files, all under `tests/fixtures/specs/`; none loads differently under Y78. List: `.tmp/config-build/G-6-base-merge.md`. |
| 2026-11-24 | F-1…F-9 | sonnet + coordinator | Merged cloud-alignment-foundation into the build branch (`f53bf538`) so the server-compat hook's fingerprints match (owner chose this); local Postgres :5433 (`testerkit-server-test-pg`) and MinIO :9000 (`testerkit-server-test-minio`) containers run for the hook (owner: run locally). Committed F-1 `f4c2a6af`, F-2 `a92e0dae`, F-3 `67b4535c`, F-5 `5eeab90c`, F-6 `0cae9a22`, F-7 `c322e1cb`, F-8 `f40ca7bd`, F-9 `6f32391b`. F-4 held, then resolved: owner chose inline problem rows in UI lists (Y143) and one API convention with `{kind: [...], problems: [...]}` + RFC 9457 errors (Y144); coordinator ruling (Y64): examples 06/07 rename their shadowing `catalog/generic_dmm.yaml`/`generic_psu.yaml` to new ids with `base: generic_*`. **Owner: keep the full pre-commit hook on every commit (~6–8 min per commit) — do not propose skipping hooks again.** Owner added card F-12 (startup config errors print cleanly), run before F-10. |
| 2026-11-26 | F-7b, F-12…F-18, docs pass, F-11 | sonnet + haiku + coordinator | F-12 `1573fd58`; F-13 `a1c642f7`; F-14 `077ec309`; F-7b `46e29acf`; F-16 `440b0f8a`; F-18 `bc286102` (Y146); F-15 and F-17 deferred to L2. Docs pass: limits/profiles/markers each re-audited to 0 critical, 0 warnings (last `08f3b985`). F-11 gate green: test_config 143, test_execution 622 (+2 skip), test_cli 275, test_parts 46, test_catalog 33, test_ui 148, conventions 8, server_contract 117 (+1 skip), examples 01–08, 10, 12 (12 added to CHAPTERS; 09 and 11 are script examples covered by test_example_scripts.py, 2 passed). Phase F done; release is the owner's to tag. |
| 2026-11-26 | N-1…N-6 | sonnet + haiku + coordinator | N-1 53095197; N-2 70f5d373 (+server 79c7121); N-3 487de078 (+server 43159d6); N-4 5e409337; N-5 049cb24c; MCP save id fix b0319caa; phase-F review fixes F-19…F-24 e8076b86…5cf6f5c8. N-6 gate green: test_config 173, test_parts 46, test_catalog 44, test_fixtures 16, test_instruments 419, test_matching 90, test_cli 287, test_api 80, test_ui 154, test_init 21, test_schemas 3, test_ai_surfaces_accuracy 73, test_server_contract 117 (+1 skip), test_execution 623 (+2 skip), test_data 919 (+14 skip, 112 deselected), test_e2e 43, top-level tests/test_*.py 593 (+3 skip), examples 01–08, 10, 12 + example scripts 09, 11 = 12 passed, pyright 0 errors. |
| 2026-11-26 | N review + §18 | fable + opus + sonnet + coordinator | Phase-F reviews (`.tmp/config-build/review-F-*.md`) → F-19…F-24; phase-N reviews (`review-N-*.md`) → N-7 `5ed6c0e6`, N-8 `89346ebc`, MCP not-found text + L4-4 note (this commit). Conformance re-check: phase-F DEFECTs fixed except D4 (MCP list shape → L4-4/L5-1 note) and D7 (→ L2/F-17). §18 for N signed by the coordinator on the two reviews; design items for the owner listed in `.tmp/config-build/F-review-fix-cards.md`. |
| 2026-11-27 | D-1…D-11 | sonnet + haiku + coordinator | data epoch b2ae968c (+ server 53fc277); D-10 aa9c7b43; fixes 57799bb0, 94f93890, d9a2fb33; doc re-audits to 0 critical 8213508d…18e49a44. D-11 gate green: tests/test_data 944 (+14 skip, 112 deselected), test_runs_query 10, test_steps_query 11, test_measurements_query 188, test_yield 33, test_execution 626 (+2 skip), test_instruments 419, test_ui 155, test_api 80, test_e2e 43, examples 01–08, 10, 12 + example scripts 09, 11 = 12 passed, top-level tests/test_*.py 595 (+3 skip; includes conventions, exporters, reports, read_models), test_server_contract 117 (+1 skip), test_golden_corpus 8, pyright 0 errors; server targeted compat list 317 passed (editable install = build worktree). |
| 2026-11-27 | D reviews + D-12…D-14 | fable + opus + sonnet + coordinator | Phase-D reviews (`.tmp/config-build/review-D-*.md`) → D-12 `0118c621` (+server `1dd4041`), D-13 `b762a7b4`; D-14 audits of all 46 D-10 pages (`.tmp/page-audits/`), every page with a critical fixed and re-audited to 0 critical (`f7492b8d`…`42fb3044`), warnings applied. Data bugs found and fixed along the way: event-log rotation `94f93890`, swept-step worst outcome `d9a2fb33`, inner characteristic-loop leak `bb26054f`. Code gaps found and noted on later cards: fixture wiring (L4), matcher depth + `/api/match` 500 (L5, L5-4), guardband (L2/F-17). §18 for D signed by the coordinator on the reviews. Phase D done. |
| 2026-11-27 | L0-1…L0-5 + reviews | sonnet + fable + opus + coordinator | L0-1 `b410a42c`, L0-2 `e869144a`, L0-3 `f0c84259`, L0-4 `7ed39311`; reviews (`review-L0-*.md`) → L0-5 `8aa735e2` / `0a817391` + follow-ups `d9894676`, `e568852b`, `e72e6488`, `ec7daa21`. `testerkit init --tier bringup` then `pytest` passes in a fresh dir; every first-test page re-run from a fresh scaffold and audited to 0 critical. §18 for L0 signed by the coordinator. Phase L0 done. |
| 2026-11-27 | L1-1…L1-11 + reviews | sonnet + fable + opus + coordinator | L1-1 `bd94d16d`, L1-2 `3e8f9ca8`, L1-3/L1-4 `b14e9687`, L1-5 `28bb0b33`, L1-6 `80645de6`, L1-7 no change, L1-8 `56c8a0d0` (+ `60177ae6`, `90cf31c7`, `47ccf565`, `4b8c2606`); reviews (`review-L1-*.md`) + page audits → L1-9 `05ddb615`…`cb24cb37`, L1-10 `676f9ecf`/`c80dabc1`, L1-11 `f257ba32`…`d9b3e25c`, `868435c5`, `e1109d01`; test daemon leak fixed `30aea627`; starter sentinels `1dfb2b7e`. Every L1 page re-run from a fresh bench scaffold. §18 for L1 signed by the coordinator. Phase L1 done. |
| 2026-11-27 | L2-1…L2-10b + F-15, F-17 + reviews | sonnet + fable + opus + coordinator | L2-1 `90cd2adf`, L2-2 `6c4c0f27`, L2-3 `0cfda1a2`, part save `3600cc98`, L2-4 `2855949e`, L2-5 `60ee5247`, L2-6 `4cc70ebc`, L2-7+F-15+F-17 `17561911`/`3ecb2344`, L2-8 `bd81e6a4`, L2-9 `8216049c`; reviews (`review-L2-*.md`) → L2-10a `1729c5c0`/`bab56abc` (incl. the coordinator's over-strict L2-6 when-name ruling, corrected), L2-10b `e81e832c`/`66e7b1fc`; independent audit of limits/parts/tutorial-06/profiles 0 critical, warnings `44cff124`. Phase L2 done; §18 signed by the coordinator. |
| 2026-11-30 | L3a-1…L3a-14 (backfilled 2026-12-04 from `git log --grep=L3a-`; plan-edit commits omitted) | — | L3a-1 `a25dc9e0`, L3a-2 `3912d361`, L3a-3/L3a-4 `22abda66`, L3a-4 `8c323205`, L3a-6 `44cd310c`, L3a-5 `7a487676`, L3a-7 `78c912c1`, L3a-8 `486a0c1b`, L3a-9/L3a-10 `fc71b09f`, L3a-11 `fbeab27e`, L3a-12 `ac4ffbb0`, L3a-13 `b1f40fa6`, … last `685e4c27`. |
| 2026-11-30 | L3b-1…L3b-9 (backfilled) | — | L3b-1 `a475f62b`/`8543116b`, L3b-2 `da7b5c51`, L3b-3 `d160c343`/`caf85ff3`, L3b-4 `664c37fa`, L3b-5 `17a8111b`, L3b-6 `af132e35`/`08ec492e`, L3b-7 `3f485d7b`, L3b-8 `f22f3406`/`4bd99e1f`/`53c1171e`, L3b-9 `0a4c6919`. |
| 2026-12-01 | L3c-1…L3c-26 (backfilled) | — | L3c-1 `340749c0`, L3c-2 `b9ff51fe`/`61531cee`, L3c-3 `5b62da0d`, L3c-4/L3c-5 `bbca5804`, L3c-5 `416d5712`, L3c-6 `d4db5dd0`, L3c-7 `3c3cc49d`, L3c-8 `0fafaba3`, L3c-9 `b476a558`, L3c-10 `2a68a6f2`, L3c-11 `9d8e3d65`, L3c-12 `4e1d04e7`, L3c-13 `b4aeaea6`, L3c-14 `c1787e53`, L3c-15 `a9075cd7`, L3c-16 `70a4d521`, L3c-17 `73a949ba`, … last `2c4843ea`. |
| 2026-12-02 | L4-1…L4-10 (backfilled) | — | L4-1 `bcd43424`, L4-2 `b92f4d48`, L4-2b `f45a7b32`, L4-3 `48d5e708`, L4-4 `b8ee4138`/`365ede5c`, L4-5 `566fab91`, L4-6 `6d30916b`, L4-7 `74b92220`, L4-8 `00f8094d`, L4-9 `696ccb2e`, L4-10 `19ed08b6`. |
| 2026-12-02 | L5-1…L5-7 (backfilled) | — | L5-1 `1dd1768a`, L5-2 `f1464fb3`, L5-3 `468d46c6`, L5-4 `a9058e4c`, L5-5 `e10d725f`, L5-6 `da350758`, L5-7 `0dc60735`. |
| 2026-12-03 | L6-1…L6-10 (backfilled) | — | L6-1 `b4ea6dc0`, L6-2 `ce512300`, L6-3/L6-4 `dfa21a14`, L6-5/L6-6 `18b5630b`, L6-7 `1d88b0b0`, L6-8 `b52511bd`, L6-9 `c47dcfd0`, L6-10 `9259e375`, last `2d295b77`. |
| 2026-12-02 | L7-1…L7-8 (backfilled) | — | L7-7 `b4ef96e5`, L7-8 `f7bfed3a`, L7-1/L7-2/L7-3/L7-7 tests `225fd2cb`, merge `82516d70`. |
| 2026-12-03 | L8-1…L8-8 (backfilled) | — | L8-1 `689882ad`, L8-2 `0cae0a68`, L8-3 `996cf5b1`, L8-4 `3756c2bd`/`cc360376`, L8-5 `62b9f539`, L8-6 `54330d84`, L8-7 `3c883205`, L8-8 `41085ded`, merge `8422f5cd`. |
| 2026-12-03 | Pre-L9 pause (not a plan phase) | owner + coordinator | Whole-design conformance audit of Y1–Y184 vs code (`.tmp/config-build/design-audit/`); owner rulings Y185–Y208 replace coordinator overrides; fix batches B1 `e0df1457`, B2 `825b0389`/`41eef656` on this branch; B4/B5/B6/B8 and review fixes on `build/audit-fix-2`, to be merged before L9. |
