---
name: testerkit-interactive
description: Use when a user wants to pause a test for operator input (confirm/choice/text/number prompts, prompt steps, CI auto answers), build a custom live operator screen or bench-monitor page, or live-monitor a channel outside a test. Distinct from testerkit-tests (which verb to call) and testerkit-capture (channel/file store mechanics) — this skill owns the human-in-the-loop and live-UI surface.
---

# Interactive tests & live operator UIs

Three jobs: pause a test for the operator, build a custom NiceGUI screen that
updates live, and drive a station interactively outside pytest entirely.

## 1. Operator prompts in a test

Declare each prompt with the `testerkit_prompts` marker, keyed by name; read the
answer with the `prompt` fixture:

```python
import pytest

@pytest.mark.testerkit_prompts(
    insert_uut={"message": "Insert UUT, then click Confirm.", "prompt_type": "confirm"},
    pick_bench={"message": "Which bench?", "prompt_type": "choice",
                "choices": ["bench_01", "bench_02"]},
    operator={"message": "Enter operator initials:", "prompt_type": "text"},
    chamber_temp={"message": "Set chamber temperature (C):", "prompt_type": "number",
                  "timeout_seconds": 120},
)
def test_setup(prompt):
    prompt("insert_uut")           # confirm -> True
    bench = prompt("pick_bench")   # choice  -> selected str
    who = prompt("operator")       # text    -> typed str
    temp = prompt("chamber_temp")  # number  -> typed float
```

`prompt_type` is `confirm` (default), `choice` (needs `choices`), `text` or
`number` (`input` is gone: a load error that says to use `text`).
`timeout_seconds` caps the wait; on expiry, like an operator's Stop run,
the run is terminated (outcome `TERMINATED`) — it does not auto-answer.
`prompt()` with no key works only when
exactly one `testerkit_prompts` entry is in scope for that test; pass the key
whenever more than one prompt is declared at file, class, or test level.
Add `unit:` and `limit:` (the same keys as a `limits:` entry) to a prompt to
have the answer judged: a number is also a measurement, a miss fails the test.
A text or choice prompt's `limit:` is a text `nominal` (EQ or NE); a confirm
takes none. An operator Stop is never retried, even in a step with `retry:`.

A prompt can show a picture: `image: images/connect_j3.png`, a path from the
project's folder. The operator screens show it and the terminal prints the path.
PNG, JPEG, GIF or WebP. A missing or other file is an error before the first
step.

In a sequence, a prompt can be a step of its own (`- name: x` +
`prompt: "message"`, or a mapping with `message`/`prompt_type`/`limit`); a test
step takes `requires: [x]` and `{output: x}` to use the answer.

Routing is automatic and never your test's concern: the run publishes the
question on the event log; the operator UI, `testerkit prompts answer`, the
`testerkit_prompts` tool and the run's own terminal can all answer, and the
first valid answer wins. A run with no terminal prints one line naming the
question and the command that answers it, and waits. Under `CI`, a prompt
with no `timeout_seconds` and no auto answer stops the whole run (like a
timeout), with a message naming `TESTERKIT_USE_AUTO_ANSWERS`.
**Pass `--use-auto-answers` (or set `TESTERKIT_USE_AUTO_ANSWERS=1`) for CI**: nobody is
asked, a confirm is pressed Continue, and every other prompt answers with its
**auto answer** — `auto_answer:` on a prompt step, `auto_answers: {<prompt>: v}`
on a test step (or the top of the sequence, for every step including prompt steps), or
`@pytest.mark.testerkit_auto_answers(<prompt>=v)` on a test. A prompt with no
auto answer is a `ConfigError`; the first choice or the limit's nominal is never
supplied. A phase with `require_operator_answers` (every
phase but `development` by default) does not start with auto answers on.

**Session-level prompts are a different thing.** `required_inputs:` in
`testerkit.yaml` asks once, at session start, before any test runs — for a
serial number or operator badge every test in the session needs:

```yaml
required_inputs:
  serial_number: {message: "Scan or type the UUT serial:", prompt_type: text}
```

Resolution order per key: CLI flag (`--serial-number`) → env var
(`TESTERKIT_SERIAL_NUMBER`) → the declared prompt. Unresolved after all three
fails the session before any test collects, except in `development`, which
never prompts: a missing input is a warning and is left out of the run. A text
or number prompt offers the last three values answered for its key as an
editable dropdown (a hint at the terminal), and a choice prompt lists them first;
an empty answer takes none. They are kept in `.testerkit/local.yaml` (with its own
`.gitignore`), never for a key whose name contains `serial`.
Don't reach for this to gate a single test — that's `testerkit_prompts`.

The unit serial is asked for separately, at session start, when the run's phase
requires `require_uut_serial_number` (flag `--uut-serial-number`, env `TESTERKIT_UUT_SERIAL_NUMBER`,
or a serial the unit's driver reports, otherwise a prompt). An auto answer never
supplies an identity value, and the serial is never offered from a previous run.

When a run uses a sequence (`pytest --sequence <id>`), the same entries go under
`prompts:` at the top of `sequences/<id>.yaml` or on a step, so an operator can
edit the wording without code (`testerkit docs show tests/ask-the-operator`).

A run you start with the `testerkit_run` MCP tool asks its questions of you, the agent
(any run's open questions show, whoever started it): poll `testerkit_prompts`
(`action="list"`) between `testerkit_run_status` checks, relay each question to the user (a question with
an `image` has a picture: `action="get"` returns it, so show it too),
and `answer` with what they said. Every answer says `answered_by`: `"agent_relayed"` for
one the user named or said yes to, `"agent"` for one you chose or worked out yourself (also
from a file, a photo or an earlier run). A run whose phase has `require_operator_answers`
(every phase but `development` by default) ignores an `agent` answer and the question stays
open; `agent_answers_allowed` on the question says which. Such a phase also refuses a start
with a value you chose yourself: ask the user for it. An answer is an offer: the run takes the first valid one.
Give a `required_inputs:` value up front with `testerkit_run`'s `inputs`. A start that sends
`inputs`, a serial number or a part number also sends `relayed`: the names of those the user
named or said yes to (`["cable", "uut_serial_number"]`), or `[]` if you chose them all.
TesterKit saves them as `agent_relayed` and the others as `agent`. It can't check what you
say, so say what happened.

Depth: `testerkit docs show tests/prompts` — the three prompt types, prompts in a
test or a sequence, judged answers and waiting.
Hung/timed-out prompts in CI are a `testerkit-debug` triage case
(`TESTERKIT_USE_AUTO_ANSWERS` unset; under `CI` the run stops naming it).

## 2. A custom NiceGUI operator page

**A live panel for a bench** (readings, controls, limits): read
`references/bench-panel.md` and start from its page. It has the whole pattern in one
file, and says what TesterKit already does for you.

Put any page in the project's `ui/` folder as `ui/<name>.py`. `testerkit serve` loads it
and serves it beside the built-in pages; do not call `ui.run()`. Files that start with
`_` are skipped. In a hosted page `channel_data` gets every process's samples without
`bind_channel_store`, from every station: it does not say which one.

Reuse the same primitives the built-in pages (`/results`, `/channels`, ...)
are built from — a custom page matches the site's look for free:

```python
from nicegui import ui
from testerkit.ui import page_layout, page_header, data_table, format_datetime

@ui.page("/my-bringup")
def my_panel():
    with page_layout():
        page_header("Bringup", icon="build")
        data_table(columns=[...], rows=[...], row_key="name")
```

**Colours:** name what a colour is for, never a hex value or a Tailwind palette class
(`slate-500`, `green-700`): `text-muted`, `bg-raised`, `border-line`, `text-accent`,
`text-pass` / `text-fail` / `text-warn` / `text-run` (soft ground: `bg-fail-soft`), or in a
style `var(--tk-text-muted)`. A `ui.echart` takes the theme by itself. The names are
listed in `testerkit docs show operator-ui/custom-pages`.

**The live-update rule: only the event loop touches a NiceGUI element.**
TesterKit's live data (channel samples, session/instrument events) arrives on a
background gRPC Flight reader thread, not the UI loop. `testerkit.ui.channel_data(id)`
already marshals each sample onto the loop for you — safe to mutate one
element directly in the callback:

```python
from testerkit.ui import channel_data

reading = ui.label("No reading")
channel_data("dmm.voltage").subscribe(
    lambda sample: setattr(reading, "text", f"{sample.value:.4f}")
)
```

Once a page paints more than one element per sample (a table of channels, a
chart), stop mutating from the callback — write a plain holder instead and
let a single `ui.timer` render at a capped rate. Full recipe + the
subscribe-vs-raw-thread distinction: `references/live-ui-patterns.md`.

**Anti-pattern — do not teach or write this:**

```python
ui.label().bind_text_from(channel_data("oven.temp_c"), "latest", ...)  # broken
```

`channel_data(id)` returns a bare `nicegui.Event` — a pub/sub emitter with no
`.latest` attribute. This raises. Use `.subscribe(callback)`.

Only in a script that runs its own server (`ui.run()`), bridge the station's channels
yourself. Bound before the first sample, it hears only its own process, not a running test:

```python
import testerkit
from testerkit.ui import bind_channel_store

station = testerkit.connect("bench_01", mock=True)
station.start()
if station.channel_store:
    bind_channel_store(station.channel_store)   # once, at app startup
```

Depth: `testerkit docs show operator-ui/custom-pages` — the page file, live data,
the shared layout and load errors.

## 3. Standalone interactive bench control (no pytest)

`testerkit.connect(station, mock=?)` returns a `StationConnection` for scripts,
notebooks, and the operator UI itself:

```python
import testerkit

with testerkit.connect("cell-7", mock=True) as station:
    dmm = station.instrument("dmm")                    # reserves, then connects
    v = dmm.measure_voltage()
    uri = station.observe("dmm.voltage", v, unit="V")   # -> channel:// URI
```

The station and its addresses are those a pytest run on this computer uses (a station
asset with this `hostname` replaces the file's addresses). `testerkit.connect()` without
a name chooses the station as a run does.

`mock` left out follows the project as a run does (`TESTERKIT_MOCK_INSTRUMENTS`, the default
profile, `testerkit.yaml`); `mock=False` controls the real instruments. Inside a run, leave it out:
a value that differs from the run's is an error.

`station.instrument(role, reserve=True, timeout=0)` locks and then connects by
default (`reserve=False` for connect-only); `station.reserve(role)` /
`.release_reservation(role)` manage the lock explicitly, and
`station.reservation(role)` is the RAII form. To change something on an
instrument, call its driver.

Live monitoring outside a page uses the module-level `testerkit.channels`
verbs, not a `StationConnection` method — `channels.latest(name, cb)` (newest
sample, conflated), `channels.live(name, cb, max_hz=...)` (every sample,
batched), `channels.window(name, cb, duration=...)` (backfill N seconds then go
live). **These callbacks fire on a raw background thread — never touch a
NiceGUI element from one directly.** Outside a UI page (bare script,
notebook) that's fine as-is; inside a page, marshal first exactly as in §2.

Worked example, runnable end to end: `examples/interactive_station.py`
(station monitor + control: instrument cards, a scope waveform card, an
instrument-activity log, a session table). Run it in the folder of an example
with a station file, then run `pytest` in the same folder in another terminal to watch its events and channel data
appear live.

## Best-practice defaults

- **Per-test pause → `testerkit_prompts`/`prompt`; session-start ask →
  `required_inputs`.** Don't use one for the other's job.
- **`--use-auto-answers` in every CI path** that touches a prompted test, with a
  auto answer for every prompt that is not a confirm.
- **Only the event loop touches a NiceGUI element** — subscribe-and-mutate
  for one element, holder-and-`ui.timer` for many.
- **`channel_data(...).subscribe(cb)` is pre-marshaled; `testerkit.channels.live/
  window/latest` are raw threads** — know which one you're in before you
  touch a widget.

## Deeper
`references/bench-panel.md` — a complete live bench panel, to start from.
`references/live-ui-patterns.md` — the chosen-pattern decision table and
anti-pattern catalog for building NiceGUI pages against live TesterKit data.
Sibling skills: `testerkit-tests` (verb choice, `context` fixture),
`testerkit-capture` (writing to the channel/file stores), `testerkit-data`
(reading channels/files back), `testerkit-debug` (hung/timed-out prompt
triage), `testerkit-stations` (station
YAML and instrument roles `station.instrument()` resolves).
