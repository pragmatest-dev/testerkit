# Config editors: plan and progress

Viewing and editing every config kind in the local UI and the cloud site: stations, instrument
definitions, parts, fixtures, sequences (with sweeps), profiles, assets, project settings.

Owner requirements (2026-12-23):

- Config is file-based. In the cloud it comes through git integrations; locally the project may be a
  git repo or loose files, so nothing may depend on git being there.
- YAML written by people or agents stays a first-class way to work.
- Something known only from results is shown as **Observed** and is read-only.

Research (gitignored, main checkout): `.tmp/config-editors/`: local-ui-today, cloud-and-sharing,
model-and-decisions, prior-art. Known issues: 150 to 163 in docs-redesign.md on `docs/redesign`.

## Phase 1: safe saving (Y256, adopted)

### 1a. The store (`src/testerkit/store.py`)

- **One write path.** Every `save_*` of a definition, profile or asset whose file exists changes that
  file in place, through a generalised `_update_in_place`. A new file is still written whole.
  `update_station_in_place` and `update_fixture_in_place` fold into it.
- **Lists.** The writer keeps the file's own list indentation. A list whose items are mappings is
  changed item by item: matched by `name` when every item has one, otherwise by position. Items can be
  added, removed and reordered, and an item keeps its own comments. Lists of plain values are replaced,
  keeping flow or block style. Changing one sweep in one step touches only that sweep's lines.
- **Validate, then write.** Text that does not load never reaches the target file. Today the target is
  written first and restored after.
- **Atomic.** Write a temporary file in the same folder, flush it to disk, then `os.replace`. Keep the
  file's permissions; follow a symlink to its target. No temporary file is left behind on failure.
- **Version check.** A file's version is a hash of its bytes. A save may be given the version its caller
  read; if the file differs or is gone, it raises an error naming the file and writes nothing. The version
  comes from the same read as the content, and is checked again directly before the replace.
- **Preview.** The same call can return the change as a unified diff without writing.

### 1b. HTTP and MCP save (one function, Y144)

- A field left out is unchanged, at every depth and also when the content holds `id`; `null` removes it
  (the meaning `null` already has, Y218 (95)). Where the file format itself gives null a meaning (an entry
  of a profile's `limits`, `mock_config`), `null` is written. A list that is sent is the whole new list.
- `get` returns `version`. Saving over an existing file needs that `version`; without it, or with an
  old one, the save is refused (HTTP 409 for an old one) and says to read the file again.
- `preview: true` returns the diff and writes nothing. A real save returns the diff and the new version.

### 1c. Local UI

- The New and Edit buttons go, and so do the pages behind them, so an old link cannot still damage a
  file (as the instrument edit page, Y218 (93)). Detail pages name the YAML file to edit. Empty states
  point to the CLI command or the file, not to a button.
- System Designer still draws and still shows its YAML preview; nothing in it writes a file, and it
  says so.
- One bad station file: fixture and part detail pages and Launch open, work with the other stations,
  and show the bad file's one-line problem (Y143).

### 1d. Tests and docs

- Store tests use `tmp_path` project folders and start no daemon. Batch cases; report added seconds.
- Must be covered: a comment between steps survives a one-sweep edit; an unchanged save leaves the bytes
  identical, for every YAML file in `examples/`; a failed write leaves the original; a stale version is
  refused; a station keeps manufacturer, model and revision; a left-out field survives an HTTP save;
  `base:` children stay sparse.
- User docs that describe the removed pages, the save route and the MCP action are corrected. CHANGELOG.

### Not in phase 1

New editors, validating unsaved text over HTTP, creating or deleting files from the UI, issue 162.


## Build plan (design accepted 2026-12-25)

The owner accepted the mockup and asked for it to be built. The mockup on the branch
`docs/config-editor-mockup` (`docs/_internal/explorations/config-editors-mockup/`) is the contract for
layout, wording and behaviour. Its data is invented; the build shows real data only. This section
covers the local UI. How the cloud saves an edit is still open.

### Rules for every phase

- **One set of rules.** The editor has no schema rules of its own. Unsaved text goes through the same
  loaders and the same `validate_project` as the command line. A control may be narrower (a dropdown
  of known pins), never the only guard.
- **One save.** `store.py` writes, in place, with version checks (Y256). Nothing is saved while
  typing: Save shows the changed files and their diff first.
- **Editors, not viewers.** Every value shown from a file can be changed where it is shown. Results
  appear only as a guide (past readings between the limits).
- **Missing information is asked for** where it belongs, and Save says what is missing in plain words.
- **No jumping, no long scroll.** One line per item; details in a panel with tabs that does not move
  the list. Works from 360 px to 1440 px wide, light and dark.
- **Real data or a real empty state.** Never a made-up reading.
- **No design changes on the way.** Where the mockup and the code disagree, stop and report.

### Phase 1a: unsaved changes (`src/testerkit/editing.py`, no UI import)

- `store.pending_texts({path: text | None})`: a context in which every loader and folder walk sees the
  given texts in place of the files. A path not on disk is there; `None` means gone. It replaces the
  single-file `_PENDING`. Caches keyed by file times or sizes (assets, names and units, project) must
  not serve or keep a result across it.
- `Workspace(project_root)`, several open files:
  - `open(kind, id)`, `new(kind, id, content)`, `delete(kind, id)`; kinds: part, fixture, station,
    instrument, asset, sequence, profile, project.
  - `content(kind, id)`: what the file itself states, as a working copy, sweep generators as written.
    `effective(kind, id)`: with `base:` merged by the store's own merge.
  - `change(label, edits)`: one undo step, which may touch several files; an edit is (kind, id, path,
    value) or a removal. Refuses with the loader's reason when the text cannot hold it, and then changes
    nothing. `undo()`, `redo()`, `changed()`, `discard()`.
  - `problems()`: `validate_project` over the pending texts, as (file, field, problem, fix). Marks which
    were there before the edits: those are shown but do not block Save.
  - `preview()`: one diff per changed file. `save()`: checks every version, then writes. If a write
    fails part way, the error names what was written and what was not.
- Tests: no daemon, small batch cases. Unchanged files stay byte-identical; comments survive; a stale file
  blocks the whole save; a pin renamed in a part and its fixture saves together, while renaming only the
  part reports the fixture.

### Phase 1b: the shared editor parts (`src/testerkit/ui/editor/`)

- The mockup's look as a stylesheet scoped to editor pages, its fonts shipped with the package with
  their licences (a test bench may have no internet).
- NiceGUI building blocks: page frame (top bar with file picker, Settings, New, undo, redo, Save; tabs;
  list; side panel, an overlay on a phone), field, choice, limit strip with past readings, range ruler,
  timeline, change note with Undo, save dialog with diffs, problem list.
- The page keeps the app's own navigation. On a phone the navigation folds away on editor pages.
- Built from NiceGUI elements and events. JavaScript only where a gesture needs it.

### Phase 1c: Parts, the first whole editor

`/parts/{id}/edit`, opened by Edit on the part page. Specs, conditions, pins, buses, settings, used by,
YAML, paste from a datasheet, New. Past readings come through the public query API.

### Next phases, one at a time

2. Assets, instruments, stations. 3. Fixtures and wiring, with switches. 4. Sequences and sweeps
(needs #92 and a way to list what a test measures). 5. Profiles (needs #189 and #213). 6. Project settings.
System Designer stays until the fixture editor replaces it.

Each phase ends with: the checks the mockup had (sizes, taps, typing, random edits accepted by
`validate`), a review against this plan, docs and CHANGELOG, then a look by the owner.

### Build log

- 2026-12-25: design accepted. Branch `feat/config-editors` from `main` a1398a27. Phases 1a and 1b started.
- 2026-12-25: phase 1a built (`editing.py`, `store.pending_texts`). Beyond the plan: save refuses when the
  changes add problems; problems are judged by file; discard clears the history; versions are checked only
  for files being written or deleted.
- 2026-12-25: parts editor review findings fixed (readings by row, save takes what the dialog showed, paste,
  New, later-list items). Shared editor flow moved to `ui/editor/` (`EditorPage`, `FileEditor`); a kind may
  list its files as rows. Revision filter for readings left as is (all revisions).
- 2026-12-25: phase 2 built (assets, instrument definitions, stations). Editors use the loaders' own reading of
  references (`ui/editor/references.py`, `store.fixture_fits_station`). Where the mockup refuses something the
  code accepts (asset dates and duplicate serial while typing, range From at or above To), the code's rules win.
- 2026-12-25: asset, instrument and station review findings fixed. Typed text and the cursor are kept across
  a redraw (`ui/editor/keep.py`). A new file can be dropped. Still open for the owner: values that can never
  be right, deleting saved stations and definitions, and the roles of a new station.
- 2026-12-25: phase 3 built (fixtures and wiring, `ui/pages/fixtures/editor*.py`). Fit is the matching
  service's, the wire a spec uses is `connection_for_pin`, and a change is refused when the fixture or one built
  on it would stop loading or fitting. Open: two pins on one terminal is only a warning (`validate` accepts it).
- 2026-12-25: fixture review findings fixed. Restored three checks of the mockup, in the editor only: an unknown
  switch channel and a negative wait are refused, an empty channel list holds Save. `validate` and the editor
  refuse an asset's site that its fixture does not have. A new entry is written like its neighbours, and a
  file that is not YAML is a `ConfigError`. Direct wires pass the switch boxes above, between or below.
- 2026-12-25: Y262 built. The rules are in the models and in the fixture fit check, so `validate`, the run,
  HTTP and MCP saves and the editors give one message; the editors' own copies of the three checks and the
  part editor's range check are gone. The unit rule covers instrument definitions only: a part spec may be
  in `%` of a quantity (efficiency under `dc_power`).
- 2026-12-25: Y262 checked. The unit rule refused an AC level in Vpp, dBm or dB, as datasheets state it; it
  compares quantities now. While typing, an editor shows the message without the file and field. `main`
  f1fa48c8 merged in. Phase 4 waits on #92 (branch `fix/validate-vector-count`) and #220.
- 2026-12-26: #92, #220 and the list of names a test measures (Y266) merged in. Phase 4 is planned in
  `config-editors-sequences.md`, ten packages.
- 2026-12-26: packages 1 and 2 built. The editors read test and driver files and never run them; `validate`
  and pytest share the argument and sweep-name rules; vector counts are a model. An argument that nothing
  explains is a warning, worded as what was looked for, and a value from the default profile counts.
- 2026-12-26: package 3 built: `/sequences/{id}/edit` opens, shows, edits properties and saves. The kit
  gained a folding heading, a picker of several names, a page hook for the whole check result, and no New
  button for a kind that cannot fill a new file.
- 2026-12-26: package 3 reviewed: a line per measurement, `null` limits and the test's characteristic
  marker read as a run reads them, and step warnings passed to the editors as data.
- 2026-12-26: package 5 built: the Params tab, with the params of the whole sequence. The test picker moved
  to it. The kit gained reading typed text as a value (number, list, true or false, text), its reverse, a
  field without a label and word completion on a text field; a refused text field now puts the old text back.
  Unlike the mockup, adding a sequence param links no step to it, removing a used one is refused, a new one
  with no known default is not written until it has a value, and an earlier answer is picked from a list.
- 2026-12-26: package 4 built: steps are added from a column (a sheet from **+ Add** where there is no room
  for it), moved by dragging or with arrows, renamed, given another test, ticked and changed together, and
  deleted, with every reference following in one undo step. New makes a sequence with no steps. The kit
  gained an add list, drag and drop between rows, a column left of the list, and an Add button on a folding
  heading. The column shows from 1360 px of window width, not the mockup's 1180: the app's sidebar takes 240.
- 2026-12-26: package 5 corrected: a field offers its params and earlier answers itself, the With column
  shows whole tags and a count of the rest, a number with a leading zero is text, and messages show a word
  in backticks in the mono style.
- 2026-12-26: package 8 built: the Question tab. A question with no text and a judged question with an
  empty limit are refused by the model. The list says "judged by its answer" and shows no numbers, as the
  mockup does. The kit gained a text field of several lines, a segmented choice without a label and reading
  a typed list of words.
- 2026-12-26: package 6 built: limits are typed in the list and on a Limits tab, pasted as one undo step,
  and names are suggested from past results. The kit gained changing a field's placeholder, a dropdown
  without a label, Enter going to the next cell of a column also within a row, a strip with no readings
  naming only its limits, and typed text no longer being put back over what the server has written.
- 2026-12-26: after review of package 6. A change that sets values in one file is patched once, the
  save reuses the text of its trial, and a draw reads again only what changed. With 50 steps of 2
  measurements a typed cell takes 0.47 s (goal 0.35 s, not met: most of the rest is the YAML
  patcher copying its node tree) and a paste of 20 rows 0.49 s (goal 1 s).

- 2026-12-26: package 7 built: the Sweep tab of a step and of the whole sequence. The kit gained
  `ui/editor/sweeps.py` (reading and writing `sweeps:`, for a sequence or a profile),
  `ui/editor/sweep_view.py` (the tab) and two drawings, the run order of a name and its values on a
  line. With 50 steps, one with 3 loops, a typed list is drawn in 0.29 s median, 0.33 s worst (write
  54 ms, refusal check 15 ms, read 31 ms, draw 72 ms, rest about 100 ms); its new count follows at
  0.46 s. The counts of all 37 sweeps in the docs and examples match `pytest --collect-only`.
- 2026-12-26: package 9 built: past readings under a limit and on the History tab. The kit gained
  `ui/editor/readings.py` (converting units, the longest answer read, listening for ended runs), shared
  with the part editor. A strip now draws one tick for each place, however many readings stand there.
  `ParametricRow` groups an empty column under "", which the sequence filter of the readings needs.
  With 240 runs of 5 steps the queries of a step take 0.04 s (0.13 s for a step of 3 vectors); with 50
  steps a typed limit shows its new count in 0.16 to 0.27 s. Also corrected from package 7: the words
  for uneven lists, **repeats × 3** and **needs a value**.
- 2026-12-26: review of the sequence editor. A redraw keeps the elements that stay
  (`ui/editor/keeping.py`), and the page holds what it sends until the server knows it again. NiceGUI
  4.2.0, the newest, still leaves `did_handshake` set on a disconnect. The page follows the default
  profile's limits, says when the test's limits cannot be read, does not judge a reading in another
  unit, counts only the last attempt, and reads a file again that changed outside. With 50 steps, last
  change on screen, median: typed limit 0.29 s, typed param 0.30 s, picking a step 0.27 s. Open: a
  limit that states only a tolerance is accepted by the model, because only the step knows which
  characteristic it has; the number of vectors under a profile that changes sweeps is the sequence's
  own, marked; "set by profile" is cut off in the list's limit columns.
- 2026-12-26: the branch took `main`'s new user documentation. The list shows a profile's limit as
  numbers, the short chip for an unknown count is "not counted", and `check_sequence` refuses a
  tolerance with nothing to be of. It refuses only where the run is certain to: a part in the
  project, no characteristic on the step, its test or its limits, and a test that names the
  measurement and passes no `characteristic` or `limit=` and takes no `connections`. A step of a
  called sequence, a prompt's limit and a profile's own limit are left to the run.
- 2026-12-26: profile plan, package Q3: the sequence editor shows a profile as a layer
  (`pages/sequences/profile_layer.py`, `profile_ui.py`). The values come from the run's `Layer`; no
  page merges a profile with a sequence any more. Profile tabs are read only. With 50 steps of 2
  measurements and 3 profiles, one changing 20 steps, median and worst of 10: opening a profile tab
  0.46 s and 0.65 s, picking a step there 0.15 s and 0.20 s, a typed limit on the Sequence tab 0.60 s
  and 0.64 s (0.50 s and 0.61 s without the profile tabs, same project). Goal 0.35 s, missed for the
  first and the last: the server parses the sequence file with each read, and the Sequence tab
  lays the default profile over it for its "Own limit" lines. No cache was added.
- 2026-12-26: profile plan, corrections of Q3 and package Q4: a profile is changed on its tab
  (`pages/sequences/profile_edit.py`, the sequence's `Editor` writing into the profile). An entry
  equal to the sequence is not counted. Median and worst of 10 with 50 steps and 3 profiles: opening a
  profile tab 0.34 s and 0.42 s, a typed limit on the Sequence tab on screen in 0.26 s and 0.30 s; in a
  profile a typed param 0.22 s and 0.26 s, a changed property 0.22 s and 0.25 s. No cache was added.
  Not built: **New** on the Profiles page and one arrow for all changes of a profile (both open
  questions), limits and sweeps (Q5).
- 2026-12-26: corrections of Q4: the labels of a pair of fields stay on one line and the old value
  with its arrow stands on that line; a message names its field once; the list of changes writes a
  linked param as `= name` and has **↺ All**.
- 2026-12-26: Q5, limits and sweeps in a profile: the cells, forms, paste, layers, past readings and
  Sweep tab of the Sequence tab write to the profile of the open tab. A profile has no setting for
  the sweeps of the whole sequence, so Whole run only shows them. Measured with 50 steps, 2
  measurements and 3 profiles, median of 10: a typed limit 0.34 s, 20 pasted rows 0.41 s, a changed
  sweep 0.34 s, its number of vectors 0.66 s.
- 2026-12-27: the project settings editor (`ui/pages/project/`), phase 6: `testerkit.yaml` in four
  tabs under **Project** in the sidebar; passwords in addresses aren't shown.

## Log

- 2026-12-23: Y256 adopted. Branch `build/safe-config-saving` from `main` 4cdfcd39.
- 2026-12-24: 1a and 1b built. Review: 13 findings, fix before merge. Two rules above were too loose and are
  now stated: null where it is content, and the version's read. A comment that cannot stay with its value
  makes the save refuse.
- 2026-12-26: profile plan, package Q7: the tab Compare (`pages/sequences/compare.py`,
  `compare_ui.py`), read from the rows and the list of changes of each profile's tab. **Edit** opens
  the step on the Sequence tab and a line of the panel on its own tab, as the mockup does. With 50
  steps of 2 measurements, median and worst of 10, on a machine that other sessions loaded: opening
  Compare 0.34 s and 0.38 s with 3 profiles (goal 0.35 s), 0.85 to 0.88 s and 2.0 s with 10 (goal
  1 s); picking a step 0.09 s or less. No cache was added. With ten profiles the tabs do not fit and
  their row scrolls.
