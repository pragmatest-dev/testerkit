# Launch requests

A launch request is the set of choices that starts a [run](runs.md) from outside the terminal, for example `{"uut_serial_number": "SN001"}`. The browser, the HTTP API and AI tools all send the same one. TesterKit starts `pytest` with the matching options, so the choices have the same effect as on the command line.

## Request example

This is one run of the [`07-profiles` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/07-profiles), started in different ways. In the terminal:

```bash
pytest --uut-serial-number=SN001 --test-profile=characterization --test-phase=development --mock-instruments
```

Over HTTP, with `testerkit serve` running in the project folder:

```bash
curl http://localhost:8000/api/runs \
  -H 'Content-Type: application/json' \
  -d '{
    "uut_serial_number": "SN001",
    "test_profile": "characterization",
    "test_phase": "development",
    "mock_instruments": true
  }'
```

In the browser, on the **Launch Test** page, `http://localhost:8000/launch`:

| Form field | Value |
|---|---|
| UUT Serial Number | `SN001` |
| Run as | Development |
| Profile | `characterization` |
| Mock instruments | checked |

`characterization` is a [profile](../profiles/profiles.md), a named set of settings, and `development` is the [phase](../profiles/phases.md), the stage of testing the product is in. `mock_instruments` replaces the instruments with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values. With `false`, the run controls the real ones, except a role with `mock: true` in the station file.

**A field you leave out is decided by the run,** in the same [order](run-selection.md) as for `pytest`.

## Field names

A field that says what was tested, where and by whom has the name of the column it fills in the results.

| Field | Option |
|---|---|
| `uut_serial_number` | `--uut-serial-number` |
| `uut_part_number`, `uut_revision`, `uut_lot_number` | `--uut-part-number`, `--uut-revision`, `--uut-lot-number` |
| `uut_serial_numbers`, `site` | `--uut-serial-numbers`, `--site` |
| `station_definition`, `station_serial_number` | `--station-definition`, `--station-serial-number` |
| `fixture_definition`, `fixture_serial_number` | `--fixture-definition`, `--fixture-serial-number` |
| `operator_id` | `--operator` |
| `sequence`, `no_sequence` | `--sequence`, `--no-sequence` |
| `test_profile`, `no_test_profile` | `--test-profile`, `--no-test-profile` |
| `test_phase`, `rehearse` | `--test-phase`, `--rehearse` |
| `mock_instruments` | `--mock-instruments` or `--no-mock-instruments` |
| `use_auto_answers` | `--use-auto-answers` |
| `test_path`, `keyword` | the test path, `-k` |
| `inputs` | the option of each [required input](required-inputs.md) |

`site` is the unit's position, in a fixture that holds [several units](../fixtures/sites.md). `rehearse` applies the phase's policies and marks the run as a rehearsal, which doesn't count.

Some fields have no option. `inline_sequence` and `inline_profile` hold a whole sequence or profile, which isn't saved in the project. `started_by` says whether an `operator` or an `agent` starts the run.

With `started_by: agent`, `relayed` lists the values that the agent only passes on from a person, by their names in the request: a key of `inputs`, or a field. They are saved as `agent_relayed`, and every other value it sends as `agent`. It is required, also when empty, as soon as the request sends `inputs`, `uut_serial_number`, `uut_serial_numbers` or `uut_part_number`:

```json
{"started_by": "agent", "uut_serial_number": "SN001", "inputs": {"cable": "14"}, "relayed": ["uut_serial_number"]}
```

A person's request can't have `relayed`. [Values from an assistant](../ai-agents/agent-runs.md#values-from-an-assistant) says when to list a value.

pytest's other options, such as `-x`, have no field. A misspelled field is refused:

```text
uut_serial: Extra inputs are not permitted
```

## Launchers

- **The HTTP API** takes every field.
- **AI tools** use `testerkit_run`, a tool of TesterKit's [MCP server](../ai-agents/agent-runs.md), the program that gives AI assistants access to it. It has the same fields, except `started_by`, which is always `agent`, so a call that sends one of the values above needs `relayed`. An agent can't combine `use_auto_answers`, which answers the operator's questions automatically, with real instruments.
- **The form** has fewer fields. It always sends the **Mock instruments** box. **Unchecked, the run controls the real instruments,** even if `testerkit.yaml` has `mock_instruments: true`.

**The form's profile** starts at the one a run would use, such as the project's `default_profile`. With `(none)`, the form sends `no_test_profile`.

## Launch result

The answer comes at once, before the tests start. It holds the `run_id` and, while a TesterKit server runs, the address of the run's page. Ask for the status with that ID. Some fields are left out:

```text
$ curl http://localhost:8000/api/runs/6d6aa35b-f963-4b43-b0c8-afddb1fb3380/status
{"run_id": "6d6aa35b-f963-4b43-b0c8-afddb1fb3380", "status": "ended", "outcome": "passed", "sequence_id": "rail"}
```

`status` is `running`, then `ended`. Whether the unit passed is in `outcome`.

- **Some mistakes are refused at once,** with the reason in the answer and no `run_id`: a misspelled field, an unknown required input, or a `station_definition` whose file has another computer's `hostname`.
- **Others end the launch before a run starts,** such as an unknown profile. The status is then `ended` without an outcome, and its message gives the reason that pytest printed, when it printed one. Else it gives only pytest's exit code. A phase that [`testerkit.yaml`](../configuration/projects.md) doesn't list gives a `warning` in the start's answer and in the status.
- **Questions appear in the browser.** If the phase requires a serial number and you sent none, the launch [waits for the answer](answer-a-prompt.md).
- **With several sites,** the `run_id` stands for the whole launch, and its status sums them up. Each site has its own run.

The run belongs to the server that started it. [Stop a run](stop-a-run.md#stopped-server) says how to end it.

## Related pages

- [Run a test](run-a-test.md): the same choices in the terminal.
- [Launch](../operator-ui/launch.md): the form, field by field.
- [HTTP API](../reference/http-api.md): the other addresses of the server.
