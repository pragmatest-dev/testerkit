# Events

The Events screen lists what happened during runs, in the order it was recorded. Open it at `/events`.

![A table of measurement events with their time, type, instrument role and value](../_assets/operator-ui/events.png)

## Contents

The title on the screen is **Event Log**. Each row is an [event](../data/events.md):

- **Timestamp**, in the time zone of your browser.
- **Type**, such as `run.started`, or `test.measurement` for one saved value.
- **Role**, the instrument's name in the station file, such as `dmm`.
- **Summary**, for example the value of a measurement or the unit's serial number. Many types have none.

The list has the latest 100 events that match, oldest first. The newest are on the last page.

## Actions

- A click on a row opens the whole event.
- **Refresh** reads the list again. It doesn't update by itself.

To follow a run while it goes on, use its [live page](live.md).

## Filters

- **Event type** offers the common types. For another type, use the command below.
- **Role** takes the exact name.
- **Since (ISO)** takes a date and time such as `2026-12-26T06:00`. **It is read as UTC,** not as your local time.
- **Limit** is the number of events, up to 10,000.

The address keeps them. For the events of one run, open the **Events** tab of its [page](run-page.md).

## Command

`testerkit events` prints the same list and takes any type. It reads `--since` as local time:

```text
$ testerkit events --event-type run.started --since 1d
occurred_at               event_type   session_id                            run_id
------------------------  -----------  ------------------------------------  -------------
2026-12-25T23:36:05-0700  run.started  333371e1-4d1f-4ffd-98f0-97853de75967  a46ef917-16fd
```

## Empty state

"No events match the current filters." The same text appears when the project has no events yet.

## Related pages

- [Read events](../data/read-events.md): the same list from the command line, an AI tool or Python.
- [Events](../data/events.md): what TesterKit records.
