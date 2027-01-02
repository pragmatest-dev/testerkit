'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { afterEach, beforeEach, test } = require('node:test');
const { state, reset } = require('./vscode');
const { pickForNew } = require('../assistants');
const { NEEDS, create, inside, install, installSteps, older, runSteps, showTests, stateOf } = require('../setup');

const PACKAGE = 'testerkit>=' + NEEDS;
const SYSTEM = { python: '/usr/bin/python3', own: false };
const CONDA = { python: '/opt/conda/envs/bench/bin/python', own: true };
let root;
let own;

afterEach(() => fs.rmSync(root, { recursive: true }));
beforeEach(() => {
  reset();
  root = fs.mkdtempSync(path.join(os.tmpdir(), 'testerkit-vscode-'));
  own = inside(path.join(root, '.venv'), 'python');
});
const makeEnv = () => { fs.mkdirSync(path.dirname(own), { recursive: true }); fs.writeFileSync(own, ''); };

test('versions compare as numbers', () => {
  assert.ok(older('0.9.0', '0.10.0'));
  assert.ok(!older('0.10.0', '0.9.9'));
  assert.ok(!older('1', '1.0.0'));
});

test('missing, old, ready, and a source checkout as it is', () => {
  assert.equal(stateOf(null), 'missing');
  assert.equal(stateOf({ python: 'p' }), 'missing');
  assert.equal(stateOf({ version: '0.7.2' }), 'old');
  assert.equal(stateOf({ version: '0.7.2', source: true }), 'ready');
  assert.equal(stateOf({ version: NEEDS }), 'ready');
});

test('the system\'s Python is never installed into', () => {
  assert.deepEqual(installSteps(root, SYSTEM, undefined), [
    ['/usr/bin/python3', '-m', 'venv', path.join(root, '.venv')],
    [own, '-m', 'pip', 'install', '--upgrade', PACKAGE],
  ]);
  assert.deepEqual(installSteps(root, SYSTEM, 'uv'), [
    ['uv', 'venv', path.join(root, '.venv')], ['uv', 'pip', 'install', '--python', own, PACKAGE],
  ]);
});

test('an environment that is there is used', () => {
  makeEnv();
  assert.deepEqual(installSteps(root, { python: own, own: true }, undefined), [[own, '-m', 'pip', 'install', '--upgrade', PACKAGE]]);
  assert.deepEqual(installSteps(root, CONDA, undefined), [[CONDA.python, '-m', 'pip', 'install', '--upgrade', PACKAGE]]);
});

test('a uv project gets a dependency, but not when its Python is another environment\'s', () => {
  fs.writeFileSync(path.join(root, 'uv.lock'), '');
  assert.deepEqual(installSteps(root, SYSTEM, 'uv'), [['uv', 'add', PACKAGE]]);
  assert.deepEqual(installSteps(root, CONDA, 'uv'), [['uv', 'pip', 'install', '--python', CONDA.python, PACKAGE]]);
});

test('a Python chosen in the settings is the one installed into', () => {
  fs.writeFileSync(path.join(root, 'uv.lock'), '');
  state.settings.python = '/chosen/python';
  const found = { python: '/chosen/python', own: false };
  assert.deepEqual(installSteps(root, found, 'uv'), [['uv', 'pip', 'install', '--python', '/chosen/python', PACKAGE]]);
});

test('no Python: uv brings one, else there is nothing to run', () => {
  assert.equal(installSteps(root, null, undefined), null);
  assert.equal(installSteps(root, null, 'uv')[0][1], 'venv');
});

test('uv updates a version that would do', () => {
  makeEnv();
  const found = { python: own, own: true, version: '0.8.0' };
  assert.deepEqual(installSteps(root, found, 'uv'), [['uv', 'pip', 'install', '--python', own, '--upgrade-package', 'testerkit', PACKAGE]]);
  fs.writeFileSync(path.join(root, 'uv.lock'), '[[package]]\nname = "pyvisa"\n');
  assert.equal(installSteps(root, found, 'uv')[0][1], 'pip', 'installed by hand');
  fs.appendFileSync(path.join(root, 'uv.lock'), '[[package]]\nname = "testerkit"\n');
  assert.deepEqual(installSteps(root, found, 'uv'), [['uv', 'sync', '--inexact', '--upgrade-package', 'testerkit']], 'the project\'s own limit stays');
  assert.deepEqual(installSteps(root, { ...found, version: '0.7.2' }, 'uv'), [['uv', 'add', PACKAGE]]);
});

test('a TesterKit that other projects share is not moved into an empty environment', async () => {
  const cp = require('node:child_process');
  const { execFile } = cp;
  cp.execFile = (file, args, options, done) => done(null, JSON.stringify({ python: '/usr/bin/python3', own: false, version: '0.8.0' }));
  try {
    assert.equal(await install(root), false);
  } finally { cp.execFile = execFile; }
  assert.equal(state.tasks.length, 0);
  assert.match(state.shown[0].text, /installed in \/usr\/bin\/python3/);
});

test('a second button runs its own steps after the others', async () => {
  const more = { button: 'Install with Copilot Skills', about: 'Adds skills.', steps: [['testerkit', 'setup', 'copilot', '--no-mcp']] };
  let released = 0;
  const ran = async (answer) => {
    state.answers = [answer];
    state.tasks = [];
    const done = runSteps(root, 'Install?', 'Install', [['uv', 'pip']], '', more, () => { released += 1; });
    for (let i = 0; i < 2; i++) {
      await new Promise(setImmediate);
      const task = state.tasks[i];
      if (task) state.ended.fire({ execution: { task }, exitCode: 0 });
    }
    return [await done, state.tasks.map((t) => t.definition.step)];
  };
  assert.deepEqual(await ran('Install'), [true, ['uv pip']]);
  assert.deepEqual(await ran('Install with Copilot Skills'), [true, ['uv pip', 'testerkit setup copilot --no-mcp']]);
  assert.equal(released, 2);
  assert.deepEqual(await ran(undefined), [false, []]);
  assert.equal(released, 2, 'nothing is stopped before the user agrees');
  const { buttons, options } = state.shown[0];
  assert.deepEqual(buttons, ['Install', more.button]);
  assert.match(options.detail, /uv pip\n\nInstall with Copilot Skills also runs:\n\ntesterkit setup copilot --no-mcp\n\nAdds skills\./);
});

test('a new project is blank unless told otherwise, and asks for the assistant', async () => {
  const cp = require('node:child_process');
  const { execFile } = cp;
  const { homedir } = os;
  os.homedir = () => root;
  makeEnv();
  cp.execFile = (file, args, options, done) => done(null, JSON.stringify({ python: own, own: true, version: NEEDS }));
  const command = path.join(path.dirname(own), path.basename(own).replace('python', 'testerkit'));
  const created = async (...answers) => {
    Object.assign(state, { answers, tasks: [], shown: [] });
    let done = false;
    const creating = create(root, () => pickForNew(root)).finally(() => { done = true; });
    while (!done) {
      await new Promise(setImmediate);
      const task = state.tasks.at(-1);
      if (task && !task.ended) { task.ended = true; state.ended.fire({ execution: { task }, exitCode: 0 }); }
    }
    await creating;
    return state.tasks.map((t) => t.definition.step.replace(command, 'testerkit'));
  };
  const nth = (n) => (items) => items[n];
  const named = (label) => (items) => items.find((item) => item.label === label);
  try {
    assert.deepEqual(await created(nth(0), named('None'), 'Create'), ['testerkit init --no-input --no-ai']);
    assert.deepEqual(state.shown[2].options.detail.split('\n\n')[0], 'Adds the project\'s files.');
    assert.deepEqual(await created(nth(0), nth(0), 'Create'), ['testerkit init --no-input --no-ai', 'testerkit setup copilot --no-mcp'], 'Copilot is first, also before someone signs in to it');
    assert.match(state.shown[2].options.detail, /\n\nGitHub Copilot: Adds skills/);
    assert.deepEqual(await created(named('Bench'), named('Claude Code'), 'Create'), ['testerkit init --tier bench --no-input --no-ai', 'testerkit setup claude-code']);
    assert.match(state.shown[2].options.detail, /with an example test/);
    state.installed = ['anthropic.claude-code'];
    assert.deepEqual(await created(nth(0), nth(0), 'Create'), ['testerkit init --no-input --no-ai', 'testerkit setup claude-code'], 'the one of this editor is first');
    state.settings.python = '/shared/python';
    cp.execFile = (file, args, options, done) => done(null, JSON.stringify({ python: '/shared/python', own: false }));
    await created(nth(0), named('None'), undefined);
    assert.match(state.shown[2].options.detail, /^Installs TesterKit in the Python you chose, \/shared\/python, and adds/);
    assert.deepEqual(await created(nth(0), undefined), [], 'a closed list creates nothing');
    assert.equal(state.shown.length, 2);
  } finally { cp.execFile = execFile; os.homedir = homedir; }
});

test('the Testing view lists a project\'s tests without a word from the user', async () => {
  const folder = { uri: { fsPath: root } };
  await showTests(folder);
  assert.deepEqual(state.settings, {}, 'no Python extension, no tests folder');
  state.installed = ['ms-python.python'];
  await showTests(folder);
  assert.deepEqual(state.settings, {}, 'no tests folder');
  fs.mkdirSync(path.join(root, 'tests'));
  await showTests(folder);
  assert.deepEqual(state.settings, { pytestArgs: ['tests'], pytestEnabled: true });
  assert.equal(state.shown.length, 1);
  await showTests(folder);
  assert.equal(state.shown.length, 1, 'said once');
});

test('what someone chose for the Testing view stays', async () => {
  state.installed = ['ms-python.python'];
  fs.mkdirSync(path.join(root, 'tests'));
  for (const chosen of [{ pytestEnabled: false }, { unittestEnabled: true }]) {
    state.settings = { ...chosen };
    await showTests({ uri: { fsPath: root } });
    assert.deepEqual(state.settings, chosen);
  }
  state.settings = { pytestArgs: ['bench'] };
  await showTests({ uri: { fsPath: root } });
  assert.deepEqual(state.settings, { pytestArgs: ['bench'], pytestEnabled: true });
});

test('every text that names the TesterKit the extension needs names the same one', () => {
  for (const [file, before, after] of [
    ['package.json', 'extension, which needs ', ' or newer'],
    ['README.md', 'older than ', ''],
    ['../../docs/integrations/vs-code.md', 'extension needs TesterKit ', ' or later'],
  ]) {
    const text = fs.readFileSync(path.join(__dirname, '..', file), 'utf8');
    assert.ok(text.includes(before + NEEDS + after), `${file} does not say "${before}${NEEDS}${after}"`);
  }
});
