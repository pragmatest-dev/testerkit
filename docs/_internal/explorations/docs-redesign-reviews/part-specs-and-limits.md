# Review A: part files, limits, matching

Commit reviewed: 0f77030e (main). Scratch project and probes: `config-review/A/` (`probe1.py` limits, `probe2.py` matching, `probe3.py` rows in limit words, `tests/`, `ctl/`, `lim/`, `seq/`). Everything quoted was run unless it says "from reading".
Not run: the repository's own tests.

## Summary

1. Every part, limit and matching finding of the October audit that I re-ran still happens, except the ones listed under "Fixed since the audit".
2. A part spec can turn into a limit that passes anything, or far too much, in six ways. New beyond issues 80 to 83: a tolerance written in mV on a V part (3.3 V ± 50 mV is judged as -46.7 to 53.3 V, and 20 V passed), and an exception row that states only what differs (9.9 V passed at 70 degC).
3. Limit entries have the same row problem without any part: a row that changes only `high` drops `low`, and a guardband beside `bands:` is not applied inside a row.
4. `bands_covered` passes for every part written the documented way. It never looks at the part's `bands:`.
5. The part screens show no numbers at all: every characteristic says "SpecBands 0".
6. The 2026-11-16 exchange says what you reported, with one caution: the question that closed it did not name part characteristics (section 2).
7. The limit resolver cannot yet carry that schema: a row that changes only the tolerance loses the nominal and errors. The part example shown that day would also be refused by Y34.
8. The design fits plus/minus, uneven, max-only and min-only rows. It does not settle typical values, combined % + fixed tolerances, continuously adjustable outputs, or how good a meter must be.
9. I found no decision row that drops or defers the unified part schema. There is a deferral of the matching half: a **coordinator** ruling of 2026-12-01 in ROADMAP, with no Y row.

## 1. Which findings still happen

### Can pass a bad unit

**A1. A fixed tolerance in another unit is read as the part's unit.**
Writes: `unit: V`, `bands: [{value: 3.3, accuracy: {absolute: 50, unit: mV}}]`. Expects 3.25 to 3.35 V.
```
v: 20 V [passed]  limit -46.7 to 53.3
```
`AccuracySpec.total_uncertainty` (models/capability.py) never reads its own `unit`. Limit side: execution/limits.py `_calculate_bounds`. Known in the October audit (G10), not in the numbered issues. Older than the refactor.
The limit entry does it too: `{characteristic: x, tolerance_abs: 50, unit: mV}` on a V part gives `Limit(low=-46.7, high=53.3, unit='mV')` (sidecar.py `_tolerance_limit` puts the entry's unit on the part's number).
Fix: convert, or refuse a second unit.

**A2. An exception row that states only what differs judges nothing.**
Writes: a base row `{value: 3.3, accuracy: {pct_reading: 2}}` and `{when: {temperature: {low: 60, high: 85}}, accuracy: {pct_reading: 5}}`. Expects 3.3 V ± 5 % when hot.
```
v: 9.9 V [passed]  at temperature=70
v: 9.9 V [failed]  limit 3.234 to 3.366  at temperature=25
```
Decided otherwise: Y23 "a clause states only differing fields", design 5.3 "a row states only differing fields". `SpecBand`'s own text also says a missing field means "use the top-level default". Matching does fall back; part limits do not (parts have no top level to fall back to).
The reverse row, `{when: ..., value: 3.28}`, becomes exactly 3.28.
The mechanism is older; Y34 made this form the normal way to write exceptions.
Fix: a row inherits the fields it leaves out.

**A3. A quoted number judges nothing.** `value: "3.3"` with 2 % gives `Limit(unit='V')`, and 9.9 V passed. `accuracy` with no `value`, and an empty row `{}`, do the same. `testerkit validate` says `parts/rail.yaml OK`. The owner's 2026-12-22 limits rule (point 3) makes these errors; not built. Same family as issue 80.

**A4. A limit row that changes only `high` drops `low`.** No part involved.
`{low: 3.2, high: 3.45, bands: [{when: {temperature: {low: 60, high: 85}}, high: 3.5}]}`
```
v: 0 V [passed]  limit <= 3.5  at temperature=70
```
limits.md says a band "states only what differs" and then that it inherits four things (`characteristic`, `unit`, `comparator`, tolerance). Code: sidecar.py `_inherit` (L2-10a, 2026-11-27, first in v0.7.0). Goes against Y23's wording.

**A5. A guardband beside `bands:` is not applied inside a row.** `{low: 0, high: 10, guardband_pct: 20, bands: [{when: {t: 1}, low: 0, high: 20}]}`: `v: 19.9 [passed] limit 0 to 20`. limits.md: "`guardband_pct:` on a limit tightens whatever the limit resolves to". v0.6.0 did not apply the entry's guardband at all, so this gap came with the refactor that did.

**A6. A sweep named `limit_low` or `limit_high` replaces the part's limit.** `v: 9 V [passed] limit <= 9.5 at limit_high=9.5` for a 3.3 V ± 2 % part. The sweep values are passed as keyword arguments to `PartContext.get_limit`. A sweep named `guardband_pct`, `comparator` or `char_id` stops with a TypeError ("got multiple values for keyword argument"). Goes against Y168 (condition names are free).

**A7. `bands_covered` cannot see a documented part.** The part needs 500 V at 1 MHz (in `bands:`); the meter covers 0 to 10 V up to 1 kHz. With the requirement on, the run started and `big: 500 V [passed]`. The control (`ctl/`), with a need also written under `signals:` and `conditions:`, stopped correctly:
```
requirement 'bands_covered' (testerkit.yaml:5): the part needs points the station's instruments do not cover:
  dmm dc_voltage_input voltage: unspecified at voltage=5, frequency=1000000; no band covers this point
```
`_band_findings` loops over `required.signals`, which is empty (matching/service.py). Y206 says it checks "the loaded part ... a needed point", so this is a decision not carried out. Adds to issue 82.

**Still open as already logged:** 80, 81, 82, 83. Confirmed again: a max-only row `range: {high: 0.0001}` passes 5 A; example 06 with its rail set to 2000 V is still compatible.

### Wrong or misleading result

**A8. The number's own `unit` is ignored.** `bands: [{value: 3300, unit: mV}]` on a V part: `v = 3.3 V fails limit 3234 ≤ v ≤ 3366 V`. Fails a good unit.

**A9. Matching never compares accuracy.** A part needing 0.01 % is matched to a 5 % meter, even written under `signals:`. Documented (capabilities.md, tutorial 08) and deferred by the coordinator (ROADMAP "Station matching at accuracy depth"). Even at full depth, "needs 0.01 %" against a meter stated as "± 1 V" is accepted, and 1 mV against 0.5 V too: different kinds are skipped and units are not read. The last two also affect the instrument recommendation, which does use accuracy.

**A10. Other matching results that are wrong today**

| Case | Result |
|---|---|
| `signals: {voltage: {value: 5, range: 0..500}}`, 10 V meter | accepted: `range` is skipped when `value` is there. The designer refuses it |
| Condition 0 to 1900 Hz, meter good to 1000 Hz | accepted, no gap listed: only the middle (950) is tried |
| Part at 1 MHz, meter `conditions:` 3 to 300 Hz | accepted: instrument `conditions` are never compared |
| Characteristic `unit: mV`, `signals: {voltage: {value: 5000}}` | refused: the 5000 is read as volts |
| 5 V and 500 V rails, 1000 V and 10 V meters | "missing hi": the first free meter is taken |
| Bidirectional part, input-only meter | service refuses, designer accepts |
| Example 06 `rail_3v3` | matched to the PSU's readback, not the DMM. The designer leaves readbacks out |
| Example 06 `idle_current` | matched to the PSU's current output |

**A11. The part screens show no numbers.** The page for a part with nine specified characteristics reads "Units V, SpecBands 0" nine times. `parts/detail.py` counts `specs`, the old key, and `render_capability_detail` never shows `bands`. The "Signals" column is empty and "Missing" says only "dc_voltage output". The edit page's "Add characteristic" has no field for a number. Already so in v0.6.0.

### Reported late

**A12. A planned vector in a part's band gap is not found at load.** Y23 / Y34: "planned vector in a gap = load error". With a sweep of 25 and 85 and a band ending at 50:
```
sequences/limit_gap.yaml FAIL  ... no band of limit `v` holds the planned vector temperature=85
sequences/part_gap.yaml OK
```
`check_when_names` (execution/sequence.py) looks only at bands written in the limit. The step errors at run time, so no bad unit passes. Same for "every `when:` name needs a value source" (Y22).

**A13. Wrong pin and group names load.** `pin: NOPE` and `signal_group: typo_group` pass `testerkit validate`.

### Confusing

- **A14.** Three written guides disagree. The testerkit-parts skill writes `bands:`. `test-pipeline.md` step 4.1 (also the MCP `datasheet-to-test` prompt) tells an AI that characteristics use "the same four dicts (signals, conditions, controls, attributes)". `signals:` with a value and accuracy gives "has no spec band at no conditions; its bands apply when: no bands". The `PartCharacteristic` class example uses `parameters:` and `conditions:`, which are refused (from reading).
- **A15.** `tolerance_pct` and `tolerance_abs` together are accepted; the second is ignored: `{nominal: 100, tolerance_pct: 10, tolerance_abs: 1}` passed 108.
- **A16.** `{characteristic: x, unit: mV}`: the `unit` is dropped silently.
- **A17.** The saved `spec_ref` is the `datasheet_ref` plus conditions for a plain reference, but the characteristic's name when the limit adds a tolerance.
- **A18.** `guardband_pct: -100` is accepted and widens the limit; 150 crosses `low` over `high`, so nothing passes.

### Fixed since the audit
Edges now have comparators (G1); overlapping rows must nest (G2); limit bands and range matching convert units (G8, but not A1, A8); the run-time band gap errors instead of recording an unchecked reading; one-sided comparators work with a characteristic (G5); units are a checked list (G9).

### A wrong line in the December audit
`design-audit/Y001-Y037.md` marks Y4 as "delivered by Y22/Y34 (one band mechanism shared by part spec lookup and instrument matching)". The function is shared, but matching never gives it the part's bands. The same audit marks Y34 BUILT; A12 shows one clause that is not.

## 2. What was decided, checked at the source

I read the exchange in the config session's transcript (2026-11-16, 16:32 to 16:50 UTC).

| Your statement | Finding |
|---|---|
| One window `{low, high, comparator, unit}` | Correct (Y22, Y24) |
| One tolerance `{nominal, tolerance_pct or tolerance_abs}`, for limits **and part characteristics** | Shown to the owner in those words at 16:42. Y22 kept the shape and lost "part characteristics" |
| One spec feeds pass/fail and matching | Shown at 16:42: "So one spec feeds both pass/fail and instrument matching, but a spec and a limit aren't the same object" |
| Simple case has no `bands:` | Shown twice: 16:32 `rail_3v3: {nominal: 3.3, tol_pct: 2, unit: V}` under "settled form", and 16:43 with `bands:` for exceptions |
| `accuracy` is how good an instrument is | Shown at 16:42 |
| Proposals 2 and 5 had found it | Correct. They were a proposal with `min`/`max` and `applied:`, later rejected (Y24, Y27) |
| config-before-after 3.2: "the characteristic body is untouched" | Correct, line 450 |
| No row drops or defers it | Correct for the Y rows. But the execution plan listed the unread `range` and capability `bands` (lines 890, 901), and ROADMAP "Station matching at accuracy depth" defers matching on a part's `bands` by a **coordinator** ruling (a9058e4c). The ignored `range` was left out of that ROADMAP row |

**Caution.** The closing question was "Settle D1, the comparator bound, and D5 together?". The owner answered about the table ("The inline yaml seems better?") and the assistant recorded D1, the bound and D5. The part tolerance was in the proposal and never objected to, but it was not in the list being settled. D1's own example does show it. Asking the owner to confirm that one sentence would remove the doubt.

## 3. What must change to carry it out

**Models**
- `models/part.py`: `PartCharacteristic` gets `nominal`, `tolerance_pct`, `tolerance_abs`, `low`, `high`, `comparator` beside `unit`, and its own row type for `bands:`. It stops taking `range`, `accuracy`, `resolution` in rows. `value` and `accuracy` become load errors naming the new key. Correct the class examples.
- `models/capability.py`: the shared `Capability` base gives parts the instrument keys, so parts need their own base or a refusal. Its top-level `bands:` then has no reader on an instrument.
- `models/test_config.py`: share the window and tolerance checks instead of copying them. A part must not accept `guardband_pct` (Y82), `callable` or `characteristic`.

**Limits**
- `execution/sidecar.py` and `execution/limits.py`: one resolver for a part row and a limit row. `_inherit` must also pass on `nominal` (A2, A4, A5). Drop `derive_limit`'s use of `accuracy`. Pass conditions as one mapping (A6).
- `parts/context.py` (`get_limit`), `execution/harness.py` (fallback by name), `execution/sequence.py` (part bands at load, A12).

**Matching**
- `matching/service.py`: build the need from the characteristic's window at each row, with the row's `when:` as the conditions, in `get_required_capabilities`, `_build_operating_point`, `_band_findings`, `describe_requirement` and `_parse_requirements` (which builds a part characteristic from `signals`).
- `ui/pages/designer/matching.py`: use the same matcher, not a second one.
- `bands_covered`: `pytest_plugin/run_instruments.py` and `phase_policy.py` follow without change.

**Screens and tools**
- `ui/pages/parts/detail.py`, `edit.py`, `requirements.py`, `ui/shared/services.py`, `ui/shared/components.py` (`render_capability_detail`).
- `cli/part.py`, `store.py` (save and `base:`), `/api/parts`, `/api/match`, MCP `testerkit_match`, the JSON schema, `mcp/tools.py` help near lines 807 to 834.
- `init.py` line 655 (starter part), `ontology/testerkit.yaml` (lines 244, 376, 1346).
- testerkit-server names `characteristics` in `firestore_store.py` and `web/components/ConfigDetailTabs.tsx`; not opened.

**Examples and test data:** parts in `examples/05`, `06`, `07`; `evals/golden/parts_spec_buck` (check `check_grader.py`); eight files in `tests/fixtures/specs`; tests in `test_parts`, `test_matching`, `test_execution` (limits, bands_covered), `test_e2e/test_spec_to_results.py`, `test_ui/test_part_edit_save.py`.

**Docs that write a part's numbers the old way:** concepts parts, capabilities, fixtures, architecture; how-to spec-driven-testing, limits; tutorial 06, 08, 09; reference configuration, plus the generated models and schema pages. Check the wording in operator-ui parts, pytest-existing and traceability. The instrument schema and cookbook pages keep `accuracy`.

**Skills:** testerkit-parts (lines 3 to 24, 47 to 53, 93 to 95), testerkit-datasheets `test-pipeline.md` step 4.1. testerkit-tests section 4 needs a check.

**Records:** Y22 needs the missing sentence, config-before-after 3.2, design 5.1, the ROADMAP rows for accuracy depth and qualifier.

## 4. Real datasheet rows in the limit words

The "today" column is current main with documented `value` / `accuracy` / `range`. The next column feeds the same row to today's limit resolver as a limit entry.

| Row | Documented way today | In limit words | Matching needs |
|---|---|---|---|
| 3.3 V ± 2 % | right | right, 3.234 to 3.366 | the window; fits |
| 3.3 V ± 50 mV | **-46.7 to 53.3 V** | right as `tolerance_abs: 0.05`. With `unit: mV` the nominal must be 3300 | the window; fits |
| ± (1 % + 10 mV) | right | **breaks**: only the % is used (A15). Use `low` / `high` | fits |
| 3.20 / 3.30 / 3.45 | exactly 3.3 | right, `{nominal, low, high}` | fits |
| max 100 µA | passes anything as `range` | right, `{high: 0.0001}` | the top is known; fits |
| typ 50, max 100 µA | not possible | right, nominal is information | fits |
| min 60 dB | passes anything as `range` | right, `{low: 60}` | **open**: no top, so any meter is accepted |
| typical only, 3.3 V | exactly 3.3 | exactly 3.3 today; an error once the 2026-12-22 rule is built | unclear: a value but no window |
| ± 2 %, ± 3 % above 1 A | right if every row repeats `value`, else passes anything | **breaks**: the row errors with a part, and gives no limit when called without one | the need per row |
| uneven, wider when hot | not possible | **breaks** if the row states one side (A4) | the need per row |
| 1.2 to 5 V adjustable, ± 2 % | one row per set value | one row per set value works; values between have no row | **breaks**: the span is in no single row |
| input supply 4.5 to 5.5 V | `value: 5` only | `{nominal: 5, low: 4.5, high: 5.5}` loads | fits: the supply must cover the window, by `direction: input` |
| offset 0 ± 2 mV | right as `absolute` in V | right as `tolerance_abs`; `tolerance_pct` on 0 gives 0 to 0 | fits |

**The example shown to the owner** has one row for `vin` + `load` and another for `mode`. Loaded as a limit entry it is refused: "bands[0] (load, vin) and bands[1] (mode) constrain different conditions, so they overlap wherever both hold". Y34 came later the same day, so Y34 wins, but the example must not go into docs.

**Handing the window to today's matcher** works: 495 to 505 V and max 100 V are refused for a 10 V meter, 3.234 to 3.366 V is accepted. Two weak spots: min 60 V is accepted for a 10 V meter, although its lowest passing reading is already out of range; and a limit of 10.0 V on a 10 V meter leaves no room to see a failing unit.

**Which instrument signal** the number belongs to follows from `function` for 35 of the 37 shipped capabilities (`dc_voltage` to `voltage`). The two `waveform` ones do not: they use `voltage` and `frequency`.

## 5. What the exchange did not settle

1. **Uneven window:** may `low` / `high` stand beside `nominal` on a part? Limits accept it. Y164 ("a spec that already has the one bound uses it") assumes a part can state a bound.
2. **What a row inherits:** every field it leaves out, or a fixed list? If the parent has a tolerance and the row has `low` / `high`, or the reverse, one form must replace the other. If the row states only `high`, does it keep `low`? In a row inside a row, is the parent the enclosing row or the top level?
3. **Typical values:** where `qualifier` goes on a part, and what a limit does with it: refuse, record without judging, or require a tolerance from the test. This is issue 81. The ROADMAP item covers instruments only.
4. **% plus a fixed amount:** refuse the pair, or add them? Parts could add them until now.
5. **Adjustable outputs:** nothing says "nominal is the set value".
6. **Signals, conditions, controls, attributes on a part.** Today matching reads `signals`, and the middle of a condition's `range`; a condition's unit also fills in a `when:` with none. `controls` and `attributes` on a part have no reader in limits or matching. With the window and `when:` as the source, none is needed, except for a function with several signals (waveform).
7. **How good a meter must be.** Y28 withdrew automatic ratios and uncertainty, but keeps them possible inside an opt-in match. Open: no check, meter error smaller than the tolerance, or a ratio. A one-sided limit has no tolerance to compare with. A meter's `pct_range` needs its range.
8. **No top bound** (min 60 V): what reach the meter needs.
9. **A nominal with no tolerance:** examples 05 to 07 write it and let the limit add the tolerance. The 2026-12-22 rule allows that; matching still needs only the point.

## 6. Against later decisions

| Decision | Effect |
|---|---|
| Y23, Y34 | Fits: top-level values are the fallback and a row states what differs. Not built for parts. Refuses the example shown |
| Y27 | `direction` stays, so an input supply range works |
| Y28 | Matching stays opt-in; no ratio may be applied to a verdict |
| Y53 | `conditions` stays a spec-side word; `when:` keys carry it |
| Y78 | A variant replaces a characteristic whole, so a tighter grade repeats `nominal`. Same as today |
| Y79, Y15 | Sequences and profiles still never change a part |
| Y81 | Fits: one band mechanism |
| Y82 | Guardband stays on the limit, not on the part |
| Y161 | `{param: name}` is for limits, not parts. This is why the adjustable output has no answer |
| Y164 | Needs a part to be able to state one bound; today it cannot |
| Y168, Y207 | Names match exactly; a part's `when:` names become the ones `bands_covered` compares |
| Y217 (5), (6) | `part show` prints the new keys with no new rule |
| 2026-12-22 limits rule | Fits; it turns A3 and "typical only" into errors |
| ROADMAP accuracy-depth row | Conflicts with "one spec feeds both" and was not an owner ruling |

I compared rows Y4, Y22 to Y24, Y34, Y81, Y82, Y164, Y206 and Y207 on the design branch with `reg.md`: no difference. Y219 to Y222 do not touch parts.

## 7. Part file keys: who reads them

| Key | Read by | Same everywhere? |
|---|---|---|
| `bands[].value` | limits | no: matching and screens ignore it |
| `bands[].accuracy` (3 numbers) | limits | no: matching ignores it here |
| `bands[].accuracy.unit`, `bands[].unit` | nobody | A1, A8 |
| `bands[].range`, `resolution`, `qualifier` | nobody on a part | issues 81, 83 |
| `bands[].when` | limits | no: matching ignores it, load check skips it |
| `unit` | limits | no: matching ignores it |
| `signals.*` `value`, `range` | matching only | second home for `value`; nothing says which counts |
| `signals.*` `accuracy`, `resolution`, `bands` | matching below range depth, so never for a station | no |
| `conditions.*.range` | matching (middle only), unit for `when:` | no |
| `conditions` other keys, `controls`, `attributes` | part page only (the bands inside them: nobody) | no |
| `function`, `direction` | matching, designer; `function` also routing | designer differs on bidirectional |
| `pin`, `pins` | routing, matching trace, designer | yes; names not checked (A13) |
| `net` on a characteristic | only `PartContext`, first pin of the net | no: routing and designer ignore it (from reading) |
| `signal_group`, `signal_groups.*` | nobody (from reading) | - |
| `datasheet_ref` | `spec_ref`, not with a tolerance | A17 |
| `datasheet`, `schematic` | nobody found at run time (from reading) | - |

**Suspected and found fine:** `part_number`, `revision`, `driver`, `base` and pin `designator`, `net`, `type` have readers. The part edit page starts its save from the existing part, so fields it does not show are kept (from reading). Negative nominals give the right window (-12 V ± 5 %: -12.6 to -11.4). Partial overlap is refused at load. A limit with its own `low` / `high` beside `characteristic:` uses its own numbers, as documented.
