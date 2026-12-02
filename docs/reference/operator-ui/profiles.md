# Profiles

**URLs:** `/profiles` (list), `/profiles/{name}` (detail)

A profile is a named configuration set declared in `testerkit.yaml` under `profiles:` or
as a standalone file in `profiles/*.yaml`. It carries session-wide test configuration —
limits, mocks, markers, retry rules — plus metadata that ties the profile to a
list of stations and a fixture, with optional facet labels. Profiles are config-only: they exist in YAML and
are resolved at session start. The Profiles pages browse declared profiles and inspect
one profile's resolved state.

## List — `/profiles`

A table with one row per configured profile. A badge in the page header shows the
number of profiles that loaded; problem rows are not counted.

| Column | What it shows |
|---|---|
| Name | The profile name (key in `testerkit.yaml` or YAML filename stem) |
| Extends | The parent profile this profile inherits from, or `—` if none |
| Stations | The station IDs in the profile's `stations:` list, comma-separated. `—` if unset (any station); see [Station check](#station-check-at-session-start) |
| Fixture | The fixture ID this profile selects, or `—` if unset |
| Facets | Key=value pairs from the profile's `facets:` map, comma-separated, or `—` |
| Tests | Count of test-level overrides declared in this profile's `tests:` block |

The table has no Configured / Observed chip or filter. Profiles are declared in YAML
and have no run-history backing, so the merged-with-badge pattern does not apply —
every row is configured-only by definition.

Clicking a row navigates to `/profiles/{name}`.

### Profiles with problems

A profile that does not load does not hide the rest of the list. The header shows
a **⚠ N with problems** chip, the table gains a Status column and a Problem column,
and each broken profile gets a row with status `error`, `—` in the other columns,
and the file path plus the first line of the problem (prefixed with the field).
The chip toggles `?status=problems`, which shows only those rows.

A profile is a problem row when its file fails validation, when
`stations:` is an empty list, when `runner:` contains `addopts`, when `extends:`
names a profile that does not exist or forms a cycle, or when a
`profiles/<name>.yaml` file repeats the name of a profile declared in
`testerkit.yaml`. The full message with its fix is on the broken profile's
detail page.

Details of the rows:

- A `testerkit.yaml` that fails to load is one problem row with ID `testerkit`.
  No inline profiles are listed; the `profiles/*.yaml` files still are.
- A duplicate name shows two rows: the inline profile as `ok`, and the
  `profiles/<name>.yaml` file as `error`.
- A cycle (`a` extends `b`, `b` extends `a`) gives one error row per profile in
  the cycle. Each row's file path is the other profile's file.

### Empty state

When no profiles are declared in the project, the table is replaced with a card:

> No profiles configured.
>
> Add profile YAML files under profiles/ or declare them inline in testerkit.yaml.
> See the profiles reference for the schema.

## Detail — `/profiles/{name}`

The detail page has no tabs. It renders three cards stacked vertically:

**Summary card** — shows the same five fields as the list (Extends, Stations,
Fixture, Facets, Tests count) in a row of labeled key-value pairs.

**Inheritance card** — present only when the profile has one or more parents. It
displays the full extends chain as a left-to-right sequence of names separated by
arrows, root-first. Parent names are links to their own detail pages. The current
profile's name appears as a primary badge (not a link). The card carries a note:
"Parent profiles are applied first; this profile's fields override the merged result."

The Inheritance card is omitted when the profile has no `extends:` set.

**Profile YAML card** — displays the profile's own configuration as YAML in a
code block: the profile as loaded, every field that is not null, including the
empty defaults (`limits: {}`, `sweeps: []`, `tests: {}`, ...) for fields the file
does not set. It does not merge in
the parent profiles; a value inherited from a parent does not appear here (open
the parent's page to read it). The YAML is read-only; edits require changing the
source file directly.

### Launch shortcut

A **Launch Test** button appears in the page header (top right). It navigates to
`/launch?test_profile={name}`, which pre-selects this profile in the launch page's
Profile dropdown.

### Did-not-load state

When `{name}` is a profile that did not load, the page shows an error card
titled "This definition file did not load" with the file, the field, the
problem, and the fix, a link to the list filtered to files with problems, and a
"← Back to Profiles" link.

### Not-found state

When `{name}` does not match any declared profile, the page shows a card:

> Profile '{name}' not found.

with a "← Back to Profiles" link.

## Station check at session start

A profile's `stations:` list names station definitions. It is a check, not a
selector: the station chosen for the run (or a definition it builds on with
`base:`) must be in the list. Two cases stop the session before any test runs:

```text
ERROR: stations: station 'bench-a' is not in the `stations:` list of the profile: ['lab-9']
  Fix: choose one of those stations (--station <id>), or add 'bench-a' to the profile's `stations:`
```

```text
ERROR: stations: no station can be detected, and the profile's `stations:` lists ['lab-9']
  Fix: add a station definition, pass --station <id>, or give a listed station a `hostname:` that matches this machine
```

The first is a detected station that is not listed. The second is a profile with
`stations:` and no station to detect: no `stations/` definition exists, so the
list has nothing to match against. A profile with no `stations:` accepts any
station and starts without a detected one. A fixture's `stations:` list is checked
the same way. For how a station is chosen, see
[Concepts → Stations](../../concepts/configuration/stations.md).

## Underlying data

Profiles are loaded by merging two sources:

1. The `profiles:` block declared inline in `testerkit.yaml`.
2. Any `profiles/*.yaml` files in the project root (loaded by filename stem).

The detail page shows each profile as loaded from its own entry or file; the
`extends:` chain is applied only when a session selects the profile.

### API and MCP

`GET /api/profiles` returns `{"profiles": [...], "problems": [...]}`. Each entry in
`profiles` is `{"id": "<name>", "config": {...}}`, where `config` holds the
profile's own fields (`extends`, `stations`, `fixture`, `facets`, `tests`, ...).
Each entry in `problems` carries `id`, `file`, `line`, `field`, `problem`, `fix`.

`GET /api/profiles/{id}` returns the one `{"id", "config"}` object, or 404 when
no profile has that ID. A profile that did not load returns 422
`application/problem+json`: `{"type": "definition-not-loaded", "title", "status",
"detail", "problems": [...]}`, where `problems` holds the same problem object as
above. For a cycle, the problem names the other profile's file.

The MCP tools return the same objects: listing entities of kind `profile`
returns what `GET /api/profiles` returns, and getting kind `profile` by ID
returns what `GET /api/profiles/{id}` returns, including the
`definition-not-loaded` body for a profile that did not load. An ID with no
profile returns `{"error": "Profile '<id>' not found"}`.

For the full schema of a profile block, see
[Configuration reference → Profile blocks](../configuration.md#profile-blocks-under-profiles).

For the workflow of authoring and selecting profiles, see
[How-to → Profiles](../../how-to/execution/profiles.md).

## See also

- [Configuration reference → Profile blocks](../configuration.md#profile-blocks-under-profiles) —
  every field in a `ProfileConfig`, including `extends`, `facets`, `stations`,
  `fixture`, and `verify_requires_limit`
- [How-to → Profiles](../../how-to/execution/profiles.md) — how to author, extend,
  and select profiles at session start
- [Launch Test](launch.md) — the `/launch` page the detail page's Launch button
  navigates to
- [Stations](stations.md) — `stations` restricts a profile to the listed station definitions
- [Fixtures](fixtures.md) — `fixture` ties a profile to a fixture ID
