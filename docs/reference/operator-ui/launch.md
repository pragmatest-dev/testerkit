# Launch Test

**URL:** `/launch`

A single-form view for starting a test session from the browser
instead of the command line. Fill in the form, click Start Test, and
the page redirects to the live monitor at `/live/{launch_id}`.

The form takes a Part, UUT Serial, an optional Sequence, an optional
Test Path, Station, an optional Profile, optional Operator name, and a
Mock Hardware checkbox. The form sends the same fields the run's columns and
command-line flags are named after: `uut_part_number`, `uut_revision`,
`uut_serial_number`, `station_definition`, `sequence`, `test_path`,
`test_profile`, `operator_id` and `mock_instruments`. A field left empty is not
sent, so the run decides it as `pytest` does.

## Form

![Launch — form](../../_assets/operator-ui/launch/form.png)

| Field | Purpose | Required |
|---|---|---|
| Part | The UUT part / part the test targets. Dropdown is populated from the project's `parts/` directory. Selecting a part filters the Station dropdown to compatible stations, and the run starts with that part's `part_number:` and, when the part file states one, its `revision:` (`--uut-part-number`, `--uut-revision`). When the project has part files the field is required, and the only part file is pre-selected. A link whose `?part=` names no part file leaves Part empty and says so under the field. | required when the project has part files |
| UUT Serial Number | The serial number stamped on the unit you're about to test (e.g. `DPB001-0001`). Free-text. Left empty, the run asks for it when it needs one. | optional |
| Run as | `The profile's phase` (the start value), `Rehearsal` (the phase's rules, saved as development: `--rehearse`) or `Development` (the profile's settings without the rules: `--test-phase development`). A link sets it with `?rehearse=1` or `?test_phase=development`. | optional |
| Sequence | Which sequence to run (`--sequence`). Dropdown lists the project's `sequences/<id>.yaml` files. A Profile that names a sequence fixes this field to that sequence and locks it; a profile with its own `steps:` and no sequence empties and locks it; clearing the profile unlocks it. | optional |
| Test Path | Which test directory or file to run. Dropdown is populated from the test directories TesterKit discovered in the project. It narrows the run to the sequence's steps in that path: those of the chosen Sequence, or of the project's `default_sequence` when none is chosen. A path with no step of the default sequence stops the run with an error. In a project with neither, the run is a bare pytest run of that path. | optional |
| Station | Which station to run on. Dropdown is filtered by the selected Part when one is selected; otherwise shows every station. The field starts as the station the run would choose (the one that matches this computer, the `default_station`, or the only station); change it to run on another. Its label says why, for example `Bench 7 (matches this computer)`, `(default_station)` or `(only station)`. A hint line below the dropdown tells you what's filtered ("3 compatible station(s)" / "Showing all stations. Select a part to filter." / "No compatible stations - consider mock mode"). | only when the run could not choose a station |
| Profile | Which test profile to apply for the session (its limits, markers, and fixtures). Dropdown lists the project's discovered profiles; defaults to `(none)`. | optional |
| Mock Hardware | When checked, runs against mock-instrument stand-ins instead of real hardware. Useful for dry runs and CI. The box starts at the value the run would use: the `TESTERKIT_MOCK_INSTRUMENTS` environment variable of the server, then the selected Profile's `mock_instruments` (the project's `default_profile` when none is selected), then `mock_instruments` in `testerkit.yaml`, then off; it follows the Profile until you set it yourself. The form always sends its box value as an explicit mock or no-mock choice. | optional |
| Operator | Your name. Stamped on the run record for traceability. Left empty, the run uses the project's `operator_id` required input (asked before the first step), else the OS login user of the machine running the test. | optional |
| Start Test button | Submits the form. Validates required fields, starts the run via the API, then redirects to `/live/{launch_id}`. |

If a required Part is not chosen, the form pops "Pick a part"; if the run
could not choose a station and none is selected, it pops "Please fill in
required fields". The form stays on the page so you can fix the input and
retry. With no Sequence, the run follows the project's
`default_sequence`, as `pytest` does.

## What the run asks

A UUT Serial Number entered in the form is passed to the run, so the serial is not asked a second time; left empty, the run asks for it when its phase requires one. The run's phase is the `test_phase` of the Profile, which is the project's `default_profile` when you pick none; a run with no phase is `development`. A run in any other phase does not start with mock hardware or uncommitted test files. What else a run asks for follows that phase, as set out in [Phase requirements](../configuration.md#phase-requirements):

- A value the project lists under `required_inputs:` (a lot number, an operator badge) and the part number or revision when a blank Part field leaves several parts matching are asked before the first step. Only a phase that requires `required_inputs_recorded` asks; `development` does not by default, so a missing input is left out of the run. These questions are asked before the run's first step, yet each question asked is still recorded as a dialog in the session's event log, with the run id of the run you launched.
- A text or number question offers the last three values answered for it: pick one or type a new value (an empty answer takes none). A choice list shows those that are among its choices first. The values are kept per checkout and never for a serial.
- A requirement the run cannot meet, such as an instrument that is not in calibration, stops the session before the first step; the message in the run's output names the requirement and where it comes from: the line of `testerkit.yaml` that turned it on, or `built in`.

## Pre-fill via URL

The Dashboard's station cards link here with the station pre-filled
(`/launch?station=<id>`). The Part field accepts the same query
parameter (`part=<id>`), and `mock` sets the Mock Hardware box. Once you set the box yourself, the page's address records it as `mock=1` or `mock=0`. Useful for bookmarking a specific test setup.

| URL parameter | Pre-fills |
|---|---|
| `part` | The Part dropdown |
| `station` | The Station dropdown |
| `test_profile` | The Profile dropdown |
| `mock` | `1` or `true` checks Mock Hardware, `0` or `false` clears it; absent, the box starts at the value the run would use |

## A file that does not load

A part or station file that fails to load is left out of its dropdown and named
in one line under the field, with the problem. A station left out because of
another file, such as its instrument definition, is named together with that
file. A broken asset file, and a broken fixture or instrument file that an asset
names, get a line under Station. The page still opens and lists the other files.
A run reads these files strictly, so a launch made while one is broken ends
before the run starts, and the live monitor says so. While a station, fixture or
asset file is broken, the Station field may also not start pre-filled. Fix the
named file and reload the page.

## After Start Test

Successful submit redirects to `/live/{launch_id}` — the live monitor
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
