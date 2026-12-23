# Live test monitor

**URL:** `/live/{launch_id}` (`?site=<site>` opens with the Site filter set)

The live monitor renders a streaming view of one launch: every site's run, together. It's
the destination for the [Launch Test](launch.md) form's Start Test button and the ACTIVE
TESTS sidebar block — when an operator clicks either, the browser lands here. A run id
that belongs to a launch opens that launch's page.

The page doesn't list the run history. For that, go to the
[Results list](results/list.md). Once the launch completes, a "View Full Results →" link
per site appears and takes you to `/results/{run_id}` (a single link for a one-site launch).

## Launch status

A strip at the top of the page: the launch's state pill, the current step label, the launch
id (small and muted so the URL stays copyable) and a progress bar.

- **Launch** — current state pill. Starts at `Starting...`, then reads the run's status
  (`PENDING`, `RUNNING`) as the launch runs. When the run ends the pill shows the run's own
  outcome, uppercased: `PASSED`, `FAILED`, `ERRORED`, `TERMINATED`, `ABORTED`, `SKIPPED`. Colors
  track it (blue while active, green on pass, red on fail or abort, amber on errored or
  terminated, grey on skipped). A launch that ended before any run started has no outcome: the pill
  reads `ENDED` in the errored amber, and the step label shows why (for example a pytest usage
  error). If the stream fails, the pill reads `ERROR` in red and a notification names the failure.
  If the run's record had not ended when the page stopped waiting, the pill stays blue and the
  step label says so; the pill then follows the sites table once every site has ended.

## Sites table

One row per site, in the same table style as the [Results list](results/list.md). The rows
appear as each site's run starts, and refresh every second.

| Column | What it shows |
|---|---|
| Site | The site's name (its index when the fixture names none) |
| UUT serial | The serial of the unit on that site |
| Status | The same status chip the Results list shows (Running, Passed, Failed, ...), with an amber bell while that site waits on a prompt |
| Step | The step in flight, or the last one that ended, with how many of the run's steps are done: ended, or skipped before they ran |
| Waiting for | The question that site is asking, with an **Answer** button that opens its dialog |
| Run | A link to that site's run in [Results](results/detail.md) |

Before any site has started its run, the page says so and points at the Output tab; if the
launch ends before any run starts, it says that and names the Output tab as the place to
look.

## Site filter

Above the tab strip, a **Site** dropdown narrows the Events, Channels and Streams tabs to
one site; the choice is kept in the URL (`?site=`) so the view can be bookmarked or shared. A launch with one site has no Site dropdown and no Site column.

## Tab strip

| Tab | What it shows |
|---|---|
| Events | Streaming timeline of every event the launch has emitted so far, in chronological order, with a Site column, per-category filter chips (Session, Run, Test, Channel, File, Dialog, …) and expandable JSON rows. New rows append in real time as the sites emit events. |
| Channels | Current channel readouts: a table of each channel's last value, its units and the time of its last update. Each stream is one row, named by the site that wrote it: two sites that write the same name and wiring show two rows, each with its own value. Channels are discovered from the launch's events; their live values come from the channel data stream, and a row takes only the samples of its own stream. |
| Streams | Live file streams the sites are writing — site, name, format, `OPEN` → `DONE` status, size, and a link to the captured artifact. |
| Output | Tail of the test's captured output (stdout and stderr combined), last 100 lines, monospace on a dark background. |

The default tab is **Events**.

## Operator dialogs

When a run reaches an operator prompt, whether a [`prompt:` step](../../how-to/execution/operator-prompts.md#ask-in-a-sequence-prompt-steps)
of the sequence or a prompt a test asks for through a
[`testerkit_prompts`](../pytest/markers.md#testerkit_prompts) marker, the
prompt renders as a modal on this page, and as the question in that site's row of the sites table: the message with a Cancel button
and a confirm button (Confirm on a confirm prompt, OK otherwise), plus a radio list for a choice (nothing is selected until the operator picks, and OK is refused before that) or an input field for text or a
number; a number prompt asks again when the operator types something that is not a number. In a
multi-site launch the modal is titled with the site it asks for, and every site's question is listed in the table whether or not the modal is open. Questions are matched to the launch by its session, so a question a site asks before its run exists is shown too, and a line above the table names it until the site's row appears. **Answer** opens that site's question, also after the modal was dismissed. The same
session is also pushed to the
[ACTIVE TESTS sidebar block](../../how-to/overview/operator-ui-tour.md#active-tests-dynamic)
so an operator on any other page sees an amber row reading
"N dialog(s) waiting" and can click straight back here. The
modal is the dialog UI; the sidebar is the notifier.

A run started with `--auto-confirm` shows no modal: confirms are pressed
Continue and every other prompt answers with its stand-in. The events tab
still shows each automatic answer as an opened and a responded dialog event.
Only a `development`
run can be started with it. With
`TESTERKIT_AUTO_CONFIRM=cancel` every prompt is cancelled and no modal shows.
A prompt with no `timeout_seconds` waits until it is answered. If the
operator cancels a modal, or a `timeout_seconds` that was set runs out, the run's outcome is `TERMINATED`, and a step with `retry:` is
not asked again. The current step finishes, teardown runs, and nothing else
starts. The launch pill on this page reads `TERMINATED`, the same outcome the
Results page shows.

For prompt-design guidance, see
[Design operator prompts](../../how-to/execution/operator-prompts.md).

## When the run finishes

- The launch's state pill shows the run's own outcome and takes that outcome's
  color; the process exit code does not decide it.
- The progress bar fills to 100%.
- The Events tab keeps the full timeline of the completed launch.
- A "View Full Results →" link appears for each site's run — click to
  jump to the [Results detail](results/detail.md) page for that
  run.

The page stops streaming when the run ends. The sites table keeps refreshing
every second while the page is open.

## On stream errors

If the underlying runner connection fails (a connection or runtime
failure), the launch pill turns red and reads `ERROR`. A toast at
the bottom of the page
prints the exception type and message. The page does not
auto-retry — refresh to reconnect.

## Underlying data

- The launch status pill, progress bar, step label, and Output tail come
  from the runner's live status stream — a poll of the in-progress
  launch.
- The sites table reads the runs that share the launch's session through the
  Runs and Steps queries, and the open questions from the event log.
- The Events, Channels, and Streams tabs stream from the launch session's event
  log as new events land; the Channels tab reads live sample values
  from the channel data stream.
- The captured output is held by the active runner; closing and
  re-opening this page reconnects to the live output without losing
  anything.

## Common tasks

- **Start a test and watch it run** — [Launch Test](launch.md) →
  Start Test → you land here.
- **Respond to an operator dialog** — when a test pauses, the
  amber sidebar row brings you back to this URL; the modal opens
  automatically.
- **Drill into a completed run** — once the launch pill shows an outcome, click "View Full Results →" (one link per site) for the per-step
  detail view at [`/results/{run_id}`](results/detail.md).

## See also

- [Launch Test](launch.md) — the form that redirects here
- [Results detail](results/detail.md) — the post-run reference view
- [Design operator prompts](../../how-to/execution/operator-prompts.md) — the design guide for the dialogs this page surfaces
- [Tour of the Operator UI](../../how-to/overview/operator-ui-tour.md) — the ACTIVE TESTS sidebar block
