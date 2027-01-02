'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { afterEach, beforeEach, test } = require('node:test');
const { state, reset } = require('./vscode');
const { copilotServers, copilotSkills, toSetUp, isSetUp } = require('../assistants');

let home;
let root;
const { homedir } = os;
const put = (file, text) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, typeof text === 'string' ? text : JSON.stringify(text)); };

afterEach(() => { os.homedir = homedir; fs.rmSync(home, { recursive: true }); });
beforeEach(() => {
  reset();
  home = fs.mkdtempSync(path.join(os.tmpdir(), 'testerkit-vscode-'));
  root = path.join(home, 'work', 'board');
  fs.mkdirSync(root, { recursive: true });
  os.homedir = () => home;
});

test('only an assistant that is there and has no TesterKit is offered', () => {
  assert.equal(toSetUp(root), undefined);
  state.installed = ['anthropic.claude-code', 'openai.chatgpt'];
  assert.equal(toSetUp(root).label, 'Claude Code');
  put(path.join(root, '.mcp.json'), { mcpServers: { testerkit: {} } });
  assert.equal(toSetUp(root).label, 'Codex');
  put(path.join(home, '.codex', 'config.toml'), '[mcp_servers.testerkit]\ncommand = "testerkit"\n');
  assert.equal(toSetUp(root), undefined);
});

test('Cursor is the editor itself', () => {
  state.app = 'Cursor';
  assert.equal(toSetUp(root).label, 'Cursor');
  put(path.join(root, '.cursor', 'mcp.json'), { mcpServers: { testerkit: {} } });
  assert.equal(toSetUp(root), undefined);
});

test('each assistant is found set up where its own settings are', () => {
  const at = {
    'Claude Code': [path.join(home, '.claude.json'), { projects: { [path.dirname(root)]: { mcpServers: { testerkit: {} } } } }],
    Cline: [path.join(home, '.cline', 'data', 'settings', 'cline_mcp_settings.json'), { mcpServers: { testerkit: {} } }],
  };
  for (const [label, [file, settings]] of Object.entries(at)) {
    assert.ok(!isSetUp(label, root), label);
    put(file, settings);
    assert.ok(isSetUp(label, root), label);
  }
  put(path.join(home, '.claude.json'), { projects: { '/another/project': { mcpServers: { testerkit: {} } } } });
  assert.ok(!isSetUp('Claude Code', root), 'another project\'s setup does not count');
  put(path.join(home, '.claude.json'), 'not json');
  assert.ok(!isSetUp('Claude Code', root));
});

test('Copilot\'s skills are offered where there are none, and renewed where setup wrote them', () => {
  assert.equal(copilotSkills(root), undefined, 'no Copilot');
  state.installed = ['github.copilot-chat'];
  assert.equal(toSetUp(root).label, 'GitHub Copilot');
  assert.equal(copilotSkills(root).there, false);
  put(path.join(root, '.claude', 'skills', 'testerkit-data', 'SKILL.md'), '');
  assert.equal(copilotSkills(root), undefined, 'it reads Claude Code\'s');
  assert.equal(toSetUp(root), undefined);
  put(path.join(root, '.github', 'skills', 'testerkit-data', 'SKILL.md'), '');
  assert.deepEqual([copilotSkills(root).there, copilotSkills(root).args], [true, ['setup', 'copilot', '--no-mcp']]);
  assert.match(copilotSkills(root).about, /\.github\/skills/);
});

test('Copilot gets the project\'s own TesterKit, once', () => {
  const [server] = copilotServers(root, '/env/bin/testerkit', '0.8.0');
  assert.deepEqual([server.command, server.args, server.cwd.fsPath, server.version], ['/env/bin/testerkit', ['mcp', 'serve'], root, '0.8.0']);
  put(path.join(root, '.vscode', 'mcp.json'), '{\n  // from testerkit setup copilot\n  "servers": { "testerkit": { "command": "testerkit" } }\n}');
  assert.deepEqual(copilotServers(root, '/env/bin/testerkit', '0.8.0'), []);
});
