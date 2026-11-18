# YAML schema proposals (specs, parts, instruments, fixtures, project config)

**Status: proposal only. Not approved by the owner. Nothing is implemented.** This is the final write-up of the YAML audit and the schema proposals. It is design v2 with every correction from the final fact-check (`schema-proposals-v2-review.md`) applied, and with four internal contradictions that review found (C-1 to C-4) resolved. The owner decisions D1-D14 (§10) are open. Known gaps that survived verification are listed in "Known gaps (verified)" below; the review verdicts are in "Verification status".

Date: 2026-11-08. Design agent. No repo edits. Branch `cloud-alignment-foundation` (HEAD `08c5c60a`). v1 (`schema-proposals.md`) is left unchanged. Owner decisions that frame this work: S1-S3, Y1-Y5 in `sequences-and-yaml.md`.
Scratch: `/tmp/claude-1000/-home-ryanf-repos-testerkit/5545f2d2-3d37-4083-8e8f-09f6b6532156/scratchpad/design/v2/`. It holds:
- `grammar_v2.py` / `.out` — the grammar prototype;
- `check_after.py` / `.out` — every spec string in the after-files checked in its slot;
- `after/` — the proposal YAML;
- `canon_emit.py` and `canon/` — what a v1-policy tool save writes;
- `migrate_proto.py` and `mig/` — what `testerkit migrate` emits;
- `repro_critique.py` / `.out` — the critique's claims, reproduced;
- `option_pairs.py` / `.out` — the option-group recount;
- `count_v2.out`, `vocab_v2.out` — the counts.

Labels: **PROPOSAL** = my design, not decided. **FINDING** = cited fact.
Report short names:
- `inv`, `inv-rev`: inventory + review.
- `audit`, `audit-rev`: spec-audit + review.
- `prior`, `prior-rev`: spec-prior-art + review.
- `human-rev`, `ai-rev`, `red`, `red-rev`: the persona and red-team reports + reviews.
- `mut`: adv-mutation, with its review.
- `fc`: `schema-proposals-review.md`, the fact-check of v1. Rows are cited as `fc L10`, `fc N4`, ….
- `crit`: `schema-critique.md`, the adversarial critique of v1. Findings are cited as `crit #3`, `crit K7`, `crit E-1`, ….

Reviews win over their reports. The critique was not fact-checked, so every load-bearing claim I rely on from it was reproduced (`repro_critique.out`, `option_pairs.out`).

Reviews win over their reports. This document was fact-checked once (`schema-proposals-v2-review.md`); its corrections are applied below.

## Verification status

Every review is a separate reviewer agent that re-ran or re-read the source. Verdict counts, as each review states them:

| Review file | What it checks | VERIFIED | PARTIAL | REFUTED | UNVERIFIABLE | Notes |
|---|---|---|---|---|---|---|
| `schema-proposals-v2-review.md` | this proposal (v2) | 61 | 14 | 0 | 0 | plus 4 measured values (Z2-Z5), not claims; 10 corrections, all applied here |
| `adv-mutation-review.md` | mutation sweep (2,785 mistakes) | 39 | 5 | 1 | 0 | 46 claim rows; 1 further row is mixed (9 verified + 1 partial); 15/15 random SILENT-WRONG reproduced |
| `adv-persona-human-review.md` | TestStand/LabVIEW-engineer persona | 50 | 9 | 1 | 1 | 64 rows; 3 further rows are not verdicts (2 new findings, 1 process note) |
| `adv-persona-ai-review.md` | cold AI-agent persona | 59 | 3 | 1 | 0 | 63 claims |
| `adv-redteam-review.md` | structural red-team of file kinds | 52 | 8 | 1 | 1 | 62 claims |
| `spec-audit-review.md` | spec-system audit (parts + catalog) | 42 | 7 | 1 | 1 | 51 rows |
| `spec-prior-art-review.md` | prior art for spec formats | 78 | 5 | 2 | 0 | 85 claims |
| `inventory-review.md` | YAML surface inventory | 67 | 7 | 3 | 0 | |

Background only (not counted above): `schema-proposals.md` (v1), `schema-proposals-review.md` (fact-check of v1), `schema-critique.md` (adversarial critique of v1, not itself fact-checked; every load-bearing claim used here was reproduced).

## Known gaps (verified)

These are open after the final review. None reverses a recommendation (`schema-proposals-v2-review.md` §10); D2, D3 and D13 had overstated support, which is corrected in §10.

1. **Grammar v2 still misparses silently in 7 cases** (of the critique's 20 silent misparses, 13 are fixed). Measured on the critique's 81 fuzz cases: 32 OK, 41 ERROR, 8 SILENT, 0 CRASH. The 7 remaining:
   - `3.3 V ± 2 pct` becomes an absolute `{absolute: 2, unit: '%'}`. This is a prototype bug: the `pct` alias makes `%` a unit.
   - `1 mHz` (meant MHz) and `100 MA` (meant mA) parse as written. Only an envelope check can catch them.
   - `3.3` with no unit gets unit `None`. No rule says a characteristic without a unit is an error.
   - `23 degC ± 5 %` gives 21.85..24.15 degC. `%` of a Celsius value is meaningless, and no rule rejects `%` on offset-scale units. A probe shows `tcal ± 5 %` is accepted the same way.
   - `0.5 dBm` as a deviation is accepted as an absolute 0.5 dBm.
   - `-0.5 dB` as a deviation is accepted as an absolute -0.5 dB.
   - A further silent case is `35 ppm` in the nominal slot, which v2 made legal (`ppm` is now a ratio unit); it is arguably correct.
   - **False error:** `1e6 to 1e8 Hz`, `1E6 to 2E6 Hz` and `1e+6 to 1e+8 Hz` raise "bounds have different units: None vs Hz", because an exponent on a unit-less bound breaks unit propagation. `migrate` prints engineering prefixes, so migrated files are not affected.
2. **The sugar printer is unprototyped.** "v2 hand = v2 printer save" is a design assertion. A plain ruamel round-trip of the unedited after-files is byte-identical for only 19 of 27 files (tuned: `width=4096`, `preserve_quotes`, matching indents); 13 of 27 with defaults (the review's T7 row says 13, its correction 4 says 14). The other 8 lose the column alignment inside flow mappings (`TP_VIN:  {name: TP1, …}` becomes `TP_VIN: {…}`). With defaults ruamel also wraps long lines and drops quotes (`'off'` becomes `off`, which a PyYAML user reads as `False`). "Touch only edited nodes" needs a node-splicing writer (or accepted whitespace churn on first save).
3. **`migrate_proto` is a feasibility proof, not the real migrator.** It regenerates all 80 table values correctly, but:
   - it drops the signal `resolution` (both files), so 26 / 30 and 14 / 15 are each at least 1 line / 1 key short of a faithful migration (34461A at least 2);
   - for the 34461A it emits `rows: full_scale` without the `full_scales:` declaration §1.3 requires;
   - it emits the E8257D `'off'` table transposed (rows = frequency, columns = power, power columns in band order), not in the hand table's layout;
   - its label maps are file-specific (`24_hour` to `24 h`, `*_range` to `full_scale`).
4. **The 268 strings / 0 errors result is a syntax-in-slot check only.** 246 strings were parsed by the grammar; 22 are free-text discrete values (`mech`, `UNY`, `off`, …) counted OK without a parse. Of 8 deliberately planted errors the check catches 3 and passes 5: `min: 5 V, max: 3 V`, `when: {temperature: 25 V}` (unit vs declared dimension), `when: {lod: 1 A}` (undeclared dimension), `tolerance: 50 mA` on a 3.3 V nominal, `assume: {load: mech}`. It does not exercise §6.3's declared-dimension, unit-dimension, kind or `min ≤ max` checks.
5. **"0 regressions" rests on a 10-of-386 sample.** The critique's own judgement on 10 of the 386 nested pairs that change winner (6 fixes, 1 conditional, 2 no-ops, 1 unclear). Nobody reviewed it. The sample file and its 2 no-ops reproduce, and 69 of the 386 flips are no-ops overall; the fix/regression verdicts were not re-judged.

Smaller open items:
- The implicit-rules counts in §8 are hand counts with no per-set list.
- Line counts for the "v1-policy canonical save" assume all-block output (§8).
- Four design gaps are not yet closed in the text: a unit-less level, `%` on offset-scale units (degC, `tcal`), dBm as a deviation, and negative deviations.
- The 7 silent misparses above are listed as 6 bullets (`1 mHz` and `100 MA` share one).

## Changes from v1

| # | Change | Source | Verdict |
|---|---|---|---|
| 1 | Fact-check wording/number fixes (17 rows). "Zero shipped files change" now says *YAML files*; docs snippets: 3 `on:` change meaning, 11 duplicate keys will now error. K2001 overlap is 0..760 °C. "386 nested pairs change winner". E8257D band 0 shadows only the 20 `'off'` bands. `resolution` 1,520. `station init` wording. Station-type INC 31. `load_project_defaults` wording. Mutation totals INC 505 / SD 754 (11 SW are artifacts). ruamel vs `CSafeLoader` ≈17×. `LimitStepConfig.below` is a docstring precedent only. Key-saving range −18…−92 %. | fc §8 items 1-17 | adopted |
| 2 | After-files corrected and re-checked **in slot** by the grammar (268 strings, 0 errors: 246 parsed by the grammar + 22 free-text discrete values counted OK; a syntax-in-slot check only, see "Known gaps"; v1 files: 19 errors under the v2 grammar). | fc N4/N6/N7/N12/N15 (part), crit §3b K8-K11 | adopted |
| 3 | 34461A: every invented item flagged `[I1]`-`[I5]` (calibration-interval default, `line_variation`, `nplc`, tempco window, control rename). Discrete `full_scale` uses lists, not intervals. | fc N4, crit K10 | adopted |
| 4 | K2001 restores the 4 dropped attributes (38 / 62). Ex12 keeps `net` (no part to derive it from) and drops the dangling `part_id`. Ex07/12 prose restored; invented template `name` removed. PSU discloses the `id`/`scaffold` drops. | fc N6, N12, N15 | adopted |
| 5 | **Tool writers print sugar.** Canonical = the data model, not text. Saves rewrite only edited nodes and print the simplest round-tripping sugar. `migrate` emits sugar and generates `tables:` (the prototype regenerates all 80 table values from OLD, but drops `resolution` and the `full_scales:` declaration and emits one table transposed). The save printer itself is unprototyped. See "Known gaps". | crit #1, K1, §6.2 | adopted as a design; printer unprototyped |
| 6 | **Grammar v2.** Unit propagation (`1 to 100 MHz`). One meaning of `±` (centre ± deviation, % of centre). Unit-less deviation terms and duplicate terms are errors. Prefixes only on canonical-case units. NFKC + U+2212/U+2013 minus. `+/-`, `of reading/range`, `ppm`. `<`-leading bounds. Point form. `tcal ± …`/`tacal ± …`. Time units (`h d wk mo y`, `min` only after a number). Prototype result: 13 of the critique's 20 silent misparses fixed, 7 remain, plus a false error on `1e6 to 1e8 Hz` (see "Known gaps"). | crit #2, G-1, G-3, K11, K12, C5, C6, C10 (reproduced) | adopted, with residuals |
| 7 | **One-liners are levels.** A deviation-valued attribute is written `{deviation: …}`; `nominal:` holds a quantity only; non-numeric attributes use `{text: …}`. | crit G-2, K8, C7 | adopted |
| 8 | **Exact numbers:** `(Decimal, unit)` from the source text; no base-unit floats are stored or compared (`100 µA` was `9.999999999999999e-05` in v1's prototype, reproduced). | crit #4, P6, S7 | adopted |
| 9 | **Band rule amendments:** atomic acceptance window; adders stack (exempt from nesting); meet-closure; equal values never conflict; `n/a` = unspecified (blocks the default); optional band `id:` as variant merge key; variants clip base bands to their envelope. | crit #3, S1-S6, C4, C9 | adopted (`n/a` instead of `~`, see row 13) |
| 10 | **Validity vs discriminator:** spec-wide `when:` → **`assume:`** (assumed satisfied unless the operating point contradicts it, provenance "assumed"). Band `when:` still fails loudly when its dimension is missing. Capability-level `assume:` allowed. | crit #5, C1, C2, S9 | adopted (key renamed; SysML `assume`, prior §5c) |
| 11 | **Stations:** `template: true` explicit; only templates can be extended; `resource`/`asset`/`serial` are never inherited; tag = nearest template; an explicit tag needs no template. | crit #6, E-1, E-2, E-3, K16 | adopted |
| 12 | **Option groups:** exclusive choices are discrete dimensions (`option_groups:`); `options:` = independent add-ons (`has/lacks`); option codes are read as source text (`007` → int 7 in both loaders, reproduced). | crit #7, M-1, D1 note (my recount: 378 pairs vs crit's 336, same direction) | adopted |
| 13 | **`null` has one meaning** (merge-delete). Absence = literal `absent`. An empty `when` value is an error. Table holes = `n/a` (not `~`, which is null). | crit #10, 3.6, K3 | adopted with change |
| 14 | **Part direction:** `applied: true` marks a stimulus (default = measured); `direction:` on a part is rejected with a fix. `function` is inferred only for V and A, marked "assumed". | crit #8, 3.3, 3.4, K4 | adopted with change: key `applied`, not `role` (pins already have `role:`, `models/part.py` `Pin.role: PinRole`) |
| 15 | **Read-time upgrade forever** (history reader, deprecation warning, never written back); authors see only new names; `base:` → `extends:` everywhere. | crit #9, §6.1, K5 | adopted |
| 16 | Vocabulary splits removed: part tolerance `%` → key `pct` (of nominal); discrete declarations `options:` → `values:`; selected range `range` → `full_scale` / `full_scales:`; grades never levels (`grades:` map, no `typical:` level); names unique per capability; asset present ⇒ role `catalog_ref`/`type` rejected; one channel-list form. | crit K2, K6, K7, K9, C8, K14, K17 | adopted |
| 17 | Fixture `parts: [...]` is a compatibility check only; it no longer selects the part. | crit E-7 | adopted |
| 18 | Local overlay prints an "overrides active" banner (session start + `validate`). | crit E-6 | adopted (run stamping = separate decision) |
| 19 | D12 moves to **collection time**. An explicitly non-guaranteed grade gives a collection-time **warning**; refusal is parked with `allow_grade` (sequence/limit design). | crit 3.5, K15 | adopted |
| 20 | Tables: multi-key `columns:` = cross product in written order; `set:` may target `tempco.add`; cells come from source text; errors cite `tables[i].data[row][col]`. | crit 3.7, C12 | adopted |
| 21 | Error rewrites for YAML indicator traps (`%`, `*`, `&`, `!`, `@`, `` ` ``, `{4, 5}`, flow-map comma decimal, `- ` in a value) + a lint for a comment that looks like a tolerance (`3.3 V #2 %`). Bracket fix text depends on the declared kind. | crit §2.1, C11 (reproduced) | adopted |
| 22 | §8 adds an **implicit-rules** column and v1-canonical vs v2-printer vs migrate counts; `testerkit show <kind> <id> --resolved` for every kind. | crit Y-1, K1; coordinator | adopted |
| 23 | "One merge rule" restated: one deep-merge applied at different roots (file `extends`, overlay, asset `overrides`, fixture sites) + one keyed-list rule (bands by `id:`, else region). | crit K13 | partly rebutted: sites/overrides *are* the same deep-merge at a different root; the band-list key is the one genuine second rule, now said plainly |
| 24 | "Pin defaults to the characteristic id so the one-liner survives stage 06." | crit Y-1(c) | **rebutted**: it is one more invisible rule, the thing Y-1 itself warns about; the one-liner stays the pin-less (stage-05, attribute, catalog) form |
| 25 | Sweep-name ↔ condition-name mapping (`iout` vs `load`). | crit P8 | deferred: owned by the sequence design (S1-S3); listed as an interaction |

## 0. Executive summary

PROPOSAL (v2):
1. **One quantity-spec primitive** for parts and instruments:
   - levels `nominal/min/max/above/below`, with no `typical` level; grades via `grade` or a `grades:` map;
   - a deviation: part `tolerance` (`%` of nominal), instrument `accuracy`, or `deviation` for error-term attributes;
   - `tempco` and `additional` (both stack), `coverage`;
   - `assume:` (validity, assumed unless contradicted), band `when:` (discriminators), `bands`, `tables`.
2. **Grammar v2**, exact and unit-propagating, with one meaning of `±`. It covers `tcal`/`tacal`, time units, `of reading`, `ppm`, `+/-` and Unicode. Prototype: 268 after-file strings in their slots, 0 errors (246 parsed by the grammar plus 22 free-text values; a syntax-in-slot check only). 13 of the critique's 20 silent misparses are fixed; 7 remain. One-liners are always levels.
3. **The data model is canonical; text is sugar.** Tool saves touch only edited nodes and print sugar (a design; the printer is unprototyped). `migrate` prints sugar and generates `tables:`; the prototype regenerated all E8257D table values from OLD (523 → 26 lines), omitting `resolution` and emitting the `'off'` table transposed.
4. **Declared dimensions:** continuous, discrete, exclusive `option_groups`, add-on `options` (`has/lacks`), and the literal `absent`. `null` means only merge-delete.
5. **Band selection:** most-specific wins, with an atomic acceptance window, stacking adders, meet-closure, `n/a` = unspecified, band `id:` + clipping for variants, and exact arithmetic. OLD: 3,659 touch pairs auto-migrate, 304 need a human, 386 nested pairs change winner.
6. **YAML 1.2 reader**: rejects duplicate keys; spec scalars come from source text (`007`, `1E1`, `1e6` mean what was typed). 0 repo YAML *files* change meaning. Docs: 3 snippets change (intended) and 11 now error.
7. **One spec feeds limits and matching** through one selector. Matching checks envelope, conditions, assumptions, TUR, grade, options, fixture wiring, and `applied` vs measured.
8. **Instrument chain:** the catalog is opt-in reference data; the asset is the physical unit (one owner of model identity); the station role holds resource, driver and mock. Station types become `template: true` stations; instance keys are never inherited; tag = nearest template.
9. **Fixtures:** name = key; `net` derived when a part exists; `parts:` is a compatibility check only; sites deep-merge over the shared connections.
10. **`testerkit.yaml` (repo) + `testerkit.local.yaml` (machine)**, same schema, with an "overrides active" banner.
11. **Two override mechanisms**, stated plainly: one deep-merge (`extends`, overlay, asset overrides, sites) + one band-list key rule.
12. **Failure posture:**
    - one strict reader everywhere;
    - no vacuous pass, checked at collection;
    - file:line + fix + did-you-mean errors, including YAML-trap rewrites;
    - `--resolved` for every kind.
13. **Migration:** read-time upgrade forever (history reader); authors see only new names; `migrate` prints sugar.
14. **Sidecars/profiles not redesigned** (sequences pending).
15. **Cost honesty:**
    - examples: keys −13 to −15 % by design, lines −35 to −39 %, but *concepts* flat (46 → 47) because keys became inference rules;
    - spec files: keys −18 to −92 %;
    - a v1-policy canonical save would have made every spec-heavy file longer than today by key count (E8257D 627 keys vs 523). `generic_psu` and the ex06 part come out shorter. The line counts assume all-block output; with ruamel's leaf-flow default E8257D is 247 lines, still about 6× the 39-line hand file.

| File kind (today) | After (v2) |
|---|---|
| `testerkit.yaml` | repo scope (no inline profiles, `runner`, `mock_instruments`; relative `data_dir`) |
| — | **new** `testerkit.local.yaml` (machine overlay, gitignored, banner) |
| `<TESTERKIT_HOME>/config.yaml` | unchanged; lowest layer |
| `parts/<id>.yaml` | quantity specs, `applied`, `assume`, one `pin`, `extends` |
| part-folder manifest family | **deleted** |
| `catalog/**` | opt-in reference data; named capabilities; `option_groups`/`options`; `tables` |
| `instruments/<id>.yaml` | per-unit asset via `asset:` |
| `stations/<id>.yaml` | stations + `template: true` stations |
| `stations/types/*` | **deleted** (read-time upgraded to templates) |
| `fixtures/<id>.yaml` | key = name, derived `net`, `parts:` check, sites map |
| `profiles/*` + inline | `profiles/*` only (shape unchanged) |
| sidecars | unchanged |
| **11 kinds** | **10** (−2, +1 overlay) |

Owner decisions: §10 (D1-D14).

## 1. Spec primitives ("best of both")

### 1.0 What each side contributes

| From the friend's format (diary) | From TesterKit's model (audit §1, §4.2) |
|---|---|
| A flat, named spec | `function` + `direction` for matching and routing |
| Conditions inline, unit next to the number | Accuracy composition `pct_reading + pct_range + absolute` (2,658 OLD blocks combine terms) |
| Half-open intervals | Derated `range` per band (735 OLD bands); `resolution` (1,520 blocks, audit-rev row 40) |
| All-of option sets | Controls vs conditions vs attributes; channels; readback |
| Explicit absence | Variants, pins/nets, `datasheet_ref` → `spec_ref` |

FINDING: the friend's literal does not load (`[-20, 10) dBm` ParserError, `[1e6, 1e8] Hz` ParserError, `{4, 5}&` ScannerError, `None` → the string `'None'`; prior §6e, prior-rev rows 1-4). An unquoted closed `[1, 4]` loads silently as a list, i.e. any-of (`capability.py:592-594`). The likelier typo `{4, 5}` loads silently as the mapping `{4: None, 5: None}` (reproduced, `repro_critique.out`).

PROPOSAL in one paragraph: keep TesterKit's structure and adopt the friend's ergonomics.
- **Grammar.** One published string grammar for quantities, intervals and deviations. It is exact (Decimal), unit-propagating, and gives `±` the same meaning in every slot.
- **Text vs model.** A tool writer re-prints the simplest sugar that round-trips. The canonical form is the *data model*, which JSON Schema describes; it is not a second text form tools force on files.
- **Conditions.** Declared dimensions, with exclusive option groups, add-on option sets and an explicit `absent`.
- **Validity vs selection.** `assume:` (validity, assumed unless contradicted) is separate from band `when:` (discriminators).
- **Band selection.** Deterministic, most-specific-wins, with an atomic acceptance window, stacking adders and meet-closure.
- **Also:** tempco, grade, units and datasheet tables.
- **Reader.** YAML 1.2, plus source-text reading for every spec scalar.

### 1.1 Loader and typing (closes `1e6`, `007`, `1E1`, duplicate keys)

FINDINGS:
- Under PyYAML, an unquoted `1e6` stays the string `'1e6'`. Union-with-str fields keep it, and those bands never match (prior-rev row 8a).
- `on:` loads as the key `True` (ai-rev row 14). Duplicate keys keep the last value (mut M7; reproduced).
- `007` loads as int 7 in **both** PyYAML and YAML 1.2. YAML 1.2 reads `1E1` as 10.0 (`repro_critique.out`).
- Loading every repo YAML *file* (examples/, tests/, src/testerkit/, evals/: 57 files) with PyYAML vs ruamel 1.2 gives identical data. In OLD, 31 files differ in 811 leaves, all `str → float` (`design/loader_diff.out`, fc L1).
- Fenced YAML in `docs/`: 3 of 181 snippets change meaning (`retry: {on: …}`, the intended fix), and 11 raise `DuplicateKeyError` (fc L10).
- Speed on the 91k-line OLD catalog: PyYAML `safe_load` 1.73 s, `CSafeLoader` 0.22 s, ruamel safe 2.73 s, ruamel round-trip 3.81 s. Round-trip is ≈2.2× today's pure-Python reader and ≈17× `CSafeLoader` (fc L6).

PROPOSAL P1.1:
1. **Reader: YAML 1.2, duplicate keys rejected** (ruamel rejects them by default, reproduced). Every node keeps its line/column (0-based in ruamel; the loader adds 1, fc L5).
2. **Spec scalars are read as source text.** The loader takes each scalar's raw text from the composed node (`yaml.compose` / ruamel `compose`; verified: `options: [007, 1E1, UNT]` composes to raw `'007'`, `'1E1'`, `'UNT'`). Spec slots (quantities, intervals, deviations, option codes, discrete values) are parsed from that text by the grammar. So `007`, `1E1`, `1e6` and `3.3` mean what was typed, and **numbers are `Decimal`** (crit #4). In v1's prototype `100 µA` was `9.999999999999999e-05` and a reading of exactly 1e-4 A failed `max 100 µA` (reproduced). The v2 prototype gives `Decimal('0.000100')`, `0.0001 ≤ limit` is True, and `700 mV == 0.7 V` (`grammar_v2.out`).
3. Non-spec fields (`mock_config` values, `runner`, booleans) keep YAML 1.2 typing.
4. **Known split:** user scripts that read the same files with PyYAML will see `on`/`off`/`1E1`/`1:30` differently. Documented in the migration notes.
5. Large catalogs are parsed once and cached (UI).

### 1.2 One string grammar; the data model is canonical, sugar is what tools print

Candidates evaluated (v1 table unchanged in substance; all checked with both loaders):

| Criterion | `"[-20, 10) dBm"` | `-20 dBm <= p < 10 dBm` | `{min: -20 dBm, below: 10 dBm}` |
|---|---|---|---|
| Unquoted YAML | ParserError; closed `[a, b]` silently any-of | plain scalar. A leading `>` must be written with the variable or `above` | yes |
| Openness / unit per bound | yes / no | yes / yes | yes / yes |
| Datasheet-native | no | R&S (prior §3c) | TI/ECLASS MIN/MAX |
| JSON Schema | `pattern` only | `pattern` only | typed keys |
| Backward compatible | — | — | `{min, max, unit}` = today's `RangeSpec` |

PROPOSAL P1.2.

**Model.** An interval is `{min|above, max|below, unit}` (`min/max` inclusive, `above/below` exclusive; 1:1 with `Comparator` GE/GT/LE/LT, `models/enums.py:264-294`). The mapping form is always accepted and is what JSON Schema describes. *Naming precedent only:* `below:` already appears in the `LimitStepConfig` docstring (`models/test_config.py:596-607`), but nothing reads it (fc C1).

**Grammar v2** (published; prototype `v2/grammar_v2.py`, run log `grammar_v2.out`):
```
interval  := qty "to" qty                  # closed; a unit-less side takes the partner's unit: 1 to 100 MHz
           | ("min"|"max"|"above"|"below") qty
           | ("<"|"<="|"≤") qty            # YAML-safe; ">" must be written with the variable or `above`
           | qty OP NAME OP qty | NAME OP qty          # 200 kHz < f <= 3 GHz ; f > 3 GHz
           | centre "±" dev               # 5 V ± 10 % = 4.5..5.5 V (same meaning as in a level)
           | qty                          # a point: load: 0.5 A
centre    := qty | "tcal" | "tacal"       # asset calibration / last auto-cal temperature
dev       := term ("+" term)* | "+" term "/" "-" term    # spaces around "+" optional; 1e+6 is not split
term      := NUM ("%" | "ppm") [rdg | reading | "of reading" | rng | range | "of range"] | NUM UNIT
level     := qty | qty "±" dev | qty "+" term "/" "-" term | any interval form except the point
qty       := NUM [UNIT]       NUM := [-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?
```
Rules (each a rule-2 error with fix text when broken):
- `±` always means centre ± deviation. `%` is relative to the centre. The same string means the same thing in a `when` and in a characteristic (crit G-1b).
- A deviation term without a unit is an error ("`2` of what? write `2 %` or `2 V`"). So are a bare-number tolerance and a duplicate term (`rdg + rdg`, two absolutes).
- Prefixes combine only with canonical-case units (`mOhm`, `MOhm`, `kΩ`). `mohm` → "did you mean `mOhm`?"; `KΩ` → "did you mean `kOhm`?".
- Before lexing: NFKC normalisation, U+03BC → µ, U+2212/U+2013 → `-`, `+/-` → `±`.
- Time units `s ms min h d wk mo y` (never prefixed except `s`). `min` is a unit only after a number (`min 60 min` = at least 60 minutes).
- Brackets: rejected. The fix text depends on the declared dimension: continuous → the interval rewrite; discrete → "list the allowed values: `[10, 100]`" (crit C11).

Prototype results (verbatim from `grammar_v2.out`):
- `'1 to 100 MHz' -> {'min': Decimal('1E+6'), 'max': Decimal('1.00E+8'), 'unit': 'Hz'}`
- `'5 V ± 10 %' -> {'min': Decimal('4.5'), 'max': Decimal('5.5'), …}`
- `'tcal ± 5 degC' -> {'ref': 'tcal', 'half_width': Decimal('5'), …}`
- `'3.3 V ± 2' -> ERROR '2' has no unit`
- `'10 mohm' -> ERROR … did you mean 'mOhm'?`
- `'0.0001% of reading + 0.0001% of range' -> {pct_reading, pct_range}`
- `'0.0002 % rdg + 0.0001 % rng'` as a one-liner → `ERROR … looks like a deviation; one-liners are levels — write {deviation: …}`

**What tools write (crit #1, K1, §6.2; adopted).** v1 said tool writers emit the canonical *mapping*. My recount shows that this policy erases the design's savings (§8: E8257D v1-canonical re-emission = 630 lines all-block, 627 keys, vs 39 hand / 523 today; 247 lines with ruamel's leaf-flow default, still 6× the hand file). v2 instead:
- *Hand edits are never rewritten.*
- A UI/MCP save rewrites **only the edited nodes**. This is a design assertion: no save printer was prototyped, and a plain ruamel round-trip does not deliver it (it re-emits the whole document and normalises the column-aligned flow mappings; byte-identical for only 19 of 27 after-files even when tuned). It needs a node-splicing writer, or the doc must accept whitespace normalisation on first save. The printer prints the simplest sugar that parses back to the same model: engineering prefix, `±`, `to`, `max`, tables kept.
- `testerkit migrate` prints sugar and **generates `tables:`** where a band list forms a grid. The prototype `migrate_proto.py` regenerates every value (80 of 80 cells) of both hand tables from OLD data mechanically: E8257D power 523 → 26 lines; 34461A DCV signal → 14 lines. These counts exclude the signal `resolution` (dropped by the prototype, at least 1 line / 1 key each) and, for the 34461A, the `full_scales:` declaration that `rows: full_scale` needs (at least 1 more); the E8257D `'off'` table comes out transposed (rows = frequency, columns = power). The output closes epsilon gaps at the rounder endpoint and gives touching endpoints to the earlier band (`v2/mig/*.sugar.yaml`).

**JSON Schema / editors (crit §2.3, accepted as a limit).** Each sugar slot gets a `pattern` for shape, plus `examples`. Key completion exists only for the mapping form. Semantics (units vs declared dimension, slot meaning) are load-time checks surfaced by `validate` and an editor-side `testerkit validate --stdin` hook, not by JSON Schema.

### 1.3 Dimensions, option groups, set semantics, absence

FINDINGS:
- `when` values are an untagged union; a list is any-of; an absent param means no match; a non-numeric value against a range silently matches (`capability.py:570-598`).
- Capability-level `when` keys are never validated (audit-rev row 17). There is no all-of and no absence (audit G3).
- OLD option keys are mostly **exclusive choices** (`phase_noise_option: standard | UNX | UNY…`). Treating them as a `has` set would turn **378** sibling pairs that are disjoint today into intersecting pairs (my recount over the 11 option-named keys, `option_pairs.out`: N5186A 200, M9484C 100, E8257D 78; crit M-1 counted 336 — same direction, different key set).

PROPOSAL P1.3 — every `when`/`assume` key names a **declared dimension**. `when`/`assume` keys always mean dimensions, never characteristics (crit P2). Names are unique within a capability across signals, conditions, controls and attributes (crit C8; extends today's disjointness check, `capability.py:465-476`).

| Declaration | Kind | Allowed values in `when`/`assume` |
|---|---|---|
| `frequency: 9 kHz to 6 GHz` / `{range: 0.01 to 10, default: 1}` | continuous | interval, point |
| `calibration_interval: [24 h, 90 d, 1 y, 2 y]` / `{values: [...], default: …}` | discrete | scalar; list = any-of; `{in}`, `{not_in}` |
| catalog root `option_groups: {phase_noise: [UNX, UNY]}` | discrete, **exclusive**; value from the asset's installed list, `standard` when none | as discrete |
| catalog root `options: [1EA, UNT]` → dimension `options` | **set** (independent add-ons) | scalar = has; `{has}`, `{has_any}`, `{lacks}` |
| any | — | `absent` = not installed / not set |

- Absence is the reserved literal `absent`; that scalar is the canonical form (D14). The mapping `{absent: true}` is the critique's option and is not adopted. `null`, `~` and an **empty value** are errors in a `when` ("value missing"; crit #10). Reproduced: `when: {attenuator: }` loads as `None` in both loaders, which v1 would have read as "absent".
- A bare list on a set dimension is rejected ("write `{has: [4, 5]}` or `{has_any: [4, 5]}`"). `{4, 5}` (loads as a mapping) gets the same did-you-mean.
- A discrete value on a continuous dimension, or an interval on a discrete dimension, is an error (crit K10).
- Selected full scale: a signal declares `full_scales: [100 mV, 1 V, …]`. `full_scale` in a `when` is the selected one and feeds `% rng` (crit K7; v1 overloaded `range`).
- Operating-point values come from: vector params (sweep names), then declared `default:`, then the asset (installed options, option groups, calibration interval, `tcal`/`tacal`), then station/profile (interaction, not redesigned). Mapping a test's sweep name to a differently named dimension (`iout` → `load`) is owned by the sequence design (crit P8).

### 1.4 `assume:` (validity, assumed) vs `when:` (discriminator, required)

FINDING (crit C2/S9, a design hole in v1): datasheet footnotes ("60-minute warm-up, 10 or 100 NPLC, autozero on, ACAL within 2 days") are validity conditions that no sweep supplies. v1's "missing dimension fails loudly" made a faithful entry unusable.

PROPOSAL P1.4:
- `assume:` may sit on a capability, signal, attribute or characteristic. It states the spec's **validity domain**. Each assumed condition is **taken as satisfied unless the operating point supplies a contradicting value**. Provenance marks it "assumed: warmup ≥ 60 min".
- If the point contradicts it, the spec does not apply. Matching reports why; limit derivation errors with the contradicted condition.
- Bands keep **`when:` = discriminators**. If a candidate band constrains a dimension that has no value and no default, resolution fails naming it. `tempco` extends a temperature assumption (§1.6).
- Precedent: SysML v2 `assume constraint` vs `require constraint` (prior §5c).

### 1.5 Band selection (v2)

FINDINGS:
- First match wins in three resolvers (`part.py:218-220`, `service.py:447-450`, `sidecar.py:260-264`). ≥352 OLD bands are unreachable (audit-rev row 36). ≥334 epsilon-gap pairs exist (row 34). Variant bands are appended after the base bands (row 50).
- My pair classification of OLD, reproduced independently by fc B1-B11: 3,659 touching pairs, 297 partial overlaps (up to 5 may be `deltaC`/`degC` artifacts, fc B5), 7 duplicates, and 5,476 nested pairs that share a field. **386** of the nested pairs change winner vs first-match (fc B3).
- crit §3.2 sampled 10 of the 386: 6 fixes, 1 conditional, 2 no-ops, 1 unclear, 0 regressions. This is the critique's own judgement on 10 of 386 pairs, and nobody has reviewed it (the sample file and its 2 no-ops reproduce; 69 of the 386 flips are no-ops). I did not re-sample; its caveat stands: value-interval range keys (`input_range: ±5 V`) must migrate to `full_scales`, or "most specific" becomes "best range always".

PROPOSAL P1.5 (v1 rule + crit #3 amendments):
1. **Acceptance window is atomic** (crit S1). The group `{nominal, tolerance, min, max, above, below}` on parts, and `accuracy` (incl. asymmetric) on instruments, is selected as one unit from the most specific band that sets *any* of it. It is never mixed field by field. Other fields (`range`, `resolution`, `tempco`) are selected independently.
2. **Most specific wins**: candidates = bands containing the point that set the field (group). The one whose region is contained in all the others wins.
3. **Adders stack** (crit S2): `additional` and `tempco.add` from *every* matching band are summed. They are exempt from the nesting rule.
4. **Load-time guarantee**: any two bands that set a common field (group) with different values and intersecting regions must nest, **or** a band whose region covers their intersection must set that field (meet-closure; crit S3). Equal values never conflict (crit S4/C9).
   - Errors: partial overlap, e.g. "bands 0 and 4 both set accuracy at temperature 0 degC to 760 degC; neither contains the other; add the missing discriminator or a band for the overlap" (fc B15).
   - Errors: a closed-closed touch, with the fix `0 dBm < p <= 10 dBm`.
   - Warning: an epsilon gap, with the exact rewrite.
5. **`n/a` = unspecified** (crit S6). An `n/a` table cell, or `accuracy: n/a` on a band, *blocks* the default. Matching says "unknown"; limits error. It is not `~`: null keeps its one meaning (§3.5).
6. **Variants** (crit S5): a band may carry `id:`. The merge key is `id`, else the region. A variant can override, replace or delete (`null`) a base band by id. Base bands outside a variant's envelope are **clipped** (inert, shown by `--resolved`), not warned about.
7. Exact arithmetic (§1.1) makes touch/gap detection independent of spelling (`700 mV` = `0.7 V`, crit S7).

**Tables (sugar; crit 3.7 fixes).**
- `tables:` generate bands from a grid *before* the checks. The generator keeps a provenance map, so every error cites `tables[i].data["10 V"][2]`.
- `columns:` with several keys = cross product, in written order. `rows:` names one dimension.
- `set:` targets a field or `tempco.add`.
- Cells are read from source text and go through the deviation grammar after the optional `cell:` template is applied. A float cell no longer crashes (v1 prototype crash reproduced).
- `n/a` = unspecified.

### 1.6 Accuracy composition

FINDINGS (v1 unchanged): `AccuracySpec` linear sum (`capability.py:106-133`); `unit` ignored by limit math (audit-rev row 11); `pct_range ≡ pct_reading` on parts (row 10); 235 tempco attributes in 26 files (row 43); 107 formulas in `unit` (row 45).

PROPOSAL P1.6:

| Field | Sugar | Model | Notes |
|---|---|---|---|
| `accuracy` (instrument signal) | `0.0035 % rdg + 0.0005 % rng`, `0.5 dB`, `+0.5 dB / -1.0 dB`, `5 ppm` | `{pct_reading, pct_range, absolute, unit}` or `{plus, minus}` | bare `%` = of reading |
| `tolerance` (part) | `2 %`, `+5 % / -3 %`, `50 mV` | `{pct, absolute, unit}` | `%` = **of nominal** (key `pct`, crit K2); `rdg`/`rng` rejected on parts |
| `deviation` (instrument attribute that *is* an error term: linearity, regulation, autozero error) | `0.01 % + 2 mV` | as `accuracy` | crit G-2 |
| `tempco` | `{add: 0.0005 % rdg + 0.0001 % rng, per: degC, outside: tcal ± 5 degC}` | same | `tcal` = asset `calibration.temperature` (default 23 °C), `tacal` = last auto-cal temperature (crit C3). Stacks. |
| `additional` (band) | `0.25 dB` | deviation | stacks (§1.5.3) |
| `coverage` | `2` | k | used by matching's uncertainty ratio |

Rules: a `dB` deviation is legal only on log-unit quantities. Multiplicative formulas and proportional adders are not native (**stated loss**).

### 1.7 Grade

PROPOSAL P1.7 (changed, crit K9 + coordinator: grades must not be written as levels):
- Rename `qualifier` → `grade`, values `guaranteed | typical | nominal | supplemental | measured`.
- **Levels** are only `nominal`, `min`, `max`, `above`, `below`. There is no `typical:` level.
- A spec's grade (default `guaranteed`) qualifies the whole statement.
- One quantity with statements of several grades uses a **`grades:` map keyed by grade**. Each value is a full spec with its own bands:
```yaml
switching_speed:
  grades:
    typical: {nominal: 11 ms, bands: [{when: {speed_option: UNY}, nominal: 26 ms}]}
    nominal: {nominal: 7 ms,  bands: [{when: {speed_option: UNY}, nominal: 22 ms}]}
```
- A TI min/typ/max row on a part is `{min: 3.20 V, nominal: 3.30 V, max: 3.45 V}`: TYP becomes the informative centre, and the guaranteed bounds carry the limit. Writing `grades: {typical: {nominal: 3.30 V}}` is the precise form.

### 1.8 Units

PROPOSAL P1.8 (v1 + crit fixes):
- One unit table owned by us does **all parsing** (crit D9: pint's parser would be a second grammar).
- Canonical spellings, plus aliases built from the 209 OLD spellings (audit-rev row 46). Aliases load; tool saves print the canonical spelling.
- Prefixes only on canonical-case units. Time units (§1.2).
- Dimensions convert only within themselves. `digits`/`bits` are their own dimensions, so `resolution: 6.5 digits` and `resolution: 0.01 dB` are both legal and never compared (crit K18).
- Log units: dBm↔W convertible; dB is never absolute.
- Exact Decimal arithmetic.
- Conversion (pint or a table) is an implementation choice behind this layer.

### 1.9 Worked examples (after-files re-checked in slot: `check_after.out`, 268 strings, 0 errors; 246 parsed + 22 free-text values; syntax-in-slot only)

**Friend's spec** — literal (8 lines, does not load) → today's model (16 lines / 36 keys; wrong: capability-level band never read by matching, any-of instead of all-of, `'none'` string, `9e3`/`1e6` strings under PyYAML) → **v2** (17 lines / 18 keys):
```yaml
options: [4, 5, 6]                       # independent add-ons; an asset lists the installed ones
capabilities:
  rf_cw:
    direction: output
    conditions:
      frequency: 9 kHz to 6 GHz
      attenuator: [mech, elec]
    signals:
      amplitude:
        range: -130 dBm to 20 dBm
        bands:
          - when:
              amplitude: -20 dBm <= p < 10 dBm
              frequency: 1 MHz to 100 MHz
              options: {has: [4, 5]}
              attenuator: absent
            accuracy: 0.5 dB
```
Loss: the friend's flatness (depth 10 by my walker vs 5).

**Hard real specs** (before = verbatim OLD excerpt, fc N1-N7 verified identical):

| Spec | Hard because | Before lines / keys | v2 hand | v2 `migrate` output |
|---|---|---|---|---|
| E8257D `rf_cw.signals.power` (`keysight_e8257d.yaml:158-680`) | 47 bands; epsilon gaps; band 0 shadows the 20 `'off'` accuracy bands (the 26 `'on'` bands are reachable, fc N2) | 523 / 523 | 39 / 43 (adds the frequency signal + attenuator declaration) | 26 / 30 (power signal only; excludes `resolution`, at least 1 line / 1 key short) |
| 34461A `dc_voltage` (`keysight_34461a.yaml:74-343`) | range × cal grid; tempco attributes; names encoding conditions | 270 / 248 | 47 / 80, invented items flagged `[I1]`-`[I5]` | signal only: 14 / 15 (excludes `resolution` and the `full_scales:` declaration, at least 2 short) |
| HMP2030 attributes (`rs/rs_hmp2030.yaml:78-86`) | formulas in `unit` | 9 / 9 | 4 / 6 | — |
| Keithley 2001 temperature (`keithley_2001.yaml:1469-1580`) | nested RTD bands; TC bands without discriminator | 112 / 108 | 38 / 62 (all OLD attributes kept; `thermocouple` dimension = my inference, flagged) | — |
| E8257D switching speed (`:687-697`, `:751-778`) | grade used as a when-key | fragment | 13 / 19 (`grades:` map, option group) | — |

E8257D (abridged; `n/a` = unspecified):
```yaml
      power:
        range: -20 dBm to 15 dBm
        resolution: 0.01 dB
        accuracy: 0.6 dB
        tables:
          - set: accuracy
            when: {step_attenuator: 'off'}
            rows: power
            columns:
              frequency: [250 kHz to 2 GHz, 2 GHz < f <= 20 GHz, 20 GHz < f <= 40 GHz, 40 GHz < f <= 50 GHz, 50 GHz < f <= 67 GHz]
            data:
              16 dBm < p <= 20 dBm:   [0.8 dB, 0.8 dB, 1.0 dB, n/a, n/a]
              10 dBm < p <= 16 dBm:   [0.6 dB, 0.8 dB, 1.0 dB, n/a, n/a]
              0 dBm < p <= 10 dBm:    [0.6 dB, 0.8 dB, 0.9 dB, 1.3 dB, 1.5 dB]
              -10 dBm <= p <= 0 dBm:  [0.6 dB, 0.8 dB, 0.9 dB, 0.9 dB, 1.0 dB]
              -20 dBm <= p < -10 dBm: [1.2 dB, 1.2 dB, 1.3 dB, 1.2 dB, n/a]
```
Cells above 15 dBm / below −20 dBm / above 20 GHz lie outside this model's envelope. They serve variants that widen it, and are clipped here (crit S10). OLD gives no wider power envelope for `step_attenuator: 'on'` (flagged in the file).

34461A (core; `[I…]` = invented, flagged):
```yaml
    conditions:
      calibration_interval: {values: [24 h, 90 d, 1 y, 2 y], default: 1 y}   # [I1] default invented
      line_variation: {values: [0 %, 1 %, 3 %], default: 0 %}                # [I2] invented dimension
    signals:
      voltage:
        range: -1000 V to 1000 V
        full_scales: [100 mV, 1 V, 10 V, 100 V, 1000 V]
        resolution: 6.5 digits
        accuracy: 0.0035 % rdg + 0.0005 % rng
        tempco: {add: 0.0005 % rdg + 0.0001 % rng, per: degC, outside: tcal ± 5 degC}   # [I4] window invented
        tables:
          - set: accuracy
            cell: "% rdg + % rng"
            rows: full_scale
            columns: {calibration_interval: [24 h, 90 d, 1 y, 2 y]}
            data:
              100 mV: [0.0030 + 0.0030, 0.0040 + 0.0035, 0.0050 + 0.0035, 0.0065 + 0.0035]
              # … 4 more rows
    attributes:
      overrange: {nominal: 20 %, assume: {full_scale: [100 mV, 1 V, 10 V, 100 V]}}
      ad_linearity: {deviation: 0.0002 % rdg + 0.0001 % rng}
      cmrr: 140 dB
```
LOSS: OLD's two numeric autozero-off conditions become `note` text (fc N4).

**Corpus phenomena → construct** (coverage check):

| Phenomenon | Construct |
|---|---|
| 4,985 bands; grids | bands + `tables:` (migrate generates them) |
| ≥334 epsilon gaps | `above`/`below`/chained; migrate closes them at the rounder endpoint |
| ≥352 unreachable; 3,659 touch / 297 partial / 7 duplicate pairs | P1.5 + migrate (touch: earlier band keeps the endpoint) |
| 378 (crit: 336) option pairs | `option_groups:` (exclusive) → stay disjoint; `options:` + `has/lacks` only for add-ons |
| 235 tempco attributes; 107 unit formulas; 212 accuracy-like attributes | `tempco` (stacking), `deviation:` attributes, `accuracy` |
| 209 unit spellings | unit table + aliases |
| 417 range-setting keys | `full_scales` / `full_scale` |
| 24 `qualifier` when-keys; `*_typical/_max/_min` names | `grades:` map; `min`/`max` levels |
| 75 `note` keys; 53 string attributes | `note:`; `{text: …}` |
| footnote validity conditions | `assume:` |

## 2. Product side — parts

### 2.1 Findings (unchanged from v1, all verified by fc)
- `PartCharacteristic` inherits `Capability` (`part.py:121`), so `function` + `direction` are required (audit §5, red-rev 5a).
- A nominal needs `bands: [{value}]`. `signals.*.value` is accepted and yields no limit (inv-rev 4b). All 20 shipped characteristics are bands-only (audit-rev row 23).
- `derive_limit` ignores band `range`: a range-only band → always pass; value + range → exact (rows 8-9). `pct_range ≡ pct_reading` (row 10).
- Capability-level `when` is never validated (row 17). `base:` replaces whole sections (row 50).
- Example 06 `idle_current` (`direction: input`) matches the PSU current *source*, not its readback (row 6).

### 2.2 PROPOSAL P2 — a characteristic is a quantity spec

| Field | Meaning | Default |
|---|---|---|
| `nominal`, `min`, `max`, `above`, `below` | levels (quantities only) | — |
| `tolerance` | deviation around `nominal` (`%` = of nominal, key `pct`) | — |
| `grade` / `grades:` | grade of the statement / several graded statements (§1.7) | `guaranteed` |
| `unit` | normally from the values | from values |
| `function` | matching / function-aware routing | inferred **only** from V → dc_voltage and A → dc_current, shown as "assumed" in `--resolved` and match results. Any other unit must declare it before matching runs; matching errors with the candidate list (crit 3.4) |
| `applied` | `true` = the bench drives this quantity (stimulus) | `false` = measured |
| `pin` | pin key or list (replaces `pin/pins/net/signal_group`) | needed once a fixture routes it |
| `assume`, `bands`, `tables` | validity domain, discriminated overrides | — |
| `datasheet_ref`, `note` | traceability | — |

- **`direction` on a part is rejected**: "parts use `applied: true` for stimuli; a measured quantity needs nothing".
  - Why a new key (crit #8, adopted with a change): the same word `direction` would otherwise mean instrument frame in the catalog and test frame on parts. That breaks rule 5, and a learner taught today's power-flow `idle_current: direction: input` would silently reintroduce the example-06 mis-pairing.
  - Why `applied` and not the critique's `role:`: pins already have `role:` (`Pin.role: PinRole`, `models/part.py:44-73`).
  - A quantity that is both applied and verified (input voltage set by the PSU and measured for efficiency) is two characteristics. **Stated cost.**
- Part-level `conditions:` declares the dimensions once. Instrument-only fields (`range` envelope, `accuracy`, `resolution`, `signals`, `controls`) are rejected on parts, each with a fix.

**Simplest → full** (each line valid on its own; every string is a *level*):
```yaml
characteristics:
  rail_3v3: 3.3 V ± 2 %                                # 1. nominal + tolerance
  vout: 3.20 V to 3.45 V                               # 2. min..max
  iq: max 100 uA                                       # 3. one-sided (exact: a reading of 100 uA passes)
  rail_1v8: {nominal: 1.8 V, tolerance: 3 %, pin: TP_1V8}          # 4. + pin, once a fixture routes it
  rail_5v0:                                            # 5. asymmetric, validity domain, discriminated band
    nominal: 5 V
    tolerance: +3 % / -2 %
    pin: TP_5V0
    datasheet_ref: DS-001 Table 7
    assume: {temperature: -40 degC to 125 degC}
    bands:
      - {when: {load: above 1 A}, tolerance: +4 % / -3 %}
```
crit Y-1(c) objects that the one-liner disappears once a fixture needs `pin:`. **Rebutted**: defaulting `pin` to a pin whose key equals the characteristic id would add one more invisible rule. The one-liner remains the form for stage 05, for attributes and for catalogs.

### 2.3 Limit derivation

| At the selected point (acceptance window chosen atomically, §1.5.1) | Limit |
|---|---|
| `min`/`max`/`above`/`below` | bounds; comparator from bound kinds (GELE, GELT, GTLE, GTLT, GE, LE, GT, LT); `nominal` informative |
| `nominal` + `tolerance` | nominal ± deviation, exact Decimal; asymmetric honoured |
| `nominal` only | no bounds. A test limit must supply them (`tolerance_pct`/`tolerance_abs`, as example 06 does). **Checked at collection**: "test_x verifies rail_3v3, which has a nominal but no tolerance or min/max; add one to the part or the limit" (crit 3.5) |
| statement with a non-guaranteed grade **written explicitly** | at collection: a warning, not an error. `verify` records the result, and `spec_ref` says `(typical)`. Refusal or `allow_grade` waits for the sequence/limit design (crit 3.5, K15). A spec with no `grade:` is `guaranteed` (default) |
| `assume` contradicted / band dimension missing / `n/a` | error naming the condition (§1.4-§1.5) |

Unchanged from v1:
- units convert to the characteristic's unit;
- `spec_ref = datasheet_ref @ conditions` on every path;
- sidecar `tolerance_pct` keeps the band's nominal and replaces its tolerance;
- `guardband_pct` and `--guardband` apply.

### 2.4 Inheritance — `extends:` everywhere (crit K5)
`base:` becomes `extends:` for parts and catalog variants. It is read-time upgraded (§7). The merge is the one deep-merge (§3.5): named maps merge by key; spec values and lists replace; `null` deletes; bands merge by `id:`, else region.

### 2.5 Before / after

**Example 06/07 part** (37 lines / 37 keys → 12 / 25; `v2/after/ex06/parts/buck_3v3.yaml`):
```yaml
part_number: DEMO-BUCK-3V3
name: Demo 3.3 V Buck Converter
revision: A
description: 5 V to 3.3 V buck converter, 500 mA max.
pins:
  TP_VIN:  {name: TP1, net: VIN_5V}
  TP_VOUT: {name: TP2, net: VOUT_3V3}
  TP_GND:  {name: TP3, net: GND}
characteristics:
  input_voltage: {nominal: 5 V, applied: true, pin: TP_VIN}
  rail_3v3:      {nominal: 3.3 V, pin: TP_VOUT}
  idle_current:  {nominal: 50 mA, pin: TP_VIN}
```
Behaviour change: `idle_current` is measured, so matching pairs it with the PSU's current *readback*, which is what the test uses (audit-rev row 6).

**Test-fixture part** (`tests/fixtures/specs/power_board_v1.yaml`, 116 / 114 → 50 / 93; `v2/after/power_board_v1.yaml`), core:
```yaml
conditions:                      # envelopes inferred from the values used (C5 migration rule)
  temperature: -40 degC to 85 degC
  load: 0 A to 1 A
  input_voltage: 4.5 V to 5.5 V
characteristics:
  rail_5v_input:
    nominal: 5 V
    applied: true
    pin: VIN                       # OLD `net: VIN` → the unique pin on that net
    assume: {load: 0.5 A}
    bands:
      - {when: {temperature: 25 degC}, tolerance: 5 %}
      - {when: {temperature: -40 degC}, tolerance: 7 %}
      - {when: {temperature: 85 degC}, tolerance: 6 %}
  quiescent_current:
    pin: IIN
    assume: {load: 0 A}
    bands:
      - {when: {temperature: 25 degC}, max: 10 mA}    # FLAGGED: OLD bare `value`; max is my reading
      - {when: {temperature: 85 degC}, max: 15 mA}
```

## 3. Instrument side — catalog, assets, stations, station types

### 3.1 Findings (v1, with fc corrections)
- **Catalog:** reached at run time only as a driver fallback (red-rev 2a). Example catalogs are bundled copies (2d). No catalog-type vs role-type check (2f).
- **Variants:** lose `model/driver/form_factor/scaffold`; bands appended (inv-rev 4e, audit-rev row 50).
- **Vocabulary:** `channels` has three meanings; type aliases are not normalised on load (inv-rev row 5).
- **Strictness:** `extra=forbid` contradicts the documented additive-minor promise; OLD validates 0/169 (inv-rev rows 7c, 13).
- **Matching gaps:** instrument conditions/attributes are never matched; no per-unit spec (audit G17/G18).
- **Assets:** joined by role name; asset `resource` never read (inv-rev 3a).
  - `station init` writes a station file that does not load, and an asset file that loads but never joins (inv-rev 3b; fc C19).
- **Station types:** only a role-type string check; `driver` required but unread; a missing type file is skipped silently, and so is a broken one (red-rev 3a-3d; mut: **31** INCONSISTENT after removing 8 artifacts, fc C20).
  - The `station_type` tag is a run column (red-rev 3e).
- **`mock_config` typos:** the mocked method returns `None` → green pytest with an errored row (mut; fc C21).

### 3.2 PROPOSAL P3.2 — catalog entry = opt-in reference data, same primitives

- **`capabilities`:** a named map. The key is the function unless `function:` is given.
- **Options at the root:** `option_groups:` (exclusive choices → discrete dimensions) and `options:` (independent add-ons → set dimension), §1.3. Option codes are read as source text.
- **Root `channels`:** accepts range keys (`CH[1:2]: {...}`). A capability's `channels` is always a **list** (crit K17).
- **Signals and attributes:**
  - a signal one-liner is its envelope (`voltage: 0 V to 30 V`);
  - attribute one-liners are levels;
  - error-term attributes use `{deviation: …}`;
  - non-numeric attributes use `{text: …}`.
- **Declarations and names:** `conditions`/`controls` use the §1.3 forms (`values:` for discrete). Names are unique per capability.
- **Defaults:** `id` = stem; `name` derived; `type` aliases normalised on load.
- **`assume:`** is allowed at capability level (footnote conditions, §1.4).
- **Forward compatibility (D6):** an optional `catalog_schema: "1.2"`. Unknown keys are errors unless the file declares a newer minor → one warning.
- **Variants:** `extends:` (was `base:`). All root scalars inherit; `model` must differ. Bands merge by `id:`/region, and base bands outside the variant's envelope are clipped (§1.5.6).

**Bundled `generic_psu.yaml`** (77 / 65 → 27 / 36; design-free drops disclosed: `id`, `scaffold: true`, `name` → derived "Generic PSU"; fc N15):
```yaml
manufacturer: Generic
model: PSU
description: Programmable DC power supply for sourcing voltage and current to UUT
type: psu
channels:
  CH[1:2]: {terminals: [hi, lo], connector: binding_post, ground: floating}
capabilities:
  dc_voltage:
    direction: output
    channels: [CH1, CH2]
    signals: {voltage: 0 V to 30 V, current: 0 A to 5 A}
  dc_current:
    direction: output
    channels: [CH1, CH2]
    signals: {current: 0 A to 5 A, voltage: 0 V to 30 V}
  dc_voltage_readback:
    function: dc_voltage
    direction: input
    readback: true
    channels: [CH1, CH2]
    signals: {voltage: 0 V to 30 V}
  # dc_current_readback: same shape
```

**OLD variant** (`keysight/keysight_n5186a_503.yaml`, 20 lines). Today it re-lists the capability and appends a range-only band:
```yaml
extends: keysight_n5186a
model: N5186A-503
name: Keysight N5186A-503 (9 kHz – 3 GHz)     # display suffix can't be derived
capabilities:
  rf_cw:
    signals:
      frequency: {range: 9 kHz to 3 GHz}
```
Base bands above 3 GHz are clipped (inert), not warned about (crit S5).

### 3.3 PROPOSAL P3.3 — asset = the physical unit, referenced explicitly
```yaml
# instruments/dmm_sn1234.yaml
catalog_ref: keysight_34461a
serial: MY12345678
options: []                         # installed add-ons; also determines each option group's value
calibration: {last: 2026-01-10, due: 2027-01-10, interval: 1 y, temperature: 23.4 degC}   # optional
overrides:
  capabilities:
    dc_voltage:
      signals:
        voltage: {accuracy: 0.0040 % rdg + 0.0006 % rng}
```
- **Reference:** a station role gives `asset: dmm_sn1234`.
- **One owner per fact (crit K14):** when `asset:` is present, the role's `catalog_ref` and `type` are **rejected** ("the asset names the model"). The role keeps `resource`, `driver` and mocking. Asset `resource`/`driver` are removed.
- **Checks:** an asset assigned to two stations is an error (crit E-4).
- **Calibration data (crit E-5):** optional and importable from a cal system. A past `due` date is a warning, never a run blocker.
- The role-name join gets a deprecation warning for one release, then an error.

### 3.4 PROPOSAL P3.4 — station; station types become templates

- **Role fields:**
  - `id` = stem;
  - `type` optional when `catalog_ref` supplies it (both present → must agree);
  - when the role sets `asset:`, the role's `catalog_ref` and `type` are **rejected** ("the asset names the model"), as in §3.3 and §6.3;
  - `channels` → `channel_kinds` (enum-checked at load);
  - `mock_config` keys checked against the driver class (an unknown key is an error with did-you-mean). This closes the `mock_config`-typo → `None` hole.
- **Templates (crit #6 / E-1 / E-2 / E-3, adopted):**
  - `template: true` marks a station that other stations extend. A template cannot be selected for a run.
  - **Only templates can be extended.**
  - **Instance keys (`resource`, `asset`, `serial`) are never inherited.** `bench_02: {extends: bench_01}` would otherwise drive bench_01's instruments over the LAN.
  - `stations/types/` is deleted as a file kind (read-time upgraded into templates, §7).
- **`station_type` tag:** the nearest template in the `extends` chain, or an explicit `station_type:` string. An explicit tag needs no template file (crit K16).
- **Compatibility:**
  - a profile's `station_type: X` accepts a station whose tag is X;
  - when X is a template, the station must also have every role of X;
  - fixture compatibility is derived: every fixture `instrument:` role must exist on the selected station.
- **Resolution:** one station-resolution path for `connect()` and pytest (red-rev 8a). The machine-specific station goes in the overlay (§4.3).

Example 07 (35 lines / 40 keys → 2 files, 24 lines / 33 keys; prose kept as in today's files; no invented `name`):
```yaml
# stations/bench.yaml
template: true
description: |
  Minimal bench station-type — a PSU to source the UUT input and a DMM
  to measure the UUT output. Concrete bench instances declare which
  resources (GPIB, TCP/IP, etc.) play each role.
instruments:
  psu: {driver: drivers.PSU, catalog_ref: generic_psu}
  dmm: {driver: drivers.DMM, catalog_ref: generic_dmm}

# stations/bench_01.yaml
name: Bench 01
extends: bench
description: Minimal bench — PSU sources the rail input, DMM measures the rail.
instruments:
  psu:
    resource: TCPIP::192.168.1.101::INSTR
    mock_config: {…as today…}
  dmm:
    resource: TCPIP::192.168.1.102::INSTR
    mock_config: {…as today…}
```
Example 06 station: drop `id` and both role `type`s (derived from `catalog_ref`); keep the explicit `station_type: bench` tag. Example 12: drop `id`; keep `type` (no catalog) and the explicit tag.

### 3.5 Inheritance and overrides — stated honestly (crit K13)

PROPOSAL P3.5 has two mechanisms, not one:
1. **One deep-merge operation.** Named maps merge by key, recursively. Spec values (quantity, interval, deviation) and lists are atomic and replace. `null` deletes the key — and `null` means nothing else anywhere (§1.3).
2. **One keyed-list rule for band lists:** merge by `id:`, else by region, with clipping to the envelope.

| Applied at | Root | Notes |
|---|---|---|
| part / catalog `extends:` | file | was `base:` |
| station `extends:` | file | templates only; instance keys excluded |
| `testerkit.local.yaml` over `testerkit.yaml` | file | §4.3 |
| asset `overrides:` | the catalog entry | |
| fixture `sites.<s>.connections` | the shared `connections` map | |
| profile `extends` / sidecar-profile cascade | — | **interaction only** (sequences pending). Recommend the same deep-merge, so `mocks: []` clears because lists replace |

## 4. Fixtures and testerkit.yaml

### 4.1 Fixtures

FINDINGS (v1):
- `name:` repeats the key; the *name* is stamped while binding uses the key (inv-rev 4a).
- `net` duplicates the part pin's net but is stamped on rows (`run_scope.py:164-165`).
- Sites are copies; `connections`/`sites` are exclusive (inv-rev 4c). Unquoted channel ints fail. `part_id` is unchecked.
- Per-site channels never reach drivers (red-rev 7a).
- A fixture schema error is demoted to a RuntimeWarning, and bound tests then pass with zero measurements. The stored run outcome is `done`; 62 of 63 cases (fc C23).

PROPOSAL P4.1:
- **Names:** connection name = key; `name:` is removed (read-time upgraded when equal to the key, an error when it differs).
- **`net`:** optional — derived from the part pin when a part is active, still stamped, and an error if it disagrees. With no part, `net` stays explicit (example 12; fc N12).
- **Channels:** `instrument_channel` ints are coerced to strings and validated against the role's catalog channels.
- **`parts: [buck_3v3, buck_5v0]`:** the parts this fixture fits — a **compatibility check only** (crit E-7). Part selection stays `--part` > `--uut-part-number` > the single file in `parts/`. Old `part_id`/`part_family` are read-time upgraded into `parts`.
- **Sites:** `sites:` is a map keyed by site name (order = site index). Each site deep-merges over the shared `connections` (§3.5). A site key naming no shared connection is an error.
- **Cross-file checks:** `uut_pin` ∈ part pins; `instrument` ∈ station roles; two same-function connections on one pin → error.
- **Not closed:** per-site channel delivery to driver calls is a runtime-API decision (D11).

Example 12 fixture (42 / 38 → 14 / 26). `part_id` dropped because it dangled; `net` kept:
```yaml
name: Dual-Site Bench Fixture
description: >- …
connections:
  vout: {uut_pin: TP_VOUT, net: VOUT_3V3, instrument: dmm, instrument_terminal: hi}
  vin:  {uut_pin: TP_VIN,  net: VIN_5V,   instrument: psu, instrument_terminal: hi}
sites:
  left:  {connections: {vout: {instrument_channel: 1}, vin: {instrument_channel: 1}}}
  right: {connections: {vout: {instrument_channel: 2}, vin: {instrument_channel: 2}}}
```
Example 06/07 fixture (19 / 19 → 6 / 14):
```yaml
name: Buck 3.3 V Bench Fixture
description: Direct-wire bench fixture — PSU on VIN, DMM on VOUT.
parts: [buck_3v3]
connections:
  vin_source:   {uut_pin: TP_VIN,  instrument: psu, instrument_channel: CH1, instrument_terminal: hi}
  vout_measure: {uut_pin: TP_VOUT, instrument: dmm, instrument_channel: 1,   instrument_terminal: hi}
```

### 4.2 testerkit.yaml findings (fc C25 wording)
- `name` stays required (red P3: the fallback changes `project_name` on a repo rename). `runner:` is dead.
- Inline `profiles:` duplicates the `profiles/` directory. `mock_instruments` duplicates `pytest.ini` in 9 examples (red-rev 8b).
- Per-machine values are committed to git (red-rev 8d).
- `load_project_defaults` swallows any error in testerkit.yaml or a profile and falls back to defaults, which drops `data_dir`, defaults and profiles.
  - Without `-q`, a `UserWarning` appears, and it names `testerkit.yaml` even when a profile is the broken file. A full run then INTERNALERRORs (exit 3).
  - Only `--collect-only -q` is fully silent (inv-rev 2a; human-rev F37c).

### 4.3 PROPOSAL P4.3 — repo scope + machine overlay

Same schema in each layer, merged with the deep-merge. Precedence: CLI/env > `testerkit.local.yaml` (gitignored, next to the repo file) > `testerkit.yaml` > `<TESTERKIT_HOME>/config.yaml`.

| Key | Repo | Machine overlay | Notes |
|---|---|---|---|
| `name`, `required_inputs` | yes | rejected | project identity |
| `default_station`, `default_fixture`, `default_profile` | yes | yes | |
| `data_dir` | relative only | any; absolute only here | |
| `mock_instruments` | rejected (fix: `pytest.ini` addopts) | yes | |
| `server.url`, tuning blocks | yes | yes | GlobalConfig.url = lowest layer |
| inline `profiles:`, `runner:` | removed | — | |

- **Banner (crit E-6, adopted):** at session start and in `validate`, print every key the overlay changes. Example: `testerkit: local overrides active (testerkit.local.yaml): default_profile=development`. The overlay can otherwise loosen limits invisibly to CI. Stamping overlay keys on runs would be a data-model addition and is **not** proposed here.
- **One failure posture:** every reader calls the same strict loader. Pytest stops with a `UsageError` naming the broken file (e.g. `profiles/dev.yaml:4`), the field and the fix. Only a *missing* file falls back to defaults.

Example 06 `testerkit.yaml` (5 keys → 4): `name`, `data_dir: data`, `default_station`, `default_fixture`. Example 07 adds `default_profile`; example 12 is like 06.

## 5. Matching and limits — one source of truth

### 5.1 Findings (v1, verified)
- Limits read capability-level `bands` only, while matching reads `signals` + `conditions` (audit-rev rows 1-3).
- Matching depth defaults to RANGE, so accuracy is never checked (row 49). Assignment is greedy first-unused. Readback is not filtered, although MCP says it is (row 5).
- The designer UI has a second matcher (row 7). Instrument conditions are never compared (G17). No units (row 12).

### 5.2 PROPOSAL P5 — one spec, one selector, one matcher
1. **One source:** the part characteristic is both the limit source and the matching requirement.
2. **One selector**, `select(spec, field_or_group, point) → value + provenance`. Provenance = band `id`/region, grade, assumed conditions, clipped/unspecified.
   - It implements §1.3-§1.5: atomic acceptance window, stacking adders, meet-closure, `n/a`, exact units.
   - It replaces `band_matches`, `get_spec_at`, `_get_spec_field` and the designer's matcher.
3. **The requirement is derived from the characteristic**, with nothing extra to type:

| Requirement | From |
|---|---|
| function | `function`, or assumed from V/A ("assumed" in the result); any other unit without `function` → match-time error listing candidate functions |
| instrument direction | measured → instrument `input`; `applied: true` → instrument `output` (each side keeps its own key, so no frame inversion in one word) |
| value envelope | the acceptance window per region |
| operating points | `assume` (assumed) + band regions (box corners, points) + sweep values when known |
| required accuracy | tolerance ÷ TUR (default 4:1, a match-call parameter) |
| candidates | roles wired to the pin when a fixture is active, else every role |

4. **Capability check**, each failure a reason with the point:
   - function and direction;
   - the envelope ⊆ the derated signal range (exact, converted);
   - the operating point lies inside the instrument's declared condition envelopes, and does not contradict its `assume:`;
   - instrument accuracy (incl. stacked tempco and adders) ≤ the required accuracy, giving a TUR score;
   - grade: a statement explicitly graded below `guaranteed` gets a collection-time warning and the result is recorded with `(typical)` in `spec_ref`; refusal waits for `allow_grade`, which is parked (§2.3);
   - installed options and option groups from the role's asset (else catalog defaults, marked "assumed");
   - `n/a` → "unknown", never compatible;
   - readback ranked below dedicated instruments.
5. **Assignment:** maximise the minimum TUR.

Example 06 under P5 (by reading — a design claim, not executed):
- `rail_3v3` → the DMM (wired to TP_VOUT). Today: the PSU readback (audit-rev row 4).
- `idle_current` (measured) → the PSU current *readback* (TP_VIN is wired to the PSU). Today: the current source (row 6).
- `input_voltage` (`applied: true`) → the PSU `dc_voltage` *output*, and the check now asks whether it can *source* 5 V (crit 3.3's hidden-stimulus case is closed by the explicit flag).

### 5.3 Limits
§2.3. The sidecar/profile limit *shape* is not redesigned (sequences pending). Its `when:` bands use the same grammar and selector, so there is one dialect (human F14). `allow_grade` is parked (crit K15).

## 6. Errors (rule 2)

### 6.1 Findings (fc C26 numbers)
Mutation sweep, 2,785 mutations, after its review (`mut` + review):
- LOUD-ACTIONABLE 204, LOUD-UNHELPFUL 1,090, SILENT-DEFAULT **754**, INCONSISTENT **505**, SILENT-WRONG 232. 11 of the 232 SILENT-WRONG are baseline mock-erasure artifacts.
- Reader disagreements: 1,106 (strict loader fails while lenient lookups return None/defaults); 327 cross-file errors that `validate` never sees.

Also:
- Duplicate keys keep the last value (reproduced).
- Enum errors dump 68 values (human-rev F31).
- Sidecar errors name the `.py`, not the `.yaml` (mut).
- YAML indicator traps (reproduced, `repro_critique.out`):

| Typed | What YAML does |
|---|---|
| `cell: % rdg + % rng` | ScannerError |
| `x: - 20 dBm` | ScannerError |
| `{4, 5}` | the mapping `{4: None, 5: None}` |
| `3.3 V #2 %` | `'3.3 V'` (the rest became a comment) |
| `{nominal: 3,3 V, pin: X}` | `{nominal: 3, '3 V': None, …}` |
| `&ref 5 V` | `'5 V'` |
| an empty value | `None` |

### 6.2 PROPOSAL P6 — three hard requirements
- **R-A One failure posture for every reader.** One store function per kind returns a model or a structured `ConfigError` list.
  - Every consumer calls it: pytest, `resolve_data_dir`, `connect()`, UI, API, MCP, `validate`, and the cloud's git reader.
  - No swallowing anywhere (`store.py:306-316, 348-352`; `profiles.py:93-101`; `store.py:1394-1403`; `safe_get_session_fixture`).
  - Listings keep going past a broken file and report it. Pytest refuses to run when a file it *uses* is broken.
- **R-B No vacuous pass**, checked at **collection** wherever the inputs are known (crit 3.5). Each of these is an error:
  - a bound test whose characteristics/connections resolve to zero connections;
  - a sweep that expands to zero vectors;
  - a `tests:` key that matches no collected test;
  - a limit naming a missing characteristic;
  - a verified characteristic with a nominal but no tolerance (§2.3).

  Raw-limit sanity is also checked: `low > high`, tolerance ≤ 0 or ≥ 100 %, and `0 < tolerance_pct < 0.1` → "2 % or 0.02 %?". Bands that can never apply, unspecified grid holes and assumed conditions are listed by `--resolved`; they are not errors.
- **R-C Every message: file:line:column, YAML path, problem, fix, and did-you-mean** (difflib over the valid names in scope). The same text appears in every surface.
```
parts/buck_3v3.yaml:18:9  characteristics.rail_3v3.bands[1].when.lod
  unknown condition 'lod' — this part declares: load, temperature, input_voltage.
  did you mean 'load'?   fix: rename the key, or declare `lod` under conditions:
```
**Rewritten YAML-level errors** (crit §2.1, adopted):

| Input | Message |
|---|---|
| leading `>` | "name the variable (`f > 3 GHz`), use `above 3 GHz`, or quote it" |
| leading `%` (cell template) | "quote templates: `cell: \"% rdg + % rng\"`" |
| `*`, `&`, `!`, `@`, backtick | "YAML treats `&` as an anchor here; quote the value" |
| `{4, 5}` | "did you mean `{has: [4, 5]}`?" |
| flow-map key that looks like a number + unit | "comma decimal? write `3.3 V`" |
| `- ` in a value | "a leading dash plus a space starts a list; write `-20 dBm`" |
| duplicate keys | "`high` appears twice (lines 3 and 5); the second silently won before" |
| empty `when` value | "value missing; write `absent` if you mean not installed" |

- **Lint:** a comment immediately after a spec value that parses as a deviation ("`#2 %`") → "did you mean `3.3 V ± 2 %`? `#` starts a comment" (ruamel round-trip keeps comments).

### 6.3 Load-time checks per file kind

| Kind | Within the file | Cross-file |
|---|---|---|
| all | duplicate keys; unknown keys + did-you-mean; id = stem; read-time upgrade warnings for old shapes | — |
| spec primitives | grammar in slot (§1.2); declared dimensions and kinds; interval vs discrete; `absent` only where meaningful; option codes from text; unit dimension per field; `min ≤ max`; band rules (§1.5) with table-cell provenance; dB only on log units; `pct_range` / `of reading` not on parts; one-liners are levels | — |
| part | pins exist; no `direction`; `extends` exists, no cycles | sweep names ⊇ the band-discriminator dimensions of bound characteristics (interaction; mapping owned by the sequence design) |
| catalog | channels ⊆ root channels; unique names per capability; `type` canonical; variant `model` differs; `catalog_schema` rule | — |
| asset | installed options ⊆ catalog options/groups; ≤ 1 code per exclusive group; `overrides` paths exist | `catalog_ref` exists; assigned to ≤ 1 station |
| station | `template`/`extends` rules; instance keys not inherited; `channel_kinds` enum; with `asset:`, no role `catalog_ref`/`type` | `catalog_ref`/`asset` exist; `mock_config` keys exist on the driver |
| fixture | key = name; sites override only existing connections; no two same-function connections on a pin | `parts` exist; `uut_pin` ∈ part pins; `net` = pin net; `instrument` ∈ station roles; channel ∈ catalog channels |
| testerkit.yaml + overlay | scope rules (§4.3) | `default_*` exist |
| sidecar / profile (shape unchanged) | R-B rows; errors name the `.yaml` | characteristic ids exist; `fixture:` exists |

### 6.4 Surfaces
- `testerkit validate`:
  - detects the file kind **by path**, covering sidecars, profiles, station templates, assets and the overlay;
  - runs cross-file checks;
  - exits non-zero on any error;
  - gains `--type sidecar|profile` and `--stdin` (editor hook).
- The same function backs pytest startup, a new MCP `validate` tool and HTTP `/validate` (parity), and every save (a save refuses to write a file that would not load).
- `testerkit show <kind> <id> --resolved` exists for **every** kind (crit Y-1). It prints each effective value with its source: file:line, inherited from X, or an inferred rule. Examples: "function: dc_voltage (assumed from unit V)", "station_type: bench (nearest template)", "net: VOUT_3V3 (from part pin TP_VOUT)", "accuracy at … : 0.8 dB (tables[0].data['16 dBm < p <= 20 dBm'][1])".
- JSON Schema covers every kind and the mapping form, plus `pattern` for sugar.

## 7. Migration

PROPOSAL P7 (changed, crit #9 / §6.1) has three layers. Its goals: history stays readable; authors see one vocabulary.
1. **Read-time upgrade, forever.** The loader recognises every old shape by its *shape fingerprint*, not by a header. It upgrades the shape in memory and emits a one-line deprecation warning naming file:line and the new spelling. It never writes the old shape back.
   - This is the history reader: the cloud re-reads old commits through the store loaders (inv §2.6).
   - It also covers long-lived branches, shared catalogs pinned to older versions, and cached AI instructions.
   - Red's "aliases double the vocabulary" objection is met for *authors*: docs, JSON Schema, completion, MCP templates and skills show only the new names.
2. **`testerkit migrate [--check]`** rewrites files through the store, in **sugar** (§1.2): it closes epsilon gaps at the rounder endpoint, gives touching endpoints to the earlier band, generates `tables:`, and rewrites only changed nodes. Anything it cannot do mechanically goes in a "needs a human" list with file:line and the reason. The prototype (`v2/migrate_proto.py`) does gaps, touches and tables for E8257D and 34461A, with the gaps listed under "Known gaps" (it drops `resolution` and the `full_scales:` declaration, and emits the E8257D `'off'` table transposed).
3. **Tool saves** print sugar and touch only edited nodes.

| # | Change | What breaks | Automatic? | Code areas (`src/testerkit/`) |
|---|---|---|---|---|
| C1 | YAML 1.2 reader, duplicate keys rejected, spec scalars from source text, Decimal | duplicate keys (now errors) — **in docs: 11 fenced snippets** (`configuring-stations.md` ×3, `mock-mode.md:318`, `catalog/cookbook.md` ×6, `markers.md:143`); 3 docs snippets with `retry: {on:}` change meaning as intended (fc L10); user scripts reading with PyYAML diverge | migrate reports duplicates (a human picks); docs fixed by hand | `store.py:175-184`; fold in the raw readers `execution/sidecar.py:58-59`, `pytest_plugin/helpers.py:81-83,165-166`, `ui/shared/services.py:888-890`, `cli/data_cmd.py` |
| C2 | range expanders only inside `sweeps:` | none shipped | n/a | `store.py:1461-1494`, `sidecar.py:64` |
| C3 | grammar v2 + typed slots + unit table | nothing in mapping form | n/a | `models/capability.py`, new `units.py` |
| C4 | band rule v2 (§1.5) + option groups | OLD: 3,659 touch (auto), 297 partial + 7 duplicate (human, 304), 386 nested pairs change winner (reported; value-interval range keys → `full_scales` first); option-choice keys → `option_groups` (keeps today's 378 disjoint pairs disjoint); docs example `parts.md:139-151` | mostly | `capability.py:570-598`, `part.py:208-221`, `matching/service.py:439-475`, `sidecar.py:258-264`, `store.py:982-1010` |
| C5 | declared dimensions; spec-wide `when` → `assume` | fixture parts 26/26 undeclared; OLD 103/5 keys | yes (infer from values used) | `capability.py:456-530` |
| C6 | part reshape: `bands:[{value}]`→`nominal`; `accuracy`→`tolerance` (`pct`); `pins/net/signal_group`→`pin`; `direction` → `applied` | every part file, docs, `init.py:524-556`, MCP instructions, skills, UI part pages | yes, except **`direction`**: power-flow `input` vs test-view stimulus can't be inferred → every old `direction: input` is listed with the question "is this applied by the bench?" (review-only, as v1 C7) | `models/part.py`, `execution/limits.py`, `parts/context.py`, `execution/connections.py:140-200`, `ui/pages/parts/*` |
| C7 | catalog: capabilities map, `option_groups`/`options`, `values:`, `full_scales`, `qualifier`→`grades`, unit formulas→`deviation`/`tempco`, `base`→`extends`, canonical units, list-form channels | all catalog files (6 bundled, 4 example copies deleted, OLD 169) | yes; `*_min/_max` names → levels (semi); `*_typical` → `grades.typical` (semi) | `models/catalog.py`, `models/capability.py`, `store.py:895-1027`, `reports/datasheet.py`, `ui/shared/components.py:1310-1415` |
| C8 | asset per-unit + `asset:`; role `catalog_ref`/`type` rejected when `asset:` | `init.py:597-616`; role-name joins (one release of warnings) | yes | `models/instrument_asset.py`, `models/station.py`, `instruments/loader.py:27-52`, `store.py:1299-1346`, `cli/station.py:93-117` |
| C9 | station types → `template: true` stations; instance keys non-inheritable; tag = nearest template | `stations/types/*` (1 shipped) | yes (read-time upgrade + migrate) | `models/station.py:73-140`, `store.py:1373-1403`, `pytest_plugin/__init__.py:166-179`, `execution/profiles.py:332-400` |
| C10 | station `channels`→`channel_kinds`; `mock_config` keys checked | latent `mock_config` typos surface | rename yes; typos human | `models/station.py`, `instruments/observers/pymeasure.py:69-71` |
| C11 | fixture: no `name:`, derived `net`, `sites` map, `parts:` (compat only), int channels | every fixture; example 12's dangling `part_id` | yes, except example 12's dangling part (human) | `models/test_config.py:361-547`, `pytest_plugin/__init__.py:394-488,560-581`, `execution/run_scope.py:160-196` |
| C12 | overlay + scope rules + banner; `mock_instruments` repo-rejected; inline `profiles`/`runner` removed | 9 examples' `mock_instruments` | yes (delete when `pytest.ini` has the flag, else move to `addopts`) | `models/project.py`, `store.py:365-423`, `data/data_dir.py`, `execution/profiles.py:93-101`, `init.py` |
| C13 | R-A / R-B (§6), collection-time checks | suites that pass only because errors were swallowed or loops were empty | n/a (release note; one release of warning mode) | `store.py:290-357`, `pytest_plugin/autouse.py`, `hooks.py`, `cli/validate.py`, `schema_export.py`, MCP/HTTP validate |
| C14 | delete the part-folder manifest family | none working (red-rev 4a-4c) | n/a | `parts/folder.py`, `models/part_manifest.py`, `store.py:875-887`, `ui/shared/services.py:106-107` |
| C15 | one matcher, one selector | YAML-neutral | n/a | `matching/service.py`, designer matcher, `mcp/tools.py:825` |
| C16 | sugar printer (needs a node-splicing writer; unprototyped) + `--resolved` for every kind | — | n/a | store writers, `cli/show` |

Also update: docs, generated reference pages (regenerate), the 12 skills, MCP templates, `init` scaffolds, examples 05-07/12, `evals/golden/*`.

Ordering:
1. C1 + C13 (posture);
2. C3, C5, C4 (spec engine, read-time upgrade);
3. C6-C7;
4. C8-C11;
5. C12;
6. C14-C16.

C2 can land at any point.

## 8. Counts before vs after

**Counting rule** (`design/count.py`, unchanged from v1; fc reproduced every v1 figure with an independent node-level counter):
- files; lines = non-blank, non-`#` lines; keys = mapping keys at every depth; leaves = scalars.
- **vocab** (`design/vocab.py`, approximate): distinct framework key names, user-chosen names excluded.
- **implicit rules** (new, crit Y-1, counted by hand): inference/default rules a reader must know that are *not* visible as a key in the file. Examples: "id = filename stem", "function assumed from unit", "measured unless `applied`", "role type from catalog", "connection name = key", "net from part pin", "deep-merge from `extends`", "tag = nearest template", "fixture↔station roles derived", "sites merge over connections", "pin role defaults to signal".

All v2 after-files parse identically under PyYAML and YAML 1.2. Every spec string passes the v2 grammar in its slot (`check_after.out`, 268 strings, 0 errors: 246 parsed by the grammar, 22 free-text discrete values counted OK without a parse). This is a syntax-in-slot check; it does not exercise §6.3's declared-dimension, unit-dimension, kind or `min ≤ max` checks. Sidecars and profiles are copied unchanged.

| Set | Files | Lines | Keys | Vocab | Implicit rules | Vocab + rules |
|---|---|---|---|---|---|---|
| ex06 today (no catalog copies) | 5 | 111 | 123 | 45 | 1 | 46 |
| **ex06 v2** | 5 | **69** | **102** | 40 | 7 | 47 |
| ex07 today (no catalog copies) | 10 | 144 | 161 | 44 | 1 | 45 |
| **ex07 v2** | 10 | **93** | **135** | 37 | 10 | 47 |
| ex12 today | 4 | 77 | 72 | 27 | 0 | 27 |
| **ex12 v2** | 4 | **47** | **58** | 23 | 4 | 27 |
| friend — today's shape | 1 | 16 | 36 | 17 | 0 | 17 |
| **friend v2** | 1 | 17 | **18** | 13 | 1 | 14 |

Design-attributable key savings, net of design-free deletions (ids, duplicated `mock_instruments`):

| Example | Keys saved | Design-free | By design |
|---|---|---|---|
| ex06 | −21 | 4 | **−17 (−14 %)** |
| ex07 | −26 | 5 | **−21 (−13 %)** |
| ex12 | −14 | 3 | **−11 (−15 %)** (−10, −14 %, if the dangling `part_id` deletion is counted as design-free) |

Lines: −38 % / −35 % / −39 %. v2 restored the prose v1 had trimmed (fc N12), so 07/12 lines are slightly higher than in v1.

**Honest reading (crit Y-1, confirmed):** on the examples, *concepts* (vocab + implicit rules) are flat (46 → 47, 45 → 47, 27 → 27 with the corrected ex12 count). Keys move into inference rules. The examples gain correctness (every key works), not less to learn. `--resolved` (§6.4) is the mitigation, because it makes every rule visible on demand.

**What a tool save produces** (crit K1 / §6.2; coordinator request). For each file below:
- *v2 printer save*: the v2 policy, a design assertion (no printer was prototyped; the column is the hand file by definition). An unedited save is meant to be byte-identical to the hand-written file; an edit re-prints only that node in sugar. See "Known gaps" item 2.
- *v1-policy canonical save*: what v1 said tools write (`v2/canon_emit.py` → `v2/canon/`).
- *migrate output*: what `testerkit migrate` prints from OLD under v2 (`v2/migrate_proto.py` → `v2/mig/`; signal subtree only).

| File | Today lines / keys | v2 hand = v2 printer save | v1-policy canonical save | migrate output |
|---|---|---|---|---|
| part (ex06) | 37 / 37 | 12 / 25 | 31 / 31 | — |
| `power_board_v1.yaml` | 116 / 114 | 50 / 93 | **158 / 156** | — |
| `generic_psu.yaml` | 77 / 65 | 27 / 36 | 71 / 60 | — |
| friend | 16 / 36 | 17 / 18 | 36 / 29 | — |
| E8257D power | 523 / 523 | 39 / 43 | **630 / 627** | **26 / 30** (its bands in v1-canonical form: 600 / 600) |
| 34461A dc_voltage | 270 / 248 | 47 / 80 | **347 / 322** | voltage signal: **14 / 15** (v1-canonical: 122 / 122) |
| Keithley 2001 temperature | 112 / 108 | 38 / 62 | 132 / 119 | — |
| HMP2030 attributes | 9 / 9 | 4 / 6 | 14 / 14 | — |
| E8257D switching speed | fragment | 13 / 19 | 29 / 27 | — |

So v1's "tools emit the canonical mapping" policy would have produced files **longer than today's** for every spec-heavy file. The critique's K1 is confirmed by measurement. The migrated E8257D signal (26 lines, mechanical) is shorter than the hand-written one, because the hand file also carries the frequency signal and the attenuator declaration, and also because the prototype omits the signal `resolution`.

Two caveats on the v1-canonical column. By key count (style-independent) it is longer than today for E8257D (627 > 523), 34461A (322 > 248), K2001 (119 > 108), HMP2030 (14 > 9) and `power_board_v1` (156 > 114), and shorter for `generic_psu` (60 < 65) and the ex06 part (31 < 37). The line counts assume all-block output; with ruamel's leaf-flow default E8257D is 247 lines, 34461A 148 and `power_board_v1` 80, all below today's counts but still well above the hand files (E8257D 247 vs 39).

Key reduction on spec files (v2 hand vs today): E8257D −92 %, 34461A −68 %, `generic_psu` −45 %, Keithley 2001 −43 %, HMP2030 −33 %, part (ex06) −32 %, `power_board_v1` −18 %. **Range −18 % to −92 %**, largest on datasheet grids. (fc N18 corrected v1's "−50 to −90 %".) Depth does not shrink.

## 9. Self-attack (v2)

v1 objections now resolved by adopted critique fixes:
- canonical re-emission (§1.2);
- `range` overload (`full_scale`);
- `direction` frame flip (`applied`);
- template-by-absence (`template: true`);
- float region algebra (Decimal);
- `tcal` and time units missing from the grammar.

Remaining objections, strongest first:

1. **The grammar got bigger, not smaller.** v2 adds unit propagation, `±` everywhere, `tcal`/`tacal`, time units, `of reading`, `ppm` and `<`-leading bounds. Every consumer needs the same Python module. Editors can only pattern-check the sugar; key completion exists only for the mapping form. *Mitigation:* the mapping is always accepted; `validate --stdin` gives in-editor semantics; tools print sugar from one printer. If the owner wants no DSL, D3's mapping-only option keeps the rest intact. Note that the v2 printer then has nothing to print, so §8's spec-file savings disappear.
2. **Concepts are flat on the examples** (§8: 46 → 47). The design trades visible keys for inference rules. `--resolved` makes them visible, but a reader of the raw file still has to know them. This is the honest cost of "nothing typed twice" (rule 3) against "self-documenting" (crit Y-1).
3. **Two condition keys, `assume:` and `when:`, with different failure semantics.** That is necessary (crit C2), but it is one more distinction to teach. Writing a discriminator under `assume:` silently makes it "assumed satisfied". *Partial mitigation:* `--resolved` lists assumed conditions, and matching reports them.
4. **Band rule complexity.** Atomic window + stacking adders + meet-closure + `n/a` + id/region variant keys + clipping is a real algorithm to implement, explain and test.
   - Containment can still hide a missing discriminator (K2001 J ⊂ K; crit S8 confirms Chroma 63600).
   - Clipping can hide a wrong variant envelope; `--resolved` shows clipped bands.
5. **Read-time upgrade forever** means old-shape parsing code is never deleted. That is the price of readable history (crit 6.1).
6. **Reserved literals** `absent` and `n/a` cannot be option values. Each collision is a load error with a fix ("option value `n/a` collides with a reserved word; rename it"). Rare, but a new rule.
7. **`applied: true`** makes "applied and also verified" two characteristics. An e-load sink is `applied` even when the characteristic is named `output_current` (crit 3.3: confusing either way).
8. **Option groups need asset data.** Without an asset, each group takes `standard`, which may be optimistic. Matching marks it "assumed".
9. **YAML 1.2 + source-text reading** splits the world from PyYAML-based user scripts (`on`, `1E1`, `1:30`). Round-trip loading is ≈2.2× slower than today's reader and ≈17× slower than `CSafeLoader` (fc L6); catalogs need caching.
10. **R-B and collection-time checks fail suites that pass today.** That is intended; one release of warning mode is advised.
11. **Machine overlay:** the banner shows overrides, but CI still never sees them. Team settings put there are invisible to the cloud.
12. **Not native (stated):** multiplicative formulas; proportional adders ("per volt over 500 V"); graph-only specs; per-site channel delivery to drivers (D11); sweep-name ↔ dimension mapping (sequence design).
13. **The 34461A after-file still carries 5 invented items** (`[I1]`-`[I5]`). The faithful OLD content lacks the cal-interval default and the line-variation dimension that the bands need to resolve without a test supplying them. A datasheet pipeline must capture these.
14. **Matching by TUR** changes today's "compatible" verdicts for benches that only matched on function/direction.

Not redesigned: sidecars/profiles (S1-S3 pending). Interactions only: limit-band grammar, expanders scoped to `sweeps`, cascade merge recommendation, `station_type` via templates, R-B checks, sweep-name mapping.

## 10. Owner decisions needed (updated with the critique verdicts)

Only genuine forks. "Crit" = the critique's verdict on the v1 decision. Everything else follows from the rules and the evidence.

| # | Decision | Options | Recommendation (crit verdict) and why |
|---|---|---|---|
| D1 | YAML reader | (a) ruamel YAML 1.2 round-trip + spec scalars from source text (Decimal) + dup-key rejection; (b) a PyYAML subclass with 1.2 resolvers, dup-key check and node marks; (c) keep PyYAML, type the fields only | **(a)** (crit: agree-with-change, changes adopted: source-text option codes, indicator-error rewrites, documented PyYAML split, catalog caching). It closes `1e6`, `on:`, `007`, `1E1`, duplicate keys and float limits in one move. (b) if load time (≈2.2× today, ≈17× `CSafeLoader`) matters more |
| D2 | Band selection | (a) most-specific wins + atomic acceptance window + stacking adders + meet-closure + `n/a` + band `id:`/clipping for variants; (b) disjoint siblings + explicit nesting; (c) first-match + lint | **(a)** (crit: agree-with-change; all five amendments + option groups adopted). The critique's 10-flip sample (10 of 386 pairs) judged 0 regressions; that judgement is unreviewed. 3,659 touch pairs migrate mechanically, 304 need a human |
| D3 | Spec syntax | (a) grammar v2 sugar, printed back by tools, mapping = model; (b) mapping-only | **(a)** (crit: conditional agree — its conditions G-1, G-2 and the sugar printer are all adopted. G-2 is prototyped; G-1 is prototyped with residuals (7 of 20 silent misparses remain, plus the `1e6 to 1e8 Hz` false error); the save printer is not prototyped). (b) is the fallback; then §8's spec-file savings vanish (the v1-canonical column shows how much) |
| D4 | Vocabulary/shape bundle, one migration | `value`→`nominal`; `qualifier`→`grades:` map; part `accuracy`→`tolerance` (`pct`); `options:` (declarations)→`values:`; `range` setting→`full_scale(s)`; `base`→`extends`; part `direction`→`applied`; spec-wide `when`→`assume`; capabilities→named map; `channels`→`channel_kinds`; fixture `sites`→map, `name:` removed, `part_id`→`parts` | **Do them all at once**, authors see only new names, **with read-time upgrade forever** (crit: agree-with-change — "no aliases" must not mean "no reader"; adopted). Otherwise pre-rename runs become unreadable from git |
| D5 | Station types | (a) delete the kind; `template: true` stations, instance keys never inherited, tag = nearest template or explicit; (b) keep the file as a role→type map; (c) tag only | **(a)** (crit: agree-with-change; safety fixes adopted) |
| D6 | Catalog forward-compat | (a) `catalog_schema` newer-minor → warning; (b) always forbid; (c) ignore unknown | **(a)** (crit: agree) |
| D7 | Instrument assets | (a) per-unit file, explicit `asset:`, one owner (role `catalog_ref`/`type` rejected with `asset:`), optional calibration; (b) fold into station | **(a)** (crit: agree-with-change; adopted) |
| D8 | Part stimulus/measure key and `function` default | (a) `applied: true` (default measured), `direction` rejected on parts, function assumed only for V/A; (b) the critique's `role: measured \| applied`; (c) keep `direction` with the test-view meaning | **(a)** (crit: disagree with keeping `direction`, proposed `role:`). I adopt the rename but not the name: `role` already means `PinRole` on pins in the same file |
| D9 | Unit conversion engine | (a) our own unit table parses, pint (or a table) behind it for conversion only; (b) pint parses | **(a)** (crit: agree-with-change, adopted). Measure pint's import time before adding it, and check the version on PyPI (CLAUDE.md) |
| D10 | Machine overlay | (a) `testerkit.local.yaml` + "overrides active" banner; (b) a per-project section in `<TESTERKIT_HOME>` | **(a)** (crit: agree-with-change, banner adopted). **Sub-decision:** stamp effective overlay keys on runs? That is a data-model addition → separate owner decision; I recommend *not now* |
| D11 | Per-site channel → driver call | (a) the test reads `connection.instrument_channel`; (b) a channel-bound proxy via a driver hook; (c) inject `channel=` | **(a) now, (b) later** (crit: agree) |
| D12 | `verify` against a nominal-only or explicitly non-guaranteed characteristic | (a) collection-time error for nominal-only; warning + `spec_ref "(typical)"` for explicit non-guaranteed; `allow_grade` parked until the sequence/limit design; (b) the v1 verify-time error | **(a)** (crit: agree-with-change, adopted) |
| D13 | `tables:` | now (catalog + migrate generates them) / later | **Now** (crit: agree-with-change; `n/a`, cross-product columns, `set: tempco.add`, cell provenance adopted; migrate generation prototyped as a feasibility proof: every table value is right, but `resolution` and the `full_scales:` declaration are missing and one table is transposed) |
| D14 *(new)* | Absence/unspecified literals | (a) reserved scalars `absent` (when) and `n/a` (cells/fields), `null` = merge-delete only; (b) the critique's `{absent: true}` mapping and `~` for holes | **(a)**. `absent` is the canonical form; `{absent: true}` is not used. A scalar is the simplest form (Y2). `~` *is* null in YAML, so using it for holes would re-create two meanings of null |
