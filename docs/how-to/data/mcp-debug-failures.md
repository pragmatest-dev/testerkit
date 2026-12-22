# Debug failures via MCP

The MCP tools turn an AI assistant into an investigation partner
that can pull run data, channel waveforms, and event timelines
without you leaving the chat. This recipe is the diagnostic
workflow — "the run failed, why?"

## Prerequisites

- [MCP server registered](../overview/mcp-integration.md) with your AI client
- A failing run in the data dir (this recipe assumes you already
  know which one)

## The investigative toolkit

| Tool | What it surfaces |
|---|---|
| `testerkit_diagnose(run_id=...)` | For a limit failure, start here: the reading's history across units and benches, the causes still possible and the next check ([details](../overview/mcp-integration.md#testerkit_diagnose)) |
| `testerkit_runs(action="get", run_id=...)` | Run-level summary — outcome, station, part, started / ended timestamps, and the `session_id` the run ran in |
| `testerkit_steps(run_id=..., action="list")` | Every step the run executed, in order, with outcome, measurement count and `started_at` |
| `testerkit_steps(run_id=..., action="tree")` | Same data as a step_path hierarchy (better for cluster / parametrize layouts) |
| `testerkit_events(session_id=..., event_type=..., role=..., since=..., limit=...)` | Events of one session — dialogs, instrument connects, channel starts. `session_id` is the full UUID, not a prefix |
| `testerkit_sessions()` | The `session.started` event of every session. It does not link a run to its session; read `session_id` off the run row |
| `testerkit_channels(channel_id=..., session_id=..., last_n=..., max_points=...)` | Time-series channel data — waveforms and numeric arrays logged with `context.observe()`. Scalar observations stay on the step, not in a channel |
| `testerkit_open(type="run", id=...)` | Returns a browser URL to the operator UI's Results detail — fallback when you need to see the rendered view |

## Recipe — "Why did this run fail?"

### 1. Get the lay of the land

> Show me run a4f8b201.

Assistant calls `testerkit_runs(action="get", run_id="a4f8b201")`
and reports outcome, station, part, started time. The row also
carries `session_id`, which step 3 needs. If
outcome != `failed`, redirect — TesterKit distinguishes `failed`
(measurement crossed a limit or assertion failed), `errored`
(exception during the step), `terminated` (operator or harness
graceful stop with cleanup), and `aborted` (the run ended without a
proper close — the rig may be in an unknown state). Each implies a
different next step.

### 2. Find the step that flipped

> Which step failed?

`testerkit_steps(run_id="a4f8b201", action="list")` returns the flat
step list with outcomes, each row with its `started_at`. The
assistant scans for the first `failed` or `errored` row and notes
that row's `started_at`. From there:

- **failed**: a measurement crossed a limit, or a bare `assert`
  failed (that step may have no failing measurement). Drill into the
  step's measurements (see Recipe step 4 below).
- **errored**: a non-assertion exception was raised. TesterKit
  records the `errored` outcome but not the exception type or
  message: neither the step events (`test.step_ended`) nor the step
  row carries it. Read the traceback in the pytest output of that
  run (terminal, or the report you configured for pytest). Step 3
  shows what happened around it.

### 3. Pull the events around the failure

Take the `session_id` from the run row (step 1) and the step's
`started_at` (step 2), then:

`testerkit_events(session_id="<session_id>", since="<step_started_at>",
limit=100)` returns the session's events in time order: dialogs,
instrument connects, channel starts. Two things to know:

- `limit` keeps the **most recent** matching events, not the first
  ones after `since`. If the session has more than `limit` events
  after `since`, the ones closest to the step are dropped. Raise
  `limit` or narrow with `event_type`.
- Events are filtered by session, not by run. In a multi-site
  session the events of sibling UUT runs come back too; each event
  carries its own `run_id`.

When the step failed (limit violation), events are less useful
than the measurement table itself — skip to step 4.

### 4. Inspect the measurements

For a `failed` step, the measurement table is the source of truth.
The MCP tool surface doesn't have a direct "fetch measurements"
method, so the assistant either:

- Opens the run in the operator UI via `testerkit_open(type="run",
  id="a4f8b201")` (returns the URL — paste it into a browser), or
- Queries the measurements directly with a parquet / DuckDB query

For a programmatic measurement diff across runs, see the
[Compare two runs](compare-runs.md) recipe — that walks the
DuckDB join you'd run.

### 5. Cross-check environment with channels

If the measurement is wild but the UUT is fine, the cause is
usually environmental. No tool lists channels, so get the channel ids
from the session's `channel.started` events:

`testerkit_events(session_id="<session_id>", event_type="channel.started")`
returns one event per stream (a channel name plus its wiring, and its site in a multi-site launch), each with its `channel_id`; a name read at two pins or through two instruments has one event for each.

> Show me the last 300 rows of the supply-rail channel from session
> <session_id>.

`testerkit_channels(channel_id="<rail_name>", session_id="<session_id>",
last_n=300)` returns the last 300 timestamped rows of that channel. The
tool has no time-window filter, so `last_n` is a row count: it covers 5
minutes only if the channel logs once per second. The assistant
inspects for brown-outs, glitches, or thermal drift coincident with the
failure window, matching row timestamps against the step's `started_at`.
`max_points` reduces a large series to at most that many rows
([details](querying-channels.md)) when it has too many points to
return in one response. When the name matches more than one stream, the response lists them under `streams` (each with its wiring and, in a multi-site launch, its `site`); narrow with `instrument_role`, `instrument_channel`, `uut_pin` or `site`, as described in [querying channels](querying-channels.md).

### 6. Hand off to a human if needed

When the assistant has narrowed the cause but the operator needs
to verify visually:

`testerkit_open(type="run", id="a4f8b201")` returns the
`/results/<run_id>` URL — share it in the chat, the operator
opens it.

## Tips that compound

- **Prefix run IDs.** `testerkit_runs`, `testerkit_steps` and
  `testerkit_open` accept the 8-char prefix TesterKit uses in
  human-readable contexts, so you need not copy the full UUID.
  `testerkit_channels` matches a session by its first 8 characters, so a
  prefix works there too. `testerkit_events(session_id=...)` and
  `testerkit_files(run_id=...)` need the full value.
- **Phase filter on metrics.** With no `test_phase`, `testerkit_metrics`
  excludes `development` runs only when the other filters (part,
  station, dates) leave data from another phase; if `development` is
  the only phase in view, it is returned. Pass `test_phase="production"` to
  narrow to one phase, or `test_phase="all"` to include development noise
  when you want to see everything.
- **Channel queries return raw rows by default.** Setting
  `max_points` reduces a large waveform to at most that many rows (M4:
  first, last, min and max per time bucket, so spikes survive) —
  useful when it has too many rows to return in one response;
  skip it when you want every raw row.

## See also

- [Find flaky tests](find-flaky-tests.md) — the UI-first version of the same diagnostic, for the cases where you'd rather click than chat
- [Compare two runs](compare-runs.md) — when the question is "what changed between this run and a known-good one"
- [Query runs and metrics via MCP](mcp-query-runs.md) — the broader "ask TesterKit questions" surface
- [MCP integration](../overview/mcp-integration.md) — server setup
- [API reference → MCP tools](../../reference/runtime/api.md#tools) — full per-tool parameter list
