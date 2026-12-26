# Automatic answers

Automatic answers let a run with [prompts](prompts.md), questions to the operator at the bench, go on when nobody is there. You write an answer beside the prompt, and a switch makes the run use it. This tests a sequence and its code without an operator, for example on a CI server, which runs tests automatically. There, a prompt without its own time limit otherwise [stops the run](prompts.md#prompts-in-ci).

A [sequence](../sequences/sequences.md) is a YAML file that lists [steps](../sequences/steps.md) to run in order. Here, `auto_answer` is the written answer:

```yaml
# sequences/led.yaml
steps:
  - name: seat_board
    prompt: "Seat the board."

  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    limits:
      v_rail: {low: 3.2, high: 3.4, unit: V}

  - name: led
    prompt:
      message: "What colour is the status LED?"
      prompt_type: choice
      choices: ["green", "amber", "dark"]
      limit: {nominal: "green"}
    auto_answer: "green"
```

The file is added to the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence). `rail_within_spec` runs a test from the example, which checks a simulated 3.3 V supply rail. The other steps are prompts. `seat_board` has no `prompt_type`, so it is a `confirm` prompt, which only asks to confirm.

Run it without an operator:

```bash
pytest --sequence led --auto-confirm
```

TesterKit's `show` command then prints, among other lines:

```text
Step Results:
   0. seat_board: done
      observed seat_board=True
   1. rail_within_spec: passed (1 measurements)
   2. led: passed
      observed led=green
```

`observed` marks a saved answer. `green` is the text from the file.

## Auto-confirm

The switch, auto-confirm, is off by default and works only in the `development` [phase](#allowed-phases). The first of these that is set counts:

1. the option `--auto-confirm`
2. the environment variable `TESTERKIT_AUTO_CONFIRM`: `1` is on, `0` is off
3. `auto_confirm: true` in a [profile](../profiles/profiles.md), a file of settings for one kind of run

While it is off, written answers are ignored and the prompt waits for an answer or, in CI without its own time limit, stops the run.

While it is on, a `confirm` prompt needs no written answer: TesterKit confirms it at once. Nobody has done what the prompt asks. On a real bench, `rail_within_spec` would then measure with no board seated.

Auto-confirm never supplies the unit's serial number. [Give it at the start](../runs/unit-identity.md).

## Written answers

A `choice`, `text` or `number` prompt needs a written answer. TesterKit doesn't pick one, not even the first choice.

- **For a prompt step**, write `auto_answer` in the step, as above.
- **For a test that asks**, write `auto_answers` in its step, with the name of each prompt. In this excerpt from the [`06-station-instruments` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/06-station-instruments), `pick_fixture` is the name of the test's prompt, and `bench_01` and `bench_02` are the fixtures to choose from:

```yaml
# sequences/rail.yaml
steps:
  - name: operator_choice
    test: tests/test_rail.py::test_operator_choice
    prompts:
      pick_fixture:
        message: "Pick a fixture variant"
        prompt_type: choice
        choices: [bench_01, bench_02]
    auto_answers: {pick_fixture: bench_01}
```

Without a sequence, the [marker](https://docs.pytest.org/en/stable/how-to/mark.html) `testerkit_auto_answers`, a label above the test, does the same: `@pytest.mark.testerkit_auto_answers(pick_fixture="bench_01")`.

`auto_answers` at the top of a sequence file gives defaults, by the name of the prompt or prompt step. An answer in the step replaces the default, and `auto_answer` or `auto_answers` under that step in the profile's `steps` replaces both.

## Missing answers

With auto-confirm on, a `choice`, `text` or `number` prompt step without a written answer stops the launch: no step runs, and the message names the step. In a test, a missing answer is found only when the test asks. The step ends as errored, and by default later steps of the sequence don't run, except [cleanup steps](../sequences/setup-and-cleanup.md).

An answer in a sequence step that isn't one of the prompt's `choices` is refused before the first step, with auto-confirm on or off.

## Judged answers

A written answer is saved and judged like an operator's. With `auto_answer: "amber"`, the `led` step fails, because its limit asks for green.
The saved data marks the answer as automatic. `show` prints it like any other answer.

## Allowed phases

A [phase](../profiles/phases.md) is the stage of testing the product is in. `development` is the default. With auto-confirm on, a run in any other phase, such as `production`, doesn't start, and no setting allows it. The message includes:

```text
  - auto-confirm is on. Fix: drop --auto-confirm / TESTERKIT_AUTO_CONFIRM / the profile's auto_confirm
```

A [rehearsal](../profiles/rehearsals.md), which applies another phase's rules but is saved as `development`, is refused too.

## Agent answers

An [AI agent](../ai-agents/agent-runs.md) that starts a run with TesterKit's tools for agents can use auto-confirm only when [simulated instruments](../stations/mocks.md) are switched on for the whole run. Otherwise the run doesn't start.

With auto-confirm off, an agent can answer a run's open prompts:

- **An answer a person gave it** is accepted with simulated and real instruments, and is saved as the operator's.
- **An answer it chose itself** is accepted only when simulated instruments are switched on for the whole run, and is saved as the agent's. Otherwise the prompt stays open.

## Related pages

- [Prompts](prompts.md): the types of prompt and who can answer.
- [CI](../deployment/ci.md): tests on a CI server.
- [Policies](../profiles/policies.md): what a phase asks of a run.
- [Sequence file](../reference/sequence-file.md): `auto_answer` and `auto_answers`.
