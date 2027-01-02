# Read events

List the [events](events.md) of a run or a session: in the operator UI, in the terminal, through an AI agent, or in Python. You need a project with at least one run. The output here comes from the [`08-waveform-evidence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/08-waveform-evidence), after `pytest --uut-serial-number SN001`.

An event that a program writes after its session has ended is not in these lists; the event file keeps it. A run's `run.ended` is the exception: it is always listed, so that the run gets its outcome.

## Screen

Start the operator UI in the project folder and open the address that the command prints:

```bash
testerkit serve
```

For one run, choose **Results**, open the run and choose its **Events** tab. The list includes the events of the session around the run, such as `session.started`:

| Timestamp | Type | Role | Summary |
|---|---|---|---|
| 2026-12-25 20:28:39 | `run.started` | | SN001 |
| 2026-12-25 20:28:41 | `channel.started` | | scope_step (V) |
| 2026-12-25 20:28:41 | `measurement.recorded` | | rise_time_us = 11.0 (passed) |

The screen and the command show local time; the Python output below is in UTC. Some rows are left out here. Click a row to see all the fields of the event.

For all sessions together, choose **Events** in the sidebar. You can filter by session, by event type, by role (the name of an instrument, such as `dmm`) and by start time. The screen shows the latest 100 events that match, newest first. Raise **Limit** to see more. The address in the browser keeps the filters, so you can bookmark it.

## Command

`testerkit events` prints the latest 100 events, oldest first. Filter by session, event type, role or start time:

```bash
testerkit events --event-type measurement.recorded --since 1h
```

```text
occurred_at               event_type            session_id                            run_id         outcome
------------------------  --------------------  ------------------------------------  -------------  -------
2026-12-25T22:37:45-0700  measurement.recorded  8cc298c4-e787-4d05-8753-571eeb081b56  b6af69b2-5e15  passed
2026-12-25T22:37:45-0700  measurement.recorded  8cc298c4-e787-4d05-8753-571eeb081b56  b6af69b2-5e15  passed
```

The table has only the main fields. `--json` prints them all, such as a measurement's name and value.

A filter for an event type that doesn't exist is an error that names the closest one, not an empty list. This is so in the command, the agent tool, the HTTP API and the UI. In Python, `EventStore.events` gives an empty list with a warning, such as `No event type named "run.startd".`, once for a name; an old name is an error. For a type that was removed in 0.8.0, the error says what to use, or that nothing ever wrote it. In the UI, the error stands in place of the table. The types are in the [Events reference](../reference/event-types.md).

## Agent tool

An AI agent [connected to TesterKit](../ai-agents/connect-an-agent.md) reads events with the tool `testerkit_events`. It filters by session, not by run. The agent finds the session ID in the `session_id` field that `testerkit_runs` gives for the run, and passes it on:

```json
{
  "session_id": "4c986301-709a-46d0-aa2e-dbf140265449",
  "event_type": "measurement.recorded"
}
```

The answer has the events under `events` and the number that match under `total`. Without a `limit`, it has the latest 100. When there are older ones, the answer has a `next_cursor`: the same call with it as `cursor` reads them.

The [HTTP API](../reference/http-api.md) has the same filters at `/api/events`.

## Python

`queries.RunsQuery` finds the run, and `queries.EventStore` reads its events. Both [wait while an index is built](manage-data.md#index-rebuild). Run this in the project folder:

```python
# list_events.py
from testerkit import queries

with queries.RunsQuery() as runs:
    run = runs.list_recent(limit=1)[0]
store = queries.EventStore()

for event in store.events(session_id=run.session_id):
    print(event["occurred_at"][11:19], event["event_type"])

for event in store.events(run_id=run.run_id, event_type="measurement.recorded"):
    print(event["measurement_name"], event["value"], event["unit"], event["outcome"])
```

```text
03:28:32 session.started
03:28:39 run.started
03:28:39 steps.discovered
03:28:39 step.started
03:28:41 channel.started
03:28:41 output.recorded
03:28:41 measurement.recorded
03:28:41 measurement.recorded
03:28:41 step.ended
03:28:41 run.ended
03:28:41 channel.ended
03:28:41 session.ended
03:28:42 run.materialized
rise_time_us 11.0 us passed
overshoot_v 0.038757089961574565 V passed
```

Each event is a dictionary. Its times are text in UTC. Events come in the order they were recorded, oldest first. `limit` keeps the latest ones; without it you get every match.

With `run_id` you get only the events that carry the run's ID. The first loop uses `session_id`, which also gives the start and end of the session.

## Related pages

- [Query API](../reference/python-queries.md): every filter of `EventStore.events`.
- [Event types](../reference/event-types.md): the fields of each event.
