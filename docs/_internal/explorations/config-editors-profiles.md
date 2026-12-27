# Phase 5: the profile editor

**Rulings that hold from before.** The mockup (v24) is accepted as a whole. Only what can never be right is refused
(Y262). No check in an editor runs project code; a step whose code is read in part gets no count and no fault. An editor
edits, it does not redraw results. The Profiles page shows, the editor edits (Y256).

Read at commit 5fbda1ac of feat/config-editors-kit. Paths are below `src/testerkit/` unless they start with docs/ or
tests/. "Tested" means tried in a temporary project, with `testerkit validate`, pytest, or the run's own functions.
The test scripts are gone; build from the text. "Layer" below is a sequence with one profile laid over it.

## 0. What to know before starting

- **The profile editor is the sequence editor with a layer.** It has the same page, rows, panel, limit and sweep forms.
  Typing writes to `steps.<step>` of the profile instead of the step of the sequence.
- **The run already has the overlay:** `apply_profile_interface`, then `apply_profile_steps`, in
  `execution/profile_steps.py`. The editor calls these. It never merges by itself.
- **validate does not lay a profile over its sequence.** It says OK for 14 kinds of fault that stop the run at
  collection (section 5). A page built today would show a broken profile as good, and would have no counts.
  So the check comes first (Q1, Q2).
- **The fix is small.** With the overlay done before `check_sequence`, the counts were those of pytest in every case
  that collects, and the faults were those of the run (tested, 33 profiles).

## 1. What a profile can state

"Whole" means that the profile's value takes the place of the whole field. "By name" means that a named entry replaces
the entry of that name, and the others stay.

### Under `steps:`, for one step (`rail`) or a step in a called sequence (`call/rail`)

| Field | Applies | `null` or empty | In the mockup |
|---|---|---|---|
| `limits` | by name, the entry whole | `v: null` records, does not judge; allowed when nobody set it (tested in a run) | Limits tab |
| `params` | by name; a value ends a sweep of that name | `null` removes; refused when the step has none | Params tab |
| `sweeps` | whole | `[]` ends the sweep | Sweep tab |
| `retry` | whole: `delay` and `when` of the step are lost | `null`: no retry, also over the sequence's | default, no, 1, 2, 3 |
| `on_fail`, `on_error` | whole | `null`: TesterKit's default, also over the profile's top level | yes |
| `timeout_seconds` | whole | `null`: none | yes |
| `skip` | `true` or a reason; `false` runs a skipped step | `null` says nothing; `""` is refused | reason only |
| `requires` | whole; earlier steps only | `[]`: needs nothing | yes |
| `connections` | whole, a list or a mapping | `[]`: none | yes, list |
| `description` | whole | | yes |
| `roles` | whole, although docs and Y156 speak of a translation (#102) | `{}` drops all | README names it as a gap |
| `prompt` | whole | | not shown |
| `auto_answer` | whole | | not shown |
| `prompts`, `auto_answers` | by name | `null` removes a prompt | not shown |
| `mocks`, `marks`, `characteristics` | whole | `[]` clears | not shown |

Which kind of step takes which field is decided by `check_profile_steps`: a test takes all; an action takes no limits; a call only
params, sweeps, requires, roles, description, on_fail, on_error, skip; a prompt step also prompt and auto_answer, but no
roles. In cleanup, `requires` and `stop` are refused.

### At the top of the profile

| Field | Applies to | Who wins |
|---|---|---|
| `sequence` | the whole run; at most one (Y118) | two different answers (`--sequence`) are an error (Y119) |
| `params` | the sequence's defaults (Y74, Y94) | a value given by a call, or a sweep of the param, wins |
| `on_fail`, `on_error`, `timeout_seconds` | replaces the default of each sequence, called ones included (Y209) | the step's own wins |
| `roles` | names the sequence's roles after the station's | |
| `test_phase` | the run; its policies come from `testerkit.yaml`, never from the profile | the command line |
| `stations` | a check, not a choice (Y90); `[]` is refused | |
| `fixture` | the run | the command line |
| `mock_instruments`, `auto_confirm` | the run | the command line |

Order for one setting: code, sequence, calling step, step, profile, command line (Y79). A limit written inside a
`verify` call wins over all. A profile's top `on_fail` does not beat a step's own: only `steps.<step>.on_fail` does.

There is **no `extends`** and no profile built on another (Y7, Y17). "Duplicate" is the answer, as in the mockup.
`default_profile` in `testerkit.yaml` names the profile a run takes when none is named; no profile is ever picked by
itself (Y132).

## 2. Where the mockup and the code differ

F = follow the code. M = follow the mockup, the code of phase 4 changes. O = owner question (section 7).

| # | Mockup | Code | Editor | |
|---|---|---|---|---|
| **What applies** | | | | |
| 1 | steps inside a called sequence are counted, not opened | `call/step` takes every field | shown as text with take back until decided | O2 |
| 2 | a value equal to the sequence's drops out of the file, also one that was there | an equal entry is legal | typing an equal value takes the change back; an entry nobody touches stays, in grey: "same as the sequence" | F |
| 3 | `params` of the profile look final | a sweep of the sequence, or the value given by a call, wins | "no effect: the sequence sweeps it" beside the field | F |
| 4 | retry is one number | replaced whole, so `delay` and `when` go | the edit copies the step's `delay` and `when`; they are shown as text | F |
| 5 | an action shows a Limits tab in one place | refused | no tab | F |
| 6 | skip is a text field | `false` runs what the sequence skips; steps that need a skipped step are skipped too | a skipped step gets "Run it in this profile"; others show "skipped with rail" from `skip_effects` | F |
| 7 | "default" for on fail | three meanings: no key, `null`, a value | as in phase 4: ↺ removes the key; a written `null` is shown as "none" | F |
| **Phase and rules** | | | | |
| 8 | mocks with another phase than development are refused | a run may use `--test-phase development`, and a phase may allow mocks (Y270) | a note, from the phase's own policies and never from its name | F |
| 9 | the phases are a fixed list | `development` and those declared in `testerkit.yaml`; this branch refuses others | list of these, plus the written one. When any name runs (Y223, Y245, not merged yet), also free text | F |
| 10 | "Auto-confirm" | `auto_confirm` today; auto answers in the words of Y274 and Y275 (#227) | label "Auto answers"; the key follows #227 | F |
| **What is shown** | | | | |
| 11 | the Sequence tab shows the file's own values | phase 4 shows the default profile's limit there as the one in force | the file's own values; the default profile's tab says "default", and the line "Own limit: production ›" leads to it. This takes back a review fix of phase 4, whose reason (one could miss the limit in force) the tabs now answer | M |
| 12 | "6 changes" leaves out settings of the whole run | they change the run | counted: one per step field or named entry, one per field at the top | F |
| 13 | stations: any may be ticked | all listed ones must fit the fixture and the sequence | the check says which one does not fit | F |
| 14 | Fixture: "the one that fits" | same, or the project's default | names the one that a run would take | F |
| 15 | roles, mocks, marks, prompts, characteristics, auto answers, bands, top-level roles not shown | all legal | "Also in the file", as in phase 4, each with ↺ | F |
| 16 | Compare with many profiles shows marks for values | | a mark per profile, values in the panel, as the README says | F |
| **Tests without a sequence** | | | | |
| 17 | shows retry, skip, connections, limits, sweeps | also mocks, marks, prompts, characteristics; not params, on fail, on error, timeout, requires, roles, description | as the mockup; the others as text | F |
| 18 | no top-level on fail, on error or timeout | accepted and silently without effect (#113) | no control; a written one is shown as text | O1 |
| 19 | a test is named by its function | two tests of one name are refused (Y120); `Class/method` or the pytest name is needed | the editor writes the shortest key that names one test | F |

## 3. The design

### One layer, made in one place

A small class in `execution/profile_steps.py`, `Layer(profile, name)`, holds what four places work out today:

- `top(sequence)`: interface and steps laid over, and which settings the profile replaced (`profile_replaced`);
- `called(prefix, sequence)`: the same for a called sequence, whose entries start with `call/`;
- `blame(error)`: an error about a field that the profile states names the profile's file and
  `steps.<call/step>.<field>`; any other error stays with the sequence.

It is used by `pytest_plugin/hooks.py` (`SequenceFile.collect` and `_load_callee`), `api/config_lists.py _views`,
`skip_effects`, validate, and the editor. This moves code that exists; it adds no rule.

### The smallest change to the check

`check_sequence` gets one argument, `layer`. It lays the profile over the sequence, hands
`replaced_by_profile` to `plan_step` (which already takes it), and gives `_call_previews` a loader that lays over
called sequences. Today `_call_previews` calls `load_called` itself, so no caller can reach the steps inside.

`_validate_project` then runs it for each profile that names a sequence, with the stations the profile lists or else all
selectable ones, and puts `vectors`, `warnings` and `previews` on the profile's `FileResult`.
`Workspace.check()` hands them on by file already, so it needs no change. The page reads the counts of
`profiles/<name>.yaml` instead of those of the sequence. The run, validate and the page have one answer.

A fault that the sequence has by itself is reported once, for the sequence. The profile then says "not counted: the
sequence has a problem". (Today a profile that does not load gives the same line three times in `Workspace.check()`;
tested.)

### The editor's data

| Part of phase 4 | In a profile |
|---|---|
| `EditorPage`, frame, tabs, undo, Save, YAML, outside changes | as is; `shown` files are the sequence and the profile |
| `sweeps_ui.py`, `ui/editor/sweeps.py`, `limits_ui.py`, `params.py`, `readings.py`, `history_ui.py` | as is, fed with laid-over steps |
| `Sequence` in `editor_data.py` | gets `layer`: `steps` and `all` are the laid-over dicts, and `base` is the sequence as it stands |
| `Editor._at(step)`, the one place that knows paths | returns `("steps", key)` and the profile's entry. Parents that are missing are made in the same edit: `SetValue` refuses a path whose parent is missing (tested) |
| add, move, rename, swap, delete, group | off, with the mockup's sentence |
| `_profile_limits`, `_profile_sweep`, `Measure.profiled`, `default_profile` | removed; the layer answers this |
| Properties, whole-sequence panel | split: the fields a kind of step takes come from `check_profile_steps`' own sets; the whole-run panel is new |

- **Untouched steps keep the raw dict of the file.** Only steps with an entry are taken from the overlay. A dump of the
  model turns a prompt written as text into a mapping, adds `unit` to a limit and writes 3 as 3.0 (tested on six sequences).
- **"Was" is the same reading of `base`.** What changed is the difference of two rows, never a rule about fields.
- **Taking back** removes the key; the last key of an entry removes the entry; the last entry removes `steps:`.
- **A limit is written whole.** Typing Low in a profile copies the high, unit and form of the limit in force. With only
  `low`, there would be no high at all (tested).

### Pages

- `/sequences/{id}/edit?profile=<name>` is the page; the tab is in the address. `/profiles/{name}/edit` leads to it, or to
  the page of the tests without a sequence. The Profiles page gets **Edit** and **New**.
- `EditorPage._tab` puts `tab=` in the address and picks the first item. A profile tab must keep the picked step, so a
  person can go through the profiles at one step.
- A profile that does not load keeps its tab, with the error and no rows. The other tabs work.
- Renaming or deleting a profile is refused while `default_profile` names it. Past results keep the old name; the note says so.

## 4. A profile without a sequence

- **Which tests:** those that `static_tests` finds in the project's test files: functions and methods of `Test*` classes.
  Reading does not run them. Generated tests are not seen.
- **How:** each test becomes a step of a sequence made in memory with only `test:`, laid over with the run's own functions for
  such tests (`discovered_entry`), and given to `check_sequence`. Tested with sweeps, `parametrize`, a class, one name in two files, and part or
  all of a sweep replaced: the counts were those of pytest.
- **One difference:** a test that takes `vectors` is one pytest test and counts its vectors inside (3 against 1). The
  page shows vectors, as the sequence editor does.
- **Rows** are grouped by file and are read-only in the "Test code" tab. **+ Profile** makes one with no `sequence:`.
- **What can be set:** rows 17 to 19 of section 2.
- The Profiles page of such a profile can then list limits written in the code (#189, option 1: read markers without
  running them; the editors already do so).

## 5. Refused, or a note

All 14 are tested: **validate says OK today and the run stops.** They become problems of the profile's file in Q2.

| Fault in the profile | What the run says today |
|---|---|
| sweeps a name the test does not have; the same inside a call | names the sequence's file; inside a call the path lacks the call |
| a param the test does not have; of a wrong type; `{param:}` that nobody declares | names the sequence's file |
| `vin: null` where only the step sets `vin` | "the base has no 'vin'", and no profile named (rest of #213) |
| `requires` of a later or an unknown step | names the sequence's file |
| a band that leaves a gap after the profile's sweep | names the sequence's file |
| a `fixture:` or a `stations:` entry that no file has | at the start of the run |
| a `test_phase` that is not declared (until Y245 is merged) | at the start of the run |
| no sequence, and a key that matches no test | "matches no test" |
| no sequence, and a sweep of an unknown name | also "matches no test", which is wrong: the file failed to load |

**Refused while typing** (as in phase 4): low above high, a negative tolerance, paired lists of different length, a step
that does not land, an empty station list, a timeout of 0, an empty skip reason, a prompt whose auto answer no longer
fits. validate finds these already. **Save** is held only by problems that the change made.

**A note only:** no limit where the phase asks for one (Y124); mocks or auto answers where the phase's policy forbids
them; a reading name that the test does not show (Y266); a limit wider than the sequence's; a change without effect
(rows 2 and 3); an entry for a step that is skipped; a key that matches no test **that can be read**, when a test file could only be
read in part.

## 6. Issues

| Issue | When | Why |
|---|---|---|
| #153, the part about profiles | first, Q1 and Q2 | without it no counts and no problems |
| #213 | rest in Q1 | `null` over a step's own limit works on this branch (fixed with #255, not on main yet); params and prompts do not |
| #102 roles replaced whole | Q1 | the layer shows what applies; showing the bug would teach it |
| #189 | Q6 | labelled as a question; option 1 (read the markers, do not run them) is what phase 4 already ruled for the editors. The owner confirms it with this plan |
| #113 | Q6, after question 1 | |
| #232 | closed | Y270 |
| #98, #267 | can wait | the swept type of #267 is fixed; a `null` default behaves the same with and without a profile |
| #227, #219, #285, #99, #100, #154, #156 | can wait | names, policies, and faults that this phase does not make worse |

## 7. Questions for the owner

No decision answers these two. Everything else follows from decisions or from the accepted mockup.

### 1. Stop and time settings of a profile without a sequence (#113)

**What happens now.** `on_fail`, `on_error` and `timeout_seconds` at the top of a profile without a sequence are accepted and do nothing. A person
who writes `on_fail: stop` gets a run that goes on after a failure. To decide: do they work, or are they refused?

**Options**
- **A: they work.** `on_fail: stop` ends the pytest run at the first failed test, as `-x` does. TesterKit then has a second
  way to do what pytest does, and must define "stop" for tests that have no order of their own.
- **B: they are refused.** The message says: "a profile without a sequence cannot set `on_fail`; add `sequence:`, or run
  pytest with `-x`". The same fields are already refused under `steps:` of such a profile.

**Recommendation: B.** One rule for the top and for the tests, and nothing is ignored in silence.

**What it blocks.** One check in Q6. The page has no control for them either way, as in the mockup.

### 2. Steps inside a called sequence, seen from a profile

**What happens now.** A profile can change a step inside a called sequence (`steps: {warmup/soak: ...}`), and a run applies it. The mockup only
counts such changes; its README names this as a gap. To decide: can they be edited on the page?

**Options**
- **A: the row of the call opens.** In a profile tab, a call row has a fold; its steps appear under it, indented, and
  are edited like the others. On the Sequence tab the row stays closed, since those steps belong to another file.
- **B: text only.** The page lists them under "Also in the file" with ↺; a new one is written in a text editor.

**Recommendation: A, as a package of its own (Q8).** Changing a shared sequence for one situation is what a profile is
for, and the layer already has the values. B is what the page does until then.

**What it blocks.** Only Q8.

## 8. Speed

Measured once: 50 steps, 2 limits each, a profile that changes 20 steps, in ms.

| Load the profile | check its names | lay it over | write the dicts | `check_sequence` | the same with a loop of 20 |
|---|---|---|---|---|---|
| 3 | 15 | 3.3 | 0.2 | 46 | 365 |

- The first four (about 22 ms) are on the page's own thread and are added to a typed value. The limit is 0.35 s at 50 steps.
- The check runs in a worker thread, and now once for each profile. Six profiles and a loop would take about 2 s. So a
  profile's answer is kept until its own files, the called sequences, the tests or the stations change.

## 9. Work packages

For every package: one Sonnet agent, model named; **stop and report on any deviation from this plan.** Tests first, and seen to fail. No
daemon and no `tmp_path` data folder; temporary projects as in tests/test_ui/test_editor_sequences.py. Each test file
under 10 s. Pages are checked at 1440x900 and 390x844, without page scroll and without sideways scroll except in the
tabs. Each package changes its docs pages, their notes in `docs/_internal/sources` and CHANGELOG.

### Q1. One layer for all
- `Layer` in `execution/profile_steps.py`; hooks, `_views` and `skip_effects` use it. `check_sequence(layer=...)`, called
  sequences included. `blame`, used by the run as well.
- #102: `roles` merge by name. The rest of #213: `null` for a param or prompt that only the step sets removes it.
- Docs: `configuration/setting-precedence.md`, `profiles/write-a-profile.md` (the table), `reference/profile-file.md`.
- **Fail first:** an unknown sweep name in `warmup/soak` names `profiles/p.yaml` and `steps.warmup/soak.sweeps`; a profile with
  one of two swapped roles keeps the other; `vin: null` over the step's own value falls back to the test's default.
- **Done when** a table of profiles gives the same counts and the same faults from `check_sequence` and from pytest's
  collection, and the existing profile tests pass unchanged except for the wording of errors.
- **To show:** the run's message that names the profile and the line's key.

### Q2. validate and `Workspace.check` know each profile
- `_validate_project` checks every profile with its sequence, stations, fixture and phase; counts and warnings on its
  `FileResult`; one line per fault; answers kept as in section 8. Keys and sweeps of a profile without a sequence.
- Docs: `configuration/validation.md`, `profiles/write-a-profile.md` ("Profile inspection").
- **Fail first:** the 14 faults of section 5; a fault of the sequence is not repeated for its three profiles; a profile that
  sweeps 5 values has 5 vectors while the sequence has 3; an edit of one profile does not check the others again.
- **Done when** all profiles in docs and examples validate, and a typed cell at 50 steps with six profiles stays under 0.35 s.
- **To show:** `testerkit validate` finds, without a run, what stopped the run before.

### Q3. The page shows a profile
- Tabs Sequence and one per profile with the number of changes and "default"; the `profile` address; `Sequence` with `layer` and `base`; blue bar, bold name, old value struck;
  the column "What production changes"; on a phone the bar "6 changes in production". Fields are not editable yet.
- `_profile_limits`, `_profile_sweep` and `Measure.profiled` go (row 11). The line "Own limit: production ›".
- Docs: `operator-ui/sequence-editor.md`, `operator-ui/sequence-editor-limits.md` (its part on the default profile).
- **Fail first:** every value in a profile tab equals `apply_profile_steps`, over the table of Q1; an untouched step is shown as the
  file has it; changing tabs keeps the picked step; a broken profile does not close the page.
- **Done when** no code under `ui/` merges a profile with a sequence.
- **To show:** a sequence with three profiles, at both sizes.

### Q4. Change a profile: properties, params, the whole run
- `Editor` for a profile: `_at`, missing parents, ↺ for a value, a step and all; Properties by kind of step; Params; "Whole
  run" with phase, description, stations, fixture, mock instruments, auto answers, on fail, on error, timeout.
- New, duplicate, rename, delete; **Edit** and **New** on the Profiles page. "Also in the file" with ↺.
- Docs: new page `operator-ui/profile-editor.md` with its note;
  `operator-ui/profiles.md`, `operator-ui/editing.md`.
- **Fail first:** the first change of an empty profile makes `steps:` in one undo; taking back the last one leaves the file
  as it was, comments included; a value equal to the sequence's writes nothing; a profile with every field of the
  model opens and saves unchanged; mocks in a phase that allows them give no note.
- **Done when** a new profile is made, filled and saved with mouse, touch or keyboard alone, and a run applies it.
- **To show:** the owner makes a profile for a second situation from nothing.

### Q5. Limits and sweeps in a profile
- The limit cells and forms, paste, the layers in the Limits tab (this profile, the step, the sequence, the code) with
  the ones not in force struck; past readings against the profile's limit; the Sweep tab with "was".
- A limit in the `verify` call is shown as the one in force, and the profile's as without effect.
- Docs: `operator-ui/profile-editor.md`, `operator-ui/sequence-editor-limits.md`, `operator-ui/sequence-editor-values.md`.
- **Fail first:** typing Low keeps high and unit; "only record" writes `null`; one of two swept names changed writes both,
  since `sweeps` is replaced whole; a value over a sweep removes the sweep and the count follows.
- **Done when** the count on each tab equals pytest's collection with that profile, and a typed limit answers within 0.35 s.
- **To show:** "Would pass all of the last units; 2 would fail the sequence's limit", on the example data.

### Q6. Tests without a sequence
- The picker's entry "Tests, no sequence", rows by file, "Test code" tab, + Profile, the shortest key for a test. #189 on the
  Profiles page. Question 1.
- Docs: `operator-ui/profile-editor.md`, `operator-ui/profiles.md`, `profiles/write-a-profile.md` (last sections).
- **Fail first:** two tests of one name get their full names; a test file with a syntax error is a note on its group and the
  others work; no test file is run; a limit in a marker is shown as "test code" on the Profiles page.
- **Done when** the counts equal pytest's collection for examples 01 to 03, tests that take `vectors` aside.
- **To show:** a plain pytest project gets a production profile without a sequence.

### Q7. Compare
- The tab at the right: one row per step, one column per profile, changed values in blue; the panel with the layers of the picked step
  and "Edit". With more profiles than fit, marks.
- **Fail first:** all values come from the same rows as the tabs; a step that no profile changes is in grey.
- **Done when** three profiles fit at 390 px, and ten profiles of 50 steps open within 1 s.
- **To show:** the difference between two phases at one look.

### Q8. Steps inside a call, and the last look
- Question 2, option A: the fold in a profile tab, keys `call/step`, also two levels deep. If the answer is B, this package is
  only the last look.
- Then a walk through at both sizes with heights measured, keyboard only once, and pictures for the docs.
- **Fail first:** one called sequence, called twice, is changed for one call only; a rename of a step in the called sequence
  still changes the profile's key (phase 4 does this).
- **Done when** every `call/step` key in examples and docs can be changed on the page.
- **To show:** the whole editor, with the docs page beside it.

**Order:** Q1, Q2, Q3, Q4, Q5; then Q6 and Q7 in any order; Q8 last. Q1 and Q2 are useful without the page and can go to main by themselves.

## 10. Not checked

- Runs on instruments, or with mocks in a phase that has policies: read only.
- Several sites, calls more than one level deep, and generated tests in a project without a sequence.
- The time of a page with a layer: only the parts in section 8 are measured.
- The branch that lets any phase name run (Y245) was read, not merged or tried.
