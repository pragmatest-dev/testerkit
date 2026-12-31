# Configuration of a run, versions of a definition

Execution diary. Approved by the owner on 2026-12-30, with a mockup. Local pages only.

## Problem

A run saves the settings it used, and git keeps the committed versions of the files. No page brings the
two together, so nobody can see what a unit was tested with compared with git, or which units ran with a
version of a station file, above all one that was never committed.

## Design contract

**Where a version comes from,** for each file of a run (`ConfigSection.source`):

| source | shown | from |
|---|---|---|
| `committed` | As committed | git, at the run's commit |
| `modified` | Not committed, with old and new value | the run's saved content, compared with the run's commit |
| `unknown` | the saved settings | the run (the project is not in git) |
| `inline` | Given at launch | the run |

- The file at a commit is loaded with the loaders of `testerkit.store`, from a temporary copy of the
  project's definition folders at that commit, and compared as `section_text` (same redaction on both
  sides). A `base:` belongs to the content.
- Runs of a `committed` file belong to the version of that file at the run's commit, not to a
  `content_hash`: the hash of one file changes when a release adds a setting. Runs of a `modified` or
  `unknown` file are grouped by `content_hash`.
- The same settings with another comment: "Not committed, same settings".
- Nothing is saved differently, and no field, event or file is added.
- What cannot be read is said, never guessed: "Commit not found here", "This version cannot be read by this
  release", "The run's configuration is no longer saved".
- Test code: with a `-dirty` commit it "may have changed", because the run does not save those changes.

**Which runs belong to a definition:** same repository (`git_remote`), project name, kind and path. No
remote: project name, kind and path. Never the optional display name of a station. Renamed files are joined
only when git shows the rename. Commits of `base:` files are part of the history.

**Current** marks the version equal to the file on disk: a row of its own when no run used it yet, an older
row when its settings were put back, none for an Observed definition.

**Dots:** black for a commit, orange for a version git does not have, grey when the project is not in git.
Orange never means anything else. "Observed" keeps its meaning.

## Steps

1. **Configuration tab on the run page.** One line per file, changed ones first; test code and command line
   last. A side panel shows In git / In the run, and the settings that differ.
2. **Versions tab** on station, fixture, part, instrument, sequence, profile and project pages, and on the
   Observed ones. Side panel with Settings, YAML, Units; "Use this version" opens the editor with the
   settings filled in and nothing saved. The two pages link to each other.

Not in it: the cloud, a Changes page, saving changes of test code.

## Known limits

- Two projects with the same name in one repository cannot be told apart, because a run is matched to the
  project by repository and name. A run of one, seen in the other, is compared with the other's files.
- A hidden value (password or token) is saved redacted, so a change of it is not seen. The page says so.
- With uncommitted changes and a fixture given at launch, the station cannot be compared.
- A committed sequence, part, profile, instrument or project file is taken as the run found it; its
  content is not compared again.
- A version only runs have is never offered for a fixture: no run records that its fixture had no
  sites. Nor for testerkit.yaml, nor a station run with an asset or a fixture.
- Settings that runs saved are compared with a file rebuilt with today's asset and fixture files. A row
  says the settings are the same, never what a file held when the run started.
- Where a definition folder holds a symlink, each commit that is compared needs a copy of the
  project at that commit, which is slower.
- A shallow clone, a submodule and a definition that comes with TesterKit have the history they
  had: cut, or none.

## Progress

- 2026-12-30: plan written, step 1 started.
- 2026-12-30: step 1 built and reviewed; the review's points fixed: every file's content is compared when
  the project had changes, a written `null` is a change, types are strict, symlinks and files outside the
  definition folders are read, list entries are matched by name (Y398).
- 2026-12-30: after the recheck, content is compared only for files that weren't committed, and for a
  committed station or fixture when an asset or a change could have set values.
- 2026-12-30: step 2 built: the Versions tab (`testerkit.config_history`). One saved configuration is read
  per different `config_hash`, not per run. Sequences and testerkit.yaml have no page of their own, so
  their Versions is a tab of the editor that opens `/sequences/<id>/versions` and `/project/versions`
  (confirmed by the coordinator).
- 2026-12-30: the faults a review of step 2 found with real repositories fixed.
- 2026-12-30: a group of runs belongs to a version when that version's file, rebuilt with the group's
  phase, site, and the asset and fixture files as they are now, gives the settings the runs saved. File
  times are not compared (replaces the earlier rule). A file that cannot be read is named and the older
  versions still list.
