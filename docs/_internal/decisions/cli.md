# Command line

**Y261 – Whatever an agent can read through an MCP tool, anyone can read from the command line,**
under the same name: `testerkit_events` is `testerkit events`. A test fails when a tool has no command.
*Why:* the two are equal ways in. An agent working in a terminal missed the failure evidence because
only the MCP server had it, and a person had no way to it at all.

**Y273 – `testerkit validate .` checks the project, the same as `testerkit validate` without a path:**
`testerkit.yaml` and the definition folders, also over MCP and HTTP. YAML files elsewhere, such as in
`.venv` or `old/`, are checked only when their path is given. *Why (owner):* it checks that TesterKit
could work with the project; to check anything else you "have to go out of your way". Not built yet:
#174.
