'use strict';
// AI assistants and TesterKit's tools. Copilot takes them from this extension; the others keep their
// own lists, which `testerkit setup` writes.
const fs = require('fs');
const os = require('os');
const path = require('path');
const vscode = require('vscode');
const setup = require('./setup');

const read = (...at) => { try { return fs.readFileSync(path.join(...at), 'utf8'); } catch (_) { return ''; } };
const json = (...at) => { try { return JSON.parse(read(...at)) || {}; } catch (_) { return {}; } };
const listed = (settings) => Boolean(settings?.mcpServers?.testerkit);

/** Claude Code keeps a project's servers by folder, which may be one above the project. */
function claudeHas(root) {
  const own = json(os.homedir(), '.claude.json');
  const above = (folder) => { const rest = path.relative(folder, root); return !rest.startsWith('..') && !path.isAbsolute(rest); };
  return listed(json(root, '.mcp.json')) || listed(own) || Object.entries(own.projects || {}).some(([folder, its]) => above(folder) && listed(its));
}

const there = (id) => () => Boolean(vscode.extensions.getExtension(id));
const ASSISTANTS = [
  { label: 'Claude Code', name: 'claude-code', used: there('anthropic.claude-code'), has: claudeHas,
    detail: 'Adds the tools to Claude Code, skills to .claude/skills and a TesterKit section to CLAUDE.md.' },
  { label: 'Cursor', name: 'cursor', used: () => /cursor/i.test(vscode.env.appName),
    has: (root) => listed(json(root, '.cursor', 'mcp.json')) || listed(json(os.homedir(), '.cursor', 'mcp.json')),
    detail: 'Adds the tools to .cursor/mcp.json, skills to .cursor/skills and a TesterKit section to AGENTS.md.' },
  { label: 'Cline', name: 'cline', used: there('saoudrizwan.claude-dev'),
    has: () => listed(json(clineSettings())),
    detail: 'Adds the tools to Cline\'s own settings, for all your projects.' },
  { label: 'Codex', name: 'codex', used: there('openai.chatgpt'),
    has: () => /^\s*\[mcp_servers\.testerkit\]/m.test(read(os.homedir(), '.codex', 'config.toml')),
    detail: 'Adds skills to .agents/skills and a TesterKit section to AGENTS.md. Prints the lines to add to ~/.codex/config.toml.' },
];

function clineSettings() {
  const { CLINE_MCP_SETTINGS_PATH, CLINE_DATA_DIR, CLINE_DIR } = process.env;
  return CLINE_MCP_SETTINGS_PATH
    || path.join(CLINE_DATA_DIR || path.join(CLINE_DIR || path.join(os.homedir(), '.cline'), 'data'), 'settings', 'cline_mcp_settings.json');
}

const isSetUp = (label, root) => ASSISTANTS.find((a) => a.label === label).has(root);

/** The first assistant in this editor that does not have TesterKit's tools. */
const toSetUp = (root) => ASSISTANTS.find((a) => a.used() && !a.has(root));

/** Lets the user pick an assistant, and runs its `testerkit setup` command. */
async function setUp(root, command) {
  const first = toSetUp(root);
  const options = ASSISTANTS.map((a) => ({ ...a, description: a.has(root) ? 'set up' : '' }));
  options.sort((a, b) => (b.name === first?.name) - (a.name === first?.name));
  const got = await vscode.window.showQuickPick(options, { title: 'Give which AI assistant TesterKit\'s tools?', placeHolder: 'They can start runs and change project files' });
  if (got) await setup.runSteps(root, `Set up ${got.label} for this project?`, 'Set Up', [[command, 'setup', got.name]], got.detail);
}

/** TesterKit's tools for Copilot, unless the project lists them itself (`testerkit setup copilot`). */
function copilotServers(root, command, version) {
  if (/"testerkit"\s*:/.test(read(root, '.vscode', 'mcp.json'))) return [];
  const server = new vscode.McpStdioServerDefinition('TesterKit', command, ['mcp', 'serve'],
    { FASTMCP_SHOW_CLI_BANNER: 'false', FASTMCP_CHECK_FOR_UPDATES: 'off' }, version);
  server.cwd = vscode.Uri.file(root);
  return [server];
}

module.exports = { copilotServers, isSetUp, setUp, toSetUp };
