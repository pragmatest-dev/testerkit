# Ask an agent about results

An AI agent such as Claude Code, Codex, Copilot or Cursor can read your results and answer in plain words. It's quickest for questions that would take you several screens: "why did this unit fail, and have others failed the same way?"

The agent asks TesterKit through its tools. TesterKit itself never calls an AI. Connect your agent first: [AI agents](../connect-other-tools/ai-agents.md).

> **What the agent reads goes to the company that runs it.** That includes serial numbers and readings. Check that you may send them.

> **Draft note, remove before publishing.** Checked on main `e48fa091`, run 2026-12-23. Outputs are trimmed to the lines that matter. The tools were called by a script. No real assistant was used.

## Ask why a unit failed

> Why did run 31c34035-959e fail?

For a reading outside its limits, the agent uses the tool `testerkit_diagnose`. It gathers every reading like this one: the same unit's other runs, other units and other benches. The agent gets them as a table, with this summary:

```text
ripple: PB-0003 read 50.2 mV [failed], limit <= 50 mV
9 other units measured at these conditions and read 32 to 37 mV; 0 failed. This unit has 2 other readings here.
Strongest patterns, with how often chance looks as strong:
- uut_serial_number: PB-0003 50.1 mV (3), B 37 mV (1), PB-0001 32 mV (1), ... Chance 2.0%
- run order: low 41.025 mV (4), middle 35.64 mV (5), high 33.25 mV (4). Chance 64.2%
Never recorded: uut_lot_number, uut_revision, fixture_serial_number.
```

**It names no cause.** It shows what changed together with the reading. Here that is the unit: PB-0003 reads about 50 mV each time and the others 32 to 37. The order of the runs explains nothing, because chance gives a pattern as strong 64 times in 100.

The agent draws the conclusion, and a test confirms it. Everything here came from one bench, so measure PB-0003 on another bench, or seat it again. An agent that calls the cause certain before that is guessing.

## Other things to ask

| Ask | The agent uses |
|---|---|
| "Which runs failed today, and at which step?" | `testerkit_runs`, `testerkit_steps` |
| "What was the first-pass yield of PB-100 this month, in production?" | `testerkit_metrics` |
| "Which reading has the least room to its limits?" | `testerkit_metrics` |
| "How does v_out change with load? Is it drifting?" | `testerkit_measurement_identities` to find the reading, then `testerkit_input_set_cells` and `testerkit_input_set_days` |
| "Show me the units behind that worst condition." | `testerkit_input_set_values` |
| "Open that run for me." | `testerkit_open`, which gives a link to the screen |

You don't have to name the tools. Naming the part, the phase and the dates helps more, because each number [depends on them](yield-and-metrics.md#before-you-report-a-number).

## Check the answer

- **Ask for the run IDs,** and open one or two of them. The [run's page](find-and-read-a-run.md) is the record. The agent's words aren't.
- **Ask what was counted.** "80%" of 10 boards and of 1,000 boards are different news.
- **A failure isn't always about the unit.** Ask whether the step failed or errored. The agent also gets the reason for an error, such as `TimeoutError: no reply from the DMM`.
- **Repairs aren't recorded,** so neither the agent nor TesterKit knows that you changed a capacitor between two runs. Tell it.

## Good to know

- **The numbers are the screens' numbers,** with the same [rules and limits](yield-and-metrics.md).
- **An agent can also start runs,** on real instruments too. Reading results never does. [AI agents](../connect-other-tools/ai-agents.md) says how to keep the two apart.
- **An agent with a terminal** can use the same commands as you: `testerkit runs`, `show` and `metrics`.
