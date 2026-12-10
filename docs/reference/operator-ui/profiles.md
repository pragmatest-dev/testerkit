# Profiles

**URLs:** `/profiles` (list), `/profiles/{name}` (detail)

A profile is one run scenario, a standalone file in `profiles/*.yaml`. It names the phase,
the sequence, the stations and the fixture of the scenario, and the step overrides it lays
over the sequence. Profiles are config-only: they exist in YAML and are resolved at session
start. The Profiles pages browse declared profiles and inspect one profile's resolved state.

## List — `/profiles`

A table with one row per configured profile. A badge in the page header shows the
number of profiles that loaded; problem rows are not counted.

| Column | What it shows |
|---|---|
| Name | The profile name (the YAML filename stem) |
| Phase | The profile's `test_phase:`, or `—` if unset |
| Sequence | The profile's `sequence:`, or `—` if unset |
| Stations | The station IDs in the profile's `stations:` list, comma-separated. `—` if unset (any station); see [Station check](#station-check-at-session-start) |
| Fixture | The fixture ID this profile selects, or `—` if unset |
| Steps | Count of entries in this profile's `steps:` block |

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

A profile is a problem row when its file fails validation (an unknown or retired key, an empty
`stations:` list, a bad `steps:` entry), or when two
files under `profiles/` share one name. The full message with its fix is on the broken
profile's detail page.

### Empty state

When no profiles are declared in the project, the table is replaced with a card:

> No profiles configured.
>
> Add a profile file under profiles/<name>.yaml.
> See the profiles reference for the schema.

## Detail — `/profiles/{name}`

The detail page has no tabs. It renders cards stacked vertically (the Summary card, then the
Steps and Keys cards when they apply, then the Profile YAML card):

**Summary card** — shows Phase, Sequence, Stations, Fixture and the Steps count in a row of
labeled key-value pairs.

**Steps card** — present when the profile names a sequence. One row per step of that sequence
(steps inside a call included), as the profile leaves it: the step's path, what it runs, its
description (the step's `description:`: the profile's when it sets one, else the sequence file's), its
limits each with the layer it comes from (`profile`, `step`, `sequence default`,
`removed by profile` or `removed by step`), its marks, and a state. A step that is skipped, by the profile, by its own
`skip:` in the sequence file, by a call that is skipped or because a step it `requires:` is
skipped, shows the recorded reason and the layer that says so, for example
`skipped by sequence buck: no load fitted (step)`, `skipped by profile prod (profile)` or
`requires 'rail_a', which was skipped (step)`. A step the profile un-skips inside a skipped call
still does not run; its reason reads `skipped by sequence buck (call down) (step)`.

**Keys card** — present when the profile has `steps:` keys. One row per key, with what it
names: step paths of the sequence, or, for a profile without a sequence, the test node ids found in
the project's test files. `nothing` means the key names no step or test.

**Profile YAML card** — displays the profile's own configuration as YAML in a
code block, in authoring syntax: the profile as you would write the file, with
defaults and empty fields left out.
The YAML is read-only; edits require changing the source file directly.

### Launch shortcut

A **Launch Test** button appears in the page header (top right). It navigates to
`/launch?test_profile={name}`, which pre-selects this profile in the launch page's
Profile dropdown.

### Did-not-load state

When `{name}` is a profile that did not load, or a profile that loads but fails the checks a run
makes against its sequence (the sequence does not exist, a `steps:` key names no step, and so
on), the page shows the Summary card (for a profile that loaded) and an error card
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
station and starts without a detected one. When a station is chosen, a fixture's
`stations:` list is checked the same way; the "no station can be detected" stop checks only the
profile's `stations:`. For how a station is chosen, see
[Concepts → Stations](../../concepts/configuration/stations.md).

## Underlying data

Profiles are loaded from the `profiles/*.yaml` files in the project root (subfolders included), by filename stem.

### API and MCP

`GET /api/profiles` returns `{"profiles": [...], "problems": [...]}`. The optional `test_phase`
and `sequence` query parameters keep only the profiles with that phase or sequence; `problems`
is always returned unfiltered. Each entry in
`profiles` is `{"id": "<name>", "config": {...}}`, where `config` holds every field of the
profile (`test_phase`, `sequence`, `stations`, `fixture`, `steps`, ...), unset fields as `null`
or empty.
Each entry in `problems` carries `id`, `file`, `line`, `field`, `problem`, `fix`.

`GET /api/profiles/{id}` returns `{"id", "config", "steps", "keys"}`: `steps` lists the profile's
sequence step by step with each limit's resolved value and the layer it comes from, the step's
effective marks (each layer replaces the list whole) and its resolved settings; `keys` lists each
`steps:` key with what it names (step paths of the sequence, or, for a profile without a sequence,
the test node ids found in the project's test files). It is 404 when no profile has that ID. A
profile file that did not load returns 422 `application/problem+json`:
`{"type": "definition-not-loaded", "title", "status", "detail", "problems": [...]}`, where
`problems` holds the same problem object as above. A profile that loads but fails the checks a
run makes against its sequence (a missing sequence, a `steps:` key that names no step, a field
its step kind does not take, a `params:` or `roles:` entry the sequence does not declare) returns
422 `{"type": "about:blank", "title": "Unprocessable Content", "status", "detail"}` with the
error and its fix in `detail` and no `problems` key.

The MCP tools return the same objects: listing entities of kind `profile`
returns what `GET /api/profiles` returns, and getting kind `profile` by ID
returns what `GET /api/profiles/{id}` returns, including the
`definition-not-loaded` body for a profile file that did not load. An ID with no
profile returns a problem object with `status` 404, `title` `Not Found`, `type`
`about:blank` and `detail` `Profile '<id>' not found`; the MCP client sees it as a
tool error.

For the full schema of a profile block, see
[Configuration reference → Profile files](../configuration.md#profile-files--profilesnameyaml).

For the workflow of authoring and selecting profiles, see
[How-to → Profiles](../../how-to/execution/profiles.md).

## See also

- [Configuration reference → Profile files](../configuration.md#profile-files--profilesnameyaml) —
  every field in a `ProfileConfig`
- [How-to → Profiles](../../how-to/execution/profiles.md) — how to author and select profiles at session start
- [Launch Test](launch.md) — the `/launch` page the detail page's Launch button
  navigates to
- [Stations](stations.md) — `stations` restricts a profile to the listed station definitions
- [Fixtures](fixtures.md) — `fixture` ties a profile to a fixture ID
