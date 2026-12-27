# Agent runs

An agent run is a [run](../runs/runs.md) that an AI assistant starts with the tool `testerkit_run`, for example when you ask it to try the test it has just written. It is a normal run of `pytest`, saved with your other runs.

**It can control real instruments.** If the project doesn't replace them with [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values, the run switches on real outputs, like one you start yourself.

## Agent launch

The example uses the `led` [sequence](../sequences/sequences.md) from [Prompts](../tests/prompts.md), added to the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence). It checks a supply rail and then asks for the colour of an LED. **It leaves the supply on and sets no current limit, so run it only with mock instruments.** You ask:

```text
Run the led sequence for unit SN001 with mock instruments.
```

The assistant calls the tool, with the path of your project as `project`:

```text
testerkit_run(project="<project>", sequence="led", uut_serial_number="SN001", mock_instruments=true)
```

The answer comes at once, while the run goes on:

```json
{"run_id": "59ce6e28-aa16-403f-93d7-d5c5691d06de", "status": "running"}
```

The assistant then asks `testerkit_run_status` until the status is `ended` and reads the `outcome`, such as `passed`. You can look too, in the project folder (lines left out):

```text
$ testerkit run-status 59ce6e28-aa16-403f-93d7-d5c5691d06de
status: running
progress_pct: 50
current_step: led
```

The arguments are the fields of a [launch request](../runs/launch-requests.md). `mock_instruments` has no special default for assistants: if it is left out, the project's settings decide, as for `pytest`. Ask for mock instruments in your request, and look for `mock_instruments=true` in the call.

The run uses the Python environment that the MCP server was started from. Install the packages your tests need there.

## Approval

TesterKit marks `testerkit_run` as a tool that needs your approval for each call. Whether you are asked [depends on the assistant](mcp-server.md#approval).

## Agent answers

At the `led` step the run waits. `testerkit_prompts` shows the question, here shortened:

```json
{"prompts": [{
  "id": "8d5256e9-066f-4135-a509-2812d6d3538a",
  "type": "choice",
  "message": "What colour is the status LED?",
  "choices": ["green", "amber", "dark"],
  "agent_answers_allowed": true
}]}
```

With mock instruments, the assistant can choose an answer itself. It marks the answer as its own:

```text
testerkit_prompts(action="answer", prompt_id="8d5256e9-066f-4135-a509-2812d6d3538a", choice=0, answered_by="agent")
```

`choice` is the position in the list, counted from 0, so 0 is `green`. The run takes the answer and saves it as the agent's: the run's [events](../data/events.md) show `agent_answered`.

**The agent's own answer is accepted only when mock instruments are switched on for the whole run.** Otherwise `agent_answers_allowed` is `false`, and the question stays open for a person. The tool still replies `offered`, which means only that the answer was sent.

## Passed-on answers

An assistant can always pass on an answer that you gave it. It leaves `answered_by` out, and the answer is saved as the operator's, on mock and real instruments.

**Answer safety questions [yourself](../runs/answer-a-prompt.md),** in the operator screens or on the command line. The first valid answer counts.

## Auto answers

With `use_auto_answers`, a run [answers its own prompts](../tests/automatic-answers.md). For a run that an assistant starts, that works only with mock instruments. Otherwise the run is refused:

```text
use_auto_answers: an agent-started run with real instruments cannot use auto answers (the request's `use_auto_answers`)
  Fix: leave `use_auto_answers` out, pass mock_instruments=true, or ask a person to start the run
```

The same applies when a profile, an environment variable or pytest's settings turn it on. Then the refusal can come after the launch, in the status of the run.

## Phase limits

An assistant can name a [phase](../profiles/phases.md), the stage of testing the product is in. The phase's [policies](../profiles/policies.md) apply as they do for you. Outside `development`, no run can use mock instruments or auto answers. A request with `mock_instruments=true` is refused: its status is `ended` without an outcome, and the message gives only pytest's exit code. An agent run there is on real instruments, and a person has to answer its prompts.

## Stop

The assistant has no tool that stops a run at any moment. These ways do:

- **Stop a run that waits for an answer:** tell the assistant to stop it, or [stop it yourself](../runs/answer-a-prompt.md).
- **Close the assistant.** This stops every run it started, so keep it open until a run has ended.
- **On Linux,** [end the run's process](../runs/stop-a-run.md#stopped-server).

The cleanup of your test or sequence then runs, and the run is saved as `terminated`. **Outputs are switched off only if that cleanup does it.** The `led` sequence has none, so its mock supply stays on. [Stop a run](../runs/stop-a-run.md) shows a cleanup step, and the cases in which cleanup is skipped.

After the assistant has closed, the saved run gives this reason:

```text
stopped: the assistant that started this run has gone
```

## Saved run

Unless closing the assistant stopped it, the saved run doesn't show that an assistant started it. The operator is the computer's login name, unless the request gives another. To mark such runs, ask the assistant to send a name you choose, such as `operator_id="agent"`.

## Related pages

- [Prompts](../tests/prompts.md): the questions a run can ask.
- [Launch requests](../runs/launch-requests.md): every field, and what is refused.
- [Auto answers](../tests/automatic-answers.md): run without an operator.
- [Mocks](../stations/mocks.md): run without real instruments.
