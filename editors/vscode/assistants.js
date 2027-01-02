'use strict';
// AI assistants and TesterKit's tools and skills. Copilot takes the tools from this extension; the others
// keep their own lists. `testerkit setup` writes those, and the skills.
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
/** From VS Code 1.101 on, the extension gives Copilot the tools itself. */
const givesTools = () => Boolean(vscode.lm?.registerMcpServerDefinitionProvider);

/** Copilot reads the skills of the other assistants too. */
const copilotHas = (root) => ['.github', '.claude', '.agents'].some((at) => fs.existsSync(path.join(root, at, 'skills', 'testerkit-data', 'SKILL.md')));
const ASSISTANTS = [
  { label: 'GitHub Copilot', name: 'copilot', get args() { return givesTools() ? ['--no-mcp'] : []; }, used: there('github.copilot-chat'), has: copilotHas,
    detail: 'Teaches Copilot to work with TesterKit.',
    get about() {
      const adds = 'Adds skills to .github/skills and a TesterKit section to .github/copilot-instructions.md and AGENTS.md, which you can commit. ';
      return adds + (givesTools() ? 'The extension already gives Copilot the tools.' : 'Adds the tools to .vscode/mcp.json.');
    } },
  { label: 'Claude Code', name: 'claude-code', used: there('anthropic.claude-code'), has: claudeHas,
    detail: 'Gives Claude Code TesterKit\'s tools, and teaches it when to use them.',
    about: 'Adds skills to .claude/skills, a TesterKit section to CLAUDE.md, and the tools with the `claude` command. Without that command no tools are added: install it, then run the line that the terminal shows.' },
  { label: 'Cursor', name: 'cursor', used: () => /cursor/i.test(vscode.env.appName),
    has: (root) => listed(json(root, '.cursor', 'mcp.json')) || listed(json(os.homedir(), '.cursor', 'mcp.json')),
    detail: 'Gives Cursor TesterKit\'s tools, and teaches it when to use them.',
    about: 'Adds the tools to .cursor/mcp.json, skills to .cursor/skills and a TesterKit section to AGENTS.md.' },
  { label: 'Cline', name: 'cline', used: there('saoudrizwan.claude-dev'),
    has: () => listed(json(clineSettings())),
    detail: 'Gives Cline TesterKit\'s tools, in all your projects.',
    about: 'Adds the tools to Cline\'s own settings, for all your projects.' },
  { label: 'Codex', name: 'codex', used: there('openai.chatgpt'),
    has: () => /^\s*\[mcp_servers\.testerkit\]/m.test(read(os.homedir(), '.codex', 'config.toml')),
    detail: 'Teaches Codex to work with TesterKit, and shows how to add the tools.',
    about: 'Adds skills to .agents/skills and a TesterKit section to AGENTS.md. Prints the lines to add to ~/.codex/config.toml.' },
];

function clineSettings() {
  const { CLINE_MCP_SETTINGS_PATH, CLINE_DATA_DIR, CLINE_DIR } = process.env;
  return CLINE_MCP_SETTINGS_PATH
    || path.join(CLINE_DATA_DIR || path.join(CLINE_DIR || path.join(os.homedir(), '.cline'), 'data'), 'settings', 'cline_mcp_settings.json');
}

const isSetUp = (label, root) => ASSISTANTS.find((a) => a.label === label).has(root);

/** The first assistant in this editor that does not have TesterKit's tools. */
const toSetUp = (root) => ASSISTANTS.find((a) => a.used() && !a.has(root));

/** Lets the user pick an assistant, `{label, about, args}`, with the one of this editor first; undefined when they closed the list. */
async function pick(root, title, ...others) {
  const first = toSetUp(root);
  const options = ASSISTANTS.map((a) => ({ ...a, description: a.has(root) ? 'set up' : '' }));
  options.sort((a, b) => (b.name === first?.name) - (a.name === first?.name));
  const got = await vscode.window.showQuickPick([...options, ...others], { title, placeHolder: 'They can start runs and change project files' });
  return got?.name ? { label: got.label, about: got.about, args: ['setup', got.name, ...(got.args || [])] } : got;
}

/** Sets up the assistant the user picks for an existing project. */
async function setUp(root, command) {
  const got = await pick(root, 'Set up TesterKit for which AI assistant?');
  if (got) await setup.runSteps(root, `Set up ${got.label} for this project?`, 'Set Up', [[command, ...got.args]], got.about);
}

/** The same question for a new project, where the answer can be none: null. */
async function pickForNew(root) {
  const none = { label: 'None', detail: 'You can add one later with Set Up AI Assistant.' };
  const got = await pick(root, 'Set up an AI assistant for the project?', none);
  return got === none ? null : got;
}

/** What an install does about Copilot's skills: renews its own, offers them where there are none. */
function copilotSkills(root) {
  const copilot = ASSISTANTS[0];
  const own = fs.existsSync(path.join(root, '.github', 'skills', 'testerkit-data', 'SKILL.md'));
  if (!own && (!copilot.used() || copilot.has(root))) return undefined;
  return { there: own, args: ['setup', copilot.name, ...copilot.args], about: copilot.about };
}

/** TesterKit's tools for Copilot, unless the project lists them itself (`testerkit setup copilot`). */
function copilotServers(root, command, version) {
  if (/"testerkit"\s*:/.test(read(root, '.vscode', 'mcp.json'))) return [];
  const server = new vscode.McpStdioServerDefinition('TesterKit', command, ['mcp', 'serve'],
    { FASTMCP_SHOW_CLI_BANNER: 'false', FASTMCP_CHECK_FOR_UPDATES: 'off' }, version);
  server.cwd = vscode.Uri.file(root);
  return [server];
}

module.exports = { copilotServers, copilotSkills, isSetUp, pickForNew, setUp, toSetUp };
