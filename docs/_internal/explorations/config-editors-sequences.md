# Phase 4: the sequence and sweep editor

**Rulings.** Decision 1 (section 6) follows Y262: only what can never be right is refused, so an argument that
nothing explains is a note and Save works. Decision 2 is A (Y267), decision 4 is A (Y268). Decision 3 waits
for the owner, before P10. P1 and P2 are built: a step whose code can only be read in part gets no count and no
fault, and no check in an editor runs project code. Errors of a step name the step (`steps.<name>`). P3 and P4
are built; #255 and #86 are fixed and merged in. New order: P5, P8 (a new question has no text yet), P6, P7, P9, P10.
For P6: a limit written in the call (`verify(name, x, limit=...)`) wins over every other and must be shown as such, and
`measure()` keeps a limit beside the value but never judges by it. For P8: a question without text holds Save. The
prototype and the scratch project the text mentions are gone; build from the text.

Read at commit 9f64b580 of feat/config-editors-kit with the main:/steps: merge (Y259) staged.
Paths are below the worktree, and below `src/testerkit/` unless they start with docs/ or tests/.
Line numbers are from those files on disk. "Tested" means tried in the scratch project beside this file.

## 0. What to know before starting

- **The rules are all in one function.** `execution/sequence.py:833 check_sequence` plans every pass the way a run does.
  It takes the function that finds a step's test (`load_test`) as an argument. The editor needs no rules of its own.
- **It stops at the first fault of a file.** So the editor shows one problem per sequence at a time, and gets no vector
  counts while there is one. The page must say so ("counted once the problem is corrected"), never show an old count as new.
- **Four gaps in the shared checks come first**, or the editor would call a broken sequence good: a missing argument, an
  unknown sweep name, an empty sweep, a sweep fault without its step's name (section 11, faults 1 to 4).
- **#255 must be fixed before package 6.** "Only record" is written `name: null`, which is refused today when nothing
  below sets that limit (tested, fault 5).

## 1. The arguments of a test, without running project code

**Today.** `testerkit validate` imports each step's test file in its own process: `cli/validate.py:502 _test_loader` ->
`pytest_plugin/step_code.py:168 import_step_test`, `exec_module` at 187, once per step (tested: two steps of one file
import it twice). The editor's check does the same **inside the UI process**: `ui/editor/session.py:92` ->
`editing.py:369 problems` -> `editing.py:540 validate_project`, twice per edit (with and without the changes), and for each
station. This already happens for every editor, parts and fixtures too.

Validate does not find an argument that gets no value. Only pytest does (`pytest_plugin/hooks.py:6021 _check_arguments`).

| Way | Result | Time | Verdict |
|---|---|---|---|
| Read the code with ast | names, order, literal defaults, literal markers, docstring, line; never runs anything | 2.8 ms for 50 functions in 10 files | **recommended** |
| `pytest --collect-only` in its own process | knows every fixture; stops at the first error; runs all project code; needs a file on disk, not the unsaved text | 1.05 to 1.27 s on 3 functions; `--fixtures` 2.6 s | too slow for each edit |
| Import, as now | exact, but runs project code in the server at each edit | see section 7 | replace in the editor |

**Recommendation: ast, through the `load_test` door that is already there.** A small reader returns a stub with the test's
signature, and the `CodeLayers` of its literal markers. Prototype (`astload.py` beside this file): `check_sequence` gave
**the same answer as the importing loader on 19 of 19 sequences**, faults and counts included.

How an argument is told apart, in this order:

1. set by the step's `params:`, `sweeps:` or `roles:`;
2. has a default in the code: optional, the default is shown;
3. a TesterKit or pytest fixture: read from the installed plugin's own fixtures, never a second list by hand;
4. a fixture in the test's file or a `conftest.py` above it: `execution/role_clashes.py:87 _fixture_names` already reads these with ast;
5. a role of a station, or an instrument the sequence's `roles:` name;
6. otherwise: a param that needs a value.

**What ast cannot see:** fixtures of other pytest plugins (`mocker`), fixtures made by a factory, a default or marker that
is computed, a test inherited from a class or imported from another file. A computed default is shown as its code text
and is not type-checked. For case 6 see owner decision 1. The command line's `validate` keeps importing.

## 2. What can be added

| Group | From |
|---|---|
| Tests | `test_*` functions, and `test_*` methods of `Test*` classes, in `tests/**/test_*.py`. `ui/shared/services.py walk_test_module` finds them but gives no arguments or docstring; the new reader replaces its walk, so there is one. A class itself is not offered (#252: it would run nothing and pass) |
| Actions | plain functions. **Nothing in the code marks an action**: `action:` takes any function (docs/how-to/execution/sequences.md:541). See owner decision 2 |
| Sequences | `store.scan_sequences`, only files in the same folder (`load_called`, sequence.py:1324, looks nowhere else) and none that leads back to this one (`check_calls`, 1344) |
| Operator | a question, always |

The grey text is the first line of the docstring, or nothing.

## 3. What is missing, and what is a note

**Stops the run (Save is blocked, with validate's own message):** an argument with no value (see decision 1); a param or
sweep name the test does not have; a value of another type than the default; paired names with different numbers of
values; a progression that cannot be made; a test, sequence or role that does not exist; `requires:` of a later step or in
a circle; a choice question with no choices; a prompt with a wrong stand-in answer; a call that leads back; a low above
the high (Y262, needs #86).

**A note only:** no limit (Y124); a measurement name not found (Y266); an unused param; an empty sequence; a limit wider
than the part's; an action that takes `verify`; a connection or characteristic name that no file has (accepted today; a
connection can come from a fixture chosen at the run).

**The mockup is wrong about limits.** It counts a measurement without a limit as missing. Y124: the phase decides.
`execution/verify.py:179-213, 405-435` errors only where the phase has `verify_limit_configured`. So the cell is empty, the
panel says "No limit. Recorded, not judged; a phase that requires limits stops here.", and Save works.

## 4. Where the mockup and the code differ

F = follow the code. O = owner decision (section 6), with its number.

| # | Mockup | Code | Editor | |
|---|---|---|---|---|
| **Steps** | | | | |
| 1 | middle list is `steps` | `main` or `steps`; the content keeps the file's word, and a path with the other word is refused (tested) | use `main_word`; heading "Main" beside setup or cleanup, else "Steps". Adding the first setup step does not rewrite the word | F |
| 2 | rename carries `requires` | names also stand in `{output: step}`, the sequence's `auto_answers`, and `steps:` keys of profiles | change all in one undo step. Profile files are only kept right here, not edited (phase 5) | F |
| 3 | delete drops `requires` | same places | drop `requires` and profile entries; refuse while an `{output:}` uses the step, and name the user | F |
| 4 | group into a sequence | a called sequence takes none of the caller's defaults (Y111); an inner stop ends only the call | | O3 |
| 5 | a module picker swaps the test | params, limits and sweeps of the old test may not fit | keep what the new test has, drop the rest, and say what was dropped in the note with Undo | F |
| 6 | cleanup hides on fail, on error, needs | `on_*: continue` is allowed in cleanup, `stop` and `requires` are not | hide; show a written value as text | F |
| 7 | moving between lists | comments in a moved step are lost (tested); inside one list they stay | allow; the save preview shows it | F |
| **Prompts** | | | | |
| 8 | Text is "recorded, not judged" | text can be judged by `nominal` | show a right answer that is written; do not offer it | F |
| 9 | retry, timeout, roles hidden | not fields of a prompt step; the prompt has its own `timeout_seconds` | hide; show the prompt's timeout as text | F |
| 10 | no stand-in answer | `auto_answer` on the step, `auto_answers` on the sequence; an unattended run needs one for anything but confirm | show as text; a changed choice that breaks it is refused by the check | F |
| **Calls** | | | | |
| 11 | same properties as a test | only params, sweeps, requires, roles, description, on_fail, on_error, skip | hide retry, timeout, connections, limits | F |
| **Params** | | | | |
| 12 | numbers and lists only | text, true/false, `{param:}`, `{output:}` too; type must match the default | accept a number, `[..]`, true/false, or text. A bare word that is a sequence param is the link; to send that word as text, quote it | F |
| 13 | a list is refused for a number default | same (tested) | validate's message | F |
| 14 | a swept param of the whole sequence is added without a value | must be declared; `null` passes validate and gives the test None (#267) | declare it with the first value of the sweep | F |
| 15 | a param also swept keeps its value | the sweep wins (Y192) | show "swept", remove the fixed value when the sweep is made | F |
| **Limits** | | | | |
| 16 | a limit is required | the phase decides (Y124) | a note | F |
| 17 | "From the part" copies numbers | `characteristic:`, worked out at the run for the part under test | write the link, never numbers; which numbers to show: | O4 |
| 18 | nominal with ± % | also `tolerance_abs`; a negative one is accepted (#86) | offer %; keep and show `tolerance_abs` as text | F |
| 19 | "Only record" | `null`; refused when nothing below sets the limit (#255) | write `null` after #255 | F |
| 20 | shows only the file's limits | a `testerkit_limits` marker and the sequence's own `limits:` count too | grey numbers with "in the test" or "whole sequence"; typing writes the step's own | F |
| 21 | one low and high | bands by condition, `callable`, comparator, guardband, `{param:}` | "2 bands" or the text in the row, the YAML in the panel, no cell to type in | F |
| 22 | any unit | an unknown unit is refused | validate's message; suggest the known units | F |
| **Sweeps** | | | | |
| 23 | at most 5000 values | no top | no top; the count is always visible | F |
| 24 | numbers only | any value, `{param:}`, `{output:}` | list: numbers and text. `{param:}` shown as text, kept | F |
| 25 | a step that does not land offers a fix | same, with the fix in the message (`utils/generators.py`) | buttons from the message's numbers only | F |
| 26 | empty list blocks | "0 vectors", OK (tested) | fault 3 | F |
| 27 | pairing two loops | refused when both changed list items hold comments (tested: `UnwritableChangeError`) | merge into the first item by path, then drop the second, as two edits of one undo step; if still refused, say which comment | F |
| **Running** | | | | |
| 28 | retry default, no, 1, 2, 3 | any whole number, `delay`, `when` | these five; another written value is a sixth choice; delay and when as text | F |
| 29 | "default" for on fail, on error, timeout | leaving out inherits; `null` clears what is inherited (`cascade`, sequence.py:128) | "default" removes the key and names the value in force. A written `null` is shown as "none" | F |
| 30 | timeout in seconds | above 0, per attempt at one vector (Y218) | label "s per vector" | F |
| 31 | skip needs a reason | same | validate's message | F |
| 32 | connections picked from a list | a list or a mapping; an unknown name passes | pick from the project's fixtures; a mapping is shown as text; unknown is a note | F |
| 33 | roles from one station | validate checks every station the sequence can run on | offer the roles; the check says which station lacks one | F |
| 34 | Reserved only when roles are chosen | allowed without roles; with roles it must be one of them | same as the mockup, but show it when written | F |
| 35 | marks, mocks not shown | both on step and sequence | text | F |

## 5. Sequence fields the mockup does not show

All are kept by the writer, which changes only edited lines (`Workspace.change`). None needs a control in this phase.

- **Text in the panel ("Also in the file"):** on a step `mocks`, `marks`, `prompts`, `characteristics`, `auto_answers`, `roles`,
  retry `delay` and `when`; on a prompt `level`, `auto_answer`, its timeout; in a limit `bands`, `callable`, `guardband_pct`,
  `comparator`, `spec_ref`, `tolerance_abs`, `{param:}`; on the sequence `limits`, `mocks`, `marks`, `prompts`, `auto_answers`.
- **Must be followed, not only kept:** `{output: step}` and `auto_answers` keys on a rename or delete; step `roles`, because
  they supply arguments.

## 6. Owner decisions

**1. An argument that nothing in the project explains.** The code is read, not run, so a fixture from another pytest
plugin looks the same as a param without a value.
- A. Amber "needs a value", Save works. The start of the run refuses it if it is really missing. **Recommended:** it is
  not certain, and Y262 refuses only what can never be right.
- B. Save is blocked, as in the mockup. Safest, but a project with such a fixture could not save.

**2. Which functions are listed as actions.** Test files also hold helper functions.
- A. Those that take a fixture or a station role, and those a sequence already uses as an action. Others show up when
  searched for. **Recommended.**
- B. Every plain function whose name does not start with `_`.

**3. Making a sequence from picked steps.** The new sequence does not take over the old one's limits, retry, on fail, on
error or timeout.
- A. Copy those that apply to the picked steps into the new file, so every step is judged as before. An inner "stop"
  then ends only the new sequence, and the note says so. **Recommended.**
- B. Copy nothing and list what no longer applies.

**4. "From the part" when several parts have that characteristic.** A sequence names no part.
- A. Numbers only when all those parts give the same ones; otherwise "from the part" in the row and one line per part in
  the panel. **Recommended.**
- B. A picker "show for part" at the top. More to click, and a setting that is not in the file.

## 7. Past readings for a limit

Only `MeasurementsQuery`, in a worker thread, as `ui/pages/parts/readings.py` does.

1. `measurement_identities()` (measurements_query.py:1722) gives the step path, name, characteristic and pin seen.
2. `parametric(y=FieldRef.measurement(name), x="measurement_timestamp", group_by=...)` (1538), once each grouped by
   `step_path`, `run_id`, `uut_serial_number`, `sequence_id` and `measurement_unit`, narrowed with `FilterSet` on `step_name`.
   Rows are joined by time and value, and a row whose time and value are not its alone is left out.
3. `FilterSet` cannot filter on step path or sequence (measurement_facets.py:425-492), so both are compared after reading.
4. `parametric` has a LIMIT and no order: a full answer is a random part. When the limit is reached, show no history and
   say "too many readings to show here", as the part editor drops them.

**Swept step:** one mark per run, its worst vector (least room to the limit being typed); the panel says "worst vector of each run".
With bands the vector's own band is not known from this query, so show the readings without "would fail".
**Not shown:** readings in another unit that cannot be converted, and anything at all for a step with no history.
"Would fail 3 of the last 240 units" uses the newest run of each serial number.

## 8. Vector counts and speed

The numbers are worked out by `check_sequence` and dropped by `Workspace.problems`. **Keep one calculation:** `_preview`
(sequence.py:1080) first builds a small model (`StepVectors`: step path, total, levels with names and counts, terms with the
outer values), then prints its lines from it. `FileResult` carries the model beside `previews`, and a new
`Workspace.check()` returns problems and counts from the same run. The page shows the last count greyed until the answer comes.

Measured: 50 steps in 10 test files, one station, best of 2 or 3, in ms.

| Sweep on one step | write the change | same, with the refusal check | whole check (`problems`) | `check_sequence` once, importing | code cached |
|---|---|---|---|---|---|
| none | 73 | 198 | 162 | 67 | 17 |
| 936 vectors | 83 | 247 | 169 | 51 | 26 |
| 10,400 | 102 | 218 | 177 | 58 | 45 |
| 104,000 | 91 | 239 | 503 | 201 | 149 |
| 936, sequence loop of 20 | 88 | 229 | 809 | 696 | 502 |
| 10,400, sequence loop of 20 | 98 | 160 | 1207 | 566 | 865 |

These are single runs on a busy machine; the last two columns of the last row show the noise. What they say:

- The check runs in a worker thread, so the page stays usable; the count is 0.2 s late, up to 1.2 s with a sequence loop.
- With a loop, planning every step for every pass is the cost, not the import. ast does not make this faster (617 to 552 ms).
- Half is the second check of the unchanged files. Its answer cannot change while editing: keep it per workspace.
- Writing the change (0.2 s) runs on the page's own thread. It is the delay a user feels at each key cell. Package 3 measures it.

## 9. What ui/editor/ gives

**As it is:** `EditorPage` and `open_page`, tabs, `row`, `cell` with its `paste` hook (limits from a spreadsheet), `SidePanel` with
tabs that do not jump, fields, `choice`, `Segmented`, `chip`, `limit_strip`, `FileEditor` with `refuse_impossible`, the save
dialog, the problem list, keeping focus, undo over several files, `References` for roles, connections and parts.

**New:** a left column "Add to the sequence" and its sheet on the phone; folding sections; drag and drop of rows; a tick box
per row with a bar of actions; the small step drawing of a loop; an `_ICONS` entry for sequences. Making a sequence from
steps is data code only: `Workspace.new` and `change` already share one undo step.

## 10. Work packages

For every package: one Sonnet agent, model named; **stop and report on any deviation from this plan**. Tests first, and
seen to fail. No daemon: temporary projects with the query replaced, as tests/test_ui/test_editor_part_page.py does.
Each test file under 10 s. Checked by hand at 1440x900 and 390x844. Docs and CHANGELOG in the same package.

### P1. Read a test's code without running it
- New `execution/test_source.py`: `TestFunction` (file, name, class, line, first docstring line, arguments, markers),
  `Argument` (name, default, default text, kind: value, fixture, role or unknown), `functions_in(path)`, `arguments_of(...)`,
  `source_loader(root)` for `check_sequence`. Move `_fixture_names` out of role_clashes.py to share it; `walk_test_module` and
  `measured_names._find_test` use the same reader.
- `validate_project(..., load_test=None)`; `Workspace` passes `source_loader`. The command line is unchanged.
- **Fail first:** a test file that writes a file when imported is not run by `Workspace.problems()`; both loaders give the same
  answer over a table of sequences (use the 19); a syntax error in a test file is a problem of that step.
- **Done when** all editors check without importing project code.

### P2. The shared checks say everything the editor needs
- A missing argument and an unknown sweep name (allowed when the test takes `vectors`) are found by `check_sequence`; pytest's `_check_arguments` calls the same
  function. When fixtures are not fully known (validate, editor), the fault is a warning line, per decision 1.
- An empty sweep is refused. Every sweep fault names its step. One spelling of fields: `steps.<name>.…`.
- `StepVectors`, `FileResult.vectors`, `Workspace.check()`; the unchanged files are checked once per workspace.
- **Fail first:** faults 1 to 4; `8 vectors = 3 (top=2) + 5 (top=4)` as a model; the printed lines stay the same to the letter;
  a second `check()` runs validate once, not twice.
- **Done when** all sequences in the docs and examples still validate.

### P3. The page: open, read, edit text settings, save
- `ui/pages/sequences/editor.py` (`SequenceEditorPage`, `/sequences/{sequence_id}/edit`), `editor_data.py` (`Sequence`, `Row`,
  `Project`, `Editor(FileEditor)`), a link from the list, `place()` for each field spelling.
- Rows with Measures, Low, High, Unit and With; three folding sections; the whole-sequence row; panel with Properties (needs,
  on fail, on error, retry, timeout, connections, skip, description), whole-sequence settings, roles, reserved, and YAML.
  "Also in the file" text (section 5).
- **Fail first:** both words of Y259 survive a save; needs offers earlier steps only; default removes the key; a file with
  every field of the model opens and saves unchanged.
- **Done when** a change to any property is saved and a 50-step file answers a typed cell within 0.3 s.

### P4. Add, move, copy, delete, rename
- The left column with search and "used"; the Add sheet; drag and drop, with up and down as the keyboard way; tick boxes with
  Duplicate, Skip, Delete, Retry. `Editor.add/move/duplicate/delete/rename` with all references (rows 2, 3, 5).
- **Fail first:** a move that puts a step before one it needs is refused with the reason; a rename changes `requires`,
  `{output:}`, `auto_answers` and the profile's key in one undo; comments stay on a move inside a list.
- **Done when** an empty file becomes a sequence that validates, without a keyboard and without a mouse.

### P5. Params
- The Params tab from P1's arguments, with defaults, "needs a value", back to default, and links to sequence params. Params of
  the whole sequence: add, remove, used by. Params of a call come from the called file.
- **Fail first:** `[1, 2]` is sent as a list; `1, 2` is refused with the way to write it; a bare name links; a quoted one is text.
- **Done when** every argument of every example's tests is shown with the right kind.

### P6. Limits (needs #255; #86 for low above high)
- Forms: from the part, range, nominal ± %, only record. Name suggestions from `measured_names`. Extra rows per measurement.
  Paste of rows of low and high. Limits from the test or the sequence in grey.
- **Fail first:** no limit is a note and Save works; "from the part" writes `characteristic:` and no number; a pasted block is one
  undo; bands stay untouched.
- **Done when** each form is judged in a real run as the panel says.

### P7. Sweeps
- The Sweep tab: loops, "for each" and "with", List, Linear (count or step), Log, Repeat, order, in and out of a loop, and the
  whole-sequence sweep with its warning. Counts only from `Workspace.check()`; values from `utils/generators.py`.
- **Fail first:** pairs of different length are refused by validate's message; pairing keeps the comments or says which it
  cannot keep; per-pass sums are shown; no count is shown as current while a check runs.
- **Done when** the count on the page equals the number of items pytest collects, for the docs' examples.

### P8. Questions
- The Question tab: confirm, choose, number, text; choices, right answer, low and high, unit.
- **Fail first:** changing the kind drops what the new kind cannot have; `off` is written in quotes; a stand-in that no longer
  fits is reported.
- **Done when** each kind asks correctly in a run with the terminal.

### P9. Past readings
- `ui/pages/sequences/readings.py` and the History tab (section 7); the strip and "would fail" under a limit.
- **Fail first:** two steps with one measurement name do not mix; the worst vector of a run is used; a full answer shows nothing.
- **Done when** a step without history shows no numbers at all.

### P10. A sequence from picked steps, and the last look
- `Editor.group`: neighbours in one list only; new file; params passed on; needs moved to the call; decision 3; refused when an
  `{output:}` crosses the border. Then a walk through at both sizes, with heights measured, and the how-to page.
- **Fail first:** the effective settings of every step (`effective_step`) are the same before and after; one undo removes the file.
- **Done when** pytest collects the same number of vectors before and after.

Order: P1, P2, P3, P4, then P5 to P9 (P5 before P7), P10 last.

## 11. Faults found on the way

Base: `tests/test_a.py` with `def test_need(measure, load, vin=12): measure("i_x", 1.0, unit="A")`.

| # | Fault | Smallest sequence | Known |
|---|---|---|---|
| 1 | An argument with no value: validate OK, pytest stops (exit 2) | `steps: [{name: b, test: "tests/test_a.py::test_need"}]` | same kind as #153; Y21 |
| 2 | A sweep over a name the test does not have: validate OK, pytest refuses | the same with `params: {load: 1}, sweeps: [{zz: [1, 2]}]` | same kind as #153 |
| 3 | An empty sweep is OK, "0 vectors". pytest then says `load` "gets no value" although `params:` gives it one | `params: {load: 1}, sweeps: [{load: []}]` | new |
| 4 | Sweep faults name `sweeps.load` or `sweeps` and not the step; prompt faults are `steps.0.steps.q.prompt…` | two steps, one with `sweeps: [{load: [1, 2], vin: [1]}]` | new |
| 5 | `null` is refused although Y124 says "record, do not judge" | `params: {load: 1}, limits: {i_x: null}` | #255 |
| 6 | low 5 and high 3 is OK, also when pytest collects; a negative `tolerance_pct` too | `limits: {i_x: {low: 5, high: 3}}` | #86, Y262 |
| 7 | An unknown characteristic or connection is OK in validate and at collection | `limits: {i_x: {characteristic: nope}}` | new for sequences |
| 8 | Each edit in any editor runs the project's test files inside the UI server, several times | a `print` at the top of the test file, then `Workspace(root).problems()` | new; P1 ends it |
| 9 | A sequence param with `null` reaches the test as None | `params: {k: null}` and `params: {load: {param: k}}` | #267 |

Not run to the end: 7 was read and collected, never run against a part.
