# F: findings that were lost and still happen

Code: main at `0f77030e`. Every output below is from a run on 2026-12-23 in a scratch copy of example 06 (one test, DMM mocked), except where it says "read".
Searched: the full decision log on `design/sequences-and-yaml-sweep` (to Y222), ROADMAP.md, the issue list 1-83, and the user and assistant text of the config session.
"Never raised" means I found no message to the owner about it; that rests on keyword searches.

| # | Finding | Wrong result? | Status |
|---|---|---|---|
| 1 | The unit on a part's tolerance is ignored | **passes a bad unit** | never raised |
| 2 | A misspelled condition in a part's band is ignored | **passes a bad unit** | decided (Y22, Y34), built for limit bands only |
| 3 | `2.5e1` or `1e6` in a `when:` is read as text | **passes a bad unit** | raised twice, never settled |
| 4 | A pin typo in a part: the test measures nothing | exit 0, run `done` | raised once, no row |
| 5 | Matching picks a supply's output for a current that is measured | wrong instrument | decided (Y27), not built |
| 6 | A part cannot state low/high or nominal/tolerance_pct | adds to 80, 83 | partly decided but lost |
| 7 | Smaller ones | cost time | never raised, or no row |

## 1. The unit on a part's tolerance is ignored

- **Original** (spec-audit G10): "`AccuracySpec.unit` display-only; limit math ignores it (probe: 2.8..3.8 V)".
- **Today:** `{value: 3.3, accuracy: {absolute: 50, unit: mV}}` on a V characteristic gives a limit of -46.7 to 53.3 V. With the meter reading 9.9 V, `testerkit validate` says OK and pytest says `1 passed`. Written as `{absolute: 0.05, unit: V}` the same reading fails 3.25 to 3.35 V.
- The band's own `unit:` is ignored too: `{value: 3300, unit: mV, accuracy: {pct_reading: 2}}` gives `v_rail = 3.31 V fails limit 3234 ≤ v_rail ≤ 3366 V`. That one fails a good unit.
- **User suffers:** copying "±50 mV" from a datasheet makes a limit about 100 V wide, with no message.
- **Status:** never raised with the owner. An agent report of 2026-11-09 02:36 says "accuracy units are ignored"; I found it in no message to the owner.
- **Hole:** convert both units to the characteristic's unit, or refuse them.

## 2. A misspelled condition in a part's band is ignored

- **Original** (spec-audit G15): "`temprature: 25` | accepted (probe) → band never matches → unchecked".
- **Today:** part bands `3.3 ±10%` plus `when: {temprature: 25}, 3.3 ±1%`, step swept at `temperature: [25]`, reading 3.6 V: validate OK, `1 passed`. Spelled right, it fails 3.267 to 3.333 V.
- The same typo in a **sequence limit's** own bands is caught: "`when:` name `temprature` has no value source". The check (`check_when_names`, `execution/sequence.py`) looks only at bands written on the limit.
- With no fallback band the step errors at run time, so only a part with a fallback is unsafe.
- **Status:** decided. Session, 2026-11-16 16:43, on a `parts/buck.yaml` example: "Every `when:` name needs a value source. If the step, sequence and loops supply no `vin`, loading fails". Recorded as Y22 and Y34. The 2026-12-03 audit marks the value-source check "built"; it is not built for parts.
- **Hole:** run the same check on the bands of each characteristic a step uses.

## 3. Numbers such as `1e6` are read as text

- **Original** (yaml-schema-proposals §1.1): "Under PyYAML, an unquoted `1e6` stays the string `'1e6'`. Union-with-str fields keep it, and those bands never match".
- **Today:** `when: {frequency: 1e6}` loads as `{'frequency': '1e6'}`. With the bands of item 2 and `when: {temperature: 2.5e1}`, a 3.6 V reading passes; with `25` it fails. No message in either case. `low:`/`high:` bounds and `value:` convert correctly.
- **User suffers:** the tight band for one frequency is skipped and the wide one judges.
- **Status:** raised with the owner on 2026-11-09 02:44 ("a real bug in TesterKit that we hadn't seen") and again on 2026-11-14 04:14, where a "YAML 1.2 loader" was listed under "What we keep". It was never put as its own question. Y88 took only the duplicate-key part; Y75 notes only yes/no.
- **Hole:** read such text as a number, or refuse it in `when:`.

## 4. A pin typo in a part: the test measures nothing

- **Original** (inventory): "pin typo: not checked at load". Proposals R-B: "No vacuous pass", with "pins exist" as a part check.
- **Today:** `pin: TP_VOTU` on the characteristic, meter at 9.9 V: validate OK, pytest `1 passed`, exit 0. `testerkit show`: `Outcome: done`, `Measurements: 0 (0 failed)`. The loop over `connections` runs zero times.
- The same typo in the **fixture** is caught with a clear message.
- **User suffers:** CI is green and the rail was never measured. The saved run is `done`, not `passed`.
- **Status:** told to the owner on 2026-11-09 04:03 ("a pin typo, lets a test pass with zero measurements") among the worst cases. No row found, and no answer to that point.
- **Hole:** check a characteristic's pins against the part's `pins:` at load.

## 5. Matching picks the wrong capability

- **Original** (spec-audit item 2): "`rail_3v3` (measured by the DMM in the test) matches the PSU's `readback: true` capability; `idle_current` … matches the PSU's dc_current *output*".
- **Today**, shipped example 06, unchanged:
  `rail_3v3 -> psu, dc_voltage, input, readback=True`; `idle_current -> psu, dc_current, output, readback=False`; `compatible True`.
- **User suffers:** a bench that can source current but not measure it is reported as able to test idle current.
- **Status, idle_current:** decided. Session, 2026-11-16 19:36: "A characteristic used as a limit needs a receiver on that net", "Settle D9 like that?", owner: "Yes". Recorded as Y27. Matching never looks at how a step uses the characteristic. The audit marks Y27 "built"; Y86 deferred only the two-drivers check.
- **Status, readback ranked before the DMM:** never raised as a question. The designer page skips readback; matching does not.

## 6. A part cannot state its limits directly (adds to 80 and 83)

- **Original** (spec-audit G4, G5): "Part min / typ / max", "One-sided part spec: Iq ≤ 100 µA".
- **Today:** on a characteristic, `nominal` + `tolerance_pct` and `low` + `high` are both refused: "Extra inputs are not permitted".
- **Status:** `{nominal, tolerance_pct}` on parts is the one you already found (2026-11-16 16:42). **low/high is weaker:** the example in the exchange the owner said "Yes" to (19:35) has `idle_current: {direction: input, low: 0, high: 2e-3, unit: A}` in `parts/buck.yaml`, but the question was about direction. Treat low/high as shown, not decided.

## 7. Smaller ones

- **Impossible limits load.** `{low: 3.6, high: 3.0}` and `tolerance_pct: -2` pass validate, then fail every unit ("fails limit 3.6 ≤ v_rail ≤ 3 V"). Proposal R-B. Never raised.
- **Fixture facts are not compared.** The proposal asked for "`net` = pin net" and "channel ∈ catalog channels". A connection with the wrong `net`, and one with `instrument_channel: '99'`, both pass validate and the run. The wrong channel is what a test passes to its driver. No row found.
- **The part page never shows the spec.** It counts `specs`, a key that no longer exists, so "SpecBands" is always 0, and the detail below it has no `bands` (read in `ui/pages/parts/detail.py`, not seen on screen).
- **Docstrings teach YAML that is refused.** `PartCharacteristic` shows `parameters:` and `bands: - conditions:` (read). `models/capability.py` says unknown keys are ignored; they are refused.

## Checked and left out

- **Recorded deferrals (ROADMAP):** accuracy and resolution in station matching, `bands` in matching, `pct_range` on a part, `qualifier` in matching, instrument options, uncertainty.
- **Already on the issue list:** 79 to 83, 74 (mock typos), 59 (leading zero).
- **Not run:** datasheet-only keys with no reader (`connector_pin`, `form_factor`, `signal_group`), per-site channels reaching drivers, and the process items in plan-review.md.
