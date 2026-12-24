# AI agents

You use an AI assistant such as Claude Code, Codex or Cursor, and you want it to write tests, start runs and explain failures. TesterKit gives it two ways in: its own set of tools, and the command line. TesterKit itself never calls an AI model. You bring the assistant, and nothing here needs one.

> **Draft note, remove before publishing.** Tried on 0.7.2 (main `87c5dabd`), 2026-12-23, with a test client that calls the same tools an assistant does, on simulated instruments. No real assistant was used. The calls that start a run and read results were tried again on main `4cdfcd39`.

## Connect it

In your project folder:

```bash
testerkit setup claude-code
```

The other names are `claude-desktop`, `codex`, `copilot`, `cursor` and `cline`. Add `--print-only` to see first what it would do. For Claude Code:

1. It registers TesterKit's tools with the assistant, over [MCP](https://modelcontextprotocol.io/docs/getting-started/intro), the usual way to give an assistant tools. The assistant then starts `testerkit mcp serve` itself.
2. It copies twelve short guides, called skills, that teach the assistant how TesterKit works.
3. It writes a `CLAUDE.md` with the basics. Some other assistants read `AGENTS.md` instead.

You don't need `testerkit serve` for this.

## Two ways in

| | MCP tools | Command line |
|---|---|---|
| Who can use it | Assistants that support MCP | Assistants that can use a terminal |
| Start a run | `testerkit_run` | `pytest` |
| Read results | `testerkit_runs`, `testerkit_diagnose` | `testerkit runs`, `testerkit show`, `testerkit metrics` |
| Check files | `testerkit_project`, action `validate` | `testerkit validate` |
| Answer a prompt | `testerkit_dialogs` | `testerkit dialogs list`, `testerkit dialogs answer` |
| Look things up | `testerkit_project`, action `read`, path `docs:<page>` | `testerkit docs list`, `testerkit schema` |

An assistant with a terminal has both. Results are the same either way.

## A failed unit, for example

Ask: "Why did PB-0002 fail?" The assistant finds the run and puts TesterKit's answer into words. See [Ask why a unit failed](../analyze-results/ask-an-agent-about-results.md#ask-why-a-unit-failed).

You can also let it try an idea without changing your files. It can send a sequence or a profile along with the run instead of saving it.

## What it can touch

> **It can start real runs.** That switches on your supplies, like a run you start yourself. TesterKit marks `testerkit_run` as a tool that needs your approval, and most assistants then ask. Keep it that way, and read what it asks. A `pytest` command in the terminal has no such mark.

| It can | The limit |
|---|---|
| Start runs on real instruments | It can't use auto-confirm there. The run doesn't start |
| Answer prompts | Its own answer is accepted only with mock instruments. On real ones it has to pass on yours |
| Change tests, limits and stations | Mistakes in the form of a file are refused. A wrong limit is not a mistake in form |

These limits are there to prevent accidents. They are **not a safety barrier**: an assistant with a terminal can type any command you can. Only hardware can keep people safe.

To let it work freely, use a PC with no instruments connected, and mocks:

```bash
pytest --mock-instruments
```

## What leaves your PC

TesterKit sends nothing. **The assistant does.** What it reads, such as serial numbers, readings, limits and test code, goes to the company that runs the model. Check that your customer and your company allow it.

## Good to know

- **Put the project in Git first.** You can then see every change with `git diff` and undo it. Look hardest at limits.
- **Its runs are saved like yours.** Nothing on the run says that an assistant started it.
- **Stay near the bench until its run has ended.** Closing the assistant doesn't stop a run. One that waits at a prompt waits on, with the supply on. `testerkit dialogs list` shows it.
- **"Running" is not "started".** If a run is refused, the reason comes with the next question about its status.
- **Ask it to show its evidence:** the run id and the readings, not only a conclusion.

See also [Ask an agent about results](../analyze-results/ask-an-agent-about-results.md).

WAITS: Y238 (decided, not built). When the assistant that started a run is gone, the run will stop as after Ctrl-C: terminated, with its cleanup. "Closing the assistant doesn't stop a run" then changes to that, and `testerkit stop <run>` is added to the table of two ways in.
