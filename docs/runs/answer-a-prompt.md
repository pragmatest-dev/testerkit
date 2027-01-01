# Answer a prompt

A [prompt](../tests/prompts.md) is a question that a test run shows to the operator, and the run waits for the answer. You can answer from the run's own terminal, a browser, another terminal or an AI assistant.

The examples use the [sequence](../sequences/sequences.md) `led`, which asks for the colour of a status LED. Copy its file from [Prompts](../tests/prompts.md) into the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence), as `sequences/led.yaml`, and start it with:

```bash
pytest --sequence led --uut-serial-number SN001
```

## Terminal

A run that you started in a terminal asks there. Type the number of your choice and press Enter:

```text
[Prompt] What colour is the status LED?
  1. green
  2. amber
  3. dark
Select option: 1
```

A confirm prompt, such as "Seat the board", takes only an Enter pressed after it appeared. What was typed before is discarded, so a stray Enter can't confirm an instruction that nobody saw. The other prompt types take what was typed early, for example by a barcode scanner. **Don't type ahead:** the next question takes it as its answer.

## Operator screen

In the project folder, start the operator screens, and open the address that the command prints:

```bash
testerkit serve
```

1. Click the bell at the top right. It lists the waiting questions of the project, each with its step and the unit's serial number.
2. Click **Go →** beside your run. The [run page](../operator-ui/run-page.md) opens and shows the question.
3. Pick an answer and click **OK**. For a confirm prompt the button is **Confirm**. A [picture](../tests/prompts.md#pictures) of the prompt shows with the question.

**Stop run** stops the run, after it asks once. Its cleanup steps run, and it is saved as `terminated`. **Keep testing** goes back to the question. If you close the question with Esc, it stays open: click **Answer** on the amber line to see it again.

## Command line

In another terminal, also in the project folder, list the open questions:

```text
$ testerkit prompts list
ec8382d4-ffdc-41e4-905e-3ab92dcda516  [choice] Select: What colour is the status LED? (step led)
    0: green
    1: amber
    2: dark
```

**The list doesn't show the unit.** With several runs waiting, use the operator screen, which shows the serial number.

Answer with the start of the ID:

```bash
testerkit prompts answer ec83 --choice 0
```

**This command counts choices from 0,** and the terminal of the run counts from 1. Take the number from `prompts list`: `--choice 1` answers "amber" here.

| Prompt type | Option |
|---|---|
| `confirm` | `--confirm` |
| `choice` | `--choice 0` |
| `text`, `number` | `--value 23.5` |
| any, to stop the run | `--stop` |

An answer that doesn't fit is refused:

```text
Error: This is a choice prompt: answer with a choice index from 0 to 2.
```

A run without a keyboard, such as one started by a script, prints the full ID of its question in its output.

## AI assistant

An assistant that is [connected to TesterKit](../ai-agents/connect-an-agent.md) can read the open questions of the project and pass on your answer, with the tool `testerkit_prompts`.

A [phase](../profiles/phases.md) with [`require_operator_answers`](../profiles/policies.md#operator-answers) doesn't accept an answer that the assistant declares as its own, and the question stays open for you. Every phase but `development`, the default, has the policy unless you turn it off.

**In `development` such an answer is accepted, also on real instruments.** On a real bench, turn the policy on there too:

```yaml
# testerkit.yaml (under phases:)
phases:
  development:
    require_operator_answers: true
```

See [Agent runs](../ai-agents/agent-runs.md).

## First answer

The first valid answer counts, wherever it comes from. The run decides which one that is, so the command reports only that your answer was sent:

```text
Answer offered. The run takes the first valid one; `testerkit prompts list` shows if it closed.
```

An answer to a closed question gets `No open prompt has that id`.

The run's terminal shows that the answer came from another place:

```text
[Answered elsewhere: anything typed is discarded until the next prompt.]
```

## Related pages

- [Prompts](../tests/prompts.md): prompt types, judged answers and time limits.
- [Auto answers](../tests/automatic-answers.md): run without an operator.
- [Stop a run](stop-a-run.md): what happens to a stopped run.
- [Command line](../reference/cli.md): every option of `testerkit prompts`.
