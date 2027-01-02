# Releasing TesterKit

What to check before cutting any release. Copy the checklist into the
release issue/PR and work top-down. The outward-facing steps are
irreversible — do them last, deliberately.

## 1. Code gate

- [ ] `ruff check .` clean
- [ ] `pyright` clean — no new diagnostics
- [ ] `pytest` — full suite green
- [ ] Examples run end-to-end (`tests/test_e2e/`)
- [ ] **Benchmark gate** — the release `benchmarks` job overlays the
      current `test_perf*.py` onto the previous tag for a min-vs-min
      comparison. If this release adds modules those tests import, the
      prev-tag passes import-fail and the comparison is skipped (no
      baseline) — expected. `benchmarks` does **not** gate `publish-pypi`,
      so this never blocks the release; just don't read a green publish as
      "benchmarks compared".

## 2. Surfaces reflect this release's API / schema changes

The platform exposes the same data through several surfaces. When the
data model, an API, or terminology changes, these drift silently —
check each against the new shape:

- [ ] **MCP tools** (`src/testerkit/mcp/`) — every store/query has a tool;
      no renamed or removed fields; **every MCP tool has an HTTP peer**
      in `src/testerkit/api/` (and vice-versa)
- [ ] **Skills + generated `CLAUDE.md`** (`src/testerkit/skills/`) — verbs,
      the MCP tool list, and terminology are current; `testerkit refs`
      topics cover any new primitive
- [ ] **Grafana dashboards** (`src/testerkit/grafana/dashboards/`) — every
      SQL query's columns match the current parquet / channel schema
      (renamed columns break panels silently)
- [ ] **Operator UI** — pages read through the Query API; no stale
      column or field names
- [ ] **Reference docs** regenerated:
      `uv run python scripts/generate_reference_docs.py --all`
      (the `reference-docs-drift` hook must pass)
- [ ] Grep the tree for renamed/removed identifiers — no stragglers

## 3. Data & demos

- [ ] Regenerate demo / example data so no pre-rename or old-schema
      parquet ships (stale columns leak into UI dropdowns)
- [ ] Regenerate UI screenshots if the UI changed (see `scripts/SCREENSHOTS.md`)

## 4. Version & changelog

- [ ] Bump `version` in `pyproject.toml`; refresh `uv.lock`
- [ ] The same number in `editors/vscode/package.json`. When the extension uses something new
      in this release, also `NEEDS` in `editors/vscode/setup.js`; the extension's tests name the texts to change with it
- [ ] CHANGELOG: `[Unreleased] → [X.Y.Z] - <date>`, add the compare
      link refs at the bottom, leave a fresh empty `[Unreleased]`
- [ ] Breaking changes called out. Pre-1.0 there are no back-compat
      shims, so any rename / removal is breaking
- [ ] Don't document never-shipped experiments — no tombstones; the
      commit history is the record

## 5. Ship — explicit approval required (irreversible, outward-facing)

- [ ] Merge the integration branch → `main`
- [ ] Tag `vX.Y.Z`
- [ ] Publish to PyPI (`testerkit`)
- [ ] GitHub release notes from the CHANGELOG section
- [ ] Open issues labelled `unreleased` are now in a release: take the label off
      (`gh issue list --label unreleased --state open --json number -q '.[].number' | xargs -I{} gh issue edit {} --remove-label unreleased`)

## 6. The VS Code extension

The extension and TesterKit have the same version number, as with LVKit. A change to the extension
alone is also a release of both. PyPI comes first: the extension installs TesterKit from there.

- [ ] `testerkit X.Y.Z` is on PyPI (section 5)
- [ ] The README's pictures load from `main` on GitHub
- [ ] Run **Publish VS Code extension** by hand on `main`, install the `.vsix` from its artifacts, and try
      **Create Project**, **Run** and **Debug**. A run started by hand publishes nothing
- [ ] Tag `ext-vX.Y.Z` on the same commit as `vX.Y.Z`. The workflow publishes to the VS Code Marketplace and to
      Open VSX, each on its own: when one fails, rerun its job
- [ ] `pragmatest.testerkit` shows the version on both pages
- [ ] After the first release: `docs/integrations/vs-code.md` says to install the extension from the editor's
      Extensions view, not to build it

A published version can't be replaced. Fix it with the next number. Never move an `ext-v` tag once a store has
its version: the workflow skips a version that is there, so the two stores would hold different builds.

Once, before the first release. Each needs the account's owner:

- **VS Code Marketplace**: on [the publisher's page](https://marketplace.visualstudio.com/manage), open
  `pragmatest`, then **Trusted Publishing**, **Create**: owner `pragmatest-dev`, repository `testerkit`, workflow
  `publish-extension.yml`, environment empty. No token is stored
- **Open VSX**: make a token for TesterKit alone under **Settings**, **Access Tokens** on
  [open-vsx.org](https://open-vsx.org), and save it with
  `gh secret set OVSX_TOKEN --repo pragmatest-dev/testerkit`, which asks for the value
