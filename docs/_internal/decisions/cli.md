# Command line

**Y261 – Whatever an agent can read through an MCP tool, anyone can read from the command line,**
under the same name: `testerkit_events` is `testerkit events`. A test fails when a tool has no command.
*Why:* the two are equal ways in. An agent working in a terminal missed the failure evidence because
only the MCP server had it, and a person had no way to it at all. Being built on `feat/cli-reads`.
