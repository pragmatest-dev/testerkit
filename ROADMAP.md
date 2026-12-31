# TesterKit Roadmap

Active backlog (RICE-prioritized) and archive of shipped work. Items
graduate from **Backlog** to **Completed** on merge — never strike
through, just move.

---

## Prioritization

RICE scoring: **R** = reach (runs/users touched), **I** = impact
(0.5/1/2/3), **C** = confidence the work pays off, **E** = effort
in person-weeks. Score = R·I·C / E. Sorted within each release
bucket by score.

### 0.1.0 — required for first real users

Demo-quality coherence, no rough edges. Most of what's needed here
isn't in the backlog — it's in-flight session work (terminology,
design system, viewport-bound tables, browser-local time).
Backlog items that are 0.1.0 gates:

| Item | R | I | C | E | Score |
|---|---|---|---|---|---|
| `response_model=` coverage on FastAPI endpoints | high | 1.5 | 0.9 | 1.0 | high |
| `testerkit plan --profile=X` — dry-run profile resolution | medium | 1 | 0.9 | 0.5 | medium |

### 0.2.0 — first adoption push

Things that make TesterKit *good* (not just shippable). Sorted by RICE.

| Item | R | I | C | E | Score |
|---|---|---|---|---|---|
| Parquet compaction | medium | 2 | 0.7 | 3.0 | high |
| `ReactiveChart` shared chart primitive | high | 2 | 0.8 | 2.0 | high |
| Limit resolution strategies (expr / lookup / step / callable) | high | 2 | 0.5 | 3.0 | high |
| Capability-aware runnability inference | high | 2 | 0.6 | 2.0 | high |
| Live updates on Events/Channels store pages | medium | 1.5 | 0.6 | 2.0 | medium |
| Consumer-side ref: CLI `--waveform` + report embedding | small | 1 | 0.8 | 0.5 | small |
| Operator-UI store browser (Sessions + Artifacts) | medium | 1.5 | 0.7 | 1.5 | medium |
| Artifact viewer — TDMS plot | medium | 1 | 0.6 | 1.0 | medium |
| Artifact viewer — keep thumbnails | medium | 1 | 0.7 | 1.0 | medium |
| Facet prompt fallback (TTY interactive) | medium | 2 | 0.7 | 1.0 | medium |
| Parametric viewer follow-ups | medium | 1.5 | 0.8 | 1.0 | medium |
| StationType → StationConfig inheritance | medium | 1 | 0.8 | 1.0 | medium |
| SpecQualifier matching scoring | medium | 1.5 | 0.6 | 1.0 | medium |
| Exporter row-level cascade outcomes | medium | 1 | 0.7 | 1.0 | medium |
| CLI fallback for multi-UUT operator prompts | low-med | 1 | 0.7 | 1.0 | medium |
| Prompt images (ImageDialog) — after 0.7.0 (Y218 (111)) | small | 0.5 | 0.7 | 0.5 | small |
| Array channel empty-result schema | small | 0.5 | 0.9 | 0.2 | small |
| Runs daemon — record actual `row_count` in `_ingested` | small | 0.5 | 0.9 | 0.2 | small |

### 0.3.x → 0.4.x — execution-model / schema / reservation line

The execution-model line: data-model-at-rest, schema versioning, multi-site,
instrument reservation, and the identity / builder cleanups. Recovered from the
2026-07-08 session's task list (never written here at the time) and made durable
2026-07-09. **Retagged to 0.4.x on 2026-07-18** when 0.4.0 became the rebrand
release (Litmus → TesterKit); 0.3.0/0.3.1 stay as shipped history, the forward
ladder continues as 0.4.1+. Shipped rows are authoritatively recorded in
`CHANGELOG.md`. **Analytics is NOT on this line** (it was mislabeled) — see 0.5.0
below.

| Epic | Refs | Status |
|---|---|---|
| **[0.3.0]** Release finish — schema-versioning → main | — | ✅ v0.3.0 |
| **[0.3.0]** Operator-UI bug fixes (Sonnet smoke test) | — | ✅ v0.3.0 |
| **[0.3.0]** AI test-writing surfaces — accuracy + start-simple compliance | #66 | ✅ ~v0.3.1 (`b38470a5`) |
| **[0.3.1]** Schema-versioning hardening + content-addressed index epoch | #47/#53 | ✅ v0.3.1 |
| **[0.4.0]** Rebrand (Litmus → TesterKit) + class-container instrument reservation | #11 | ✅ v0.4.0 (2026-07-18) |
| **[0.4.1]** Instrument reservation / coordinator — step-lease, read-only observe, station-scoped join-on-connect | #11/#12/#18 | 🔶 per-step + class-container reserve SHIPPED (v0.4.0); coordinator + observe pending. `docs/_internal/explorations/instrument-reservation.md` |
| **[0.4.2]** Multi-site launch UI + live execution view (gantt) | #8/#14 | ⬜ |
| **[0.4.3]** Fixture as a first-class entity | — | ⬜ |
| **[0.4.4]** StepsQuery inputs/outputs field-query surface — query by role+name | #26 | ⬜ |
| **[0.4.5]** Tech-debt / standalone cluster (#34 flaky = do-now) | #34 | ⬜ |
| **[0.4.6]** Observed-entity identity model — read + write single-sourcing | — | ⬜ `docs/_internal/explorations/best-available-identity.md` |
| **[0.4.7]** Builder overhaul — objects correct by construction | — | ⬜ |
| **[0.4.8]** Retry collapse view — first / last / all | — | ⬜ |
| **[0.4.9]** Cross-store parity indexing — events/channels/files → runs-parity | #64 | 🔶 shared DaemonManager fingerprint + `_index_epoch` spine landed; channels + files catalog daemons to parity remain (deferred) |
| **[0.4.10]** Versioning & index resiliency backlog — copy-seed, coexisting daemons, retention, XDG runtime-dir hygiene | #65 | ⬜ deferred backlog. `docs/_internal/explorations/versioning-resiliency-backlog.md` |

### 0.4.0 — rebrand (Litmus → TesterKit) — SHIPPED 2026-07-18

Wholesale rename: PyPI `litmus-test` → `testerkit`, import `litmus` → `testerkit`,
CLI / env / config / skills / MCP all renamed; hard break, no aliases; greenfield
data dir (pre-1.0). Bundled with the class-container instrument reservation
feature and accrued fixes. Version numbering continues unbroken. See CHANGELOG
`[0.4.0]`.

### 0.5.0 — analytics release

The deferred quality-metrics work (**was mislabeled 0.3.0** — the 0.3 series is
the execution-model line above; retagged 0.4.0 → 0.5.0 once 0.4.0 became the
rebrand release). 0.2.0 shipped the Tier-1 set + the cheap wins (Ppk, RTY,
DPMO/DPPM); 0.5.0 is the capability + SPC + cross-tab pass.
Design: `docs/_internal/explorations/0.3.0-analytics-metrics.md`.

| Item | R | I | C | E | Score |
|---|---|---|---|---|---|
| Per-measurement SPC control charts (I-MR / X̄-R + Western Electric rules) | high | 2.5 | 0.7 | 3.0 | high |
| True Cpk / Cp (within-subgroup / I-MR σ) beside the shipped overall-σ Ppk | high | 2 | 0.8 | 1.5 | high |
| Yield cross-tab by station / fixture / operator / shift | high | 2 | 0.8 | 2.0 | high |
| What-if limit analysis — retune limits across history for yield (detailed in Backlog) | medium | 2 | 0.6 | 2.0 | medium |
| Generic `pareto(by=measure)` — measure-agnostic row + cumulative % + Other | medium | 1.5 | 0.7 | 1.5 | medium |
| Per-condition Ppk grouping — extend the homogeneous-population grain (0.2.0 splits by characteristic / pin / limit pair) to also split/pool by condition values (e.g. temperature / vin) via the `measurements_dynamic` EAV join; decide whether `spec_ref` joins the grain | medium | 2 | 0.6 | 2.0 | medium |
| Colab analytics notebook — no-install, notebook-native test-data analytics (Query API + DuckDB + plotting); distinct from the Codespace starter eval | medium | 1.5 | 0.8 | 1.5 | medium |

### 0.8.0 — API cleanup (blocks the release)

Owner, 2026-12-22: the rest of the API cleanup follows the use-case fixes at once and blocks 0.8.0.
`tests/test_api/test_use_cases.py` walks the API as its callers use it; a gap found here gets a
case there.

- **Answers that mislead.** Input values that look like numbers or booleans change type
  (`"00123"` reads `123.0`). A measurement query that fails reads as "no measurements". An event
  `role` filter can miss newer matches.
- **Just-ended runs.** For about 0.2 s after `/runs/{run_id}/status` says `ended`,
  `/runs/{run_id}` can be a 404 or lack inputs, outputs and instruments. Decide: status says
  `ended` only once the run is stored, or the run route waits.
- **Errors.** Negative `limit` or `top_n` and extreme dates are a 500; MCP `testerkit_runs(action="get")` answers
  `null` for an unknown run; a launch naming a sequence that does not exist returns 200 and later
  says only "usage error".
- **One convention (Y144).** Paging everywhere as `limit` + `cursor` in, `next_cursor` + `total` out
  (Y218 (182)); `since` / `until` meaning the same day on every route, then on `/runs`; the `outcome`
  filter on input-set values named as the field it filters; no `file_path` in MCP
  `testerkit_runs(action="get")`.

### Later — strategic but not pre-1.0

Big architectural moves or features that depend on adoption signals
to confirm direction.

| Item | R | I | C | E | Notes |
|---|---|---|---|---|---|
| UI Extensions API — third-party plugins | high | 3 | 0.5 | 8.0 | The OpenHTF-killer pitch; needs early adopters to shape the API |
| Alternate runner wrappers (OpenHTF / unittest / Robot) | high | 3 | 0.4 | 6.0 | Migration story; build *one* (OpenHTF) once we know which mappings stick |
| Split into `pytest-testerkit` + `testerkit` | high | 2 | 0.5 | 4.0 | Packaging refactor; only worth it once API surfaces stabilize |
| Production yield metrics by sequence (+ component → product genealogy) | high | 3 | 0.6 | 4.0 | **Built (2026-12-24):** total yield and runs per unit per sequence, sequence as a filter and as separate rows, first-pass and final yield by the usual rules (Y244, Y246, Y249). **Left:** throughput yield, product first-pass yield, targets per product. Owner adopted 2026-11-27 (for the metrics/server design, not the config redesign). Four metrics, all per `sequence_id`: **product first-pass yield** = % of component groups that fully pass first time across all sequences, over all components in the product plus the finished product (needs component → product genealogy, not modelled today); **total yield** = passes / runs; **runs per component** = runs / components; **throughput yield** = % of components/products that pass every sequence with first-to-last time within a window (30/90 days…). Data foundation (`sequence_id` on every run, first/latest keyed by sequence) is built by the config redesign (D-1, D-7). |
| Re-measure index read speed when DuckDB ships its text-read fixes | — | — | — | — | Owner decided 2026-12-17 (Y218 (178)) to keep DuckDB 2.0.1's default storage format although text reads are slower (100k generated runs: the 6 Metrics queries 171 ms, against 84 ms on the older `v1.2.0` format). The fixes (duckdb PRs 29035 and 29153) are merged upstream but not in 2.0.1; 2.1 is planned for the first half of 2027. When a release has them: re-run the Metrics comparison on a small dataset and raise the `duckdb` floor if it helps. |
| Copy-seed: start a new runs index from a copy of the old one | — | — | — | — | Owner decided 2026-12-17 (Y218 (181)): 0.7.1 only records `derivation_fingerprint` in each index. Build the copy step when a release changes only views, lookup indexes or declared copy-safe columns; changed values always need a full rebuild. Saves a full re-read of the run files (10,000 runs: 30 s → 0.3 s). Design, with its questions closed: `.tmp/rebuild-cost-design/copy-seed-closure.md`. |
| Forwarder records per server, for all four stores | — | — | — | — | Owner decided 2026-12-18 (Y218 (186)): the forwarder's records (sent lists, watermarks, set-aside log) do not know which server they belong to, so after changing servers the docs say to run `testerkit forward --once --no-cursor` and let it finish before pruning. Keep separate records per server for events, channels, files and runs. Open point: recognise a server whose address changed, likely by an id it reports, which needs the cloud side. |
| Rebuild a damaged run file from its kept events | — | — | — | — | Owner agreed 2026-12-13 (Y218 (173)). A refused run whose file is damaged can only be restored from backup or removed (Y218 (158)). Its events are usually still kept; regenerate the run file from them (`materialize_run_to_parquet`, `_rehydrate_and_supersede`). Open: marking a rebuilt run, and what to do when its events are incomplete. Design: `.tmp/refused-run-recovery/design.md`. |
| Show runs the cloud server refused | — | — | — | — | Owner agreed 2026-12-13 (Y218 (163)). A forwarded run the server keeps aside (`conflict` / `rejected`) is recorded only in `runs/_forward_conflicts.jsonl`, with no page, CLI or MCP view. Surface it next to the local refused-runs list on Results. |
| Remove the `ResourceMeta` old-field aliases | — | — | — | — | One release after the config redesign ships: drop the `station_id` and `resource` read aliases on the lock-holder record (`station_definition`, `key` only), so an old-format holder note stops being read. |
| Non-numeric measurements and limits (text, true/false) | — | — | — | — | Owner agreed 2026-12-21 to track it. Today `verify` and every recorded measurement are numbers only (`Measurement.value: float`, the index's `measurement_value DOUBLE`), and limits in `verify`, markers and limits files are numeric. The only text limit judges a `choice` / `text` prompt's answer (`nominal` as text, `EQ` / `NE`), and its expected value has no column on the measurement row. So a firmware version, a self-test true/false or a serial match can only be an output or a plain `assert`: no limit, no measurement row, nothing in the metrics. TofuPilot's framework (open source since October) measures numbers, text, true/false, JSON and multi-dimensional values with validators. The inputs/outputs struct already stores typed values (`value_type` + `value_int` / `value_double` / `value_bool` / `value_text` / `value_timestamp` / `value_json`), a pattern to reuse. Touches the at-rest format, the runs index, the cloud tables and the metrics (yield counts them; Cpk and charts are numeric only), so it needs a design pass before it gets a release. Direction already set (sequences-and-yaml Y75 (6), 2026-11-21): measurements take the IO typed-value pattern in a follow-on, and `verify(str)` belongs to the test-code pass (Y49). Comparators come from ATML / IEEE 1671 `Common.xsd`: `EQ` / `NE` judge text and true/false; ATML also has case-insensitive `CIEQ` / `CINE` for text, which our `Comparator` does not have yet. |
| List sub-units of a unit (as instances and/or part types, TBD) | — | — | — | — | Owner 2026-12-21. A unit under test can be made of sub-units (boards, modules, components); let a part and/or a run list them. Open: whether the list names part types (the bill of materials: which part numbers a product contains), instances (the serial numbers actually built into this unit), or both. Not modelled today: no sub-unit or genealogy field in the part or run models. Related: the "Production yield metrics by sequence" row needs component → product genealogy for product first-pass yield. Prior art: TofuPilot models units, sub-units, assemblies, components, parts and revisions, with MCP tools `units_add_child` / `units_remove_child`; ATML (IEEE 1671) uses one identification shape for every item. |
| Shared store by default, local data only when asked for | — | — | — | — | Owner adopted the direction 2026-12-22. `testerkit init` starter projects stop writing `data_dir: data`; the setting stays, and our examples and test suites keep it. The reason for local folders was keeping practice runs out of real results, and the phases design (`phases-design.md` on `docs/redesign`) does that: a run is `development` unless it asks for another phase, a mocked run cannot be anything else, and totals never mix phases. **First:** (1) phases is built; (2) runs, metrics and screens can be filtered by project (`project_name` is stored and shown, no filter found); (3) `testerkit_history` leaves mocked readings out when the reading in question is real. Then: what `testerkit data promote` is still for, the `testerkit init` texts, tutorial 09, `tiers.md`, `data-stores.md`, and the agent skills, which should say where results are saved. |
| `testerkit attach`: a terminal picks up a session that is open | — | — | — | — | Owner agreed 2026-12-23 (Y238). With no id it lists the open sessions with their runs and lets you choose; with a run's id it opens that run's session. It shows steps, readings and questions live from the events, answers questions, and stops the run. It is TesterKit's view, not pytest's own text. The list comes first, with `testerkit stop`. A session, not a run, because a launch with several sites is one session, a launch can wait before its run starts, and a `connect()` script has no run. |
| Resume a run that has ended | — | — | — | — | Idea, not designed (2026-12-23, Y238). Carry on a long test, such as a burn-in after a power cut, from where it stopped. By then cleanup has switched the outputs off, the unit has cooled, and another unit may be in the fixture, so setup and every step the rest depends on would have to run again. |
| Unit, fixture and instrument history from asset and maintenance systems | — | — | — | — | Future (owner 2026-12-22: "answers to units and fixtures will likely come from asset tracking systems like Odoo", "and others we could integrate with in the future"). What it is for: finding a cause. Test records never say that a fixture was repaired, a socket replaced or a unit reworked, and other systems often do. The match is by serial number, so a run must first record the fixture's and instruments' serial numbers; `assets/*.yaml` already holds serial, location and calibration per physical copy. Candidates, from their public docs, none tried: Odoo (equipment with serial number, corrective and preventive requests, lots and serials, JSON-2 API, which the hosted One App Free and Standard plans leave out), ERPNext (asset maintenance including calibration, asset repair, serial numbers), InvenTree (serialised stock with a history entry per change, API), Snipe-IT (look up by serial, maintenance records, API), and calibration systems such as Fluke MET/TEAM. **Works without us:** an agent that also has a tool for the other system can look up the dates itself and set them against the table from `testerkit_history`. Open: read at diagnosis time or copied into the run; who owns calibration dates and location when both hold them; a run must keep what was true when it ran. A site with none of these systems still needs a way to note a repair or a reseat (issue 40). Related: the MES integrations row. |
| Simulated unit and instruments (`--simulate-uut`) | — | — | — | — | Shelved by the owner 2026-12-22 ("Don't lose the shelved design"). Instruments that react to each other through one part and its fixture wiring, with the user's own drivers running. Open: a form for a part model that fits every kind of part. Design, trial, findings and where to restart: [`simulated-bench-design-record.md`](docs/_internal/explorations/simulated-bench-design-record.md); partial build on `build/simulate-uut`. |
| Natural-language adaptive test logic | — | — | — | — | Owner 2026-12-06, from a friend's suggestion: "add in ability to set natural language test logic. Like 'if you hit x type of failure try these debugging steps and see if you can characterize it or recover' and then it does adaptive testing." To explore: what this means in TesterKit given "AI-ready, not AI-dependent" (the platform never calls an LLM — an external agent through MCP would watch the run, read the failure, and choose next steps); whether YAML sequences can express it (failure-triggered branches/steps, e.g. an `on_fail:` that names a characterization or recovery sequence, plus written guidance an agent reads) or whether it needs free-form code-driven sequences (Python control flow, as in OpenHTF). Builds on Y218 (82) (agents seeing and answering run prompts). Not designed. |
| Editors | — | — | — | — | Y218 (93), (105), 2026-12-06: the instrument edit page (`/instruments/<type>/edit`) and its Edit button were retired until the editor release (it edited fields the model lacks and its save rebuilt the definition from 7 fields, destroying it); instruments are edited in YAML, and `testerkit instrument new` scaffolds one. CLI and MCP instrument editing joins this row (the CLI has only list / show / new / datasheet, and no MCP tool writes a definition). Parked provenance-editor items from Y218 (87)/(88): the set / reset / remove save contract for each value, add-discovery and test-signature reading, the file and line of each value, the full override chain with values, and copy-as-new. Display order in the fixture editor (idea, 2026-12-26): pins and instruments follow the order of the part and station files for now; later the fixture could hold its own display order as an overlay, without changing those files. |
| Pytest tooling with sequences | — | — | — | — | Verify sequence steps in VS Code's Test Explorer (discovery passes paths, so `default_sequence` may not apply; node ids under a .yaml; jump-to-source), `--lf`, JUnit XML, and common plugins; then choose: (1) `python.testing.pytestArgs` with `--sequence/--test-profile`, (2) TesterKit-side selection that applies even with test paths, (3) a TesterKit VS Code extension (a picker that writes pytestArgs, or its own test controller — overlaps the editor release). |
| Wait for another site's stream | — | — | — | — | Y218 (106): a sequence step that blocks until a named stream from another site of the launch has a sample (or a value), so one site can wait on a site that produces the signal it needs. Not designed: how the step names the site and stream, and what the wait does on a timeout. |
| Per-process writer id in the stream duplicate check | — | — | — | — | Y218 (106): only if site restarts are ever built. A restarted site worker would write the same stream (session, site, name, wiring) from offset 0 again; the duplicate check would then need a hidden per-process writer id to tell the restart from a replay. Not needed while a site cannot restart inside its launch. |
| Content-addressed store in the files store | — | — | — | — | Y218 (111): a store that names a file by the hash of its content, kept once per project. First use: prompt images (Y218 (108)-(110)). Candidates: firmware images, golden waveforms, instrument setup files, work instructions, code snapshots, resolved config snapshots, calibration certificates. It touches the session-scoped files store (URI form, catalog and index, read routes, the Files page, cloud). Not designed beyond the prompt-image use. Unscored. |
| Opt-in copy of a run's test files | — | — | — | — | Y269: run_config.yaml holds configuration only; a project may choose to keep the test files a run collected as one more file in the files store, referenced by the run, so an uncommitted or agent-written test leaves a record. |
| Switching: any switch, any vendor, by route | low (specialized) | 2 | 0.5 | 4.0 | Owner 2026-12-23: "all switch types eventually", vendor-neutral and route-based, as automatic connections already are. Built: a connection's hand-written `route:` through one switch, with any driver that has three methods. Missing: a description of the switch and of the fixed wiring between switches, so TesterKit can find the path from pin to instrument, check it before a run and draw it. Prior art: NI Switch Executive, the IVI switch class, Pickering Switch Path Manager. The effort score predates this wider scope. Detail in Backlog. |
| Sequences for fine-grained execution control | low | 1 | 0.4 | 4.0 | Was deleted in v1; revisit if pytest's primitives prove insufficient |
| `include` / `fields` across the query surfaces | medium | 2 | 0.6 | 3.0 | One convention for every row-returning call (Query API, HTTP, MCP, cloud API): `include: [{role, name}]` adds related values inline as `inputs`/`outputs` maps (first used by D28's raw-values call); `fields` (and `omit`) narrows to chosen columns. Prior art: JSON:API, Stripe v2, Google AIP-157/161, OData (owner 2026-11-19) |
| TesterKit Cloud: fleet layout for measurement summaries | medium | 2 | 0.5 | 4.0 | Owner 2026-12-12: deferred until a real fleet. Today's shared DAY-partitioned summary table meets $5 for one free station, but at fleet scale: the 90-day cells read is refused from ≈15 orgs per day partition (cap checked vs the unpruned estimate), the 200 GiB/day project quota binds from ≈13 active orgs, the 1 GiB fold cap parks folds from ≈1,227 orgs. Options on file: daily compaction (R), per-org tables/datasets, capacity pricing — plus a billed block-size check. Evidence: testerkit-server `.tmp/desk-study-fleet-layouts-2026-12-12.md` + verify |
| Production-day start for summary days | medium | 1.5 | 0.6 | 2.0 | Owner 2026-11-21. Summary days are the station's local calendar date (per-run `utc_offset`); many plants count a "production day" from the first shift (e.g. 06:00) instead of midnight (Sepasoft "Day (production)", Vorne, SAP ME, Evocon; defaults stay at midnight). Add a per-station day start, default 00:00; changing it re-cuts that station's history from per-run rows. Evidence: testerkit-server `.tmp/prior-art-plant-local-days-2026-11-20.md` |
| Correct a station's past UTC offsets | low | 1 | 0.5 | 1.5 | Owner 2026-11-21: zone changes are forward-only; a run's summary day is the local date of the offset recorded at its start. When a station recorded a wrong zone (e.g. a bench PC left on headquarters time), a command rewrites `station_utc_offset_minutes` for that station over a date range, then re-derives locally and in the cloud. Prior art: Siemens/PTC forbid zone changes; Oracle MOC effective-dates; MachineMetrics recalculates |
| Metrics filters on the definition columns | — | — | — | — | Deferred by Y211 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-12-04). Metrics filter on what the run recorded (`uut_part_number`, `uut_lot_number`, `test_phase`, `station_hostname`), not on design files. Filters on the definition columns (`station_definition`, `part_definition`, `fixture_definition`), designed together. |
| Per-phase default `on_fail` | — | — | — | — | Deferred by Y193 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-12-03). `phases.<name>.on_fail`, beside `require:` — every run stamped with that phase uses it, whichever profile launched it. Today the default is `continue` everywhere and a profile's top-level `on_fail:` changes it (Y193). Add if teams run several production profiles that must all stop. |
| Results client and phase requirements | — | — | — | — | Deferred by Y205 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-12-03). Client runs carry `test_phase` as a label only. Possible refinement: demote a client run that doesn't meet its phase's record-time requirements (e.g. no serial) to development, if teams mix sources. |
| Deep `on_fail` override | — | — | — | — | Deferred by Y209 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-12-04). A new `on_fail` value or key a profile or a sequence can set to force one value through every level below, beside the plain default. Today a profile's top-level `on_fail` replaces each sequence's own default and a step's own `on_fail` still wins (Y209). |
| Late identity writes — a run that learns the unit's serial (or another identity value) only after a step powers the unit writes it to the run then, instead of before step 1 | — | — | — | — | Today identity is known before step 1 (Y124); a unit that reports its serial only once powered is handled by entering the serial (Y177) and a step that reads it back and checks it against the recorded serial (Y218 (59)). |
| Transports — read side (download / fetch / replay) | medium | 1.5 | 0.6 | 2.0 | Wait until storage layer settles |
| `@testerkit.judges` marker | low (escape hatch) | 0.5 | 0.7 | 0.5 | Only if the runtime `pytest_assertion_pass` + measurement-with-limits inference proves insufficient in practice |
| `execution_index` global pre-order counter on step rows | medium | 1 | 0.7 | 0.5 | Today `step_started_at` is enough for total ordering; revisit if hierarchical-sequence reports need a stable pre-order key independent of timing. |
| `testerkit export --to delta/iceberg/snowflake` | medium | 1.5 | 0.5 | 2.0 | Built-in transform from TesterKit parquets to lakehouse table formats. The 3-line SQL pattern is documented at `docs/integrations/data-warehouse.md`; turn it into a first-class command once a real adopter asks. Don't pre-build. |
| Table-format catalog evaluation (DuckLake / Delta / Iceberg) | medium | 2 | 0.5 | 3.0 | Replace ~3K lines of `_runs_duckdb_daemon.py` ingest sweep + `_materialized` table management with a managed catalog. DuckLake the closest fit (DuckDB-as-catalog, parquet-as-data); Delta/Iceberg as interop options. See `docs/explorations/data-architecture.md` open questions. |
| Pluggable `Materializer` interface (parquet / postgres / snowflake / etc.) | medium | 2 | 0.6 | 4.0 | The runs daemon currently materializes runs to parquet only. Event payload already carries `materializer` + `destination`, so adding a `Materializer` plugin contract is forward-compatible. Wait until a real consumer asks. |
| Runner-invocation capture (full vs ad-hoc) | high | 2 | 0.4 | 3.0 | Demoted: the naive `is_adhoc` (CLI `-k`/`-m`/node-ids) is wrong with profiles — a profile injects `markexpr`/`keyword` via `PYTEST_ADDOPTS`, so profile runs mislabel as ad-hoc and "Full" overclaims (a profile already scopes the test set). Needs a profile-aware model: scope = (profile, selection beyond the profile) + `profile` on `RunStarted`. |
| TesterKit Cloud: MES integrations | high | 3 | 0.5 | 6.0 | Future (owner 2026-10-03). Top 3 commercial MES: Siemens Opcenter, Rockwell Plex, SAP Digital Manufacturing; open source: ERPNext (Frappe). First wire standard IPC-CFX (IPC-2591) — its `UnitsTested` maps onto run → step → measurement and one connector reaches Opcenter, Aegis, Critical Manufacturing; ISA-95/B2MML terms for the mapping model. Shape mirrors the GitHub integration (per-org connection, secrets in Secret Manager, HMAC webhooks, idempotent result posting, mapping YAML in the customer's git); on-prem MES needs a station-side connector. Two directions: results out to the MES, and work orders / dispatch IN from the MES — the MES stays the source of truth and feeds the operator work queue (TesterKit's own light queue serves only MES-less customers; see the operator work queue & dispatching follow-on). Research: testerkit-server `.tmp/research-mes-integration.md`. Test access (researched 2026-10-04, `.tmp/research-mes-trial-access.md`): build and test against free targets first — IPC-CFX (free Apache-2.0 SDK + example endpoint; AMQP 1.0 into a local RabbitMQ 4.x with a mock MES; no official Python SDK → own message models) for results out, and ERPNext self-hosted in Docker (Work Order, Job Card, Quality Inspection, REST + signed webhooks, all open source) for work orders in; then Odoo Community (`mrp.workorder`; Quality/Shop Floor are Enterprise, hosted API needs the Custom plan). Siemens Opcenter X has a 30-day self-serve trial (API credentials unconfirmed); SAP DM API specs are public but a tenant needs SAP PartnerEdge (`partnertandd`) or a customer; Plex, Critical Manufacturing and Aegis need a design-partner customer (CFX reaches the latter two). Free asks now: IPC Self-Validation price, Siemens Xcelerator Technology-partner application, optional SAP BTP trial for the auth flow. Candidate targets to assess (owner 2026-10-04, unverified): Dassault DELMIA Apriso (owner hears NI has just chosen it) and Emerson DeltaV MES. Research to do before design: (1) Apriso + DeltaV MES test access (trials, developer/partner programs, public APIs) and confirm the NI–Apriso report; (2) per target, what product/spec data the MES holds and exposes — product definition, routings, inspection plans / characteristics with nominal + LSL/USL, sampling, recipes (ISA-88 for DeltaV) — and via which APIs. Open design question: who masters test limits when an MES is connected — MES/PLM (TesterKit imports into `parts/` specs, versioned to the work order's revision), TesterKit (MES records the result only), or both with a pre-run mismatch check; ties to the YAML schema audit. |
| Channel alarms (local + cloud) | medium | 2 | 0.5 | 3.0 | Future (owner 2026-10-08: "we can set up alarms on channels, but they carry better data" — vs NI SystemLink tags). Server/daemon-side rules on channel values: threshold with severity + deadband, staleness (value stopped updating), wildcard channel selection across stations; routed through the dialogs/notification-routing follow-on (scoped to assignment, not org-wide). Prior art (verified, testerkit-server `.tmp/verify-research-ni-systemlink-tags-purpose-2026-10-08.md`): SystemLink tag rules — threshold alarms with severity, deadband, email, wildcard paths on Server and Enterprise; staleness on Server only. Related gaps vs tags, not yet decided: a value several systems can read and write; automatic station-health telemetry (CPU/memory/disk). TesterKit has no alarm surface today. |
| Net driver-contention check | — | — | — | — | Deferred by Y86 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-11-21) to after the first sequence release; unscored. Load error when two output drivers are wired to one net without a mux (Y27; owner: "The only thing disallowed is two output drivers at the same time without a mux. Many inputs is fine"). Needs the characteristic → pin → fixture-connection binding. Meanwhile wiring is reviewed by people. |
| Synonym autofix + CI mode | — | — | — | — | Deferred by Y86 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-11-21) to after the first sequence release; unscored. Rewrite synonym names (`freq` → `frequency`) in the user's files via `store.py` with a reviewable diff; error instead of warn in CI (Y25). Meanwhile synonyms load with a warning and data stores the standard name. |
| pint for unit conversion | — | — | — | — | Deferred by Y86 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-11-21) to after the first sequence release; unscored. Replace the built-in SI prefix/unit table with pint if its import time is acceptable (Y25). |
| YAML step calling a test class | — | — | — | — | Deferred by Y86 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-11-21) to after the first sequence release; unscored. `sequence: tests/test_x.py::TestRail` runs a whole class as one group step (Y13; classes ≈ sequences). Meanwhile call the class's methods as individual steps; bare pytest runs already show a class as a group row (Y76). |
| Inline loop step in sequences | — | — | — | — | Owner 2026-11-23: consider instead an **inline sequence** — a `sequence:` step whose value is an inline body (`sequence: {steps: [...]}`) looped by the call step's `sweeps:`; no new step type; move the body to `sequences/<name>.yaml` to reuse it. Decide when built. Original note: future step type (Y88, `docs/_internal/explorations/sequences-and-yaml.md`, 2026-11-21): a named group with `sweeps:` and inline `steps:` looped together in one file (TestStand For-loop analogue). Already fixed by Y88: names unique per level; references local, resolved outward, never into another group; profiles reach children by nesting `steps:` under the group name; data `step_path` = `group/child`. Open when built: how a group exposes values to steps outside it. Meanwhile: loop a sub-sequence call (Y21). Unscored. |
| Sites running a step in parallel, sequentially or combined | — | — | — | — | Owner 2026-12-17, with the removal of `sync`: shape discussed, not adopted, not built. Sites run a step `parallel` / `sequential` / `combined`; a sync on a sequence step or group; a `sites` fixture whose use makes a test run once for every site and hands each site its own value. `combined` must come from the test, not from config: an ordinary test run once would record one board's reading for every site. Use case (owner 2026-12-24, Y241): a temperature chamber is set once for all units in it, "with the ability to return data for all sites". With turns alone (Y241), a class that reserves the chamber tests one board after the other. Not for 0.8.0 (owner, same day). Unscored. |
| Check that isolated supplies stay isolated | — | — | — | — | A part says which grounds must not be connected, and `validate` reports a fixture that connects them. Unscored. |
| A run keeps its list of installed packages when files are pruned ([#422](https://github.com/pragmatest-dev/testerkit/issues/422)) | — | — | — | — | Pruning deletes `packages.json` although the run is still there; today the docs say to create the SBOM first. Unscored. |
| Ordered-dict form for sequence `steps:` | — | — | — | — | Possible future option (owner 2026-11-21, Y89): a sequence written as an ordered dict keyed by step name instead of a `- name:` list. Not now — the list is unambiguous and keeps profile path semantics (dict keys that may be `a/b` paths) out of sequences, which establish names rather than refer to them. Unscored. |
| Instrument options (installed option codes) | — | — | — | — | Deferred by Y107 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-11-21) until capability matching needs it. Design together: asset `options:` list (per physical unit, Y38), reading via IEEE 488.2 `*OPT?` through an optional driver attribute (same pattern as `cal_due`, Y84), and definitions stating which capability requires which option, checked when matching. Unscored. |
| Station matching at accuracy depth | — | — | — | — | Coordinator ruling 2026-12-01 (L5-4): station matching stops at function / direction / range (with unit-correct range comparison). Not built: the accuracy and resolution tiers, characteristic-level `bands` and `attributes` in `/api/match`, `check_station_compatibility` and `find_compatible_stations`; a part band `when:` check on characteristic-level bands; `pct_range` on a part characteristic (today measured against the band value, so it behaves like `pct_reading`; range-relative accuracy belongs with the instrument-definition accuracy rules). Unscored. |
| Auto-answer fallback to a limit's exact nominal | — | — | — | — | Deferred by Y112 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-11-21). When `auto_confirm` is on and a prompt has no `auto_answer`, use its limit's exact `EQ` nominal (never a range midpoint) instead of erroring. Pure convenience; changes no shapes. Add once real CI profiles show many stand-ins that restate the nominal. Unscored. |
| `testerkit.definitions` entry point for vendor packages | — | — | — | — | Deferred by Y116 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-11-21). A package registers itself as a definition root (kind-named folders, e.g. `testerkit_keysight/instruments/*.yaml` beside its driver classes and an optional `testerkit.discovery` plugin). Decide together with id namespacing across packages (flat ids will collide; a user can't fix that load error; Ansible collections needed `namespace.collection.name`). Build when the first vendor package appears. Unscored. |
| Hardware continuity checks outside a sequence | — | — | — | — | Future (owner 2026-11-23, Y123): run continuity / wiring checks against a station or fixture by themselves (e.g. a `testerkit` command) to check the hardware, not as part of a test sequence. Today a wiring check is an ordinary test step (`on_fail: stop`, `requires:`). Unscored. |
| Active fixtures with sites | — | — | — | — | Coordinator ruling 2026-12-02 (L6-7): a fixture with `driver:` or `instruments:` and `sites:` is rejected at load ("an active fixture can't be shared across sites yet"), because its built-in instruments are the same physical devices for every site and multi-site workers share only station roles. Future work: share a fixture's own roles across site workers, then lift the rejection. **Then fixture detection (owner, 2026-12-03, Y179):** the active multi-site fixture reports, before the run starts, which sites hold a unit and each unit's serial; those sites get no serial prompt and empty sites don't run. Until then a multi-site run prompts one serial per site and each site's unit report is only checked. |
| One API convention across all resources (HTTP + MCP) | — | — | — | — | Y144 (`docs/_internal/explorations/sequences-and-yaml.md`, 2026-11-24): the config redesign builds the convention for config endpoints; this row brings the rest in line — drop `count` (reserve `total_size`); metrics `data` and step `tree` → kind-named keys; `/channels` dict → list; typed Pydantic rows for measurements, dialogs and every `GenericObjectResponse`; `limit` + `page_token`/`next_page_token` paging on runs, files, events (replacing `since`/`last_n` variants); RFC 9457 problem objects at the ~30 remaining error sites; MCP `{"error"}` → the shared problem object as a tool error; unknown query parameter = 400. Merge with the include/fields/omit row. Unscored. |
| Config migration tool (if needed) | — | — | — | — | Follow-on, only if real users appear (owner 2026-11-20: "Put notes down for a followon if we need a migration tool. We're still pre 1.0"). The config redesign (`docs/_internal/explorations/sequences-and-yaml.md` Y57–Y70: `catalog/`→`instruments/`, `resource`→`resource_name`, `catalog_ref`→`definition`, station/fixture/part id columns, asset schema, `part_family`/`station_type` retired, …) ships without one; old keys fail at load with a "did you mean" error. If needed: a `testerkit config migrate` that rewrites a project's YAML via `store.py` and prints a reviewable diff. Config is text the user reviews and commits; results migration (epoch/derived index) is the harder, separate problem. PyPI at decision time: 823 downloads/69 days, mostly installs/CI/bots (pypistats.org). |
| Measurement uncertainty & signal path (opt-in) | medium | 2 | 0.4 | 6.0 | Future (owner 2026-11-16: "we'd LATER need a non-test-code way to define which uncertainty but that's so complicated right now"). A config way to state which uncertainty applies to a measurement: layers instrument model (catalog datasheet terms) → paired head (power sensor / probe / preamp as its own catalog model + asset, bound per station role) → asset calibration override → station wiring/switching → fixture connection per pin/site; corrections (e.g. path loss vs frequency) separate from residual uncertainty; GUM combination (bound/√3, RSS, U = k·u_c); ILAC-G8 guard band w = r·U and TUR = TL/U; optional per-measurement record of U, k and contributors (data-model call). **Where it lives (owner 2026-11-16: "It's specific to instrument and it's not clear that ANYTHING in sequence or test is that specific"):** derived from the measurement's recorded route — measurement rows already carry `uut_pin`, `fixture_connection`, `instrument_name/resource/channel`, and run rows carry each instrument's model/serial/cal — so uncertainty is looked up per element on that route (station role binding + head, fixture connection, catalog model, asset calibration); nothing in sequences or tests. A mux/switch route choice is environment state recorded with the run. Prerequisite: a reliable characteristic → pin → fixture-connection binding (also needed by the D9 driver-contention check). Not automatic: guardbands are a per-limit `guardband_pct` (the phase-level guardband was dropped, Y82) and range is treated like any other condition. Research (opened sources): main checkout `.tmp/yaml-sweep/signal-path-uncertainty-prior-art.md` (GUM, ILAC-G8, Z540.3 via NASA/Fluke/Keysight, ATML `Paths`/`Option`, IEEE 1641 `errlmt`, vendor correction tables). Design record: `docs/_internal/explorations/sequences-and-yaml.md` Y26/Y28. |
| TesterKit Cloud: compliance & trust center for T&M | high | 3 | 0.4 | 6.0 | Future (owner 2026-10-03). Like cloud providers' compliance reports (AWS Artifact / Google Compliance Reports Manager) but extended into test & measurement, two layers: (1) **platform** — security certs (SOC 2, ISO/IEC 27001) and process certs for TesterKit itself, downloadable reports; (2) **customer evidence generated from their data** — calibration traceability (NCSL International ANSI/NCSL Z540.1/Z540.3, NIST-traceable calibration certificates per instrument, due dates, out-of-cal flags on the runs that used it), ISO/IEC 17025 lab requirements (traceability, measurement uncertainty, procedure/version control), process standards (ISO 9001; industry: AS9100, IATF 16949, ISO 13485), record integrity + audit trail (21 CFR Part 11-style where relevant), retention. Builds on: write-once run record (D24/I1), instrument catalog + station config (calibration metadata), git-versioned test config, the audit log (must move off container /tmp first). Scope/research not started. |
| Top-level YAML list crashes the station/fixture/part/instrument loaders | — | — | — | — | They raise `AttributeError` on a file whose top level is a list. Route them through the same top-level-mapping check `_validate_with_filename_id` uses, so the user gets a file-named error. Target 0.7.1. |
| LVKit + TesterKit: turn a VI into a TesterKit test with its interactive panel | — | — | — | — | Future (owner 2026-12-23: "eventually"). LVKit already generates Python from a VI, its VISA and several NI driver calls included, and a live NiceGUI front panel. Left: name each instrument on a station, connect the panel to TesterKit's live readings, and turn the VI's comparisons into `verify` with limits in the part file. That last one takes judgment: an agent proposes, the engineer confirms. Proof: run the VI and the test on the same unit and compare. |
| Policy: a step's limits must be used | — | — | — | — | Future (owner 2026-12-27, Y288): a phase could require that every limit written on a step is used by a measurement. Until then an unused limit gives a warning (#98). To settle first: steps that run a sequence, and tests that take a measurement only sometimes. |

---

## Backlog

### The upgrade of 0.7 run files as SQL — not before 0.8.0

`run_table_upgrade_sql(source_relation) -> str`, so that DuckDB renames in the scan instead of
`upgrade_run_table` doing it in memory; the runs service and a server could both use it. Looked into
2026-12-30, nothing tried in DuckDB:

- DuckDB has no struct-field rename: `inputs`, `outputs` and `measurements` are rebuilt with
  `list_transform` and `struct_pack`. A fixed field list is safe, the structs are the same in
  v0.7.0 to v0.7.4.
- No units to convert in run files.
- The hard part is typing a `list` from `value_json` (`json_type` of the elements): a NaN or
  infinity is wrapped (`{"$numberDouble": ...}`) or bare in older files, and mixed lists, empty
  lists and large integers need checking.
- If built, the SQL is the only implementation and `upgrade_run_table(table)` runs it. Test it
  against the results of today's function on 0.7.4 files.

### Channels — streaming & liveness

Open follow-ups deferred from the 2026-06 branch work. Source:
`docs/_internal/explorations/channels-real-stream-handoff.md`,
`live-ui-pattern.md`.

_RICE: R=med, I=1.5, C=0.7, E=3w → **med**. Target 0.2.0 for the list
live-column + liveness MCP/HTTP wiring; Later for declare→standing-watch
and physical-channel-id (open design forks)._

- **`/channels` list live-status column.** The detail badge derives live
  from lifecycle events (`ChannelStarted ∧ ¬ChannelEnded`, latest-start vs
  latest-close); the **list** page has no live column (any liveness it
  derives is activity-based, not lifecycle). Add a Live column driven by
  lifecycle events — the channel twin of the `/files` live table. Reuse
  `LiveBadge` pills + the holder+timer rule. (Also tracked under "Live
  updates on Events and Channels store-browser pages" below.)
- **Wire `channels_liveness_query` as an MCP tool + HTTP endpoint** —
  `testerkit_channels_liveness` + `GET /api/channels/_liveness`. Drafted then
  reverted: on a large store the inline `_maybe_scan_disk()` inside the
  registry read blocks the Flight `do_get` past the client deadline
  (`FlightTimedOutError`). **Decouple the disk scan from the registry read
  first** (no heavy scan inside the read) — do not bump the deadline — then
  re-wire the tool + endpoint.
- **Declare → standing-watch + active-match (Half B Slice 2).** Has open
  design forks; needs a shaping pass before build.
- **Live-badge "idle while streaming" finding.** Investigate (instrument,
  don't guess) the case where a channel is streaming but the badge reads
  idle.
- **Present polymorphic channels (list + detail).** A `channel_id` can have
  different shapes across sessions (type locked within a session, not
  across). Today last-write-wins hides it. Source from the non-unique
  registry: list Type cell flags divergence, sparkline scoped to the latest
  shape; detail page facets by shape. Present, not prevent.
- **Channel identity ↔ physical channel number.** A multi-channel
  instrument (DMM ch1/ch2, DAQ ai0/ai1, scope ch1–ch4) is only
  distinguishable today by baking the number into the `channel_id` string.
  Decide whether channel identity carries the instrument's physical channel
  number as a first-class field. Subsumes the array-index question
  (waveform array index = intra-capture time; multi-channel array index =
  physical channel, which needs a per-channel split + selector + labels).
- **Stacked cross-session compare on `/channels/{id}`.** Overlay the same
  channel across sessions for comparison.
- **`offset` → `sample_offset` rename** (was task #6). Column + index + wire
  schema + `ChannelSample.offset` + the ticket field/URI param + the
  surfaced offset in `channels_query` results + the chart's `r.get("offset")`.
  No backcompat; needs a `data/channels` clear. (Note: the `offset` →
  `sample_offset` column rename itself landed via `a6c11fc`; verify what
  remains before scoping.)
- **Ephemeral (non-persisted) streams — channel and file.** A creation flag
  ("this will not be persisted" / loss-acceptable, stream-only) that keeps the
  live fan-out tier but skips the persistence tier: no segment/object writes, no
  checkpointing, no at-rest registration, and no `run_id`/`session_id`
  affiliation (which today exists to persist related data). Late subscribers get
  no history; overflow drops (the bounded-queue overflow-gap model already in
  place). Use case: transient interactive UI streams purely for data exchange,
  unaffiliated with run IDs. More important for channels than files. Build on the
  existing live-fan-out abstraction (live = push frames), not a bespoke side path.
- **Auto-associate a stream with the vector (`stream` → `out_<name>`).** Today only
  `observe` stamps the vector's `outputs`; a `stream` opened in a vector scope must be
  manually `observe(sink)`-d to contextualize. Could auto-stamp `out_<name> = channel://|file://`
  once on stream open (URI is stable; no per-sample churn), unifying `stream` with `observe`.
  Discuss-first (see task notes): the lifecycle/checkpoint events carry `run_id`+`uri` but
  NO step/vector coords (would need time-correlation or new fields); open questions —
  multiple streams per vector iteration, async/external streams not in the vector's scope,
  and name collision with an explicit `observe`. Punted from 0.2.0; add later if needed.
### Channels — write-path & relay performance

Source: `docs/_internal/explorations/channels-write-scaling.md`,
`store-perf-writemany-handoff.md`, `data-stores.md`.

_RICE: R=low-med, I=2, C=0.6, E=4w → **low-med**. Target Later (bites at
multi-producer / HIL scale, not single-station). Quick win now: extend the
`testerkit benchmark` sweep to `write_many` / `stream` (E≈0.3w) so a regression
like the Phase-5 one is visible next time._

- **Daemon write path (`serve=True`) doesn't scale across writers** — one
  `_index_lock` serializes ingest. Shard parallel ingest per writer.
- **Index as a pull-consumer tailing segments by offset.** (Note:
  `pyarrow.dataset` was ruled OUT for this; pull-by-offset is the path.)
- **Batched-relay fan-out** to raise the ~4k/s live-relay ceiling.
- **`testerkit benchmark` concurrent sweep covers only `channels.write`** —
  extend to `write_many` / `stream`.
- **R4 backend-swap proof** (Redis / S3) for the channels store.
- **Streaming-relay convergence (broken contract).** Channels and files
  duplicate the producer/consumer relay (bounded queue + drop-oldest
  overflow + gap count + drain-coalesce); `files/catalog_manager._FrameRelay`
  *mirrors* the channel push relay instead of reusing it. Extract ONE shared
  relay component; converge both. Daemons may stay separate; the
  optimization must not be duplicated.

### FileStore — streaming, atomicity, perf

Large/blocking item per the diaries — the next store after channels.
Source: `docs/_internal/explorations/data-stores.md`,
`streaming-media.md`, `streaming-unification.md`,
`data-store-backends.md`.

_RICE: R=med, I=2.5, C=0.7, E=5w → **high**. Target 0.2.0 — the headline
next store after channels. Atomicity F1/F2 is a correctness sub-item; the
warm index + real Range removes today's O(days) `rglob` read path._

- **Files-streaming as the next store** — segment-objects + manifest, S3
  has no append. Live = push frames (bounded queue, signal overflow gap);
  history = warm index / at-rest object; persist = local append → ONE
  immutable object on close. PUT = new record per call; STREAM = append one
  record. `raw`/`jsonl` byte-drop vs `tdms`/`h5` boundary-rejoin.
- **Files-streaming perf gate is `@skip`'d and distrusted — re-measure.**
  (Memory bans flaky/skip markers; this gate must be made trustworthy, not
  carried skipped.)
- **FileStore atomicity (F1 / F2).** Temp + rename; emit the index row only
  after durability.
- **Files warm index + real HTTP Range (F3).** Today the read path is an
  O(days) `rglob`.
- **EventStore dual-write is unmeasured** — benchmark it.

### Streaming media (after files-streaming)

Sequenced after files-streaming. Source:
`docs/_internal/explorations/streaming-media.md`.

_RICE: R=low-med, I=2, C=0.5, E=4w → **med**. Target Later — gated on
FileStore streaming landing first; encode-bound, narrower audience
(video/audio capture)._

- **Media codec / muxer formats** — mp4 via PyAV, wav / flac.
- **Container rejoin / fragment-boundary checkpoints.**
- **Flight → HTTP fMP4 / HLS browser bridge.**
- **Per-media-format benchmark.**

### Store federation & retention remainder

Most of the 2026-06 federation/retention sweep shipped (reference-aware
channel + file retention #262/#272, `testerkit data import` #271,
promote-carries-refs #269, dangling-ref resilience #263). Remaining open.
Source: `docs/_internal/explorations/data-stores.md`,
`data-store-backends.md`, `data-store-unification-invariants.md`.

_RICE: R=med, I=1.5, C=0.7, E=2.5w → **med**. Target 0.2.0 for run
seal/export + the `materialize` boundary fix; Later for the layout reorg
(v0.3.0) and req-6 (no real remote server yet — don't ship dead env vars)._

- **Run seal / export bundle.** A `testerkit data` verb that seals a run and
  exports it (with its referenced channel/file data) as a portable bundle.
  `testerkit data import` is the inbound half; the outbound bundle isn't built.
- **`materialize` globs channel `.arrow`** — store-boundary violation; it
  reads channel segments through an ephemeral non-indexed `ChannelStore`
  instead of the channels daemon API. (Gated on the #262 ref-vs-copy
  decision, which has since landed — re-scope.)
- **Cross-store retention coordination.**
- **req-6 serving-tier daemon-location swap.** The remote-daemon-location
  hook is proven (1 helper + ~4 one-line hooks + a test add) but not
  shipped — deferred until a real server exists (don't ship dead env vars).
  Recipe recorded at `docs/_internal/explorations` (req6 swap recipe).
- **Session-first layout reorg** (v0.3.0).
### Session / liveness foundation remainder

Session core P1–P4 landed on `spike/session-overhaul` (will + spine-only
reaper, terminal-fence finality). The remainder is below. Source:
`docs/_internal/explorations/session-foundation.md`.

_RICE: R=med, I=1.5, C=0.7, E=4w → **med**. Target 0.2.0 for P8 liveness
projection + `StationInfo` (#35) — they unblock the live UIs; Later for the
P6 `event_log` optional→required flip (~51 sites, internal) and the P7
rename (high churn, low user impact)._

- **P5 — envelope-naming discipline.** Per-writer gap detection landed
  (`def605f`); the envelope-naming half is pending.
- **P6 remainder.** The session-less `ChannelIndex` reader split landed
  (`f15a06b`); still open: flip `event_log` from optional → required (~51
  sites), add a first-class session-less reader entry point, and the
  public "Store" naming pass.
- **P7 — rename `StationConnection` → `Session`** (flagged suspect:
  collides with `SessionScope`).
- **P8 — liveness projection → UI / MCP / HTTP.**
- **Multi-participant join / leave emitters.**
- **Auto-root permissive session creation** (strict → permissive is
  additive; deferred until the foundation is solid).
- **Client-side `SessionExpired` typed exception** (the seal IS
  `SessionEnded`; a typed client exception is the optional follow-on).
- **Cross-host pid liveness** (P4 self-heal is same-host only).
- **`StationInfo` event / auto-capture station info at session creation
  (#35)** — stamp richer station context (instruments + roles/resources,
  fixture, calibration/asset refs, config snapshot) onto `SessionStarted`,
  degrading gracefully when a field is unavailable.
- **Hardware safe-state on abrupt death (#36).**

### Emission-grammar remainder

Part of the uniform `{Entity}Started` / `{Entity}Ended` grammar landed
this branch (`ChannelClosed → ChannelEnded`, `StreamStarted/Ended →
FileStarted/FileEnded`, `StreamCheckpoint → ChannelCheckpoint +
FileCheckpoint`). Remaining inconsistencies. Source:
`docs/_internal/explorations/session-foundation.md`,
`store-event-rename-plan.md`, `checkpoint-split-plan.md`.

_RICE: R=low, I=1, C=0.9, E=1w → **small-med**. Target 0.2.0 — cheap, and
finishes the uniform `{Entity}Started/Ended` grammar. The missing one-shot
file-write event is the meatier sub-item (a one-shot PUT emits nothing today)._

- **`SlotCompleted` → `SlotEnded`** (the lone non-`Ended` lifecycle event).
- **`RouteOpened` / `RouteClosed`** — align to the verb-keyed tense.
  (`SyncArrived` / `SyncRelease` keep their names: they are only read, from
  runs saved before 0.8.0.)
- **Missing one-shot file-write event.** A one-shot file PUT emits nothing
  today; add a discrete file-write event (1 event per discrete write, never
  per-sample).

### Run materialization — failure handling & recovery (#37)

When `materialize_run_to_parquet` raises (e.g. a mixed-type `out_*` column),
the runs daemon swallows it to a `logger.warning` and returns — the run
**silently vanishes from `/results`**. Two failures: it's invisible (a green
CI loses runs with no signal), and the run stays in the "unmaterialized" set
forever, so the daemon **re-replays + re-fails it on every launch**. The
unmaterialized auto-replay (`events_for_unmaterialized_runs`) is only bounded
*because it assumes runs eventually materialize* — a persistent failure breaks
that bound, turning the replay set into unbounded, growing per-launch cost.

The data isn't lost, though: parquet is a *derived projection*; the events
are the source of truth and are retained. So a failure is **recoverable** —
fix the bug, upgrade, re-materialize, and the runs reappear retroactively.
Making that real is a small lifecycle sub-system (the pieces are coupled —
the marker alone fixes neither the cost nor recovery):

- **`RunMaterializationFailed`** — a *terminal* event. Run states become
  in-flight | materialized | failed. Durable + queryable: "deferred, not lost."
- **Exclude failed from the unmaterialized auto-replay** — replay becomes
  `RunStarted AND NOT (RunMaterialized OR RunMaterializationFailed)`, so a
  failing-bug class no longer re-replays every daemon launch. This is the
  marker's operational point — emitting it *without* excluding doesn't fix
  the per-launch cost.
- **`testerkit data rematerialize [--run <id> | --all-failed]`** — clears the
  marker, replays the cohort, re-materializes. Run after upgrading with the
  fix. Surface a count ("N runs failed to materialize → run
  `testerkit data rematerialize`").
- **Retention must pin un-materialized / failed cohorts** — `prune_date_dirs`
  is date-blind today; it must skip date-dirs holding not-yet-materialized
  runs, mirroring reference-aware channel retention. (The `RunMaterialized`
  docstring already *claims* retention is materialization-gated, but the code
  isn't — close that gap, else a recoverable run's events get pruned before
  the fix lands.)

Independent of the JSON redesign below (that fixes the common *cause*; this
handles the failure *mode* for any cause) and profile-independent — safe to
build now, and it's the safety net that makes the breaking redesign
recoverable.

_RICE: R=med, I=2.5, C=0.7, E=1.5w → **high**. Target 0.2.0 — build alongside
or ahead of the redesign as its recovery net._

### Measurement-storage redesign — nested-struct at-rest + EAV projection (#37 / #38)

**Large + blocking; sequenced after the session overhaul + files branch.**
Design + phased plan: `docs/_internal/explorations/measurement-storage-eav.md`.
Benches: `scripts/bench_measurement_storage.py`, `scripts/bench_at_rest_encoding.py`.

_RICE: R=high, I=3, C=0.7, E=4w → **high**. Target 0.2.0 — today it
**silently drops runs** (mixed-type column fails materialization on a green
CI = data loss); the cause fix is below, the recovery net is the Run
materialization item above._

Today `out_*` / `in_*` are wide dynamically-typed columns: mixed types in one
column raise → materialize swallows → run **silently dropped**; across files
`union_by_name` flips a column to VARCHAR corpus-wide (`1.5` → `'1.5'`); distinct
names explode to tens of thousands of columns; `int` collapses to `float64`.

What needs to land:

- **At-rest:** store `in` / `out` / `custom` as one nested **`LIST<STRUCT<name,
  kind, value_int, value_double, value_bool, value_text, value_json, unit?>>`**
  column each — typed lanes, `kind` reusing `observation_kind()`. Benched
  smallest on disk, fastest rebuild (native `UNNEST`), lossless incl. `int`,
  and the most portable nested shape (Dremel-native Parquet; `ARRAY<STRUCT>` in
  BigQuery/Spark, `FLATTEN` in Snowflake). Chosen over VARIANT (6% larger, 2.4×
  slower rebuild, immature reader) and JSON (2.3× larger). `unit` slot reserved,
  not plumbed.
- **Projection:** runs-daemon index `UNNEST`s the nested column into a LONG/EAV
  table (`run_id, step_index, side, name, kind, value_* lanes`), indexed on
  `name`; query API reads the long table, lane selected by the query's type
  expectation. Numeric query on a lane runs at clean-typed speed (~0.8ms); mixed
  types never coerce (numbers/strings in different lanes → no VARCHAR flip).
- **Enum drop-downs** stay on the maintained enum index (distinct values +
  counts per name) — encoding-independent, O(distinct), ~0.2ms flat.
- Failure handling + recovery is its own item (**Run materialization —
  failure handling & recovery**, above) — the safety net that makes this
  breaking change recoverable.
- Consolidate the ~14 wide instrument fields (`step_instruments_*` parallel
  array columns, `_INSTR_ARRAY_TYPES`) into the same nested representation —
  same wide-column smell, same swap-readiness win.

0.2.0-breaking (wipe data, no backcompat). Spiked on `spike/variant-at-rest-eav`.

### Consumer SDK & live API surface

Source: `docs/_internal/explorations/data-stores.md`,
`streaming-unification.md`.

_RICE: R=med, I=2, C=0.6, E=3w → **med-high**. Target 0.2.0 for the
`testerkit.live` subscribe/deref SDK (the external-consumer + AI adoption
surface); v0.3.0 for channels/files as test inputs._

- **Consumer SDK — `testerkit.live`** (`subscribe_events` / `subscribe_channel`
  / `subscribe_file` / `run_live`, plus deref). The subscribe-and-deref
  surface for external consumers (build item 20).
- **Channels + files as test INPUTS** (v0.3.0) — read live channel / file
  data into a running test, not just write it.
- **`observer.read` → `record_read` rename.**

### Long-term store / transport / sync

Source: `docs/_internal/explorations/data-stores.md`,
`streaming-media.md`.

_RICE: R=low, I=1.5, C=0.5, E=high → **low**. Target Later — all explicitly
long-term / symptom-driven (shared-mem transport already deferred after its
PoC)._

- **Local shared-memory transport** (build item 22) — DEFERRED; revisit on
  symptoms.
- **Per-store attribute indexes (L1).**
- **Frame-accurate video ↔ measurement sync** — needs a frame-index event
  reintroduced.
- **Materialize-on-prune output format** (`.arrow` → `.parquet` / `.npz`).

### UI — live-panel convergence

Source: `docs/_internal/explorations/live-ui-pattern.md`.

_RICE: R=internal, I=1, C=0.8, E=2w → **low-med**. Target Later — tech debt,
no user-visible change; do opportunistically as each panel is touched._

Tree-wide `event_binding` → holder+timer convergence. The channel detail
page, channel values panel, and `LiveBadge` are converged; the other ~8
live panels (`event_timeline`, `instrument_activity`, `session_table`,
`file_streams`, `results/detail`, `metrics`, `explore`, `results/list`)
still mutate elements inside `ui_subscribe` callbacks via the loop
marshalling. Converge them onto holder+timer, then drop the render-path
marshalling. Deliberately deferred to avoid changing every live panel at
once.

### Exporter conformance follow-ups

Source: `docs/_internal/explorations/exporter-conformance-audit.md`.

_RICE: R=low-med, I=1, C=0.9, E=0.5w → **small-med**. Target 0.2.0 — cheap
export-format correctness for STDF/CSV/TDMS consumers._

- **STDF conformance** — `MRR.FINISH_T`, `PARM_FLG`.
- **CSV NaN / Inf as strings + TDMS dtype** handling.

### Docs sweeps

Source: session/channels diaries.

_RICE: R=med, I=1, C=0.9, E=1w → **med**. Target 0.1.0 for the verb prose
sweep (published docs must match the shipped API); 0.2.0 for items 25–30._

- **Prose-docs + skills-template verb sweep** — `logger.measure` → `measure`,
  `logger` → `RunScope` across user-facing pages and skill templates.
- **v0.2.0 docs items 25–30** — 5 stale operator-UI pages, uuts / profiles
  pages, the four-store model.

### Example portability — copy-out + `testerkit init --from-example`

Make the bundled examples something a user can **get and run** after installing
TesterKit, bound to their installed `testerkit` and with data isolated from theirs.
Design: `docs/_internal/explorations/examples-portability.md`.

_RICE: R=med, I=2, C=0.7, E=1.5w → **med-high**. Target 0.2.0 (adoption /
getting-started). The relocate-to-root prerequisite is do-now-cheap and unblocks
"copy an example from the repo and it runs with pip or uv"; the command + wheel
bundling is the larger half._

- **Relocate uv source to the workspace root** (prerequisite, small) — move
  `testerkit = { workspace = true }` from the 11 example tomls up into the root
  `pyproject.toml`. Verified: root sources propagate to members, so example tomls
  become clean PEP 621 (bind to the user's installed `testerkit`) while in-repo
  `uv sync` still resolves examples to local HEAD (`editable = "."`).
- **Bundle examples into the wheel** — they ship in the sdist but not the wheel
  today; needed for `init --from-example` to pull from a `pip install`ed package.
- **`testerkit init <name> --from-example <id>`** — scaffold an example as a fresh
  standalone project the user names.
- **`.examples/<id>/` mode** (`testerkit pull-example`, name TBD) — the *only*
  sanctioned in-project placement; dot-dir, so hidden from the user's pytest
  collection and data, isolated by the example's own `testerkit.yaml`.
- **Project-aware guard** — refuse to scaffold over an existing project root
  (resolve via `_find_project_config`); no silent merges. The blessed in-project
  path is `.examples/` only.
- **Cleanup** — delete the `examples/05-product-spec/` orphan (verboten "product"
  term; stale product→part leftover) and refresh `examples/README.md` (advertises
  "Seven" but 08–11 exist).

### Test audit — find brittle / implementation-coupled tests

Sweep the existing test suite for patterns that test the *shape* of
an implementation rather than the *behavior* an operator or
end-user would observe. Each finding is a candidate to either rewrite
behavior-first or delete.

What "brittle" looks like:

- Tests that import private helpers (``_foo``-prefixed) and assert on
  their internal return shapes instead of going through the public
  API the rest of the system uses.
- Tests that read/write parquet directly, poke ContextVars, or check
  internal in-memory dicts when an equivalent ``RunsQuery`` /
  ``StepsQuery`` / HTTP route would exercise the same flow.
- Tests that recreate the production logic in fixtures (helper
  functions that mirror what the production code does), making the
  test pass when the helper agrees with itself rather than when the
  system behaves correctly.
- Tests that pin specific exception types, log messages, or column
  orders without reason — making refactors loud without catching
  real regressions.
- Tests asserting on outcomes derived through several layers of
  knowledge of how outcomes flow internally, rather than just
  invoking pytest and reading the run row through the same surface
  the UI uses.

Goal posture: a test should look like *"someone runs this command, then
inspects the recorded result through the public API and asserts on
the observable outcome."* Minimal new logic, minimal coupling to
internals.

Deliverable: a checklist (or follow-up tickets) of specific files /
test classes that need rewrites, plus the rewrite for the worst
offenders. Establish a "behavior-first" pattern others can copy when
adding new tests.

### Runner-invocation capture — distinguish full sweeps from ad-hoc subsets

> **Demoted to Later — design unsettled.** A first cut derived `is_adhoc`
> from CLI `-k`/`-m`/node-ids alone, but **profiles** compose a
> `markexpr`/`keyword` (injected via `PYTEST_ADDOPTS`), so a normal profile
> run (`--test-phase=validation`) mislabels as ad-hoc, and "Full" overclaims
> because a profile already scopes the test set. Corrected model: scope =
> **(active profile, selection beyond the profile)**; also stamp `profile`
> onto `RunStarted` (today it's only on `TestRun` — a materialize-from-events
> drift gap). Rework around profile-awareness before building.

The runs table records *what* was collected (every step that ran)
but not *how* the runner was invoked. Two runs with identical
collected sets but different intent — a production sweep vs a
debug-by-node-id cherry-pick — look indistinguishable in the
record. This breaks several real workflows:

- **Yield analytics** double-count ad-hoc reruns of failures alongside
  production runs, biasing first-pass yield.
- **Triage** can't filter "show me only the runs that exercised the
  full suite" from a results page that mixes everything.
- **Audit** can't tell whether a passing run was a comprehensive
  qualification or a single-test smoke-check.

Pytest exposes everything we need on ``config`` /
``config.option`` / ``config.invocation_params``:

| Field | Captures |
|---|---|
| ``config.invocation_params.args`` | Literal positional args (paths, node-ids the user typed) |
| ``config.invocation_params.dir`` | CWD pytest ran from |
| ``config.option.keyword`` | ``-k expression`` |
| ``config.option.markexpr`` | ``-m expression`` |
| ``config.option.exitfirst`` | ``-x`` |
| ``config.option.maxfail`` | ``--maxfail=N`` |
| ``config.option.lf`` / ``ff`` | ``--last-failed`` / ``--failed-first`` |
| ``config.getini("addopts")`` | Sticky options from pytest.ini / pyproject.toml |
| ``config.pluginmanager.list_plugin_distinfo()`` | Active plugins (audit trail) |

New persistent shape on ``TestRun``:

```python
class RunnerInvocation(BaseModel):
    argv: list[str] = []
    cwd: str | None = None
    keyword_filter: str | None = None
    marker_filter: str | None = None
    exit_first: bool = False
    maxfail: int | None = None
    last_failed: bool = False
    failed_first: bool = False
    addopts: list[str] = []
    collected_count: int = 0
    deselected_count: int = 0
    pytest_version: str | None = None
    is_adhoc: bool = False  # derived: argv has node-ids OR -k/-m set

# TestRun
runner_invocation: RunnerInvocation = Field(default_factory=RunnerInvocation)
```

Capture site: ``pytest_sessionstart`` — read once, attach to
``logger.test_run`` before any test runs. Persists with the run via
the existing parquet schema (the field becomes a JSON column or a
dedicated set of columns on the steps sidecar — TBD).

Display:

- **/results table** — a small chip column "Scope" with values
  ``Full`` / ``Filtered`` / ``Selected``, colored. At-a-glance scan
  separates production sweeps from triage runs.
- **Run-detail "Invocation" card** — full literal ``argv``, active
  filters, plugin list, collected/deselected counts.
- **Filter on /results** — facet by Scope so analytics surfaces can
  exclude ad-hoc reruns from yield calculations.

Related open question (owner to rule, raised 2026-11-14): items
deselected by `-k`/`-m` are recorded as never-ran step rows. A paced
`-k` run of 100 vectors carried about 930 never-ran rows, 901 of them
deselected tests (testerkit-server
`.tmp/plan-option-f-cheaper-fold-2026-11-14.md`). Should a deselected
item count as planned-but-never-ran, or not appear in the run at all?
Changing it changes the at-rest runs model, so it is decided here with
scope capture, not in the live pusher.

Out-of-scope for this entry but likely follow-up: similar capture
for non-pytest runners (OpenHTF, ``with conn:``) once the runner-
adapter shape is settled.

### `@testerkit.judges` marker — explicit verdict-intent override

The runner's pass-vs-done decision for a step that ends without an
exception or a measurement-level verdict relies on a static AST
scan of the test's module: any `assert` or `limit*=` kwarg in any
function in that module marks the test as "judging", which means a
clean pass becomes `PASSED`. Otherwise (no judgment signal in the
module) a clean pass becomes `DONE` — the recorded-but-unjudged
semantic.

The AST scan handles the common cases:
- bare asserts in the test body or a same-module helper
- `logger.measure(..., limit=...)` anywhere in the same module
- TesterKit wrappers that internally record limits — the cascade
  from the measurement layer surfaces the real verdict regardless

The gap: a test that delegates judgment to a **cross-module**
helper. AST static analysis can't follow imports cheaply or
reliably; we'd over-stamp `DONE` for what's actually a judging
test.

The escape hatch:

```python
@testerkit.judges
def test_with_imported_helper(measure):
    _check_thing(measure)  # asserts live in another module
```

`@testerkit.judges` flips the inference to "this test makes a verdict";
clean exit → `PASSED`, no AST guessing. The complementary
`@testerkit.records_only` would force `DONE` for a setup-style step
that explicitly opts out of a verdict even when its module has
asserts elsewhere.

Both markers are tiny: one entry in the marker registry, a check
in `_stamp_step_from_call_outcome` (`hooks.py:642`-ish) ahead of
the AST cache lookup, and the corresponding rows in
`tests/test_pytest_plugin/test_outcome_inference.py`.

This is what makes TesterKit's combination of pytest's organic style
and OpenHTF's typed verdict semantics actually robust — pytest
gives you fixtures / parametrize / conftest / plugins; OpenHTF's
declarative-intent story is recovered via these two markers when
the AST inference can't reach.

### UI Extensions API — third-party Python plugins ship as native UI

The "TesterKit is Python-only" pitch has a hidden second beat: a test
author writing Python should get a **native UI extension surface**
for free. They `pip install my_power_dashboard` and a new page
shows up in the operator UI — no JS toolchain, no separate build,
no bundling, no API to version. Same Pydantic models they already
use in their tests.

This is the feature that justifies NiceGUI as a strategic choice
rather than a tactical one: SPAs (React / Next / Vue) cannot do
this without iframe embedding or bundle federation, and other
Python UI frameworks (Streamlit, Dash, Reflex) can't do it either
because their plugin models require JS or compile steps.

What needs to land:

- **Extension contract** — small set of decorators that register
  contribution points:
  - `@register_page(path, icon, section, label)` — full page on
    a new route, picked up by the sidebar
  - `@register_run_tab(label, icon, predicate)` — adds a tab to
    `/results/{run_id}`; predicate decides whether to show
  - `@register_dashboard_card(order)` — card on `/`
  - `@register_results_column(name, render_fn)` — extra column
    in run lists
  - Start narrow (page + run_tab); widen on demand.
- **Discovery via entry points** — `[project.entry-points."testerkit.ui_extensions"]`
  in the extension's `pyproject.toml`. TesterKit walks the group at
  server startup and imports each module; registration happens via
  decorator side-effects, same as pytest plugins.
- **Versioning handshake** — extension declares the TesterKit minor
  version it was built against; mismatch → warning + load anyway,
  link to migration notes.
- **Theme helpers** — surface the small set of consistent UI
  primitives (`info_field`, `metric_card`, `format_datetime`) so
  most extensions don't reach for raw HTML / CSS and the visual
  language stays coherent.
- **Reusable chart primitive** — see "Shared chart primitive"
  below; extensions need this so they don't re-invent zoom-refetch /
  decimation / debounce per page.
- **Process isolation note** — extensions share the uvicorn process.
  Document the rule: heavy work in `asyncio.to_thread(...)`. Lift to
  subprocess only if a real misbehaving extension shows up.

Decision points: which contribution points ship in v1 (page +
tab is enough; resist the urge to ship all five at once); how
strict to be on extension API stability (semver minor for breaking
changes feels right); whether to bundle a starter `testerkit-extension-template`
repo so authors get a working example without cargo-culting from
the main repo.

### Shared chart primitive — `ReactiveChart` for zoom-refetch and decimation

The parametric viewer (`/explore`) and channel detail page
(`/channels/{id}`) both need:

- Initial render with optional decimation when row count exceeds
  a threshold (LTTB for ~10k rows; consider Datashader-via-`ui.html`
  for ~1M+)
- Debounced `dataZoom` listener that re-queries on the new range
- Cancel-in-flight via generation counter so a slow query that
  started before the latest zoom doesn't overwrite the current
  view with stale data
- "Don't re-fetch unless the window changed materially" guard
  (≥95% overlap → keep cached set) to stop wheel-jitter

Today both pages either hard-`LIMIT` (parametric) or apply LTTB
once at load time (channel detail) — no zoom-refetch anywhere.
With the UI Extensions API on the horizon, this primitive becomes
load-bearing: every third-party page that plots engineering data
needs the same machinery, and we don't want each extension
reimplementing debounce + cancel + decimation differently.

What needs to land:

- `testerkit.ui.shared.reactive_chart.ReactiveChart` taking
  `query=Callable[[XRange], list[Row]]`, `decimate=...`,
  `debounce_ms=...`, `chart_type=...`. Wraps `ui.echart` and
  manages the zoom listener internally.
- Move `_lttb_indices` from `data/channels/store.py:51` into a
  shared `data/_lttb.py` so both `ChannelStore` and `ReactiveChart`
  pull from the same place.
- Migrate `/explore` and `/channels/{id}` onto it (proves the
  primitive on real pages before extensions land).
- Datashader-via-`ui.html` as an optional render mode for the
  big-data case; selected automatically when row count crosses a
  threshold.

### Parquet compaction — consolidate per-run files into fewer larger ones

Post-0.1.0. Tables (``runs`` / ``steps``) already solve hot-path
query cost; compaction is the right answer for the ``measurements``
view at 10k+ runs but is not gating the 0.1.0 cut.

Today every run writes its own ``{timestamp}_{serial}.parquet`` (and
companion ``_steps.parquet``). For interactive UI hot paths
(``runs`` / ``steps`` queries) we precompute tables in the runs
daemon — bounded query cost regardless of file count. But the
``measurements`` view and any analytics that read raw rows hit the
parquet glob directly: every query opens every file's footer
(~80μs/file), giving a 1k-files = 80ms baseline that scales linearly.

Compaction job (background sweep, daily / weekly):
- Group "completed" runs (older than some grace window so streaming
  writes have finished) by some bucket — date, part, station
- Read all parquets in a bucket, write a single combined parquet,
  attach provenance metadata
- Same for ``_steps.parquet`` sidecars

**Strategy: provenance-tracked supersedes (not blind delete).**
Each compacted parquet embeds the source-file list in its parquet
file metadata. The daemon's ``_ingested`` ledger records the
"compacted X supersedes [Y, Z]" relationship. The ``measurements``
view filters out rows from any source file marked ``superseded`` so
the result is deduplicated even when both forms are present on
disk.

Why provenance > blind-delete: re-uploads (S3 resync, restored
backups, sync-from-archive) are realistic in field deployments.
Compacting and deleting originals locally doesn't help if a sync
brings them back; the ledger is the only mechanism that survives.

**Delete rules** (lifecycle tiers, all configurable):
1. ``ok`` — just-written, original
2. ``superseded`` — a compacted parent exists; row data filtered
   from ``measurements`` view, file kept on disk for grace window
3. ``hard-deleted`` — source files removed after grace window
   expires; cascade-delete (already implemented for vanished files)
   removes any stale ledger rows

Grace window default: keep originals for 30 days post-compaction.

**Open design points:**
- **Dedup race**: if a re-sync re-uploads originals AFTER hard-delete,
  daemon sees them as "new" again. Ledger must record the
  superseded-ness durably (separate ``_compaction_log`` table) so
  re-uploaded originals can be re-marked without re-ingesting their
  rows.
- **Bucket granularity**: date is the obvious default (keeps queries
  bounded by date range). Cross-day buckets defeat date-pruning.
- **Cross-schema compaction**: different ``in_*`` / ``out_*``
  columns from different tests would force ``union_by_name`` writes
  with mostly-null columns — defeats the size win. Likely
  within-schema only (group by test signature).
- **The view's ``filename`` column**: some queries probably depend
  on it for "which file did this row come from". Compaction breaks
  that — need to either preserve original filename as a per-row
  column at compaction time, or accept that ``filename`` becomes
  the compacted filename.
- **Conflict-free rewrite during ongoing test runs**: only compact
  files older than the grace window so streaming writes have
  finished.
- **Cluster awareness**: in multi-station deployments, who runs
  compaction? Single coordinator or per-station with leader
  election?

This is the right scaling answer for the ``measurements`` view at
10k+ runs. ``runs`` and ``steps`` perf is already solved by the
precomputed tables.

### Capability-aware station/test runnability inference

Today's catalog integration in discovery (`cli.py:342-358`) reads only
`entry.type` from a catalog entry to pick a default role name. The
catalog has rich capability data (signals / conditions / accuracy
bands per `MeasurementFunction`) that's never queried by the
runnability path.

The full chain that *should* close the loop:

```
test consumes fixture `dmm`
  → fixture wired by station_type "production_bench"
    → station_type declares it needs role `dmm` with type DMM
      → catalog defines: "Keithley 34461A measures dc_voltage / dc_current"
        → discovery finds Keithley 34461A at GPIB::1
          → ✓ this station can run that test
```

Build the inference layer on top of the schema landed in the
profile-binds-station_type+fixture work:

- Walk a test's used fixtures → derive instrument-role requirements.
- Walk station_type's declared roles → derive instrument-type
  requirements.
- Match against catalog capabilities (`signals.dc_voltage`,
  `conditions.range`, etc.).
- CLI: `testerkit check --test=<test_id>` returns "can this station run
  it" + missing-role explanations. Optionally `--all-stations` to
  list every station_type that could run the test.

**Why:** the data is all there (capability schema, station_type,
fixture station_types, catalog by manufacturer+model); the inference
just isn't wired. Closes the gap where an operator with a partial
bench can't tell which tests they can actually run today.

### StationType → StationConfig inheritance

Today a concrete `StationConfig` declaring `station_type:
production_bench` must still redeclare `type:` and `driver:` for
every instrument role — there's no inheritance from the
`StationType` template. Verbose for users with a fleet of
identically-typed benches.

Add inheritance: when `StationConfig.station_type` is set, instrument
`type:` and `driver:` come from the `StationType`'s `instruments:`
dict; the concrete YAML only carries `resource:` + per-instrument
overrides. Concrete station YAMLs shrink to:

```yaml
id: bench_07
name: Bench 7
station_type: production_bench
instruments:
  dmm:  {resource: GPIB::1::INSTR}    # type/driver inherited
  psu:  {resource: GPIB::2::INSTR}
  scope: {resource: GPIB::3::INSTR}
```

Pure ergonomics; doesn't change runtime behavior. Implementation:
extend the StationConfig YAML loader to merge `StationType.instruments`
into `StationConfig.instruments` when the type is loadable.

**Why:** "constrained first, open later" — the schema we shipped
requires duplicating type+driver per role, which is fine for one
bench but tedious for a fleet. Adopters with multi-bench setups
will hit this within a week of the multi-station plan landing.

### `testerkit plan --profile=X` — dry-run what a profile resolves to

Profiles declaratively override vectors, limits, markers/facets, and
addopts. Today the only way to see what a profile *actually does* to a
given test suite is to run it.

A `testerkit plan` subcommand would shell out to `pytest --collect-only`
under the given profile/station, then annotate each collected node
with:

- Vectors matrix (base vs profile override)
- Resolved limits per measurement label (base vs profile override,
  band match for condition-indexed limits)
- Active facets / spec / connections / markers
- Effective addopts

Implementation constraint: must **share** the plugin's resolution
helpers (`_resolve_entry`, `resolve_test_connections`, etc.), not fork them
— otherwise plan output drifts from actual runs.

**Why:** declarative config needs a companion "what does this
declarative config actually do" surface. Useful for CI triage, for
explaining a production run, and for catching profile/sidecar
mistakes before hitting hardware.

### Facet prompt fallback — `pytest` interactive on a TTY when facets are absent

Today, profile selection requires the operator to know which facet
flags to pass: `pytest --test-phase=production --part=tps54302`.
Forget one and you get a `UsageError` listing the available facet
combinations — workable for a developer, friction for a lab tech.

`required_inputs` (`src/testerkit/execution/profiles.py:422-470`) already
solves the same problem for things like `serial_number`: at session
start, walk the declared keys and resolve each via a three-step chain:

1. CLI flag `--<key>`
2. Env var `TESTERKIT_<KEY>`
3. Operator prompt via `testerkit.prompts.ask(PromptConfig)` — respects
   `TESTERKIT_AUTO_CONFIRM=1`, custom handlers, TTY
   fall-through; raises `ProfileError` if it can't resolve.

Extend the same chain to **facets**: the auto-registered
`--<facet>` flags (`hooks.py:450-458`) already gate step 1; add env
var lookup (`TESTERKIT_TEST_PHASE`, `TESTERKIT_PART`, …) as step 2; then
prompt the operator with the union of declared values across the
profile catalog as the choice list as step 3. Only invoke the prompt
when no flag and no env var supplied a value — CI runs and explicit
invocations stay headless.

Conflict detection (`profiles.py:262-271`) already handles
`--test-profile=<name>` + facet flags that disagree; this change
doesn't touch it.

**Out of scope:**
- A `testerkit run` subcommand. Pytest IS the test-execution interface;
  the existing `testerkit` subcommands (`runs`, `show`, `serve`,
  `discover`, `mcp`) are all observability / infrastructure. Adding
  the fallback inside the pytest invocation keeps the model coherent.
- Changing the way profiles are written or facets declared.

**Why:** the lab-tech path shouldn't require remembering which facet
keys are mandatory for a given project. The prompt machinery already
exists for `required_inputs`; reusing it for facets is a small
extension that closes the friction without introducing a new CLI
surface.

### Split into `pytest-testerkit` + `testerkit` (monorepo, two wheels)

Today `testerkit` bundles CLI + platform + pytest plugin + UI + MCP
+ all deps (NiceGUI, FastAPI, uvicorn, duckdb, …). Users who only
want pytest integration pull in the full surface.

Split into:

- **`pytest-testerkit`** — thin plugin wheel. `pytest_generate_tests`,
  marker registration, `context` / `verify` / `logger` / `spec` /
  `limits` fixtures, sidecar parsing. Depends on `testerkit`.
- **`testerkit`** — CLI, config/store, instruments, results/parquet,
  limits/derivation, models. Server + MCP gated as `[server]` /
  `[mcp]` extras.

Layout: `packages/pytest-testerkit/` + `packages/testerkit/` under a
uv workspace. Shared tests stay at repo root (or split per-package
for independent CI). Watch for circular imports — models
(`TestConfig`, `SpecContext`, `Limit`, `PartCharacteristic`) must
live in `testerkit`; the plugin is strictly a consumer.

Two steps — low-risk first:

1. Move UI/MCP/server deps into extras on the current single wheel
   (`testerkit[server]`, `testerkit[mcp]`). Captures ~80% of the
   install-weight benefit.
2. Carve `pytest-testerkit` into its own wheel under the workspace.

**Why:** "platform, not framework" story — pytest is one consumer of
the platform, not the platform itself. Matches the
`pytest-django` / `pytest-asyncio` convention. Cheaper pre-1.0 than
after users pin transitive deps.

### CLI fallback for operator prompts (multi-UUT aware)

When running without the UI/server, operator prompts (e.g. "insert
UUT", "press button X", "verify LED is green") should fall back to
**terminal prompts** rather than being no-ops or silently blocking on
a UI that isn't running.

Multi-UUT scenarios require context in the prompt: the prompt must
identify **which UUT** ("UUT-2 of 4: insert board into socket B") so
the operator doesn't act on the wrong unit. Resolution path:

- Single source of truth for the prompt API — one `request_input()`
  surface that dispatches to UI (when the server is running) or CLI
  (when it isn't).
- CLI renderer shows the active UUT slot / serial / position from the
  current run manifest.
- Non-interactive mode (CI, `--yes`, `--no-prompt`) returns a default
  or fails loudly — never blocks silently.

**Why:** the bench-user / lab-tech path without the UI is
first-class; operator prompts shouldn't require running `testerkit
serve`. Terminal is a perfectly good UI for one-operator-one-bench.

### Alternate runner wrappers — OpenHTF, unittest, Robot

The two-wheel split (above) carves pytest integration into
`pytest-testerkit`. The same pattern extends to other test runners —
each one becomes a thin wrapper that consumes `testerkit` core:

- **`openhtf-testerkit`** — OpenHTF phase/plug wrapper. Primary
  migration path for existing OpenHTF suites. Phases call into the
  same `verify` / `logger` / `spec` surface; results land in the
  same parquet store.
- **`testerkit-unittest`** — unittest `TestCase` mixin (`TesterKitTestCase`)
  that exposes `self.verify(...)` / `self.logger.measure(...)`.
  For shops already on unittest who don't want to adopt pytest.
- **`testerkit-robot`** — Robot Framework library that wraps the same
  verbs as keywords.

All three depend on `testerkit`, share config/store/instruments/
results, and produce identical parquet rows. Differences are surface
only — how the test author declares a step and how the runner
dispatches it. Different entrypoints, same platform.

**Why:** reinforces the "platform, not framework" story. Existing
investments in OpenHTF / unittest / Robot shouldn't force a full
rewrite to benefit from TesterKit's config system, instrument layer,
and results store. Each wrapper is a week or two of work once the
two-wheel split lands.

### Switching: any switch, any vendor, by route

**Goal (owner 2026-12-23):** "We'll need all switch types eventually", from different vendors, "in a
route-based fashion (something we design towards in our auto-connections already)". You say what should
be connected; TesterKit finds and closes the path.

**What already points that way:**

- A test asks for a pin or a connection, never for a relay. The connection's `route:` is closed on first
  use and opened afterwards, so changing the switch does not change the test.
- Any vendor's switch works through a driver with three methods: `close_channels`, `open_channels` and
  `open_all`. Channel names are the driver's own.
- Channels are reserved while closed, conflicts are refused, and channels left closed by a crashed run
  are opened.

**Missing:**

- A route is written by hand, as one switch role and a list of channel names in free text (`["r0c0"]`).
- No file says what a switch contains, so a wrong channel is found only when the switch is driven, a
  route cannot be worked out or checked before a run, and System Designer can draw only a labelled box.
- One route cannot go through two switches, such as a multiplexer into a matrix.
- Nothing prevents two routes that would join two outputs (the check deferred in Y27 and Y86).

**To design:**

1. **What a switch is**, in its instrument definition: its terminals and which can be joined. One form for
   single relays, changeover relays, multiplexers, matrices, RF switches and relays built into a fixture.
2. **What is permanently wired** between switches, instruments and the fixture, so a path can cross
   several switches from different vendors.
3. **Routes by endpoints:** state the pin and the instrument terminal and let TesterKit find the path.
   A route written by hand stays possible, and existing `route:` entries keep working.
4. **Checks before power:** the path exists, is free, and joins no two outputs; forbidden combinations can
   be declared. The same checks serve `testerkit validate`, the editors and the run.
5. **What is recorded:** the path that was used, for traceability.

**Prior art:** NI Switch Executive (a virtual device made of switch modules, channel aliases, hardwires,
buses, exclusions, routes and route groups); the IVI switch class (`Connect` two channels and the driver
finds the path; `CanConnect` tells "no such path" from "in use" and from "would join two sources");
Pickering Switch Path Manager (list the modules, how they are interconnected and the endpoints, then
route; it refuses a route that would short) and Test System Architect (how it draws them). Not confirmed:
how well Switch Executive mixes vendors in practice.

Related: the config editors, `docs/_internal/explorations/config-editors.md`.

### Sequences for fine-grained execution control

Profiles (config overlay) and pytest classes (test grouping) cover
v1's "validate part X" use case. What they don't cover:
operator-pickable, ordered bundles with step-level dependencies —
"run smoke, then load only if smoke passed, with a dialog before
load." Today the curriculum has zero examples that need this; v1
ships without sequences and the existing `TestSequenceConfig` + UI
get deleted on `experiment/pytest-native-sequences` rather than
maintained as dead code.

If real factory-line demand emerges post-v1, design a minimal
sequence model that translates straight to pytest primitives:

- `tests:` list (test IDs / class IDs) → pytest argument order
- `markers:` filter expression → `-m "<expr>"`
- `steps[].depends_on:` → `pytest-dependency` semantics injected at
  collection time
- `abort_on_failure:` → `-x`

That's the whole shape — about 80% smaller than the deleted
`TestSequenceConfig`. Operator UI lists sequences by `id` /
`description`; picking one runs the translated pytest invocation
under the active profile.

**Why:** profile and sequence are orthogonal axes — profile is the
config lens, sequence is the execution plan. Same profile (config
for part X) supports multiple sequences (smoke / full /
characterization) without duplicating limits or mocks. Worth
rebuilding when there's a real operator-bundle requirement; not
worth carrying dead model surface in the meantime.

**New driver — run identity for "Latest" (2026-09-26).** Beyond
execution control, a sequence is what a run *is a run of*. The
Measurements "Latest" view means: per UUT, the newest run of a given
sequence within a stage (`test_phase`), and within that run the last
attempt of each step+vector. Without a sequence identity on runs, the
cloud collapses per measurement point across all of a serial's runs —
a patchwork (step 1 from a full run, step 3 from a partial re-run) that
also can't be bounded by date, so it doesn't scale. Open questions for
the design:

- **Model:** one definition (a profile already carries config + test
  selection via `runner.markexpr`/`keyword`/`addopts`, and `extends`
  gives baselines — a sequence would add only order, `depends_on` and
  gates), or a sequence entity that references a profile? Profiles are
  already selected by facets (`test_phase`, `part`), so "orthogonal
  axes" above may be weaker than it reads.
- **Run identity:** `(uut_serial, test_phase, sequence)`, plus a
  revision/fingerprint of the definition — what counts as the "same"
  test after the definition changes?
- **Decidable now:** stamp the active profile/sequence name (later its
  fingerprint) on `RUN_ROW_SCHEMA` rows at write time. It's already
  captured in run metadata (`build_run_metadata` → `"profile"`) but not
  persisted on the rows the cloud queries.

Interim (cloud serving, until this lands): "Latest" = newest per
`(serial, test_phase, step, vector, measurement)` within the queried
date range — never mixes stages, stays bounded. See testerkit-server
`docs/46-serving-data-reduction.md`.

### Runs daemon — record actual row_count in ``_ingested``

Surfaced (twice) by the design review on the runs DuckDB daemon:
``_runs_duckdb_daemon._mark_ingested`` hardcodes ``row_count=0`` in
its INSERT, so the ``_ingested`` table never carries the real
ingest size. The schema declares the column with ``DEFAULT 0``,
making this look like a placeholder waiting to be wired.

What needs to land:

- ``_mark_ingested`` accepts an explicit ``row_count: int = 0``
  kwarg.
- ``_bulk_insert_runs`` / ``_bulk_insert_measurements`` /
  ``_bulk_insert_steps`` return the count they inserted (DuckDB
  ``SELECT changes()``-style follow-up, or a ``RETURNING`` clause
  on the INSERT).
- Per-file fallback in ``_index_parquet_file`` /
  ``_index_steps_file`` likewise returns its row count.
- Call sites pass the count through to ``_mark_ingested``.

Useful for ingest-progress monitoring + per-file diagnostics
(``testerkit data status`` could surface "indexed N rows from
``<file>``"). Doesn't gate any current functionality; safe to
defer.

### Daemon ingest — harden quarantine against stale/malformed parquets

Two options, either or both:

**Schema pre-validation** — before attempting the SQL ``INSERT INTO
runs_persisted BY NAME … SELECT … FROM read_parquet(…)``, sniff the
parquet's column list via pyarrow. If a required column is missing,
quarantine immediately (no SQL attempt, no ``BinderException`` in
the log). Keeps the daemon log clean and avoids burning a write
transaction on known-bad files.

**Move-aside quarantine** — once a file is quarantined, move it to a
``_quarantine/`` sibling directory so the disk-glob sweep never
picks it up again. Eliminates (mtime, size) ledger churn for files
that keep appearing in the scan even after they're quarantined.
Currently quarantined files that change on disk (different mtime /
size) are re-attempted correctly; move-aside trades that
re-attempt capability for a cleaner sweep. Appropriate if
quarantined files are expected to be genuinely dead.

Background: the ingest sweep now correctly skips files already in
``_ingested`` at the same (mtime, size) regardless of status, so
re-ingest loops are already fixed. These are hardening options, not
correctness fixes.

### Exporter access to row-level cascade outcomes

Surfaced by the Phase 6a.4 design review: ``MeasurementRow`` and
``MEASUREMENT_SCHEMA`` carry ``step_outcome`` / ``vector_outcome``
/ ``run_outcome`` (cascade rollups added in Phase 6a.2), but the
event-driven exporters (``EventSubscriber`` subclasses for CSV /
JSON / HDF5 / TDMS / MDF4 / STDF) consume the raw
``MeasurementRecorded`` event stream and don't see those rolled-up
columns directly. They reconstruct step outcome from
``StepEnded.outcome`` (which works for executed steps) but have
no equivalent for vector or run outcomes — they recover those
from ``RunEnded`` and from each measurement individually.

What needs to land:

- Either a thin adapter that materialises a ``MeasurementRow``
  from each ``MeasurementRecorded`` event (using cached
  ``StepEnded`` / ``RunEnded`` for cascade fields), then exposes
  it to the subscriber lifecycle, OR
- A ``MeasurementRecorded`` event-level extension that stamps
  ``step_outcome`` / ``vector_outcome`` / ``run_outcome`` at emit
  time so subscribers see them inline. This requires resolving
  the ordering: vector and run outcomes aren't known at the time
  of measurement emission, only at vector / run end.

The ``replay_to_subscriber`` path in ``data/subscribers/replay.py``
is where this would naturally land for post-hoc replay; the live
path needs the cascade backfill.

### Array channel empty-result schema

`channels/models.py:ARRAY_SCHEMA` is restored after being flagged
"dead" in Phase 6a.3. ``ChannelStore.query()`` falls back to
``SCALAR_SCHEMA`` when no writer schema is available (channel
registered but unwritten, or session filter excludes the live
writer). For array-type channels (waveforms, sample blocks), this
forces empty results into scalar shape — the consumer reading zero
rows still gets a mismatched schema header.

What needs to land: ``query()`` should branch on
``ChannelDescriptor.data_type`` (which is recorded at registration
time) and pick ``ARRAY_SCHEMA`` for array channels' empty fallback.
Currently low-impact (zero rows = no observable bug) but cheap to fix
when next in the channels store.

### SpecQualifier matching — capability scoring honors `qualifier`

The ``SpecQualifier`` enum (``guaranteed`` / ``typical`` /
``nominal`` / ``supplemental``) and the ``qualifier:`` field on
``SpecBand`` / ``Signal`` / ``Attribute`` (``models/capability.py``)
are restored after being flagged "dead" in Phase 6b.1. Industry-
standard datasheet semantic (Keysight / Keithley / Rohde-Schwarz):
distinguishes warranted specs (must be met, guardbanded) from
typical-only specs (informational, not warranted).

What needs to land: capability matching at session start should
honor this. When checking whether an instrument's ``signals[v].range``
covers a part's required range, treat ``guaranteed`` qualifiers
as warranted (must satisfy with margin) and ``typical`` qualifiers
as advisory (warn but don't block). The matcher in
``testerkit.matching`` ignores ``qualifier`` today; when a station has
only typical-spec instruments for a critical signal, we should
surface that.

Tied into: capability-aware station/test runnability inference
(separate Backlog item above).

### Limit resolution: expression / lookup / step / callable strategies

> **2026-11-21 (Y81, `docs/_internal/explorations/sequences-and-yaml.md`):** `lookup` and
> `steps` are retired — bands (Y34) express both. `callable` is wired. What remains here is
> **`expr`** (formula limits, e.g. `high = 0.01 * vin`): needs a safe evaluator and
> evaluation rules; build only when a real use appears.

`MeasurementLimitConfig` (``models/test_config.py``) declares
fields ``expr: str``, ``tolerance_pct``, ``tolerance_abs``,
``lookup: LimitLookupConfig | None``, ``steps: LimitStepConfig | None``,
and ``callable: str``, but only the direct ``low``/``high``/
``nominal``/``characteristic`` resolution paths are wired through
``execution/verify`` and the limit resolver. The Phase 6b.1 audit
correctly removed the ``LimitExprConfig`` and ``LimitCallableConfig``
sub-models because their fields were already flat on the parent —
but the *features* themselves are unwired:

- **expr-based limits** — ``output_voltage: {expr: "0.66 *
  vector.input_voltage", tolerance_pct: 5}``. Resolver evaluates
  the expression against the active vector params, applies
  tolerance to derive low/high.
- **lookup-table limits** — ``LimitLookupConfig`` (kept) typed
  with ``key: str`` and ``table: dict[str, Limit]``. Resolver
  picks the table entry whose key matches the active vector
  param. Unused today.
- **step-function limits** — ``LimitStepConfig`` (kept) with
  ``param`` and ``ranges: list[{below: X, limit: {...}}]``.
  Resolver picks the first range whose ``below`` exceeds the
  param. Unused today.
- **callable-based limits** — ``callable: "myproject.limits.x"``
  — dotted path to a Python function returning a ``Limit``.
  Unused today.

What needs to land: extend ``execution.verify._resolve_measurement_limit``
to honor each shape, with sensible precedence (direct > char-derived
> expr/lookup/step/callable > fallback). Each shape has a real
test-engineering use case (load-curve specs, temperature-derated
limits, formula-driven limits) — they're not aspirational, just
not built yet.

### What-if limit analysis — retune limits across history for yield (v0.3.0 analytics)

A differentiating analytics surface: take an existing measurement and apply
*hypothetical* limits to its full historical value distribution, then report the
resulting yield (% pass) — so a test engineer can tune a limit against real data
*before* committing it, and see exactly how much yield a tighter/looser bound buys
or costs.

- **Input:** a measurement (by name / characteristic) + candidate limit(s)
  (low/high/nominal/comparator), optionally scoped by conditions (DUT / product /
  station / date, or input-vector values).
- **Output:** pass-rate over the matched historical values under the candidate
  limits vs the current limits — a before/after **yield delta**, ideally with the
  value distribution and where the proposed bounds cut.
- **Extension:** sweep a limit across a range → plot **yield-vs-limit** (find the
  knee / the bound that hits a target yield); Cpk under the candidate limits.

Why it's differentiating: limit-setting is usually a matter of engineering judgment;
this adds a data-driven "what does this limit do to my yield?" loop on top of that,
answered from history. No mainstream HW-test stack offers it as a first-class loop.

Enabled by the runs redesign: measurements are long-form with the raw typed
``measurement_value``, and conditions are queryable via the EAV — so re-evaluating
arbitrary limits across the historical value set is a scan + comparison, no re-run.
Current limits live in config (``MeasurementLimitConfig``), so "current vs candidate"
is a clean diff.

### Consumer-side ref materialization (waveform viewing)

Surfaced by the Phase 6a.2 `data/backends/` design review: the
write path saves large observations (Waveform / ndarray / bytes /
Pydantic models) to `_ref/` sidecar files and stores
``file://_ref/abc.npz`` strings in parquet's ``out_*`` columns.
The deref path is now wired: the API (`GET /api/runs/{run_id}/ref`), the
`artifact_viewer` UI component, and MCP all call
`parquet.py:load_ref` (the `channel://` / `file://` URI dispatcher) →
`load_file` (npz → `Waveform`, npy → ndarray, json → dict/Pydantic, …).

Remaining gaps (re-scoped 2026-06):

- **Reports**: HTML/PDF still embed the literal ref string instead of a
  rendered waveform plot.
- **CLI**: `testerkit show <run> --waveform <name>` round-trip through
  `load_ref`.
- **RunView eager-vs-lazy**: decide whether run-detail materializes
  waveforms inline or on demand.

### Prompt images (ImageDialog) — after 0.7.0

Y218 (111): prompt images (Y218 (108)-(110)) move to after 0.7.0; 0.7.0 ships the event-log
prompt relay text-only (`DialogOpened` carries no image). The old HTTP dialog queue and its
`ImageDialog` are gone, so there is nothing to port. Prompt images are designed as the first use of
the content-addressed store in the files store (see Later): a project-wide content folder touches
the session-scoped files store (URI form, catalog and index, read routes, the Files page, cloud).

### `response_model=` coverage on FastAPI endpoints

Surfaced by the Phase 6c.1 `api/` design review: only one endpoint
(`GET /api/runs/{run_id}`) declares `response_model=`. The other
~39 endpoints return either a typed Pydantic model (without telling
FastAPI what its schema is) or an ad-hoc dict envelope
(`{"runs": [...]}`, `{"run_id": ..., "status": "running"}`,
`{"data": ...}`).

Consequences:
- OpenAPI schema for these endpoints is opaque (no JSON schema for
  responses; clients can't generate types).
- No response validation at the HTTP boundary, so a regression in
  the underlying model can leak through unnoticed.
- Envelope shapes (`{"runs": [...]}`, `{"data": ...}`,
  `{"active_runs": [...], "count": N}`) are scattered conventions
  rather than declared contracts.

What needs to land:

- Define small response DTOs for each envelope shape (likely 5-10
  in `api/schemas.py`: `ListRunsResponse`, `StartRunResponse`,
  `ListEventsResponse`, `MetricsResponse[T]`, etc.).
- Add `response_model=` to every endpoint.
- Pick a convention for collection wrappers (`{"X": [...]}` vs
  `{"data": [...]}` vs unwrapped list) and apply it uniformly.

Decision points: do we keep dict envelopes for backward-compat with
existing clients, or normalize? Is a generic `Response[T]` wrapper
worth the type gymnastics? Coordinate with the MCP-tool / HTTP-API
parity rule (CLAUDE.md) so both layers expose the same shapes.

### Artifact viewer — TDMS plot

The preview grid is built (a card per file, grouped by step, read when
scrolled to). Left: a `.tdms` file is a download only. It should open as a
plot of its channels, picked from a list, with a small curve on its card.

### Artifact viewer — thumbnails kept, not recalculated

A card's preview is worked out each time a page shows it. A stored file
never changes, so its thumbnail could be made once, the first time a card
is seen, and kept beside the file; making it at save time would slow the
test. Open: where the thumbnail of a channel capture is kept.

### Uncommitted changes saved with a run — after 0.8.0

A run saves the commit and, with uncommitted changes, the `-dirty` mark. It
saves the settings it used, but not changed test code. Planned: the run also
saves the changes since that commit as `uncommitted.diff`, beside
`run_config.json`, so the commit and the diff give back the files that ran.
No file when everything is committed. Weights & Biases, MLflow and ClearML
save the diff in the same way. It only adds a file: older runs stay readable,
and a page says that their changes were not saved.

To work out: the full text of test files never added to git, a diff for each
submodule, passwords removed as in the saved settings, and a size limit.

### Operator-UI store browser — Sessions + Artifacts pages

The first cut shipped Events + Channels under "DATA STORES" in the
sidebar (poll-and-refresh tables, click-through detail). The
remaining surfaces:

- **Sessions page** — drill into a session and see all sibling slot
  runs at once (multi-UUT view). Today subsumed by the events
  ``session_id`` filter, but a dedicated page makes the multi-slot
  cohort obvious.
- **Artifacts page** — search across every ref ever written, group
  by run / output key / MIME type. Reuses the artifact-viewer
  dialog. Needs cheap MIME detection for `.bin` refs (covered by
  the inline-previews entry above).

Decision points: server-side pagination for stores that grow
unbounded (events especially). What's the right cross-store search
syntax — DuckDB SQL via a console, or facet filters? Coordinate
with the existing Yield Analytics page so we don't duplicate.

### Transports — read side (download / fetch / replay)

The ``Transport`` abstraction (``data/transports/``) currently
handles **upload only**: parquet / event files / refs are flushed to
S3 / GCS / Azure / SFTP / HTTP via background workers. There's no
counterpart for **reading back** — `testerkit serve` and the analytics
layer can only see what's on the local disk.

What needs to land:

- A ``Transport.fetch(remote_path) -> bytes`` (or ``open()`` /
  ``stream()``) sibling to the upload path. Must compose with the
  existing per-backend auth.
- A ``RemoteResultsBackend`` or equivalent that proxies
  ``ParquetBackend`` reads through a transport. Cache locally so
  repeat queries don't pay the round-trip.
- API parity: ``/api/runs/{id}/ref?uri=s3://bucket/run123/...`` should
  work the same as the local-file path. The endpoint dispatches on
  URI scheme.
- Sync helper: ``testerkit pull <run_id>`` to fetch a remote run into
  the local results dir for offline analysis.

Decision points: do we cache full files locally on first read, or
stream byte-ranges? How do we surface remote runs in the UI without
materializing them all (lazy entries with a "fetch" button)? Does
this share machinery with the upload-queue worker (one queue, two
directions) or run separately?

### Live updates on Events and Channels store-browser pages

The first cut of the Events / Channels browser is poll-and-refresh:
hit the page, scan the table, click Refresh to re-query. The
existing `/live/{run_id}` page already proves that live tailing
works (`EventStore.on_event` / `ChannelStore.on_channel` +
`ui_subscribe` thread-safe bridge in
``ui/shared/event_binding.py``), it just isn't wired into the
browse pages yet.

What needs to land:

- **Events page** — toggle to start a live subscription with the
  current filters as the catch-up + ongoing filter. New events
  prepend to the table; pause toggle stops the firehose. Subscription
  closes on page navigation.
- **Channel detail page** — when viewing a channel, the chart and
  table auto-extend with new samples as the test that's writing them
  runs. The most important UX: **watching a waveform fill in
  during capture** without manual refresh.
- **Cross-process delivery** — `EventStore.on_event` already does
  500ms-poll fallback for cross-process; `ChannelStore.on_channel`
  doesn't yet have a cross-process path, so the live-channel chart
  needs a Flight subscription on the channel daemon (the daemon
  already serves Flight; the client side is the missing piece).

Decision points: throttle / batch updates so a 10kHz channel doesn't
flood the websocket? Coalesce by Nth sample before pushing to the
chart's `appendData` call. Subscription lifecycle when the page
unmounts — do we reuse the existing `event_binding` cleanup pattern
or extend it for Flight subscriptions?

**Update (2026-06 branch work):** the **channel detail page** sub-bullet
shipped — live tail via a page-level deque + `ui.timer` + `LiveBadge`,
with a cross-process Flight subscription on the channel daemon
(`ui/pages/channels/detail.py`). Remaining open scope: the **Events
page** live-subscription toggle (no live wiring today) and the
**`/channels` list page** live-status column (deferred item below;
2s poll-refresh only, no lifecycle column).

### Parametric measurement viewer — follow-ups

The thin slice (`/explore` page, `MetricsStore.parametric()`,
schema-driven dropdowns, URL state, scatter / line / bar /
histogram) shipped 2026-05-02. Outstanding work:

- **Range filters and facet pickers.** Today filters are a JSON
  textarea — equality only. Add dedicated `since`/`until` inputs and
  multi-select pickers for `station_id` / `part_id` / `test_phase`
  / `outcome` so the common filters don't require typing JSON.
- **Derived metrics for Y.** Pure column queries today — no yield
  rate, Cpk per group, or sigma. Decide where these live: keep them
  in `analysis/metrics_store.py` alongside the hardcoded queries, or
  carve out `analysis/metrics/` with one module per derived metric.
- **HTTP / MCP symmetry.** No `/api/parametric` endpoint or MCP tool
  yet. The MetricsStore method is in place; just needs the wrappers.
- **Row caps and decimation.** Hard `limit=5000` cap on raw
  scatter / line. LTTB-decimate large series before sending to the
  chart so 50k-point queries don't lock the browser.
- **Per-test grounding.** Today the user picks Y/X over all silver
  rows. For the "test selector" use case (filter to one test or one
  measurement name) we already have `measurement_name` as a filter
  column — but a dedicated dropdown would be more discoverable.

---

## In progress

_None._

---

## Completed

### Channel/file tuning consolidation — per-store data options — 2026-06-16

The scattered channel/file durability + cadence knobs were consolidated into
per-store Pydantic options in `models/data_options.py` — `ChannelOptions`
(sink/writer flush rows + interval, push relay), `FileOptions` (frame relay),
`SessionOptions` (the liveness will), and a shared `StreamTuning` (`cadence`)
reused by both the channel and file checkpoint paths — all settable in
`testerkit.yaml` under `channels:` / `files:` / `session:` / `stream:`.
`StreamTuning` keeps its name ("stream" = the streaming activity, a verb),
and the cadence field is already `cadence` (the `checkpoint_cadence` rename
was considered and declined — redundant under the `stream:` block). Landed
across the streaming-unification Phase 2 work.

### Channel attribution — `instrument_role` / `resource` on the descriptor — 2026-06-16

`ChannelStore.write()` now accepts `instrument_role` / `resource` and
`instruments/observer.py` passes `self._role` / `self._resource` on every
channel write, so the channel descriptor carries "which instrument owns
this channel". The daemon serves the full descriptor from segment Arrow
schema metadata (`_registry.json` retired), and the producer hostname is
stamped on it — the analytics / UI read path attributes channels to
instruments via `channels()` rather than a side file. Key commit
`e8f7742` (daemon serves descriptors; #231); hostname `b43ea50`; write-path
wiring `46a109c`.

### Unified per-run parquet — 2026-05-07

One parquet per run replaces the prior `{run}.parquet` +
`{run}_steps.parquet` sidecar pair. A single denormalized
`RUN_ROW_SCHEMA` carries both row kinds:

- **Measurement rows** — `measurement_name IS NOT NULL`, full step
  + vector context denormalized.
- **Step-summary rows** — `measurement_name IS NULL`, one per
  `(step_path, vector_index)` for steps that recorded no
  measurements (containers, action steps, planned-but-unrun sweep
  vectors).

Per-vector identity becomes load-bearing: PK is
`(run_id, step_path, vector_index)` across the unified file. The
streaming subscriber and the batch `save_test_run` writer now share
the `build_step_summary_row` helper so a step row has identical
shape regardless of which path produced it.

Companion fixes:

- Events DB closes orphan runs — the 30s sweep emits
  `RunEnded(outcome=aborted)` to the events DB alongside the
  `_write_orphan_parquet` call, so abandoned runs drop out of
  `events_for_active_runs()` and don't accumulate as zombies.
  Test helpers stop hardcoding `pid=1` so the sweep can
  pid-liveness-check real test processes.
- Inflight measurements wired into the `measurements` view —
  `LiveRunsSubscriber` registers an `inflight_measurements` Arrow
  table from the `AccumulatorPool` snapshot; the `measurements`
  view is now `measurements_persisted UNION ALL inflight ...`,
  matching the `runs` / `steps` pattern. Live run detail pages
  see measurements appear as events arrive, not at run end.
- StepRow surfaces `inputs` / `outputs` in the run detail UI;
  unrun-vector entries from `build_step_manifest` make it into
  the parquet so partially-run sweeps account for every planned
  vector.

What this unblocks: parquet compaction (one file per run is the
right granularity for compaction), warehouse-style reads (single
file = single SELECT * FROM read_parquet), and per-run identity
in tooling (no more "which file holds the steps?" ambiguity).

### Parametric measurement viewer (thin slice) — 2026-05-02

`/explore` page for cross-run measurement comparison. Pick any
silver column for Y / X, optionally split by a categorical group,
toggle between scatter / line / bar / histogram. URL query string
holds all selections so the view is shareable by copy-paste.

What landed:

- `MetricsStore.parametric(y, x, filters, group_by, chart_type, bins,
  limit)` returns long-format `{x, y, group}` rows. Histogram bins
  server-side; bar aggregates AVG; scatter / line return raw rows
  capped at `limit`.
- `MetricsStore.describe_silver()` for schema introspection — the
  Y / X / group_by dropdowns are populated from real columns rather
  than a hardcoded list.
- Column identifiers are validated against `^[A-Za-z_][A-Za-z0-9_]*$`
  before going into SQL; filter values escape via `sql_escape`.
- Time-axis sniffing: `datetime`-typed X gets ECharts `type: time`,
  strings get `type: category`, numerics get `type: value`.

Sibling to `/events` / `/channels` (browse) and `/metrics` (canned
dashboards) — the freeform counterpart that lets an operator ask
"how does X track Y across runs" without writing SQL.

### Profiles bind station_type + fixture (test-phase wiring) — 2026-04-27

Profiles can now select `station_type` + `fixture`, closing the
"profile is a half-config" gap from before. Selecting
`--test-phase=production` sets limits, the required station-type,
AND the fixture in one flag — the operator no longer has to remember
a matching `--fixture-definition=...` per phase.

Schema additions (all optional, additive):

- `StationConfig.hostname: str | None` — auto-match key for
  `socket.gethostname()`. When set, the resolver picks the matching
  station before falling back to `ProjectConfig.default_station`.
- `StationConfig.station_type` (existing field) — promoted from
  advisory to load-bearing. Cross-checked at session start.
- `FixtureConfig.station_types: list[str]` — declares which
  station-type layouts the fixture can wire against.
- `ProfileConfig.station_type: str | None` — required station-type
  contract for the phase. Profile cascades merge it last-wins via
  `extends:`.
- `ProfileConfig.fixture: str | None` — fixture id; CLI `--fixture-definition`
  wins on conflict (warning emitted).

New `validate_station_against_type` (pure data check) +
`validate_phase_wiring` (raises `ProfileError` on mismatch, wrapped
as `pytest.UsageError` by the existing hook). Run-record stamps
already covered `station_type` and `fixture_id` (no `TestRun` schema
change needed).

Profile portability is preserved — profiles bind a *type*, never a
concrete station instance. Same `production` profile runs on any
bench whose `station_type` matches.

The `testerkit_connections(connections=[...])` narrowing mode stays a
niche escape hatch — fixtures + characteristics auto-derive
connections per phase via this work; the explicit narrowing mode is
for rare deliberate scoping.

Curriculum: `examples/07-profiles/` demonstrates all four bindings
(station type definition, station instance with type+hostname,
fixture compatibility, profile binding). Examples 01-04 untouched
(bringup tier doesn't need stations). 1489 tests pass.

### Runner-neutral logic extracted from plugin.py — 2026-04-26

Pulled the test-execution code that doesn't depend on pytest into a
new `testerkit.runner` package. The pytest plugin now delegates to it
through thin pytest-shaped adapters; `pytest-testerkit` as a separate
distribution depending on `testerkit` is one rename + entry-point
edit away. OpenHTF / Robot / unittest wrappers consume the same
shared modules.

New modules under `testerkit.runner`:

| Module | Surface |
|---|---|
| `markers` | `MarkerSpec`, `entry_to_marker_specs`, `normalize_inline_list_payload`, `enforce_no_inline_stacking`, `extract_specs_characteristic` |
| `sweeps` | `sweep_to_parametrize_args`, `parametrize_calls_for_entry`, `parametrize_call_rows`, `runner_marker_parametrize_calls` |
| `cascade` | `cascade_for(sidecar, profile, cls, func) → TestEntry`, `find_unmatched_profile_keys` |
| `audit` | `audit_traceability(logger, *, strict, spec_active)` |
| `metadata` | `build_run_metadata(...)` taking already-resolved inputs |
| `instrument_events` | `emit_instrument_events(logger, event_log, records)` |
| `outputs` | `make_transport_callback`, `find_format_transport_callback`, `create_subscriber`, `run_configured_outputs` |
| `mocks` | `install_mocks(by_target, *, resolve_fixture, register_cleanup, fixture_lookup_error)` |
| `retry` | `retry_policy_to_flaky_kwargs(RetryPolicy)` |

`plugin.py` shrinks from 2,777 → 2,353 lines (~15%). What's left is
the pytest contract: hooks, fixtures, `pytest.Item` / `metafunc` /
`request` adapters. None of it is pytest-CAN-be-removed; it's
pytest-IS-the-API.

Also killed `parse_retry_marker_kwargs` — it was a one-line wrapper
around `RetryPolicy.model_validate`. Pydantic owns YAML / kwargs
validation; helper functions that re-implement it are dead weight.

**Followups (separate Backlog entries):**
- Rename `testerkit.pytest_plugin` → `testerkit.pytest_plugin` (clearer
  it's the pytest adapter; touches ~20 references).
- Concrete `pytest-testerkit` package split — entry-point + wheel
  packaging only; the code is already organized.
- First non-pytest runner wrapper (OpenHTF preferred) to validate the
  `testerkit.runner` interface against a second consumer.

### YAML schema generalization — flat marker scope, typed sub-models — 2026-04-26

Sidecar / profile / per-test entries now share one flat shape.
`SidecarConfig`, `ProfileConfig`, and `TestEntry` are all the same
marker-scope model: TesterKit marker fields (`limits`, `sweeps`, `mocks`,
`specs`, `connections`, `retry`, `prompts`) live directly at each
entry's root, alongside the reserved `runner:` and `tests:` keys.
Reserved keys are the only namespacing; everything else is a TesterKit
marker name with a typed Pydantic sub-model.

```yaml
# tests/test_rail.yaml
limits:
  v_rail: {low: 3.2, high: 3.4, units: V}
sweeps:
  - {vin: [3.3, 5.0]}
runner:
  markers:
    - flaky: {reruns: 2}

tests:
  TestRails:
    limits:
      i_idle: {low: 0.0, high: 0.1, units: A}
    tests:
      test_strict:
        limits:
          v_rail: {low: 3.25, high: 3.35}
```

**Typed end-to-end.** Every TesterKit-marker field is a Pydantic model
(`MeasurementLimitConfig`, `SweepEntry` with zip-coherence validator,
`MockEntry` with target shape validator, `ConnectionsBinding`,
`RetryPolicy`, `PromptConfig`). Pydantic validates at YAML load —
typos and type errors fail with structured messages before any test
runs. The hand-rolled parsers (`parse_limits_block`, `_LimitRef`,
`_PolicyLimit`, `_BandSet`, etc.) are gone; one resolver
(`resolve_limit`) walks the typed model directly.

**Catch-all bands.** `MeasurementLimitConfig.bands: list[Self]` makes
the model recursive: every band is itself a `MeasurementLimitConfig`
with its own `when:`. The parent (siblings to `bands:`) acts as the
catch-all when no band matches, by design of the type — no
`{when: {}}` workaround needed.

**Flat `runner:` block.** One runner per session means one schema
validates the whole runner block. `PytestRunner` (Pydantic,
`extra="forbid"`) catches `addopst:`-style typos at session start.
Ecosystem markers go under `runner.markers:` per scope.

**No-stacking enforcement.** Multiple `@pytest.mark.testerkit_X(...)`
decorators on one function raise `pytest.UsageError`. Multi-axis
goes in the single payload list; `parametrize` is the explicit
exception via `runner.markers`.

All 1496 tests pass; all 7 example chapters pass end-to-end. Inline
`@pytest.mark.testerkit_X` syntax unchanged in user code; YAML drops the
prefix because the entry's root is already TesterKit-scoped. Pre-release,
no shims.

JSON Schema falls out of every model (`Model.model_json_schema()`),
ready for VS Code autocomplete via the Red Hat YAML extension once
schema-export is wired into `testerkit init`.

**Followups:**
- Schema export → `.vscode/settings.json` for autocomplete in user
  projects (small, deferred).
- Lift runner-neutral logic out of `plugin.py` (separate Backlog
  entry; this PR was the prerequisite).
- Align runtime vocabulary to industry — `spec_*` → `characteristic_*`
  rename (separate Backlog entry; touches parquet schema, exporters,
  every measurement query).
