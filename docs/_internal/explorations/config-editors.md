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

## Later phases (not adopted)

Mockups of the fixture, sequence and sweep editors exist as a private page. Open: whether local and
cloud share editor code, and how the cloud saves an edit (testerkit-server docs/24 hosts no editor).

## Log

- 2026-12-23: Y256 adopted. Branch `build/safe-config-saving` from `main` 4cdfcd39.
- 2026-12-24: 1a and 1b built. Review: 13 findings, fix before merge. Two rules above were too loose and are
  now stated: null where it is content, and the version's read. A comment that cannot stay with its value
  makes the save refuse.
