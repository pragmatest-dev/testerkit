# Sequences + YAML hand-editing sweep — design diary

Branch: `design/sequences-and-yaml-sweep`. Tracks ROADMAP § "Sequences for
fine-grained execution control" and TASKS #1 (YAML config audit).

Research (claim-checked by separate reviewer agents; scratch, gitignored, in
the main checkout's `.tmp/yaml-sweep/`): `sequences.md` +
`sequences-review.md`, `inventory.md` + `inventory-review.md`,
`baseline-claims-review.md`.

> **Superseded as the statement of the design (2026-11-16):** read
> [`config-design.md`](config-design.md). This file is the history log; its
> "Working model" and "Open questions" sections are out of date, and some
> decision rows were later revised (see that page's retirement table).

## Owner decisions

| # | Date | Decision |
|---|---|---|
| S1 | 2026-10-12 | Tests are loose and reusable: one test can appear in many product sequences, and repo organization varies (tests may live in a shared library). |
| S2 | 2026-10-12 | TestStand model: a sequence stores the config for its **step instances**. The same test in two sequences is two step instances, each with its own config. |
| S3 | 2026-10-12 | Profiles update cases on top of the sequence's step-instance config (the Property Loader role). |

| Y1 | 2026-10-13 | The YAML simplicity sweep is timely — it is the core of making TesterKit AI- and human-friendly. |

| Y2 | 2026-10-13 | Simple first, scale progressively: advanced forms stay supported, but the simplest form is the default and complexity is opt-in when warranted. Applied to rule 1: advanced limit forms (`expr`, `lookup`, `steps`, `callable`) are kept and wired, not removed. |

| Y3 | 2026-10-13 | Keep `sweeps`. It is the definition (layers of loops and combinatorial values, as in a parametric sweep); vectors are the expanded array. Not vocabulary drift — define both in the docs. Drops the `sweeps` → `vectors` alias proposal. |

| Y4 | 2026-10-14 | Spec schema = best of both worlds (TesterKit characteristics/specs + the friend's hand-written format); it reaches product (parts) and instrument (catalog/assets/stations) files. Full audit + written schema proposals requested for the morning. |
| Y6 | 2026-11-14 | Sweep semantics stay as built: keys in the **same layer iterate together** (paired, equal lengths); **separate layers are combinatorial** (nested loops). No `zip:` key, no one-key-per-layer rule — retires Fable decision 11. Fix is docs only (`reference/configuration.md:289` "cross-products" comment; `markers.md` unequal-length "OK" example), plus a validator error naming both lengths when a same-layer list mismatches. |
| Y8 | 2026-11-14 | `requires:` also pulls in: selecting step X (e.g. `-k`, UI "run X") also runs every step X requires, transitively, in sequence order. Not only "skip X if Y failed". Details (same-run only? profile `skip` on a required step?) open. |
| Y9 | 2026-11-14 | Machine-local settings (A4): two git-ignored files split by subject, each key in exactly one. Global `~/.testerkit/config.yaml` = machine facts (which station this PC is, server URL, fallback data location). Project `.testerkit/local.yaml` = checkout facts (non-discoverable per-role addresses, `data_dir` override). Neither may change a verdict; session-start banner lists overrides. Committed config stays at the root. Owner: "just do something, tweak later". |
| Y10 | 2026-11-14 | Owner: "I don't love encoding important information into file names." Working rule: behaviour-changing information lives in file content; a filename/folder may carry only what fails loudly when wrong (id → broken references; kind folder → schema error). Applied: profile scope moves from `profiles/<sequence>/` folders to a `sequences: [...]` key (C2); kind stays by folder, not suffix (A6). |
| Y11 | 2026-11-15 | **Code markers and config stay representable the same way** (owner core rule, restated after the coordinator proposed a new `{start, stop, count}` range shape and wrongly said ranges weren't built). Ranges already exist with parity: `from testerkit import linspace, arange, logspace, geomspace, repeat` inline ↔ `{linspace: [start, stop, num]}` etc. in any YAML (`expand.py`, `store.py` `expand_ranges`, documented in `how-to/execution/vector-expansion.md`). Sequence steps use the same generators; no new range shape. **Generators (owner 2026-11-15, after Fable's test-engineer review `.tmp/yaml-sweep/fable-sweep-generators.md`):** three generators, identical in Python and YAML, arguments always named. `linear(start, stop, step=|count=)` — exactly one of `step`/`count`, keyword-only; both ends always included; a step that doesn't land exactly on stop is a load-time error naming fixes; direction from start/stop (step is a positive size); `count` ≥ 2 = total values incl. both ends. `logarithmic(start, stop, count=)` — real values (never exponents), both > 0, both ends included; `per_decade:` only if a real sweep needs it. `repeat(value, count)`. Arithmetic in decimal from the typed values (no float drift, no tolerance). `count`, not `points` (vectors-not-points rule) or `num`. **Removed:** `linspace`, `arange`, `logspace`, `geomspace`, YAML `range`, positional-list YAML, and `"start:stop:step"` strings (`utils/ranges.py`/`execution/vectors.py`, retire after usage trace); old names error with a pointer to the replacement. Numpy stays usable inline (any list is a sweep value). Follow-ups: generator mappings in the sweep-value JSON Schema (E1); `vector-expansion.md` stops saying "points"; re-open ni.com sources before quoting. Five current-code bugs reproduced 2026-11-15 (arange including stop, string overshoot/undershoot, `logspace(10, 1e6, 6)` → inf, linspace float drift). Supersedes the earlier same-day Y11 generator wording; the positional-list form (`{linspace: [a, b, n]}`) is removed (no users). Each generator gets a schema with required typed keys, derived from the `expand.py` signatures. Sweep syntax stays the flat list of layers. Retracted: the earlier Y11 text (inclusive `{start, stop, step}` mapping, `count`-only, `spacing:`). |
| Y12 | 2026-11-15 | A sequence is TestStand-shaped: a step has its own `id` (required, unique in the sequence, stable across code refactors) and names a code module via `test:` (pytest node id; `package.module::name` for installed libraries, unproven). Therefore **`sweeps:` applies at three levels with the same syntax and Y6 meaning**: sequence top level, sequence-call step, test step — parity with today's class-level `testerkit_sweeps` (outer loop over a group). Layers multiply outer→inner; loop values reach steps whose test takes that arg by name and are recorded as conditions on every measurement in the pass; retry per pass; `on_fail: stop` inside a loop ends the run unless the step says `continue`. Built with sub-sequences (B4), after the step-identity prototype. |
| Y13 | 2026-11-15 | **Classes = code-defined sequences.** Test class ⇔ sequence/sub-sequence, method ⇔ step (`id` = method name), class-level markers ⇔ sequence-level fields, method markers ⇔ step fields (today's class-level sweep already buckets methods per outer value, `hooks.py:725-748`). A YAML step may call a class like a sub-sequence (`sequence: <node id of class>`); profiles address `call_id/method`. Limit: a class can't hold two instances of one method — use YAML for that. **Fixed per-step parameters: `params:`** at step / call / sequence level, with a matching `@pytest.mark.testerkit_params(...)` marker. Owner framing: the code analogue is a function's default arguments, or a caller passing arguments — so cascade = test default < step `params` < profile. Recorded as step inputs; same name in `params` and `sweeps` at one level = error; unknown name = error listing accepted names. Open (prototype item): pytest refuses to parametrize an argument that has a default, so overriding a defaulted argument needs a supported pytest route (the clean-room prototype used a private attribute). Replaces B1's earlier `conditions:` / one-element-sweep recommendation. |
| Y14 | 2026-11-15 | **A1 settled:** a sequence is a YAML file `sequences/<id>.yaml` of step instances (`id` + `test:`/`sequence:` + marker-equivalent fields), run with `pytest --sequence <id>`; not a pytest module, not generated at run time. **Gated on one prototype** that must show: (1) two instances of one test record as two steps (distinct `step_id`, not a retry); (2) `params` overriding a test argument that has a default, via a supported pytest route; (3) a step referencing a test in an installed package. If the prototype fails, re-plan before building on A1. |
| Y15 | 2026-11-15 | **A2 settled: sidecars retire.** Cascade = test-code default (markers) < sequence step < profile < CLI, plus part numbers via `characteristic:` refs. YAML limits for one test without a sequence = a one-step sequence. No migration (no users). |
| Y16 | 2026-11-15 | **C1 settled: profiles stay separate files** (`profiles/<name>.yaml`, scope via `sequences: [...]`, carries `phase`, fixture, station type, step overrides by id). Phase sections inside the sequence file rejected: no home for a change shared across a family, none for fixture selection. A resolved-config view (sequence + profile) is the mitigation for "two files to see a step's production limit" (not built). |
| Y17 | 2026-11-15 | **C3 settled: facets dropped.** Selection = `--sequence <id>` + `--test-profile <name>` (or `default_profile`); phase is a typed `phase:` profile field recorded on every run. Removes the auto facet flags and the `part`-facet crash. May return as opt-in only with a real case (Y2). |
| Y18 | 2026-11-15 | **C2, C4, C5 settled.** C2: profile names its sequences in-file (`sequences: [...]`); with `steps:` it must list them and every step id must exist in each; without `sequences:` only non-step fields (`phase`, `fixture`, default `on_fail`). C4: a profile may change any step field, `skip: true` (SKIPPED with reason), override `on_fail`, set phase/fixture/station type; may not add or reorder steps, skip a required step (error), or use `markexpr`/`keyword`; values replace (no append), every target must exist. C5: `testerkit sequences list [--phase]`, `testerkit profiles list [--phase] [--sequence]`, `testerkit profiles show <name> --sequence <id>` (resolved config with per-value origin), with matching MCP tools and HTTP routes. C6 (settled same day): run phase = selected profile's `phase:` → else `--test-phase`/`TESTERKIT_TEST_PHASE` → else `development`; profile + differing flag = error; existing demotion to `development` (dirty git, mocks) stays and the run records the demotion reason. Sequences carry no phase. |
| Y19 | 2026-11-15 | **B2 settled (`requires:` details, extends Y8).** Earlier-run passes don't count (required steps re-run in this run); a profile `skip` on a required step = load error; failed requirement → dependent SKIPPED with reason; may name any step in the same sequence incl. a sub-sequence call (must pass whole); requiring a later step or a cycle = error. |
| Y20 | 2026-11-16 | **B3 settled.** `on_fail: continue` default (sequence / step / profile-by-step-id); `stop` = pytest `-x` semantics (current step finishes, teardown runs, unstarted steps recorded not-started), applies after retries are exhausted; inside a loop or sub-sequence `stop` ends the run unless the calling step says `continue`. `gate:` = operator prompt (PromptConfig shape) before the step; **declined gate → run TERMINATED** (cleanup runs). Always-run cleanup step (`always: true`) deferred until needed. |
| Y21 | 2026-11-16 | **B4 + B5 settled; sequence parameters.** A sequence declares top-level `params:` with defaults (its interface); a calling step sets only declared names (else error listing them); a loop on a call may only sweep declared params; cascade = sequence default < caller < profile (profile addresses inner steps by path `call_id/step`). **No by-name flow** (owner: same name ≠ same meaning across assembled tests): a test argument gets a value only from its own step — a constant or `{param: name}`; an argument with no source and no code default = load error; an unbound sequence param / loop value = warning. Revises Y12's "values reach steps by argument name". Classes keep pytest's by-name behaviour (one author). `{param: name}` = a value placeholder (YAML's variable reference) usable anywhere a value goes in `params:`/`sweeps:` — generator args, list elements, or a whole sweep list if the param holds a list; type-checked at load; references resolve before the equal-length check and vector preview (re-checked per profile); **not allowed in limits** (limit numbers come only from part characteristics/bands). Every measurement in a call/loop records the call's params and loop values as conditions. Sub-sequences + sequence loops build after the step-identity prototype. B5: a sequence applies with `--sequence`, or with no test paths and `default_sequence` set; otherwise plain collection with code defaults, no sequence, one-line notice; such runs aren't Latest candidates; missing sequence may become an error in `production` if operators misuse it. |
| Y22 | 2026-11-16 | **D1 + bound shape + D5 settled.** D1: specs are keys and numbers only (no string grammar). **One bound shape everywhere** — limits, band `when:` conditions, instrument ranges: `{low, high, comparator, unit}`, `comparator` = the existing ATML/IEEE 1671 enum (default GELE); one-sided comparators take only their bound; replaces `min`/`max`/`above`/`below` (D3 words retired, meaning kept) and `RangeSpec`'s `min`/`max`. Tolerance shape `{nominal, tolerance_pct | tolerance_abs}` (code names). `when:` entries: a bound, a single value, or a list (any-of); every `when:` name needs a value source (load error otherwise); unit-checked. D5: **no positional table** (owner: "unreadable nonsense … can't be read as a table without something like a header"); dense band lists use plain YAML flow style, one keyed row per line (`- {when: {range: 0.1, cal_interval: 24h}, pct_reading: 0.0030, pct_range: 0.0030}`); tools write band lists that way. Friend's all-of (`{4,5}&`) and absent (`None`) return as keyed forms only when a real spec needs them (Y2). |
| Y23 | 2026-11-16 | **D2 settled: bands are an ordered, sparse whitelist of clauses** (owner: nesting "is going to suck"; matches the friend's model). Flat list, first match wins (exceptions above the general case), full bounds by convention (docs/templates/tools write both bounds), every overlap reported by the validator, a clause that can never match = load error, top-level values = optional fallback, a clause states only differing fields. Gaps are allowed in spec files; checked against planned vectors at load (error), at run time (step ERRORED, never "no limit"), in instrument matching ("unspecified", warning outside production / error in production). Shared bound shape kept for limits, `when:` and ranges; the container key names the role and output prints role words ("passes when…", "applies when…", "measures…"). Replaces D2(b) nesting; the ~309 order-dependent catalog lists need no restructuring, only dead-clause fixes. |
| Y24 | 2026-11-16 | **Bound words + D4 settled.** One pair, `low`/`high` + `comparator`, in every interval role (limits, `when:`, `range:`) — Fable `.tmp/yaml-sweep/fable-interval-words.md`: no standard uses role-specific bound words; comparator codes are defined in low/high; data columns `limit_low`/`limit_high`/`limit_comparator`. `lower`/`upper` rejected (column churn, no gain); Cpk/metrics pages may label bounds LSL/USL. `min`/`max` rejected with a did-you-mean (no aliases); `RangeSpec` `min`/`max` → `low`/`high` + comparator. Role wording lives in output ("limit 3.20 ≤ x ≤ 3.45 V", "applies when …", "range 1 mV to 750 V"). Validator must reject a one-sided comparator with its bound on the wrong side (bug confirmed: `{low: 5, comparator: LT}` passes every value, `test_config.py:221`). **D4:** shipped dimension list seeded from `ConditionKey` (`capability.py:375-424`), reconciled with the catalog's 102 names, one unit/value list per name, single data file generating the Python enum, JSON Schema enum and docs table; maintained by the catalog pipeline; projects add names under `dimensions:` in `testerkit.yaml`, may not redefine or alias shipped names; standard names recommended, enforced only where two files must agree; near-synonym warning (e.g. `freq` → `frequency`). Examples use `input_voltage`, `calibration_interval`. |
| Y25 | 2026-11-16 | **D4 amended + D10 settled** (prior art: `.tmp/yaml-sweep/synonyms-prior-art.md` — SCPI, Ruff, ECLASS, SNOMED, ASAM ODS, Kubernetes, SI, UCUM, pint). **Dimension names:** comprehensive shipped list (ConditionKey + catalog names + common datasheet spellings); shipped synonyms, each unique across the list and carrying a removal date; a synonym in a file loads with warning + autofix, is an error in CI; run data / matching always store the canonical name; projects/companies add names and synonyms under `dimensions:` but cannot redefine canonical names; one synonym → two names = load error. Retracts Y24's "no aliases". **Units (D10):** shipped units list with quantity per unit and SI prefixes; one canonical symbol per unit, case-sensitive; small closed list of unambiguous typographic variants only (`Ω`→`ohm`, `°C`→`degC`, `µ`→`u`, l/L) — no bare-letter or ambiguous aliases (no `C`, no `sec`); each dimension declares a quantity, compatible units convert, incompatible = error; dB/dBm don't convert without a stated reference; projects add units (with quantity) but can't redefine or alias existing ones; conversion via pint (0.26.2 on PyPI) with redefinition set to raise, behind our own list — measure import time before adding, else a small prefix table. Replaces old D9. |
| Y26 | 2026-11-16 | **D8 settled:** `phases:` policy block in `testerkit.yaml` keyed by phase (`guardband_pct`, `tur_min`); the run's phase (C6) selects it; profiles cannot loosen it; `--guardband` kept for one-off runs and may only tighten (lower than the phase value = error); `tur_min` checked at session-start matching (error in production, warning otherwise); TUR uses "the uncertainty model" — instrument-only (`AccuracySpec.total_uncertainty`) until the signal-path item lands. **New open design item: signal path and uncertainty** — owner points: uncertainty is static or calculated and belongs to the whole signal path; paired heads (power sensors, probes, remote preamps) change range and uncertainty. Working proposal (unverified, research first): layers instrument model (catalog) → head (own catalog model + asset, bound per station role) → asset calibration override → station wiring/switching → fixture connection per pin/site; each carries corrections + uncertainty contributions in the D2 band shape with D10 units; combination per GUM (to research; today's code sums linearly); recording totals/contributors per measurement = data-model owner call. Fixture remains a file kind and is the home of per-pin path data. |
| Y27 | 2026-11-16 | **D9 settled: `direction` stays** on parts and instruments, each from its own file's perspective (owner: "literally the same concept"); `applied: true` proposal withdrawn; matching inverts (DUT input ↔ instrument output, DUT output ↔ instrument input). **Electrical rule (owner):** per net at most one active driver (output) at a time; any number of receivers (inputs); two drivers on one net only through a declared mux/switch. New load check: build nets from part pins (`Pin.net`) + fixture connections; two outputs on a net with no declared switch = error naming both. Apply vs measure comes from step usage: characteristic used as a limit → needs a receiver on its net; used as a setpoint → exactly one driver; both → both (source + readback). Switching declared where it physically lives (station switch matrix, fixture relays) — designed with D11. Setpoint-from-characteristic reference in `params` is a new use, to be shown before settling. |
| Y28 | 2026-11-16 | **No automatic uncertainty.** D7 (range rules) withdrawn — range is an ordinary param/condition under the generic rules (Y21–Y23); owner: "Why is RANGE SPECIAL?" D8 keeps the plain % guardband from the phase policy (Y26) — no `r·U` revision, no automatic `tur_min` check (TUR/match stays an opt-in `testerkit match` action). D11 (signal path & uncertainty, paired heads) moved to ROADMAP Later as an opt-in config feature, research attached. Lesson recorded: the coordinator stacked TUR floor → r·U → range resolution without being asked. |
| Y29 | 2026-11-16 | **Bare runs (revises Y21 B5).** The one-line notice prints in every project ("Notice is fine for simple. It's a nudge to a more deterministic and controlled experience") and must be friendly, not alarming ("Just don't make it scary"): an informational tip, not a warning. Bare runs **count toward Latest** with `sequence` empty in the Latest key, so they never hide a sequenced run; the UI groups by sequence. |
| Y30 | 2026-11-16 | **Bare-run notice wording + no auto pickup.** One line per pytest session, at start, never per test (owner: "how many notices are you planning? Most simple uses would be pytest to start"). No sequences: `Running without a sequence.` Sequences exist: `Running without a sequence. Available: <ids> — use pytest --sequence <name>`. Bare/IDE runs always use code defaults; TesterKit never picks a sequence step automatically (audit row 32 rejected). |
| Y31 | 2026-11-16 | **Part identity: one input** (Fable `.tmp/yaml-sweep/fable-part-identity.md` §1–7). The unit's `--uut-part-number` (+ `--uut-revision`) is the only selector; the spec file is looked up from them (case-insensitive part number, then revision). `--part` removed (errors naming the replacement). Part file: `part_number:` else its `id`; `revision:` present = that revision only, absent = all revisions; two files claiming the same (part number, revision) = load error; a part file that fails to load = error, not skipped. Nothing given + exactly one part file → used, with a session line naming it; several → error in development, prompt in other phases. Recorded `uut_part_number` uses the part file's spelling; no new columns. Multi-site: one part number + revision per session, one serial per site. No `default_part` key. History: the two flags came from different jobs (7eaddf89 report metadata 2026-02-08; ed89f47b spec loading 2026-04-27) and were never reconciled. Fixes today's silent part/revision mismatch, case-split history, null part number on id-only files, and family base/variant double-match. Operator UI runner (`api/runner.py`) must pass the part number, not `--part=<id>`. Developer judging a unit against another spec → a profile choice later, not a flag. |
| Y32 | 2026-11-16 | **Prompting** (Fable `fable-part-identity.md` §9). Identity values resolve once at session start: flag → env → prompt, through one prompt path (`prompts.ask`; terminal or UI dialog). Prompt only when required: development never prompts (missing value = error listing choices); other phases prompt serial always, part number only when several parts, revision only when that part number has several revision files; anything listed in `required_inputs` is always required (the config switch, owner: "prompt when required? Or put it behind a config"). Order: operator, part number, revision, lot, other `required_inputs`, serial last. Headless: flag/env or an error naming both; auto-confirm never supplies an identity value. Multi-site: one serial prompt per site. Fixes: bare-`input()` serial prompt, `required_inputs` resolving before the UI bridge and in development, auto-confirm taking the first choice, operator never recorded from a prompt. |
| Y33 | 2026-11-16 | **Recent inputs + what `.testerkit/` is.** Prompts offer the last 3 values per field (newest first) plus "Enter new" (owner's design) — part number, revision, lot, operator, other `required_inputs`; never a serial; read only when a prompt is actually shown (flag/env/headless/development runs never read it); no expiry timer (no `recall_hours` key) because the operator always picks; UI shows the same as a dropdown. Stored as a `recent:` section in `.testerkit/local.yaml`. **`.testerkit/` is TesterKit's own state folder** (like `.git/`/`.venv/`): tool-written via `store.py`, git-ignored, not project configuration; `local.yaml` is tool state (discovered addresses, `data_dir` override, `recent:`), not a hand-maintained file — clarifies Y9 and keeps two local files. |
| Y34 | 2026-11-16 | **Bands: covered subsets, no order** (replaces Y23's first-match; closes audit item 8). Each row is a box in condition space (range = interval with comparator edges, value/list = finite set, unmentioned dimension = whole axis). Overlapping rows must be nested: the row inside another (every dimension within the other's) wins — the innermost containing row is always unique; a partial overlap (neither inside the other) is a load error naming the overlapping box and fixes; identical rows = error; top-level values = optional fallback; order meaningless. Computed exactly (standard units, decimals), pairwise at load; lookup = innermost containing box; tools can print each row's effective region (box minus nested boxes). Every `when:` name across the list needs a value source (Y22), even for rows that don't name it. Owner: "covered subsets vs partial overlaps". Gap rules from Y23 stand (planned vector in a gap = load error; run time = ERRORED; matching = unspecified). |
| Y35 | 2026-11-16 | **`test_phase` everywhere** (audit item 14): the run column, `--test-phase`, `TESTERKIT_TEST_PHASE`, and the profile key `test_phase:` (replaces C6's `phase:`). Kept as the one exception to the run table's entity-prefix pattern (`run_*`, `step_*`, `uut_*`, `part_*`, `station_*`…); a bare `phase` would collide with `MeasurementFunction.PHASE`. The `phases:` policy block in `testerkit.yaml` keeps its name. |
| Y36 | 2026-11-16 | **Run columns `sequence_id` and `profile_id`** (owner: "We'd need to add sequence"), named like `fixture_id`/`station_id`, filled from `--sequence`/`default_sequence` and `--test-profile`/`default_profile`; empty on bare runs; Latest key gains `sequence_id` (Y29). Part of E3; the rest of E3 (step-instance id, plan fingerprint, stored resolved config) stays open. Flags use hyphens and columns underscores — fine as is (owner: "Hyphen differences fine"). CLI flags may be shortened forms of their column (owner: "Shortening for cli fine") — `--uut-serial` → `uut_serial_number`, `--operator` → `operator_id` stay as they are. |
| Y37 | 2026-11-16 | **Asset model D1 (O1): station types are station files that benches build on with `base:`.** One station schema; a bench names its design with `base:` and adds only bench facts (addresses etc.); `stations/types/`, `StationType` and `validate_station_against_type` go; a station without `base:` is its own design (single bench = one file). Same `base:` inheritance as parts/catalog. Reverses the recorded O1 "label only" recommendation per owner framing "station type = repeatable design, bench = instance". Note: role `type:` is NOT just a label (`switch` changes behaviour; matching reads it) — it stays. Design source: `.tmp/yaml-sweep/fable-asset-model.md` (checked: `fable-asset-model-check.md`). |
| Y38 | 2026-11-17 | **Asset model D2 (O2): the station says where, the instrument says who.** Station roles are aliases (like NI MAX `Dev1` / IVI logical names) mapping role → address; no asset reference in the station. At connect, what answers at the address reports manufacturer/model/serial, which finds the asset record (key: model + serial). Asset records hold only class pointer (manufacturer + model → catalog), serial and unit facts (options, calibration) — `resource`, `driver`, `protocol`, `catalog_ref` leave the asset record. Role-name join removed everywhere (loader, `StationConnection`, `station init/validate/update`). Instruments without fixed addresses use an optional `serial:` pin on the role (decision 3). Two identical models with neither address nor serial pinned = session-start error. Asset records are optional (progression level 3). |
| Y39 | 2026-11-17 | **Asset model D3: optional role `model:` and `serial:`.** `model:` (today's `catalog_ref`, a catalog id) states which kind of instrument belongs in the role — written on the station design (the `base:` file) since every bench of that design expects it. `serial:` pins one exact unit — written on the bench file (bench-specific), used only where the address can't identify the unit (USB/moving addresses) or one unit is required. Machine-local `.testerkit/local.yaml` overrides addresses only (Y9/Y33), never `model:`/`serial:`. |
| Y40 | 2026-11-17 | **Driver location + asset D19.** `driver:` is optional on both: the catalog model gives the default driver class; a station role may override it (e.g. a user HAL class); a simple bench with no catalog entry writes `driver:` on the role only (owner: "fine for simplicity with no catalog"). Asset records carry no driver (Y38). Resolution order stays role → catalog default. **D19:** when a test states an interface hint and the bound driver can't be imported, it is a load error on real hardware (replaces today's warning → catalog → raw-VISA fallback); under mocks the binding is listed unchecked. |
| Y41 | 2026-11-17 | **Asset model D4: identity mismatch stops the run in every phase.** Compared: model (via the catalog entry) and the pinned `serial:` if any; manufacturer recorded, never compared (Agilent/Keysight). Nothing declared → recorded `unchecked`. Session-start error naming role, expected, found, address and fix. Development: people edit files locally to try a different instrument (owner: "People can make local edits if in development"). Replaces today's hard-coded `strict=False` warning. |
| Y42 | 2026-11-17 | **Asset model D5: one instrument entry per role, derived as a field-level cascade.** Both events stay in the append-only event log (run start = declared from catalog → role → asset; connect = live `*IDN?` + asset looked up by live serial); the run row's `instruments[]` is a projection with one entry per role where each field takes its latest non-empty value ("last value wins per field", not whole-entry replace), so later partial sources (cloud enrichment, MES validation) don't wipe each other. Model/serial disagreement is not an override: it stops the run (Y41). Entry state `declared` → `observed`; a run that stops before connect keeps the declared entry. Fixes today's duplicate entries (seen in stored run `a5814fd3`: `[psu, dmm, psu, dmm]`). Edge: a mid-run swap can't silently misattribute because a reconnect with a different serial is a mismatch. |
| Y43 | 2026-11-17 | **Asset model D6: three fields on each run instrument entry**, named per the cloud vocabulary (`testerkit-server/docs/29-observed-instance-identity.md`: Part⇄Unit, Instrument (catalog def)⇄Asset): `instrument_id` = the definition (catalog id; today the field wrongly holds the role name — repurpose), `identity_source` and `cal_source`, both from one value set `instrument | config | none` (owner: "Could just say config?"; config = from configuration/records, wherever they live — local file or cloud table; location isn't meaning, owner: "couldn't instrument source declared be in the cloud?"). No `asset_id` (instance already identified by manufacturer+model+serial_number; cloud derives its own surrogate). Existing `manufacturer`, `model`, `serial_number`, `cal_*` stay. Identity-check detail goes in the existing, never-emitted `IdentityVerified` event. Config/data rename `catalog_ref` → `instrument_id` (station role key too, replacing Y39's `model:`). Additive within the schema epoch; nested-struct null-fill across old/new parquet to be verified before building. Open naming item: local `uut_*` vs cloud "unit"; local `instruments/` folder holds assets. |
| Y44 | 2026-11-17 | **Asset model D7: calibration gate.** `phases: {<phase>: {calibration: warn | required}}` in `testerkit.yaml`, default `warn`. `required` covers every non-mocked station role (shared multi-site roles included), all connected before step 1; stops on no record, past due date, or an instrument-reported cal date conflicting with the record; error lists the roles. Profiles can't loosen it; no CLI override. Workaround = a committed policy change (visible in git, recorded via the run's commit) or a local edit, which dirties git and demotes the run to `development` (existing rule) — never silent production data. |
| Y45 | 2026-11-17 | **Asset model D8: fixture unit serial.** Opt-in per fixture file: `serialized: true`. Typed identity input `--fixture-serial` → env → prompt (same rules as the unit serial); asked only when the selected fixture is serialized and never in development (Y32); no recent-values list (Y33: serials never offered — proposal default, owner settled without changing it). New `RunStarted` field + run column `fixture_serial_number` beside `fixture_id`. Not a `required_inputs` entry. Reading a fixture ID (resistor/EEPROM) is an ordinary step that checks it equals the entered serial. |
| Y46 | 2026-11-17 | **Asset model D9 (+ replaces D21): station roles are the aliases; steps may re-point them.** Owner: "Roles are actual aliases that matter. There's not another valid way to pass along expectations." A test's role-named argument binds to the same-named station role by default (role fixtures, `hooks.py:247-290`) — the intended simple path, not an exception. A sequence step may re-point with `roles: {<test role name>: <station role>}` (explicit; checked at load: target role exists on the station, the test uses that name). Both role fixtures and `instrument("…")` honour the map. Revives the dormant per-step alias machinery (`execution/accessors.py:21-38` reads it; nothing populates it since sequences were deleted; `hooks.py:1220` clears it) under the key `roles:` (old key was `aliases:`). Lets one library test run against two identical meters as two steps without a fixture file. |
| Y47 | 2026-11-17 | **Who loops over vectors = the test's signature** (owner: "you use or you don't by signature", pytest-fixture style). No `loop:` step key. A test that takes `vectors` runs once and walks the expanded vectors itself (existing self-loop mode, `hooks.py` `pytest_generate_tests`); otherwise pytest makes one item per vector. The vector preview and `profiles show` print the mode and retry grain per step. Guardrails for mixtures (load-time errors) to be specified with the binding patterns. |
| Y48 | 2026-11-17 | **Switch protection** (owner: "protect … the individual routes and resetting behavior"; Fable `.tmp/yaml-sweep/fable-asset-model.md` §3C′). A closed route is owned per channel, across processes, from just before close to just after open; key = (switch address, channel), never role name; a route takes all its channels in sorted order, all or nothing; conflict waits then errors naming the owner (pid, station, site, connection, since). A short per-switch command gate serializes `close_channels`/`open_channels`/`open_all` (not held while measuring). Switch-wide use (`open_all`, or a test taking the switch's role fixture) only when no other process owns a channel on that switch. Teardown opens only this process's own routes, never `open_all`. Crash: lock self-frees, channel recorded as orphaned; next acquirer opens it first; a new session opens orphans at start; recovery never uses `open_all`. Routed instrument still covered by its step reservation (keyed by address); a route may close only while the step holds it. Replaces today's role-name switch lock (`route_manager.py:278-290`) and in-memory-only channel ownership. Limits: only `open_all`/role-fixture use is gated (driver-internal resets aren't); single PC; orphan recovery could open a power-holding relay. **16 tests first** (5 characterize today, 11 prove the rule) — list in §3C′. Vocabulary: examples use `conn` or a descriptive name, never `point` (vectors-not-points rule). |
| Y49 | 2026-11-18 | **Scope split: config pass now, test-code pass later** (owner: "I'd rather tackle [test code] holistically and not piecemeal … move a simplification pass for test code to after simplifying config"). This pass changes YAML/config, data records and engine behaviour only; test code keeps today's API. A sequence step carries today's marker fields unchanged, including `characteristics:` / `connections:` for wiring, and tests keep the `context.connections` loop. **Moved to the test-code pass** (research kept in `.tmp/yaml-sweep/fable-asset-model.md` §3A–3C′): asset decisions 10, 11, 13 (typed connection values, `vectors.values()`, scan/loop patterns, channel delivery, retiring `context.connections`/markers/`pins`/`routes`/`fixture_manager`), 17, 18, 20 and the hint part of 19 (interface type hints, mocks from driver class), new marker helpers (`testerkit_roles`, `characteristic()`/`connection()`), and the six binding-mixture errors. Y47 stands as a record of existing behaviour only. **Stays in the config pass:** Y12–Y46 config parts (incl. step `roles:` key, Y46), Y48 switch protection (engine behaviour). Remaining config decisions: asset 12, 14, 15, 16, 22; open O5, O6, O7, O8, O10–O16, O18, O19. |
| Y5 | 2026-10-14 | Owner is open to consolidation (merging/removing file kinds and entities), not only field-level simplification. |
| Y7 | 2026-11-14 | Drop profile `extends`. Profiles were standing in for sequences; in the new design a profile already layers onto its sequence, so the family base moves to the sequence step and per-variant numbers to part characteristics. Accepted loss: a delta shared by two profiles but not in the sequence is repeated; `addopts` chain-concatenation and the UI chain view go. Part/catalog `base:` unaffected. Facets: still open. |

## YAML sweep rules

1. Every key either works or is rejected.
2. Every mistake fails with file, field and the fix.
3. Nothing typed twice — derive from keys, filenames, other files.
4. One inheritance/override rule.
5. One vocabulary, matching the data model and UI.
6. Simple first (Y2): each concept has a one-line simplest form; complexity is
   additive and opt-in; docs, examples, templates and MCP show the simple form first.

## Working model (proposed — not yet settled)

- Test code = the reusable code module; inline markers are its developer defaults.
- Sequence = ordered step instances; each step carries the sidecar-shaped config
  (limits, sweeps, mocks, prompts, retry, connections, characteristic refs) plus
  plan fields (`requires`, `gate`, `on_fail`). A step may call another sequence.
- Part = product numbers, reached through `characteristic:` references.
- Profile = facet-selected overrides addressed to step instances; carries the
  environment (phase, fixture, station type). Sequences carry no environment —
  that coupling is what sank the deleted `TestSequenceConfig` (`bc50c3e9`).
- Cascade: inline < sequence step instance < profile.
- Run identity: Latest key `(uut_serial, test_phase, sequence)`; definition
  fingerprint stamped but kept out of the key.

## Sequence as a pytest module (owner idea 2026-10-13)

Owner: the alternative to a sequence YAML is a pytest module, so pytest
detects the steps in written order. Scratch runs (pytest, `-p no:testerkit`):

- A module's items are collected in namespace insertion order, imported
  names included — so the written order is the run order, no reorder hook.
- Every `test_*` / `Test*` name in the module namespace is collected,
  including ones brought in by `from lib import test_x` — imports must bring
  in modules, not tests, or the import itself becomes a step.
- `pytest.mark.x(imported_test)` mutates the shared function: the mark showed
  up in every other module importing it. A copy (new function object /
  subclass) isolates per-instance marks; fixtures still inject.
- The same test bound to two names gives two items with their own config —
  step instances. `step_path` reads `func.__name__` (`hooks.py:796-801`), so
  it must use the item name (or the copy must be renamed).

## Spec format comparison — owner's friend's schema (shared 2026-07-17)

Verbatim (from `~/.claude/history.jsonl`; origin of TASKS #1):

```yaml
amplitude_accuracy:
  unit: dB
  conditions:
    power_level: [-20, 10) dBm
    frequency: [1e6, 1e8] Hz
    options: {4, 5}&
    attenuator: None
  direction: 'output'
```

Same spec in today's `Capability` shape (validated in a scratch run; the
accuracy value 0.5 dB is a placeholder — the paste has no value):

```yaml
function: rf_cw
direction: output
signals:
  amplitude: {unit: dBm, range: {min: -130, max: 20, unit: dBm}}
controls:
  frequency: {unit: Hz, range: {min: 9e3, max: 6e9, unit: Hz}}
  attenuator: {options: [none, mech, elec]}
attributes:
  options: {options: [4, 5, 6]}
bands:
  - when:
      amplitude: {min: -20, max: 10, unit: dBm}
      frequency: {min: 1e6, max: 1e8, unit: Hz}
      options: [4, 5]
      attenuator: none
    accuracy: {absolute: 0.5, unit: dB}
```

What today's model can't say (`band_matches`, `models/capability.py:570-598`):
- Half-open intervals: `RangeSpec` checks `val < min` / `val > max`, so both
  ends are inclusive; adjacent bands share their boundary and order decides.
- All-of sets: a list `when` means "value is one of" (any-of) only.
- Absent: a missing param makes the band not match (`val is None → False`),
  so "when attenuator is absent" can't be written.
- A range `when` given a non-numeric param value is skipped (counts as a match).

## Open questions

1. Sidecar: retire (sequence step is the one home) or keep as library defaults?
   Owner idea (2026-10-12): baseline config lives in the test code (inline
   markers), sequences and profiles override it, no sidecar. Open sub-question:
   numbers in code, or only structure (measurement names, characteristic refs)?
   Prior art (`prior-art-authoring.md` + review): OpenTAP is exactly this
   layering — constructor default in the step class → per-instance value in
   the `.TapPlan` → external parameter at run time. Flojoy keeps numbers only
   in the `.tjoy`. OpenHTF and HardPy have no sequence file (OpenHTF's sequence
   is `htf.Test(...)` in Python; its YAML is station config only).
   Proposed: OpenTAP layering — inline default < sequence step < profile; retire
   the sidecar; numbers allowed in code; guidance prefers characteristic refs
   for library tests; a resolved-config view shows what's in effect.
2. Bare `pytest` / IDE single-test runs in a project with sequences — inline-only, or a `default_sequence`?
3. Step naming: each step instance needs a name unique within its sequence;
   today `step_path` is `Class/function` (`pytest_plugin/hooks.py:796-801`),
   so two instances of one test collide in the data.
4. Pytest mapping for a test that appears twice in one sequence (one item per
   instance — the unmerged `feat/sequence-hierarchy` used a synthetic callsite
   parametrize).
5. How a step references a test that lives in an installed library package.
6. How a profile addresses a step instance (sequence-scoped vs all sequences).
7. `requires` native vs pytest-dependency; gate decline = SKIPPED vs TERMINATED;
   profile `markexpr`/`keyword` keep or deprecate.

## Act-now findings (independent of the sequence design)

- Run metadata records the raw `--test-profile` flag; facet/`default_profile`
  selections record None.
- Profile name is never persisted (not on `RunStarted` nor run rows);
  `profiles.md` claims it is.
- A `part` facet crashes pytest (`--part` already registered).
- Profile `addopts` doesn't affect the in-process session (`PYTEST_ADDOPTS`
  is read before the plugin sets it).

## Progress log

- 2026-10-12 — research + verification done for both threads; S1–S3 recorded.
- 2026-10-14 — adversarial round: human persona, AI persona, structural red-team
  (all three claim-checked), mutation sweep (running). Overnight: spec-system
  audit + corpus analysis, spec prior art, then schema proposals with a
  scratch prototype, then fact-check + adversarial critique, then write-up.
- 2026-11-08 — overnight run resumed after a session stop. Mutation sweep
  (2,785 mutations) + review done; spec audit, spec prior art, schema
  proposal v1 → fact-check + critique → v2 → final check all done. Design doc:
  `yaml-schema-proposals.md` (this folder). Readable write-up published as a
  private artifact. Awaiting owner decisions D1–D14.
- 2026-11-13 — owner leans D3 = mapping-only (strings can't be schema-validated);
  shared dimension vocabulary proposed. Band re-review under mapping-only
  (`.tmp/yaml-sweep/band-review.md`, Fable) + Opus check
  (`band-review-check.md`: 7 V / 7 P / 3 R, corrections carried to the owner).
  Recommends D2(b) explicit nesting over D2(a); fix list in band-review §D.4.
- 2026-11-14 — independent Fable pass on the whole config ecosystem
  (`.tmp/yaml-sweep/fable-config-ecosystem.md`; 15 ranked decisions in §3.2)
  + Opus check (`fable-config-ecosystem-check.md`: 36 V / 26 P / 6 R). Key
  correction: sequence step instances need plugin step-identity changes
  (shared `step_index`/`step_path` today); cloud `include:` and the six-level
  validator are proposals, not current server behaviour.
- 2026-11-14 — Fable justified every decision (`fable-config-ecosystem-justification.md`;
  8 recommendations revised after the check) + Opus check
  (`…-justification-check.md`: 71 V / 20 P / 1 R — `--guardband` precedence
  contradicts its own prior art).
- 2026-11-14 — Fable vs OpenHTF config from source (`fable-vs-openhtf.md`, OpenHTF
  1.6.3 @ 2ea7793) + Opus check (`fable-vs-openhtf-check.md`: 61 V / 12 P / 1 R).
  No OpenHTF adapter code exists; user docs still mention an "OpenHTF bridge".
  Profile `extends`: recommendation = remove (family base → sequence; per-variant
  numbers → part characteristics); awaiting owner.
- 2026-11-14 — clean-room Fable design (`.tmp/config-clean-room/design.md`; saw
  needs + code only; memory index leaked in) → Fable three-way comparison
  (`comparison.md`) → Opus check (`comparison-check.md`: 13 V / 16 P / 4 R).
  Robust (reached independently): flow file with step ids, sidecars retire,
  patches must hit, one validator/diagnostic, one spec for limits+matching,
  TUR, mapping-only, machine-local file, expected-vs-found. Open: phase patches
  in the flow vs profile files (S3), signature-as-parameter-schema (pytest
  refuses to parametrize defaulted args), keyed bands vs positional tables.
