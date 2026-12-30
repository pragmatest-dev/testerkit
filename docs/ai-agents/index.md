# AI agents

An AI agent is an assistant, such as Claude Code, Codex or Cursor, that can run tools as well as write text. TesterKit gives it tools for hardware testing: it can read your results, write tests and settings, and start [runs](../runs/runs.md). A run tests one unit once and saves the results.

You bring the assistant. TesterKit provides tools and commands, and never calls an AI model itself. Everything an assistant does here, you can also do without one.

This is a request, and tool calls that answer it:

```text
You:        Why did unit SN105 fail?

Assistant:  testerkit_runs(action="list", uut_serial_number="SN105", outcome="failed")
            testerkit_history(run_id="d956083c")
```

The first call finds the unit's failed runs. The second returns the reading that failed, its limit, and the same reading of other units. The assistant puts the answer into words.

## Access

An assistant reaches TesterKit in these ways:

- **[MCP server](mcp-server.md):** the tools, such as `testerkit_runs`. MCP, the [Model Context Protocol](https://modelcontextprotocol.io/docs/getting-started/intro), is a standard way to give an assistant tools.
- **[Command line](../reference/cli.md):** an assistant with a terminal can use the commands you use, such as `pytest` and `testerkit runs`.
- **[Skills](skills.md):** instructions that tell the assistant how to do a task with TesterKit, such as setting up a station.
- **[Shipped docs](docs-for-agents.md):** these pages, installed with TesterKit, so the assistant reads the ones for your version.

One command, [`testerkit setup`](connect-an-agent.md), sets an assistant up.

## Reading

An assistant can read:

- **Results:** runs, steps, readings, events, recorded signals and attached files.
- **Metrics,** such as yield and the most frequent failures.
- **Project files:** tests, sequences, stations, parts and the other definitions.
- **The bench:** which instruments answer a scan. This contacts the instruments.

[Ask an agent about results](ask-about-results.md) shows requests and the tools for them.

## Acting

An assistant can also change things:

- **Write project files.** A definition with a misspelled setting is refused and nothing is written. A wrong limit in the right form is accepted, so read the changes before you use them.
- **Start runs.** **A run on real instruments can switch on real outputs,** like a run you start yourself. [Agent runs](agent-runs.md) says how to keep a run on [mocks](../stations/mocks.md), objects that take the place of the drivers and return preset values.
- **Answer prompts,** the questions a run asks the operator.

Keep the project in Git. `git diff` then shows what the assistant changed, and you can undo it.

## Limits on agents

For a run that the assistant starts with its tool `testerkit_run`:

- In a [phase](../profiles/phases.md) with [`require_operator_answers`](../profiles/policies.md#operator-answers), [auto answers](../tests/automatic-answers.md) and answers that the assistant declares as its own are refused. Every phase but `development`, the default, has it unless you turn it off. It can always pass on your answer.
- The run stops when the assistant that started it closes.

**In `development` the assistant can answer by itself and use auto answers, also on real instruments.** On a real bench, turn the policy on there too:

```yaml
# testerkit.yaml (under phases:)
phases:
  development:
    require_operator_answers: true
```

These limits prevent some mistakes. Protect people and equipment in hardware, as for any test.

## Data sent out

TesterKit's tools run on your computer and return their answer to the assistant. The assistant passes what it reads to its model. If that model runs at another company, serial numbers, readings, limits and test code go there. Check that you may send them.

When the MCP server starts, FastMCP, the library it is built on, can ask the Python package index whether a newer FastMCP exists. Set the environment variable `FASTMCP_CHECK_FOR_UPDATES` to `off` to stop that.

## Related pages

- [Connect an agent](connect-an-agent.md): set up your assistant.
- [MCP server](mcp-server.md): the tools and what they are for.
- [Skills](skills.md): the instructions TesterKit ships.
- [Agent runs](agent-runs.md): what happens when an assistant starts a run.
- [Ask an agent about results](ask-about-results.md): find runs, explain a failure, get the yield.
- [Datasheet to tests](datasheet-to-tests.md): from a PDF to a running test.
- [Docs for agents](docs-for-agents.md): how an assistant reads these pages.
