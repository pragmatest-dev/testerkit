# Pause a test for operator input

To pause a run and ask the operator to confirm a step, pick an option, or type a value, ask them in one of two places: a **prompt step** in a [sequence](sequences.md), or a prompt a test asks for itself with the `testerkit_prompts` marker and the `prompt` fixture. Both use the same prompt shape, the same dialog in the operator UI, and the same stand-in answers for CI. The design rules later help you write prompts an operator can act on with confidence.

## The mechanism in 30 seconds

```python
import pytest

@pytest.mark.testerkit_prompts(
    insert_uut={"message": "Insert UUT, then click Confirm.", "prompt_type": "confirm"},
    pick_bench={"message": "Which bench?", "prompt_type": "choice",
                "choices": ["bench_01", "bench_02"]},
    operator={"message": "Enter operator initials:", "prompt_type": "text"},
    chamber_temp={"message": "Set chamber temperature (°C):", "prompt_type": "number"},
)
def test_setup(prompt):
    prompt("insert_uut")                # waits for the operator to click Confirm
    bench = prompt("pick_bench")        # returns the selected choice (str)
    who = prompt("operator")            # returns the typed text (str)
    temp = prompt("chamber_temp")       # returns the typed number (float)
```

Markers can land file-level, class-scoped, or per-test (more
specific wins). Routing of the prompt itself is automatic. The run publishes the question on the project's event log, and every one of these can answer it, whoever started the run:

- the operator UI, as a dialog in the browser (and the amber **ACTIVE TESTS** sidebar block on every page lights up);
- an AI agent, through the `testerkit_dialogs` MCP tool (see [Answer from another process](#answer-from-another-process));
- `testerkit dialogs answer <id>` in another terminal, or the `/api/dialogs` HTTP routes;
- the keyboard, when the run has a terminal on stdin. The keyboard is read only while a prompt is open, so a test's own `input()` or `pdb` keeps its lines, and the prompt shows and takes typed answers under pytest's default output capture, without `-s`. A text, number or choice prompt takes lines already typed when it appears, so a barcode scanner or a paste that sends several lines at once answers several prompts in turn. A confirm takes only a line typed after it appears, so a stray Enter cannot confirm a prompt nobody saw. From the moment another answerer (the UI, MCP, HTTP or the CLI) takes a question, everything typed at the keyboard is discarded until the next prompt appears, and the terminal says the question was answered elsewhere and the typing was discarded. When other questions are still open at that keyboard, the first of them is shown again (`Still waiting: ...`) and that is the next prompt appearing: typing before it is discarded, typing after it answers it. A question the keyboard answered itself still carries lines typed ahead to the next prompt. The run takes exactly one answer per question, and the keyboard cannot tell in the same instant that another answerer has taken it: if an answer from elsewhere lands within about a millisecond of a line you type, the typed-ahead lines at that moment may be discarded. The cost is a lost typed-ahead line (a scan you have to repeat), never a wrong recorded answer. On Windows the keyboard is read one line at a time, so the line being read when a prompt closes can be taken by a test's own `input()` or a debugger, or kept for the next prompt.

The first valid answer wins. Every run publishes its question and waits, however it was started: a terminal, an IDE test runner, `pytest | tee`, an agent's own shell, CI, or a launch from the UI or MCP. A run with no keyboard prints one line naming the question and the command that answers it, `testerkit dialogs answer <id> ...`. A run with no terminal and no session to publish its question through cannot ask, and raises `PromptUnavailableError`; give it `--auto-confirm` or a terminal. Under `CI` (the standard environment variable, set to anything but empty, `0` or `false`) and the auto-confirm switch off, a prompt with no `timeout_seconds` stops the whole run, the way a prompt timeout does, wherever it is asked: at session start (an identity prompt or the fixture choice) the run ends before any test with an error naming `TESTERKIT_AUTO_CONFIRM`, and inside a test or a fixture's setup or teardown the step is `terminated`, no later test runs, nothing is retried, and the run's message names `TESTERKIT_AUTO_CONFIRM`, since nobody is there to answer it; this includes the built-in identity prompts (serial, part, revision, lot, operator) and the fixture choice, so pass those as flags in CI or give the prompt a `timeout_seconds`.

With `--auto-confirm` (the same switch as `TESTERKIT_AUTO_CONFIRM=confirm`) nobody is asked on any of these routes; see [Answer prompts in CI](#answer-prompts-in-ci).

## The four prompt types

| `prompt_type` | What it asks | Return value |
|---|---|---|
| `confirm` | Single OK / acknowledge action — "did you do this?" | `True` once acknowledged |
| `choice` | Pick one option from a fixed list | The selected string |
| `text` | Free-text field — "what did you scan?" | The typed string |
| `number` | A number — "what temperature did you set?" | The typed number, as a float |

A one-line string is a `confirm` prompt: `prompt: "Insert UUT, then click Confirm."`. The old type name `input` is a load error that says to use `text`.

A `number` prompt that gets something that is not a number asks again, in the operator UI dialog and at the terminal. `testerkit dialogs answer`, the `testerkit_dialogs` tool and the HTTP route refuse an answer that does not fit the question (a text for a number, a choice index out of range, no answer at all) with the same error, and the question stays open.

A text or number prompt for a named input (a lot number, say) comes with the last three values answered for it, newest first: a hint at the terminal, an editable dropdown in the operator UI, and a `suggestions` list in `testerkit dialogs list` and the `testerkit_dialogs` tool that an agent can offer the user.

A prompt has no timeout. It waits until it is answered. Set `timeout_seconds` (whole seconds) on a prompt to cap the wait, whoever is answering, at the keyboard included. On expiry, like an operator pressing Stop or Cancel, the run is **terminated**: the current step finishes, teardown runs, nothing else starts, and the run's outcome is `TERMINATED`. A step with `retry:` is not retried after a Stop, cancel or timeout, so the operator is never asked again.

## Answer from another process

Every question a run is waiting on is visible to every answerer on the project, whichever process started the run. `testerkit dialogs list` and the `testerkit_dialogs` tool list them (narrow with `--run` or `--session` on the CLI, `run_id` or `session_id` on the tool); a question closes when it is answered, when its run ends, or when its session ends.

```bash
testerkit dialogs list
testerkit dialogs answer 3f2a --value 24.5     # an id, or the start of one
```

An answer is an **offer** on the event log. The asking run is the only judge: it takes the first valid offer, records it, and ignores the rest. An answer that does not fit the question is refused when you send it, with the reason; the question stays open. A question closes the moment the run records its response, while the run is still going.

- **Your answer, relayed.** An agent started with `testerkit_run` asks you in the conversation and responds with what you said. It is recorded as the operator's: `source_method` `operator` and `DialogResponded` `response_type` `answered`, exactly as if you had clicked in the browser.
- **The agent's own answer.** In the development phase, or with mock instruments, an agent may choose an answer itself. It sends `answered_by="agent"` (`--as-agent` on the CLI), and the answer is recorded with `source_method` `agent` and `response_type` `agent_answered`. In any other run the run refuses it and the question stays open until a person answers. Each question says whether the run allows it (`agent_answers_allowed`).
- **Answers given up front.** `testerkit_run` takes `inputs`, a name-to-value map for the project's `required_inputs:`; a value given is not asked. Identity fields and the development phase work as they do for any launch.

A question for a number comes with `input_type` `number`, and each question names the `step_name` that asked it.

## Ask in a sequence: prompt steps

A step with a `prompt:` key asks the operator and nothing else. It sits in the list with the tests, so the operator's answers are part of the run's record, and an operator can reword it without a code change.

```yaml
# sequences/bringup.yaml
steps:
  - name: connect_uut
    prompt: "Connect the UUT to the bench, then press Continue."

  - name: bench_temp
    prompt:
      message: "Read the bench thermometer (degC)."
      prompt_type: number
      unit: degC
      limit: {low: 15, high: 30}
    auto_answer: 24

  - name: rail_within_spec
    test: tests/test_rail.py::test_rail_within_spec
    requires: [connect_uut]
```

A prompt step takes `name`, `prompt`, `params`, `sweeps`, `requires`, `on_fail`, `description`, `level`, `auto_answer` and `skip` (`true` or a reason). See [Sequences](sequences.md#flow-control) for `requires:` and `on_fail:`.

The prompt takes `message`, `prompt_type`, `choices`, `timeout_seconds`, `unit` and `limit`. A `choice` prompt must list its `choices`, and `unit` must be a known unit symbol.

**Fill the message from params.** A `{name}` in the message fills from the step's own `params:` or sweep values. The filled text is what the operator sees; the run's step row keeps the message as written, and the values are the vector's inputs. A `{name}` that is not a param or sweep key of the step is a load error. Write `{{` and `}}` for literal braces.

```yaml
# sequences/bringup.yaml (under steps:)
  - name: set_input
    prompt: "Set the supply to {vin} V, then press Continue."
    sweeps:
      - {vin: [3.3, 5.0]}
```

A prompt step with `sweeps:` asks once per vector and records one vector row each. In a multi-site run each site asks on its own, and the dialog is titled with the site (its name, else its index).

### What a prompt step records

- The step's `step_type` is `prompt` and its `step_target` is the message as written, with any `{name}` placeholders.
- The answer is recorded as an output of the step, typed as the prompt's type.
- With no `limit:`, the step ends **DONE**: the operator answered and nothing judged the answer.
- With a `limit:`, the answer is judged. It ends **PASSED** when it meets the limit and **FAILED** when it misses.
- An operator Stop, cancel or timeout ends the run **TERMINATED**. The step stays `terminated`, and the cancel's text is the step's `step_message` and the run's `run_message`. The text is `Prompt '<message>' cancelled (auto-confirm).` for `TESTERKIT_AUTO_CONFIRM=cancel`, `Prompt '<message>' was cancelled.` for a cancel from any answerer, and `Prompt '<message>' timed out.` for a timeout. Steps that never started carry `not started: <that text>`.
- Each answer carries a `source_method`: `operator` when a person answered, `stand_in` when the auto-answer switch did, `agent` when an AI agent chose the answer itself. See [Answer prompts in CI](#answer-prompts-in-ci) and [Answer from another process](#answer-from-another-process).

### Record the answer on the run

`level: run` on a prompt step lands the answer on the run record instead of the step. The run row carries it in `outputs`.

```yaml
# sequences/bringup.yaml (under steps:)
  - name: lot_id
    prompt: {message: "Scan the lot number.", prompt_type: text}
    auto_answer: "LOT-7"
    level: run
```

`run` is the only value `level:` takes. The same switch exists in code as `context.observe(..., level="run")`; see [the `context` fixture](test-context.md).

### Judge an answer with `limit:`

A `limit:` on the prompt takes the same keys as a [`limits:` entry](limits.md): `low` and `high`, `nominal` with a tolerance, a `characteristic:` from the part. Its `unit` defaults to the prompt's `unit`.

- A **number** answer is also recorded as a measurement, named by the step's name (or the `prompts:` key when a test asks), and a miss raises a limit failure like `verify` does. A whole-number answer from a custom prompt handler is judged the same way.
- A **choice** or **text** answer is compared with `comparator: EQ` (the default) or `NE` against a text `nominal`. When the prompt has `choices`, the `nominal` must be one of them. A text answer is not a measurement. A `low`, `high` or tolerance on a choice or text prompt is a load error, because it could not judge the answer.
- A **confirm** prompt takes no `limit:`.

```yaml
# sequences/bringup.yaml (under steps:)
  - name: led_colour
    prompt:
      message: "What colour is the status LED?"
      prompt_type: choice
      choices: ["green", "amber", "red"]
      limit: {nominal: "green", comparator: EQ}
    auto_answer: "green"
```

Quote a choice that YAML would read as another type: a bare `yes`, `no`, `on` or `off` is a boolean, not text. Write `"yes"`.

A prompt a test asks for itself can carry a `limit:` too; the answer is judged the same way and a miss fails the test. A limit goes in a prompt's `limit:` or in `limits:` under the same name, never both. That holds across the test's markers, the sequence's defaults and the step: the same name in a prompt's `limit:` and in `limits:` anywhere is a load error. Every answer a test's prompt returns is also recorded as an output of the step, judged or not.

```python
@pytest.mark.testerkit_prompts(
    lux={"message": "Read the lux meter.", "prompt_type": "number",
         "unit": "lx", "limit": {"low": 90, "high": 110}},
)
def test_backlight(prompt):
    prompt("lux")        # a miss fails this test
```

### Hand an answer to a test

A later test step can take a prompt step's answer as a param with `{output: step_name}`:

```yaml
# sequences/bringup.yaml (under steps:)
  - name: chamber_temp
    prompt: {message: "Enter the chamber temperature (degC).", prompt_type: number}
    auto_answer: 25

  - name: rail_at_temp
    test: tests/test_rail.py::test_rail
    params: {temp: {output: chamber_temp}}
```

`{output: chamber_temp}` implies `requires: [chamber_temp]`. It must name an earlier prompt step, and that step cannot have its own `sweeps:`; either mistake is a load error. It works only as a whole value in a test step's `params:`: in a call step's, a prompt step's, a `sweeps:` list or nested inside another value it is a load error. If the prompt step did not answer (it errored, missed its limit, was cancelled or was skipped), the step that takes its answer is skipped, not failed.

## Answer prompts in CI

A prompt needs a person. For a run with nobody there, `--auto-confirm` (the same switch as `TESTERKIT_AUTO_CONFIRM=confirm` in the environment) answers every prompt without asking:

- A `confirm` is pressed Continue.
- Any other prompt uses its **stand-in answer**: the value you wrote down for CI.
- A prompt with no stand-in is a `ConfigError` that names the step. For a prompt step the error comes when pytest collects the sequence, before any step runs. For a prompt a test asks, it comes when the test asks. TesterKit never picks the first choice, an empty string or the limit's nominal for you.

The stand-ins are judged like real answers: a stand-in outside the limit fails the step.

| Where the prompt is asked | Where its stand-in goes |
|---|---|
| A prompt step | `auto_answer:` on the step, or `auto_answers: {<step name>: <value>}` at the top of the sequence file as a default |
| A test step | `auto_answers: {<prompt name>: <value>}` on the step, or at the top of the sequence file as a default for every step |
| A test with no sequence | `@pytest.mark.testerkit_auto_answers(<prompt name>=<value>)` on the test |

In a sequence, a key under `auto_answers:` that names no prompt is a load error; the `testerkit_auto_answers` marker is not checked at load, and a key that names no prompt is unused. A stand-in may be `{param: name}`. On a prompt step it takes the step's own param or sweep value, or a param the sequence declares. On a test step it takes the step's own `params:` or sweep value that the test receives; a sequence param reaches it only when the step passes it on with `params: {name: {param: name}}`. A name the stand-in cannot read is an error. A number prompt's stand-in must be a number and a choice stand-in must be one of the prompt's `choices`. On a prompt step in a sequence, a wrong one is a load error; under the sequence's top-level `auto_answers:` (only the key names are checked at load) and in a marker, it errors when the prompt is answered. An automatic answer still appears in the run's dialog events, as an opened and responded pair.

```yaml
# sequences/bringup.yaml (under steps:)
  - name: pick_fixture
    test: tests/test_rail.py::test_operator_choice
    auto_answers: {pick_bench: bench_01}
```

```python
@pytest.mark.testerkit_prompts(pick_bench={"message": "Which bench?", "prompt_type": "choice",
                                           "choices": ["bench_01", "bench_02"]})
@pytest.mark.testerkit_auto_answers(pick_bench="bench_01")
def test_bench(prompt): ...
```

A run with the switch on is recorded with `test_phase` `development`, decided at run start whether or not the run has a prompt. `--test-phase=production --auto-confirm` is not an error: the run is recorded `development`. The answers are recorded with `source_method` `stand_in`, and each `DialogResponded` event carries `response_type` `auto_answered`. Stand-ins are ignored when the switch is off: the operator is asked.

With `TESTERKIT_AUTO_CONFIRM=cancel`, every prompt is cancelled and the run ends `TERMINATED`, with the cancel's text as the run's `run_message`.

## Design rules

### 1. Imperative, not interrogative

The operator is in the middle of something. A statement-shaped
prompt ("Insert UUT, then click Confirm.") is faster to act on
than a question ("Have you inserted the UUT?"). Use the imperative
when you can — questions for `choice`, `text` and `number`, statements for
`confirm`.

### 2. Name the concrete action

> ❌ `message="Begin verification protocol"`
>
> ✅ `message="Insert UUT serial 0001 into bench socket 3, then click Confirm."`

The first reads like a spec heading. The second tells the operator
exactly what to do. Include the concrete thing (serial number,
site, value) when the test knows it.

### 3. One ask per prompt

If the prompt has the word "and" in it, split it:

> ❌ `message="Connect probes 1 and 2, set chamber to 25 °C, then click Confirm."`
>
> ✅ Three prompts — `connect_probes`, `set_chamber`, `confirm_ready` — each individually verifiable.

Multi-step asks lose accountability. Single asks let the operator
back out cleanly at any point and let the test record which step
the operator confirmed.

### 4. Make `choice` lists short and stable

A long `choices` list is a sign you should be picking
programmatically. Limit to options the operator can scan in
two seconds. If you're tempted to pass `choices=["bench_01",
"bench_02", ..., "bench_47"]`, that should be a station-config
field, not a prompt.

### 5. Say the unit and format in the message

Use `number` when the answer is a quantity, and give it a `unit`; the prompt then returns a float the run can judge. Use `text` for anything else the operator types, and tell the operator what shape you expect:

> ✅ `message="Enter chamber temperature (°C):"` with `prompt_type: number`
>
> ✅ `message="Enter operator initials (3 letters):"` with `prompt_type: text`

A `text` answer is a plain string; the test should validate it and fail with a useful message on a mismatch.

### 6. Set a timeout only when the line cannot wait

A prompt waits until answered. `timeout_seconds` is a "don't hang the line forever" guard you opt into: when exceeded, the run ends `TERMINATED`. Set it long enough that an operator returning from a coffee break can still answer.

### 7. Match the marker level to the prompt's scope

- File-level (`pytestmark = pytest.mark.testerkit_prompts(...)` at module top) — for prompts every test in the module needs.
- Class-scoped — for a group of tests that share a setup prompt.
- Per-test — for prompts that only one test needs.

Putting an operator-specific prompt at file level forces every
test in the file to inherit the marker. More specific markers
override less specific ones on key conflict, so the deepest valid
scope wins.

## Operator UX in the running UI

When a run is launched from the operator UI, each prompt becomes a modal at the live monitor. That gives you:

- An amber row in the **ACTIVE TESTS** sidebar block (visible from
  every page) showing "N dialog(s) waiting".
- A modal at the live monitor (`/live/<launch_id>`) with the message,
  the choices / input field, an **OK** button (**Confirm** on a confirm dialog) and a **Cancel** button. Cancel ends the run `TERMINATED`.

Test from the bench: run `testerkit serve`, launch a run that asks a
prompt from the [Launch Test](../../reference/operator-ui/launch.md) form, then walk through what an operator would see. If
something reads ambiguously in a modal, fix the wording before
the production rollout.

## Tips

- **For headless CI, pass `--auto-confirm`.** Give every non-confirm
  prompt a stand-in, so CI exercises a known answer instead of hanging.
  Pick a stand-in that passes the prompt's limit; the switch stamps the
  run `development` regardless.
- **Don't use prompts as sleeps.** A 5-second `timeout_seconds=5`
  on a `confirm` to "wait for the supply to settle" is wrong;
  use `time.sleep()` or an actual condition-poll.
- **Reuse keys across tests.** When two tests need the same
  prompt, define it once at the higher marker scope (file or
  class) instead of repeating the dict.

## See also

- [Sequences](sequences.md) — prompt steps, `requires:` and `on_fail:` in the step list
- [Reference → testerkit_prompts marker](../../reference/pytest/markers.md#testerkit_prompts)
- [Reference → testerkit_auto_answers marker](../../reference/pytest/markers.md#testerkit_auto_answers)
- [Concepts → Step hierarchy](../../concepts/execution/step-hierarchy.md) — where prompts sit in the run timeline
- [Tour of the Operator UI](../overview/operator-ui-tour.md) — the ACTIVE TESTS sidebar block, which is your prompt-waiting signal
- [Multi-UUT testing](multi-uut-testing.md) — prompts in subprocess-per-site setups
