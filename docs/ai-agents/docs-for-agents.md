# Docs for agents

These docs are installed with TesterKit as plain text files, and an AI assistant reads them with a command or a tool. For example, `testerkit docs show sequences/timeouts` prints the page about timeouts.

An assistant's own knowledge of TesterKit can be older than the version you use. The installed pages belong to that version, and reading them needs no internet connection.

## Shipped docs

The pages are the ones you see under **Documentation** in the [operator screens](../operator-ui/tour.md), in [Markdown](https://commonmark.org/help/), a plain text format. TesterKit's [skills](skills.md) name the pages to read for a task, so that a skill doesn't need its own copy.

You don't have to set anything up. To send an assistant to a page, name it: "Read the TesterKit docs page sequences/timeouts first."

## Commands

List the pages of one topic:

```text
$ testerkit docs list limits
limits/bands
limits/change-a-limit
limits/comparators
...
```

Without a topic, the command lists every page. Print one:

```text
$ testerkit docs show sequences/timeouts
# Timeouts

A timeout is the longest time a [step](steps.md) may take, such as 10 seconds for a voltage reading. A step that takes longer is interrupted and ends as `errored`.
...
```

An assistant without a terminal reads the same text with a tool of the [MCP server](mcp-server.md):

```text
testerkit_project(action="read", path="docs:sequences/timeouts")
```

There is no search command. The assistant picks a page from the list by its name.

## Page addresses

The address of a page is its topic and its name, as in `sequences/timeouts`. In the operator screens, it is the part of the browser's address after `/docs/`. You may add the ending `.md`. Many topics start with a page `index`, as in `limits/index`. `testerkit docs list` shows the exact names.

A link in a page is relative to that page: `steps.md` in `sequences/timeouts` is `sequences/steps`, and `../runs/runs.md` is `runs/runs`.

An address from before a page was moved shows the page at its new address. An address that doesn't exist is an error. The command then lists the topics, which it calls sections, here shortened:

```text
Error: Unknown doc path 'sequences/timeout'. Available sections: ..., tests, limits, sequences, parts, stations, ...
```

## Related pages

- [Skills](skills.md): instructions for a task, which point to these pages.
- [Command line](../reference/cli.md): the other commands.
- [MCP server](mcp-server.md): the tools for assistants.
