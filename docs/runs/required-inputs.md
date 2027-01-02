# Required inputs

A required input is a value your project asks for when a [run](runs.md) starts, such as a work order. TesterKit saves the answer with the results. You list the inputs in `testerkit.yaml`, the project file:

```yaml
# testerkit.yaml
name: power-board
required_inputs:
  work_order:
    message: "Scan the work order"
    prompt_type: text
phases:
  production:
```

`work_order` is a name you choose, `message` is the question, and `text` accepts any text. Whether the value is required depends on the run's [phase](../profiles/phases.md), the stage of testing the product is in. `phases` lists the phases you use besides `development`. Here the phase is `production`, which requires the value by default. You type `WO-4711`, then the unit's [serial number](unit-identity.md). Some lines are left out:

```text
$ pytest --test-phase production
testerkit: phase 'production'

[Prompt] Scan the work order
Enter value: WO-4711

[Prompt] Serial number of the unit under test
Enter value: SN001
collected 1 item

tests/test_rail.py .                                                     [100%]

============================== 1 passed in 0.97s ===============================
```

TesterKit can't find out a work order by itself. Unless you give it, nothing in the results says which order the unit belonged to.

You don't need a required input for:

- **The serial number, part number or revision.** They have [their own sources](unit-identity.md#identity-sources). Listing `uut_serial`, `uut_part_number` or `uut_revision` here is an error when you start.
- **A value that changes during the test,** such as the load current. It is an [input of a step](../tests/inputs-and-outputs.md).

## Phase policy

By default, every phase except `development` requires all the values. `development` is the phase of a run unless you choose another, so plain `pytest` doesn't ask. It saves a value you give.

The [policy](../profiles/policies.md) `require_inputs`, a setting of the phase, turns this on or off. To make every run record the values, turn it on for `development` too:

```yaml
# testerkit.yaml (under phases:)
phases:
  production:
  development:
    require_inputs: true
```

A phase can't require only some of the inputs.

## Launch question

The questions come before the first test, in the order of the file, except that [the operator](#operator) comes first if you list it. The unit's serial number is asked last.

`prompt_type` says what kind of answer is expected. This input takes only a number, asks again if you type something else, and saves the number with its unit:

```yaml
# testerkit.yaml (under required_inputs:)
  room_temp:
    message: "Read the bench thermometer"
    prompt_type: number
    unit: "degC"
```

`image:` adds a [picture](../tests/prompts.md#pictures) to the question. With `prompt_type: choice`, you pick one from the list `choices`. [Prompts](../tests/prompts.md) describes the kinds of question.

A required input can't have a `limit`, because it is asked before the first step and nothing judges it. To judge an answer, such as a reading from a panel meter, ask for it in a [step with a `prompt`](../tests/prompts.md).

- **The last three answers are offered,** newest first, unless the input's name contains `serial`. The terminal shows them with the question, the browser in a list, and `testerkit prompts list` as `recent values`. A choice question has them first among its choices. They are never filled in.
- **An empty answer** to a text question [refuses the start](runs.md#refused-start): no test runs and no run is saved. A number or choice question is asked again.
- **If the fixture holds several units,** each in its own [site](../fixtures/sites.md), or position, each question is asked once. The answer is saved with every unit's run.

## Value sources

A value you give at the start isn't asked for. TesterKit uses the first source that applies:

1. the option: the input's name with hyphens for underscores, here `--work-order=WO-4711`
2. the environment variable: `TESTERKIT_` and the name in capitals, here `TESTERKIT_WORK_ORDER`
3. the question, if the phase requires the value

On a build server, which sets the variable `CI`, nobody can answer. A missing value that the phase requires then refuses the start. The message names the policy:

```text
ERROR: policy 'require_inputs' (built in): required input 'work_order' was not supplied (CI is set, so nothing would answer its prompt)
  Fix: pass --work-order=<value>, set TESTERKIT_WORK_ORDER, or run interactively
```

The exception is an input with `timeout_seconds`: TesterKit waits that long for [an answer from elsewhere](answer-a-prompt.md), such as the browser, and then refuses the start.

An option or variable is checked like a typed answer. A number input takes only a number, and a choice input only one of its `choices`, written the same way. Anything else refuses the start.

## Operator

A run records an operator even if you list no input for it: the value of `--operator`, otherwise the computer's login name if there is one. On a shared bench, the login name doesn't say who tested the unit. To ask for the person, list `operator_id`:

```yaml
# testerkit.yaml (under required_inputs:)
  operator_id:
    message: "Scan your badge"
    prompt_type: text
```

You can give it with `--operator`, `--operator-id` or `TESTERKIT_OPERATOR_ID`. If none is given, a phase that requires the inputs asks, and one that doesn't, such as `development` by default, records the login name.

## Inputs in results

Some names have a meaning to TesterKit: `operator_id` is saved as the run's operator and `uut_lot_number` as the unit's [lot number](unit-identity.md). Every other input is saved under its own name, for the whole run. To see it, [export the run](../analysis/exports.md) with `testerkit export`. As JSON, it contains:

```json
"run_inputs": {
  "work_order": "WO-4711"
}
```

`testerkit runs` and the browser's list of runs don't show these values.

## Related pages

- [Production setup](../profiles/production-setup.md): required inputs together with the other settings for production.
- [Project file](../reference/project-file.md): every key of a required input.
