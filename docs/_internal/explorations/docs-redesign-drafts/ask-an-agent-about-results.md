# Ask an agent about results

An AI agent such as Claude Code, Codex, Copilot or Cursor can read your results and answer in plain words. It's quickest for questions that would take you several screens: "why did this unit fail, and have others failed the same way?"

The agent asks TesterKit through its tools. TesterKit itself never calls an AI. Connect your agent first: [AI agents](../connect-other-tools/ai-agents.md).

> **What the agent reads goes to the company that runs it.** That includes serial numbers and readings. Check that you may send them.

## Ask why a unit failed

> Why did run 96d27cb9-71e1 fail?

For a reading outside its limits, the agent uses the tool `testerkit_diagnose`. It compares the reading with the same unit's other runs, with other units and with other benches. This is what the agent gets back:

```text
ripple: PB-0003 read 50.2 mV on a bench with no station name [failed], limit <= 50 mV
Not enough data to know the cause yet. No other unit was measured on another bench to compare with.
Causes:
- unit: possible
- contact: possible
- bench: possible
- batch: possible
- design: possible
- limit_or_test: possible
Next checks:
1. Reseat PB-0003 and retest it on this bench. Tells a contact problem at this one reading from a failure that repeats.
2. Retest PB-0003 on another bench. Tells the bench from the unit: a failure that moves with the unit is not the bench.
```

It names a likely cause only when the readings support one. Here they don't, because all runs came from one bench, so it says what to try next. An agent that gives you a firm cause from this answer is guessing.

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
- **A failure isn't always about the unit.** Ask whether the step failed or errored.
- **Repairs aren't recorded,** so neither the agent nor TesterKit knows that you changed a capacitor between two runs. Tell it.

## Good to know

- **The numbers are the screens' numbers,** with the same [rules and limits](yield-and-metrics.md).
- **An agent can also start runs,** on real instruments too. Reading results never does. [AI agents](../connect-other-tools/ai-agents.md) says how to keep the two apart.
- **An agent with a terminal** can use the same commands as you: `testerkit runs`, `show` and `metrics`.

WAITS: issue 24. The step list that agents read doesn't hold the reason for an error. Until it does, ask the agent to look at the run's page, or paste the pytest output.
