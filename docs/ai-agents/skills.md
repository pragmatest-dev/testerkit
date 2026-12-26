# Skills

A skill is a folder of instructions that an AI assistant reads when a task calls for it. For example, `testerkit-stations` tells it how to describe a bench in a station file. TesterKit ships its skills in the open [Agent Skills](https://agentskills.io/) format.

TesterKit's file formats and commands change between versions. The skills come from the TesterKit you installed. If you don't use an assistant, you don't need them.

## Skill

Each skill has a file `SKILL.md`. It starts with a name and a description, here shortened:

```text
---
name: testerkit-debug
description: Use when a user asks why a run failed, errored, looks wrong, or is missing
---
```

The assistant compares the descriptions with your request, and reads the rest of the file when one fits. You don't have to name the skill. If the assistant doesn't pick it up, ask for it: "Use the testerkit-debug skill."

For details, most skills point to the [shipped docs](docs-for-agents.md) instead of carrying a copy that could be out of date.

## Shipped skills

| Skill | Task |
|---|---|
| `testerkit-tests` | write a test that measures, judges or records a value |
| `testerkit-mocks` | run without hardware |
| `testerkit-stations` | describe a bench, its instruments and their drivers |
| `testerkit-parts` | describe a product: its characteristics, pins and limits |
| `testerkit-profiles` | use other limits or settings for a phase, such as production |
| `testerkit-sites` | test several units at the same time |
| `testerkit-capture` | save a waveform or a file during a test |
| `testerkit-interactive` | ask the operator, or build a live screen |
| `testerkit-data` | read and export results |
| `testerkit-analysis` | get yield, process capability and trends |
| `testerkit-debug` | find out why a run failed |
| `testerkit-datasheets` | turn a datasheet into a definition or tests |

`testerkit-tests` is the general one. It starts with the smallest test that does the job, and adds a station or a part only when the request needs it.

`testerkit-datasheets` is a fixed procedure. When it makes tests, it asks for your approval at each step. When it makes an instrument definition from a datasheet, it doesn't ask. The MCP server's `datasheet-to-test` prompt returns the same text as this skill's test workflow. See [Datasheet to tests](datasheet-to-tests.md).

## Installation

[`testerkit setup`](connect-an-agent.md) copies the skills into the folder where your assistant looks for them, inside the project. For Claude Code that is `.claude/skills/`.

For Cline, the setup copies no skills.

## Project instructions

The setup also writes a section into `CLAUDE.md`, `AGENTS.md` or `.github/copilot-instructions.md`, depending on the assistant. A skill is read when it is needed. This file is read in every conversation, so it holds what always applies: the folders of a project, how a test is written, and the names of the skills and tools.

Write your own rules in the same file, outside the TesterKit section. For example, name the bench that the assistant must leave alone.

## Updates

After you update TesterKit, [run the setup again](connect-an-agent.md#updates) to replace the copies. For instructions of your own, add a skill with another name: the setup leaves it alone.

## Related pages

- [Connect an agent](connect-an-agent.md): the setup for each assistant.
- [Datasheet to tests](datasheet-to-tests.md): one skill, step by step.
- [Docs for agents](docs-for-agents.md): the pages the skills point to.
