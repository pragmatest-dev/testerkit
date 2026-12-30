# Auto answers

An auto answer is an answer that TesterKit gives by itself to a [prompt](prompts.md), a question to the operator at the bench, so a run goes on when nobody is there. You write it beside the prompt, and a switch makes the run use it. This tests a sequence and its code without an operator, for example on a CI server, which runs tests automatically. There, a prompt without its own time limit otherwise [stops the run](prompts.md#prompts-in-ci).

A [sequence](../sequences/sequences.md) is a YAML file that lists [main](../sequences/steps.md) to run in order. Here, `auto_answer` is the auto answer:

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

The file is added to the [`04-sequence` example](https://github.com/pragmatest-dev/testerkit/tree/main/examples/04-sequence). `rail_within_spec` runs a test from the example, which checks a 3.3 V supply rail with mock instruments. The other steps are prompts. `seat_board` has no `prompt_type`, so it is a `confirm` prompt, which only asks to confirm.

Run it without an operator:

```bash
pytest --sequence led --use-auto-answers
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

## Turn auto answers on

The switch for auto answers is off by default and works only in a [phase that allows it](#allowed-phases). The first of these that is set counts:

1. the option `--use-auto-answers`
2. the environment variable `TESTERKIT_USE_AUTO_ANSWERS`: `1`, `true`, `yes` or `on` is on, `0`, `false`, `no` or `off` is off, and `stop` stops the run at every prompt. Case doesn't count. Any other value stops the launch with an error
3. `use_auto_answers: true` in a [profile](../profiles/profiles.md), a file of settings for one kind of run

While it is off, auto answers are ignored and the prompt waits for an answer or, in CI without its own time limit, stops the run.

While it is on, a `confirm` prompt needs no auto answer: TesterKit confirms it at once. Nobody has done what the prompt asks. On a real bench, `rail_within_spec` would then measure with no board seated.

An auto answer never supplies the unit's serial number. [Give it at the start](../runs/unit-identity.md).

## An auto answer for each prompt

A `choice`, `text` or `number` prompt needs an auto answer. TesterKit doesn't pick one, not even the first choice.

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

With auto answers on, a `choice`, `text` or `number` prompt step without one stops the launch: no step runs, and the message names the step. In a test, a missing answer is found only when the test asks. The step ends as errored, and by default later steps of the sequence don't run, except [cleanup steps](../sequences/setup-and-cleanup.md).

An answer in a sequence step that isn't one of the prompt's `choices` is refused before the first step, with auto answers on or off.

## Judged answers

An auto answer is saved and judged like an operator's. With `auto_answer: "amber"`, the `led` step fails, because its limit asks for green.
The saved data marks it as `auto_answer`. `show` prints it like any other answer.

## Allowed phases

A [phase](../profiles/phases.md) is the stage of testing the product is in. With auto answers on, a run doesn't start in a phase that has the policy [`require_operator_answers`](../profiles/policies.md#operator-answers). That is every phase but `development`, the default, unless you turn the policy off or on. The message includes:

```text
  - policy 'require_operator_answers' (built in): auto answers are on. Fix: drop --use-auto-answers / TESTERKIT_USE_AUTO_ANSWERS / the profile's use_auto_answers, or set `require_operator_answers: false` under phases.production in testerkit.yaml
```

A [rehearsal](../profiles/rehearsals.md), which applies all of another phase's policies, is refused too.

## Agent answers

An [AI agent](../ai-agents/agent-runs.md) is held to the same policy as anyone. In a phase with it, a run that the agent starts with auto answers doesn't start, and an answer the agent chose itself isn't accepted.

With auto answers off, an agent can answer a run's open prompts:

- **An answer a person gave it** is accepted in every phase, and is saved as `agent_relayed`.
- **An answer it chose itself** is saved as `agent`. A phase with the policy doesn't accept it, and the prompt stays open.

**In `development` an agent can use auto answers and answer by itself, also on real instruments.** On a real bench, turn the policy on there too:

```yaml
# testerkit.yaml (under phases:)
phases:
  development:
    require_operator_answers: true
```

## Related pages

- [Prompts](prompts.md): the types of prompt and who can answer.
- [CI](../deployment/ci.md): tests on a CI server.
- [Policies](../profiles/policies.md): what a phase asks of a run.
- [Sequence file](../reference/sequence-file.md): `auto_answer` and `auto_answers`.
