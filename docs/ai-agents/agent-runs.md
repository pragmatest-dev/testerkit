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
testerkit_run(project="<project>", sequence="led", uut_serial_number="SN001", mock_instruments=true, relayed=["uut_serial_number"])
```

`relayed` says that you named the serial number yourself; see [values from an assistant](#values-from-an-assistant). The answer comes at once, while the run goes on:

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

## Values from an assistant

A saved value says who or what it came from. This covers the answers to prompts, the [required inputs](../runs/required-inputs.md) of the run, and the serial number and part number of the unit:

| Saved as | Set when |
|---|---|
| `operator` | A person answered a prompt, or gave an option or a variable |
| `agent_relayed` | An AI assistant passed on a value that the operator named or said yes to |
| `agent` | An AI assistant chose the value or worked it out |
| `auto_answer` | TesterKit gave the [answer prepared](../tests/automatic-answers.md) for a prompt |
| `code` | The test's Python set it, also through a marker or `parametrize` |
| `config` | A `params:` or `sweeps:` of a sequence or a profile gave it, or a CI job gave it with an option or a variable. TesterKit knows a CI job by the variable `CI` |
| `reported` | The hardware reported it, through its driver |

For a serial number or part number that a person gave, the run says `entered` in [`uut_identity_source`](../data/traceability.md#unit). It says `entered` too when an assistant answered a prompt for the number: `agent` and `agent_relayed` are only for a number that the assistant sent when it started the run.

The difference between the two words for an assistant is whether you named this very value, or said yes to it:

| What happens | Saved as |
|---|---|
| You say "the LED is green", and the assistant sends `green` | `agent_relayed` |
| You say "test SN001 with cable 14", and the assistant starts the run | `agent_relayed` |
| The assistant asks "cable 14, as yesterday?", and you say yes | `agent_relayed` |
| You say "just run it", and the assistant takes cable 14 | `agent` |
| You say "same as yesterday", and the assistant looks it up | `agent` |
| The assistant reads the value from a photo, a display or a file | `agent` |
| The assistant starts the run, and you answer in the browser | `operator` |
| The assistant wrote the test that sets the value | `code` |

**When it starts a run,** the assistant lists in `relayed` the values that it only passes on, by their names in the call: a key of `inputs` such as `cable`, or `uut_serial_number`, `uut_serial_numbers` or `uut_part_number`. Those are saved as `agent_relayed`, and every other one that it sends as `agent`:

```text
testerkit_run(project="<project>", uut_serial_number="SN001", inputs={"cable": "14"}, relayed=["uut_serial_number"])
```

Here `SN001` is saved as `agent_relayed` and `cable` as `agent`. A call that sends one of these values without `relayed` is refused before a run starts. `relayed=[]` says that the assistant chose them all. A name that the call doesn't send is refused too.

**TesterKit can't check what the assistant says.** And an assistant or a script that types a command in a terminal looks like a person, so its values are saved as `operator`.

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

Every answer from an assistant says in `answered_by` which of two it is; there is no default. It can choose an answer itself, and marks the answer as its own:

```text
testerkit_prompts(action="answer", prompt_id="8d5256e9-066f-4135-a509-2812d6d3538a", choice=0, answered_by="agent")
```

`choice` is the position in the list, counted from 0, so 0 is `green`. The run takes the answer and saves it as the agent's: the run's [events](../data/events.md) show `agent_answered`.

**A phase with [`require_operator_answers`](../profiles/policies.md#operator-answers) doesn't take the agent's own answer.** Every phase but `development` has it unless you turn it off. There `agent_answers_allowed` is `false`, and the question stays open for a person. The tool still replies `offered`, which means only that the answer was sent.

## Passed-on answers

An assistant can always pass on an answer that you gave it, in every phase. It sends `answered_by="agent_relayed"`, and the answer is saved as `agent_relayed`:

```text
testerkit_prompts(action="answer", prompt_id="8d5256e9-066f-4135-a509-2812d6d3538a", choice=0, answered_by="agent_relayed")
```

**Answer safety questions [yourself](../runs/answer-a-prompt.md),** in the operator screens or on the command line. The first valid answer counts.

## Auto answers

With `use_auto_answers`, a run [answers its own prompts](../tests/automatic-answers.md). A phase with `require_operator_answers` refuses the run, whoever starts it. It also refuses a start with a value that the assistant chose itself, and names it:

```text
  - policy 'require_operator_answers' (built in): an agent chose `cable`. Fix: ask the operator for it and list it in `relayed`, or set `require_operator_answers: false` under phases.production in testerkit.yaml
```

**In `development` the assistant can choose values and use auto answers, also with real instruments.** The values are saved as `agent`. To require yours there too:

```yaml
# testerkit.yaml (under phases:)
phases:
  development:
    require_operator_answers: true
```

## Phase limits

An assistant can name a [phase](../profiles/phases.md), the stage of testing the product is in. The phase's [policies](../profiles/policies.md) apply as they do for you. In a phase with [`require_real_hardware`](../profiles/policies.md#real-hardware), which every phase but `development` has by default, a request with `mock_instruments=true` is refused: its status is `ended` without an outcome, and the message says why.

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

The saved run has no column that says an assistant started it. The values from the assistant show it, where the run has any. The operator is the computer's login name, unless the request gives another. To mark such runs, ask the assistant to send a name you choose, such as `operator_id="agent"`.

## Related pages

- [Prompts](../tests/prompts.md): the questions a run can ask.
- [Launch requests](../runs/launch-requests.md): every field, and what is refused.
- [Auto answers](../tests/automatic-answers.md): run without an operator.
- [Mocks](../stations/mocks.md): run without real instruments.
