# Launch Test

**URL:** `/launch`

A single-form view for starting a test session from the browser
instead of the command line. Fill in the form, click Start Test, and
the page redirects to the live monitor at `/live/{run_id}`.

The form takes a Part, UUT Serial, an optional Sequence, an optional
Test Path, Station, an optional Profile, optional Operator name, and a
Mock Hardware checkbox.

## Form

![Launch — form](../../_assets/operator-ui/launch/form.png)

| Field | Purpose | Required |
|---|---|---|
| Part | The UUT part / part the test targets. Dropdown is populated from the project's `parts/` directory. Selecting a part filters the Station dropdown to compatible stations, and the run starts with that part's `part_number:` and, when the part file states one, its `revision:` (`--uut-part-number`, `--uut-revision`). | optional |
| UUT Serial Number | The serial number stamped on the unit you're about to test (e.g. `DPB001-0001`). Free-text. | yes |
| Sequence | Which sequence to run (`--sequence`). Dropdown lists the project's `sequences/<id>.yaml` files. | optional |
| Test Path | Which test directory or file to run. Dropdown is populated from the test directories TesterKit discovered in the project. With a Sequence it narrows the run to the steps in that path; with a Test Path and no Sequence the run is a bare pytest run of that path and `default_sequence` is not applied. | optional |
| Station | Which station to run on. Dropdown is filtered by the selected Part when one is selected; otherwise shows every station. A hint line below the dropdown tells you what's filtered ("3 compatible station(s)" / "Showing all stations. Select a part to filter." / "No compatible stations - consider mock mode"). | yes |
| Profile | Which test profile to apply for the session (its limits, markers, and fixtures). Dropdown lists the project's discovered profiles; defaults to `(none)`. | optional |
| Mock Hardware | When checked, runs against mock-instrument stand-ins instead of real hardware. Useful for dry runs and CI. | optional |
| Operator | Your name. Stamped on the run record for traceability. | optional |
| Start Test button | Submits the form. Validates required fields, starts the run via the API, then redirects to `/live/{run_id}`. |

If UUT Serial or Station is empty, the form pops "Please fill in
required fields" and stays on the page so you can fix the input and
retry. With no Sequence and no Test Path, the run follows the
project's `default_sequence`, as a bare `pytest` does.

## Pre-fill via URL

The Dashboard's station cards link here with the station pre-filled
(`/launch?station=<id>`). The Part field accepts the same query
parameter (`part=<id>`), and `mock=1` pre-checks the Mock Hardware
box. Useful for bookmarking a specific test setup.

| URL parameter | Pre-fills |
|---|---|
| `part` | The Part dropdown |
| `station` | The Station dropdown |
| `test_profile` | The Profile dropdown |
| `mock` | Set to `1` to pre-check Mock Hardware |

## After Start Test

Successful submit redirects to `/live/{run_id}` — the live monitor
view for the new session. From there, the run progresses from start,
through each step and its measurements, to completion — at which point
the [Results detail](results/detail.md) page becomes the canonical view.

A failure to start the run pops an error toast and stays on the form so
you can fix the input and retry. A problem pytest finds after the run
has started (an unknown station, profile or sequence, a load error in
the sequence file) shows as a failed run on the live monitor.

## Underlying data

Stations come from the same scan the Dashboard uses. Parts come from
the project's `parts/` directory. Tests come from the project's
`tests/` directory.

The "compatible stations" filter behind the Part dropdown uses
[capability matching](../../concepts/configuration/capabilities.md): a station
is compatible with a part when its instruments cover every required
characteristic of the part.

## Common tasks

- **Run a quick smoke test on this bench** — select Station, leave
  Part blank, pick a Test Path, check Mock Hardware, Start.
- **Production launch** — select Part first (filters stations),
  pick a compatible Station, enter UUT Serial, leave Mock unchecked,
  enter your name as Operator, Start.

## See also

- [Dashboard](dashboard.md) — the start screen that links here
- [Concepts → Capabilities](../../concepts/configuration/capabilities.md) — how
  the station-compatibility filter is computed
