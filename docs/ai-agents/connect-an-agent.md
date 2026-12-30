# Connect an agent

At the end, your AI assistant can use TesterKit's [tools](mcp-server.md) and knows its [skills](skills.md). You need the assistant, a TesterKit [project](../configuration/projects.md), and a terminal in the project folder.

## Setup command

See first what the command would do. `--print-only` changes nothing:

```bash
testerkit setup claude-code --print-only
```

The output, shortened, with `<path>` for the folder TesterKit is installed in:

```text
`testerkit setup claude-code` would do three things:

1. Register the MCP server via the Claude CLI:
   $ claude mcp add testerkit -- <path>/testerkit mcp serve
2. Copy 12 Agent Skill dir(s) to .claude/skills/:
     testerkit-analysis/
     ...
3. Create CLAUDE.md
   (TesterKit context the agent reads on every conversation in this project.)
```

Then run it:

```text
$ testerkit setup claude-code
✓ Registered TesterKit MCP server
✓ Copied Agent Skills to .claude/skills/ (12 dirs)
✓ Created CLAUDE.md
```

For another assistant, use its name: `claude-desktop`, `copilot`, `cursor`, `codex` or `cline`.

## Written files

| Name | Tools registered in | Skills copied to | Instructions in |
|---|---|---|---|
| `claude-code` | Claude Code's own settings, through its `claude` command | `.claude/skills/` | `CLAUDE.md` |
| `copilot` | `.vscode/mcp.json` | `.github/skills/` | `.github/copilot-instructions.md`, `AGENTS.md` |
| `cursor` | `.cursor/mcp.json` | `.cursor/skills/` | `AGENTS.md` |
| `codex` | nothing | `.agents/skills/` | `AGENTS.md` |
| `cline` | `~/.cline/data/settings/cline_mcp_settings.json`, for all projects | none | none |
| `claude-desktop` | `testerkit.mcpb`, a file you double-click to install | inside that file | none |

- **Your own text stays.** In a `CLAUDE.md` or `AGENTS.md` that exists, the command changes only the part between `<!-- testerkit:start -->` and `<!-- testerkit:end -->`, and adds that part if it is missing. Other servers in a settings file stay too.
- **For `codex`, the tools aren't registered until you add the printed lines** to `~/.codex/config.toml`.
- **Without the `claude` command,** the setup prints the line to run yourself.
- **`copilot` writes the command as `testerkit`,** without its folder. VS Code has to find it on the `PATH`. The others write the full path. With the [TesterKit extension](../integrations/vs-code.md), which gives Copilot the tools itself, use `testerkit setup copilot --no-mcp`.
- **`claude-desktop --legacy`** writes to Claude Desktop's settings file instead of building `testerkit.mcpb`.

## Check

Restart the assistant in the project folder, and ask:

```text
Use TesterKit to list the sequences of this project.
```

The assistant should call `testerkit_project` and name the files in `sequences/`. If the project has none, the list is empty; the call itself shows that the connection works. In Claude Code, `claude mcp list` also shows [whether the server connects](https://code.claude.com/docs/en/mcp#managing-your-servers).

You don't need to start anything else: the assistant starts the server itself.

**Claude Desktop isn't started from a folder,** and the setup doesn't tell it which project to use. Name the project's full path in your request: "Use TesterKit to list the sequences of the project in `<project>`." The assistant passes it on with each call. To compare a part with your stations, [run `testerkit match`](../stations/check-a-match.md) in the project folder yourself, because the tool [finds instrument definitions only in its start folder](mcp-server.md#server).

## Updates

Run the same setup command again after you update TesterKit, so that the skills and instructions match the new version. **It overwrites the copied `testerkit-` skills,** so keep your own instructions outside them.

If you move or recreate the Python environment, the registered path is wrong. Run the setup again. Claude Code refuses a name it already has, and the setup then prints `Could not add via claude CLI`. After an update in the same place, ignore that. After a move, run `claude mcp remove testerkit` first.

## Related pages

- [Skills](skills.md): what each one is for.
- [MCP server](mcp-server.md): the tools the assistant now has.
- [Agent runs](agent-runs.md): read this before the assistant starts a run on real instruments.
