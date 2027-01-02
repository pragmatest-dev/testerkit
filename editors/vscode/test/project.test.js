'use strict';
const assert = require('node:assert/strict');
const { execFileSync } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const vm = require('node:vm');
const { afterEach, beforeEach, test } = require('node:test');
const { state, reset, window, debug } = require('./vscode');
const { Project, activate, failedSteps, stepLines } = require('../extension');
const setup = require('../setup');

let project;
let root;
let details;
let runs;

const step = (step_path, outcome, more) => ({
  step_path, step_name: step_path, step_section: 'main', step_retry: 0, outcome, measurements: [], instruments: [], started_at: 't', ended_at: 't', ...more,
});
const left = (name) => step(name, 'skipped', { message: 'not selected (narrowed by sequences/rail.yaml::a)' });
/** The next run, newest first as TesterKit lists them. */
function ran(unit, outcome, steps, more) {
  const run = { run_id: String(runs.length), uut_serial_number: unit, sequence_id: 'rail', outcome, started_at: 't', ended_at: 't', ...more };
  runs.unshift(run);
  details[run.run_id] = { steps };
}
const attention = async () => (await project.findFailing()).map((r) => r.uut_serial_number);

afterEach(() => fs.rmSync(root, { recursive: true }));
beforeEach(() => {
  reset();
  runs = [];
  details = {};
  root = fs.mkdtempSync(path.join(os.tmpdir(), 'testerkit-vscode-'));
  fs.writeFileSync(path.join(root, 'testerkit.yaml'), 'name: board\ndefault_profile: dev  # daily\ndefault_station: "bench"\nmock_instruments: true\n');
  project = new Project(root, { asAbsolutePath: (p) => p, workspaceState: { get: (_, d) => d, update() {} } });
  project.readDefaults();
  project.lists = { profile: [{ id: 'dev', config: { sequence: 'rail' } }] };
  project.python = async () => '/env/bin/python';
  project.detail = async (run) => { project.details.set(run.run_id, details[run.run_id]); return details[run.run_id]; };
  project.call = async () => ({ runs: [...runs] });
  project.readGit = async () => ({ remote: '', folder: path.join(root, 'git') });  // Starts no process.
});

const checkOut = (head) => { fs.mkdirSync(path.join(root, 'git'), { recursive: true }); fs.writeFileSync(path.join(root, 'git', 'HEAD'), head + '\n'); };
const named = (line) => { fs.writeFileSync(path.join(root, 'testerkit.yaml'), line + '\n'); project.readDefaults(); };
/** What stands beside the steps of `rail`. */
async function marks(...names) {
  const text = ['steps:', ...names.map((n) => `  - {name: ${n}, test: t.py::t}`)].join('\n');
  const shown = [];
  await project.mark({
    document: { uri: { fsPath: path.join(root, 'sequences', 'rail.yaml') }, getText: () => text, lineCount: names.length + 1, lineAt: (line) => ({ range: line }) },
    setDecorations: (_, ranges) => { for (const r of ranges) shown[r.range - 1] = r.renderOptions.after.contentText; },
  });
  return shown;
}

test('only the runs of this project are asked for, before the limit', async () => {
  const asked = [];
  project.call = async (tool, args) => { asked.push(args); return { runs: [] }; };
  await project.poll();
  project.readGit = async () => ({ remote: 'git@host:acme/board.git', folder: '' });
  project.git = null;
  await project.poll();
  named('default_station: bench');
  await project.poll();
  const list = { action: 'list', limit: 100 };
  assert.deepEqual(asked, [
    { ...list, project_name: 'board' },
    { ...list, project_name: 'board', git_remote: 'git@host:acme/board.git' },
    { ...list, git_remote: 'git@host:acme/board.git' },
  ]);
  assert.equal(project.tree.view.message, undefined);
});

test('a project that nothing tells from others shows every run, and says so', async () => {
  named('default_station: bench');
  await project.poll();
  assert.match(project.tree.view.message, /every project/);
  named('name: board');
  await project.poll();
  assert.equal(project.tree.view.message, undefined);
});

test('the failures that come with a new project name are not announced', async () => {
  await project.poll();
  ran('OLD', 'failed', [step('a', 'failed')]);
  named('name: other');
  await project.poll();
  assert.deepEqual(state.shown, []);
  ran('NEW', 'failed', [step('a', 'failed')]);
  await project.poll();
  assert.match(state.shown[0].text, /^NEW failed/);
});

test('of two readings that overlap, the newer one stays', async () => {
  const answers = [];
  project.validate = () => new Promise((resolve) => answers.push(resolve));
  const wait = () => new Promise(setImmediate);
  const both = Promise.all([project.refresh(), project.refresh()]);
  await wait();
  project.refresh();
  await wait();
  assert.equal(answers.length, 1, 'one at a time');
  answers[0]({ files: [{ file: 'a.yaml', errors: ['old'] }] });
  while (answers.length < 2) await wait();
  answers[1]({ files: [] });
  await both;
  assert.deepEqual(project.problems, []);
  assert.equal(answers.length, 2, 'however many changes came meanwhile');
});

test('a changed file does not start a closed project', async () => {
  let asked = 0;
  project.validate = async () => { asked += 1; return { files: [] }; };
  await project.refresh();
  project.bar.hide = () => {};
  project.close();
  await project.refresh();
  assert.equal(asked, 1);
});

test('an answer that comes after the project was closed changes nothing', async () => {
  let fail;
  project.validate = () => new Promise((_, reject) => { fail = reject; });
  const reading = project.refresh();
  await new Promise(setImmediate);
  project.bar.hide = () => {};
  project.close();
  fail(new Error('TesterKit is being updated'));
  await reading;
  assert.ok(!project.unavailable);
});

test('a deleted project file leaves the project its name', async () => {
  const asked = [];
  project.call = async (tool, args) => { asked.push(args.project_name); return { runs: [] }; };
  await project.poll();
  fs.rmSync(path.join(root, 'testerkit.yaml'));
  await assert.rejects(project.refresh());
  await project.poll();
  assert.deepEqual(asked, ['board', 'board']);
});

test('the failures of another results folder are not announced, also before the change is noticed', async () => {
  await project.poll();
  ran('OLD', 'failed', [step('a', 'failed')]);
  const file = path.join(root, 'testerkit.yaml');
  fs.writeFileSync(file, 'name: board\ndata_dir: ../shared\n');
  fs.utimesSync(file, 1, 1);
  await project.poll();
  assert.deepEqual(state.shown, []);
});

test('worktrees of a repository have its address and their own branch', async () => {
  const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.startsWith('GIT_')));
  const git = (...args) => execFileSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@example.com', ...args], { cwd: root, env, stdio: 'ignore' });
  delete project.readGit;  // The real one.
  await project.poll();
  const before = project.git.again;
  const read = async (folder) => {
    const there = new Project(folder, { asAbsolutePath: (p) => p, workspaceState: { get: (_, d) => d } });
    there.git = await there.readGit();
    return [there.git.remote, there.branch()];
  };
  assert.deepEqual(await read(root), ['', null], 'no repository');
  git('init', '-b', 'main');
  git('commit', '--allow-empty', '-m', 'x');
  git('remote', 'add', 'origin', 'git@host:acme/board.git');
  git('worktree', 'add', 'other', '-b', 'bench/new');
  git('worktree', 'add', '--detach', 'loose');
  process.env.GIT_DIR = '/nowhere';
  try {
    assert.deepEqual(await Promise.all(['', 'other', 'loose'].map((f) => read(path.join(root, f)))),
      ['main', 'bench/new', ''].map((branch) => ['git@host:acme/board.git', branch]));
  } finally { delete process.env.GIT_DIR; }
  const asked = [];
  project.call = async (tool, args) => { asked.push(args.git_remote); return { runs: [] }; };
  assert.ok(before < Infinity, 'without a repository, git is asked again later');
  project.git.again = 0;
  await project.poll();
  git('remote', 'set-url', 'origin', 'https://host/acme/new.git');
  fs.utimesSync(path.join(root, '.git', 'config'), 1, 1);  // Two writes can fall into one tick of the clock.
  await project.poll();
  assert.deepEqual(asked, ['git@host:acme/board.git', 'https://host/acme/new.git'], 'a new address is noticed');
});

test('the project name is read as YAML has it', () => {
  const name = (text) => { named('name: ' + text); return project.defaults.name; };
  assert.deepEqual(
    ['board  # the big one', '"R&D #2"', "'Bob''s board'", "Bob's board", 'R#2', '"a \\"b\\""', '"caf\\u00e9"', '# none', ''].map(name),
    ['board', 'R&D #2', "Bob's board", "Bob's board", 'R#2', 'a "b"', 'caf\u00e9', '', ''],
  );
  for (const line of ['\uFEFFname: board', 'name : board', '"name": board']) {
    named(line);
    assert.equal(project.defaults.name, 'board', line);
  }
});

test('a result from another branch names the branch', async () => {
  ran('A', 'passed', [step('a', 'passed'), step('b', 'passed')], { git_branch: 'new-bench' });
  ran('B', 'passed', [step('b', 'passed')], { git_branch: null });
  checkOut('ref: refs/heads/main');
  await project.poll();
  assert.match((await marks('a', 'b'))[0], /^passed on new-bench · A/);
  assert.match((await marks('a', 'b'))[1], /^passed · B/, 'a run that saved no branch claims none');
  project.validate = async () => ({ files: [] });
  const redrawing = project.refresh();
  assert.match((await marks('a'))[0], /^passed on new-bench · A/, 'also while the project is read again');
  await redrawing;
  let drawn = 0;
  project.markAll = () => { drawn += 1; };
  checkOut('ref: refs/heads/new-bench');
  await project.poll();
  assert.equal(drawn, 1, 'a switch of branches draws the marks again');
  assert.match((await marks('a'))[0], /^passed · A/);
  runs[1].git_branch = 'heads/new-bench';  // What git calls it when a tag has the same name.
  assert.match((await marks('a'))[0], /^passed · A/);
  checkOut('0123456789abcdef');
  assert.match((await marks('a'))[0], /^passed on new-bench · A/, 'no branch is checked out');
  fs.rmSync(path.join(root, 'git'), { recursive: true });
  assert.match((await marks('a'))[0], /^passed · A/, 'nobody knows which branch this is');
});

test('a failed unit needs attention until the whole sequence passes', async () => {
  ran('A', 'failed', [step('a', 'failed'), step('b', 'passed')]);
  await project.poll();
  assert.deepEqual(await attention(), ['A']);
  ran('A', 'passed', [step('a', 'passed'), left('b')]);
  await project.poll();
  assert.deepEqual(await attention(), ['A'], 'a pass of some steps does not clear it');
  ran('A', 'passed', [step('x', 'passed')], { sequence_id: 'burn_in' });
  await project.poll();
  assert.deepEqual(await attention(), ['A'], 'nor does another sequence');
  ran('A', 'passed', [step('a', 'passed'), step('b', 'passed')]);
  await project.poll();
  assert.deepEqual(await attention(), []);
});

test('a run in progress does not clear its unit', async () => {
  ran('A', 'failed', [step('a', 'failed')]);
  ran('A', null, [], { ended_at: null });
  await project.poll();
  assert.deepEqual(await attention(), ['A']);
});

test('each outcome has the colour it has everywhere in TesterKit', () => {
  const color = (outcome, more) => project.runItem({ run_id: 'r', outcome, started_at: 't', ended_at: 't', ...more }).iconPath.args[1]?.args[0];
  assert.deepEqual(['failed', 'aborted'].map((o) => color(o)), Array(2).fill('testing.iconFailed'));
  assert.deepEqual(['errored', 'terminated'].map((o) => color(o)), Array(2).fill('list.warningForeground'));
  assert.deepEqual(['passed', 'done', 'skipped'].map((o) => color(o)), ['testing.iconPassed', 'descriptionForeground', 'testing.iconSkipped']);
  assert.equal(color(null, { ended_at: null }), 'charts.blue');
});

test('the margin of a sequence never shows a pass that nobody checked', async () => {
  const outcomes = ['passed', 'done', 'failed', 'aborted', 'errored', 'terminated', 'skipped', 'cut_off'];
  ran('A', 'aborted', outcomes.map((o) => (o === 'cut_off' ? step(o, null, { ended_at: null }) : step(o, o))));
  runs[0].ended_at = 't';
  project.runs = runs;
  const text = ['steps:', ...outcomes.map((o) => `  - {name: ${o}, test: t.py::t}`)].join('\n');
  const shown = {};
  await project.mark({
    document: { uri: { fsPath: path.join(root, 'sequences', 'rail.yaml') }, getText: () => text, lineCount: 9, lineAt: (line) => ({ range: line }) },
    setDecorations: (mark, ranges) => { for (const r of ranges) shown[outcomes[r.range - 1]] = Object.keys(project.marks).find((k) => project.marks[k] === mark); },
  });
  assert.deepEqual(shown, { passed: 'passed', done: 'done', failed: 'failed', aborted: 'failed', errored: 'errored', terminated: 'errored', skipped: 'other', cut_off: 'failed' });
  for (const kind of Object.keys(project.marks)) assert.ok(fs.existsSync(path.join(__dirname, `../media/${kind}.svg`)), kind);
});

test('the lists are called empty only after they are filled', async () => {
  ran('A', 'failed', [step('a', 'failed')]);
  const detail = project.detail;
  project.detail = async (run) => { assert.notEqual(state.contexts['testerkit.ready'], true); return detail(run); };
  await project.poll();
  assert.equal(state.contexts['testerkit.ready'], true);
});

test('a stopped step does not show Python\'s word for it, but keeps a real reason', async () => {
  const about = async (message) => {
    ran('A', 'terminated', [step('soak', 'terminated', { message })]);
    const [row] = await project.runSteps(runs[0]);
    return [row.description, project.failure(details[runs[0].run_id])];
  };
  assert.deepEqual(await about('KeyboardInterrupt'), ['terminated', undefined]);
  assert.deepEqual(await about('Stopped at the prompt'), ['terminated · Stopped at the prompt', 'Stopped at the prompt']);
});

test('a step says its outcome in its line unless it passed, and always when pointed at', async () => {
  const lines = async (over) => {
    ran('A', 'errored', [
      step('ok', 'passed'), step('dmm', 'errored', { message: 'DMM timeout', step_retry: 1 }),
      step('cut_off', null, { ended_at: null }), step('failing', 'failed', { ended_at: null }), step('later', null, { started_at: null, ended_at: null, message: 'not started: stopped with Ctrl-C' }),
    ], over ? {} : { ended_at: null });
    return (await project.runSteps(runs[0])).map((row) => [row.description, row.tooltip, row.iconPath.args[0]]);
  };
  assert.deepEqual(await lines(true), [
    ['', 'ok: passed', 'pass'], ['errored · attempt 2 · DMM timeout', 'dmm: errored\nDMM timeout', 'warning'],
    ['aborted', 'cut_off: aborted', 'debug-disconnect'], ['failed', 'failing: failed', 'error'], ['not started · stopped with Ctrl-C', 'later: not started\nstopped with Ctrl-C', 'circle-outline'],
  ]);
  assert.deepEqual((await lines(false)).slice(2), [
    ['running', 'cut_off: running', 'sync~spin'], ['running', 'failing: running', 'sync~spin'], ['stopped with Ctrl-C', 'later: not started\nstopped with Ctrl-C', 'circle-outline'],
  ]);
  details[runs[0].run_id].ended_at = 't';  // it ended after the list was read
  assert.equal((await project.runSteps(runs[0]))[2].description, 'aborted');
});

test('a reading says its outcome the same way', () => {
  const line = (outcome) => {
    const row = project.readingItem({ measurement_name: 'v', measurement_value: 3.4, measurement_unit: 'V', measurement_outcome: outcome, inputs: { load: 1 } });
    return [row.description, row.tooltip];
  };
  assert.deepEqual(line('passed'), ['load=1', 'v  3.4 V: passed']);
  assert.deepEqual(line('failed'), ['failed · load=1', 'v  3.4 V: failed']);
  assert.deepEqual(line(null), ['load=1', 'v  3.4 V']);
});

test('failed steps: the last attempt counts, setup and cleanup never', () => {
  assert.deepEqual(failedSteps([
    step('retried', 'failed'), step('retried', 'passed', { step_retry: 1 }), step('bad', 'failed'),
    step('power_on', 'errored', { step_section: 'setup' }), step('power_off', 'errored', { step_section: 'cleanup' }),
  ]), ['bad']);
});

test('the reason is that of a step that stayed bad, not of an attempt that a retry made good', () => {
  assert.equal(project.failure({ steps: [
    step('glitch', 'errored', { message: 'VISA timeout' }), step('glitch', 'passed', { step_retry: 1 }), step('idle', 'errored', { message: 'no supply' }),
  ] }), 'no supply');
});

test('a retry of one condition does not hide another that failed', () => {
  const read = (vector_index, measurement_outcome) => ({ measurement_name: 'v', measurement_value: vector_index, vector_index, measurement_outcome });
  const steps = [step('sweep', 'errored', { measurements: [read(0, 'failed'), read(1, 'failed')] }), step('sweep', 'passed', { step_retry: 1, measurements: [read(1, 'passed')] })];
  assert.deepEqual(failedSteps(steps), ['sweep']);
  assert.match(project.failure({ steps }), /^v 0 /);
});

test('tests of one name in different files are told apart', async () => {
  const at = (file, outcome, more) => step('test_v', outcome, { step_target: `tests/${file}.py::test_v`, ...more });
  const steps = [at('a', 'failed', { message: 'a is bad\nassert False' }), at('b', 'errored'), at('b', 'passed', { step_retry: 1 }), step('other', 'passed')];
  assert.equal(project.failure({ steps }), 'a is bad\nassert False');
  const run = ran('A', 'failed', steps);
  const rows = await project.runSteps(run || runs[0]);
  assert.deepEqual(rows.map((r) => r.label), ['test_v (tests/a.py)', 'test_v (tests/b.py)', 'test_v (tests/b.py)', 'other']);
  assert.equal(rows[0].description, 'failed · a is bad', 'a row is one line');
  assert.match(rows[0].tooltip, /assert False/);
  assert.match(project.runItem(runs[0], 'A failed', 'a is bad\nassert False').tooltip, /a is bad\nassert False/, 'what a row cuts is in its tooltip');
  const made = [step('inner', 'passed', { step_target: 'tests/a.py::one' }), step('inner', 'passed', { step_target: 'tests/a.py::two' })];
  ran('A', 'passed', made);
  assert.deepEqual((await project.runSteps(runs[0])).map((r) => r.label), ['inner', 'inner'], 'one file: no file named');
});

test('a run that cannot be read does not clear its unit', async () => {
  ran('A', 'failed', [step('a', 'failed')]);
  ran('A', 'passed', [step('a', 'passed')]);
  const { detail } = project;
  project.detail = (run) => (run === runs[0] ? Promise.reject(new Error('not readable')) : detail(run));
  await project.poll();
  assert.deepEqual(await attention(), ['A']);
});

test('failed steps: a call gives way to its own failed steps', () => {
  assert.deepEqual(failedSteps([step('call/one', 'failed'), step('call/two', 'passed'), step('call', 'failed')]), ['call/one']);
});

test('Rerun Failed uses the failed run\'s unit, profile and station', async () => {
  ran('A', 'failed', [step('a', 'failed'), step('b', 'passed'), step('c', 'errored')], { profile_id: 'dev', station_definition: 'bench_02' });
  state.answers = ['A'];
  await project.rerunFailed(runs[0]);
  assert.equal(state.shown[0].options.value, 'A');
  assert.deepEqual(state.tasks[0].execution.args, ['-m', 'pytest', '--mock-instruments', '--uut-serial-number', 'A', '--test-profile', 'dev',
    '--station-definition', 'bench_02', 'sequences/rail.yaml::a', 'sequences/rail.yaml::c']);
});

test('the newest ten runs are listed, one line each, then a way to all of them', async () => {
  assert.deepEqual(project.runRows(), [], 'the empty text shows');
  for (let i = 1; i <= 12; i++) ran('SN-' + i, i === 12 ? 'failed' : 'passed', [step('a', 'passed')], { started_at: new Date().toISOString() });
  await project.poll();
  const rows = project.runRows();
  assert.deepEqual([rows.length, rows[0].label, rows[9].label, rows[10].label], [11, 'SN-12', 'SN-3', 'All Runs']);
  assert.match(rows[0].description, /^failed · rail · /);
  assert.match(rows[1].description, /^rail · /);
  runs[11].ended_at = null;
  await project.poll();
  assert.equal(project.runRows()[10].label, 'SN-1', 'a run still going is always listed');
});

test('without a serial number nothing runs', async () => {
  await project.start();
  assert.equal(state.tasks.length, 0);
});

test('a serial number set for development runs is used without asking, and in no other phase', async () => {
  project.lists.profile = [
    { id: 'dev', config: { sequence: 'rail', test_phase: 'development' } },
    { id: 'prod', config: { sequence: 'rail', test_phase: 'production' } },
  ];
  project.choose({ serial: 'A', part: 'PN-1' });
  await project.start();
  assert.equal(state.shown.length, 0);
  const { args } = state.tasks[0].execution;
  assert.deepEqual(args.slice(3, 7), ['--uut-serial-number', 'A', '--uut-part-number', 'PN-1']);
  assert.equal(args[args.indexOf('--test-phase') + 1], 'development', 'also where the environment names another phase');
  project.choose({ profile: 'prod' });
  await project.start();
  assert.equal(state.shown[0].options.value, undefined);
  assert.equal(state.tasks.length, 1);
  assert.equal(state.shown.length, 1);
});

test('a rehearsal is rerun as one, is marked, and neither causes nor clears an entry', async () => {
  const rehearsal = { run_rehearsal: true, test_phase: 'production' };
  ran('A', 'failed', [step('a', 'failed')], rehearsal);
  await project.poll();
  assert.deepEqual(await attention(), []);
  assert.match(project.runItem(runs[0]).description, /Rehearsal of production/);
  project.lists.profile[0].config.test_phase = 'production';
  state.answers = ['A', 'A'];
  await project.rerunFailed(runs[0]);
  let { args } = state.tasks[0].execution;
  assert.deepEqual(args.slice(args.indexOf('--test-phase'), -1), ['--test-phase', 'production', '--rehearse']);
  ran('A', 'failed', [step('a', 'failed')], { ...rehearsal, profile_id: 'dev' });
  await project.rerunFailed(runs[0]);
  ({ args } = state.tasks[1].execution);
  assert.ok(args.includes('--rehearse') && !args.includes('--test-phase'), 'the profile gives the phase');
  project.lists.profile[0].config.test_phase = undefined;
  state.answers = ['A'];
  await project.rerunFailed(runs[0]);
  ({ args } = state.tasks[2].execution);
  assert.equal(args[args.indexOf('--test-phase') + 1], 'production', 'the profile gives none');
  ran('B', 'failed', [step('a', 'failed')]);
  ran('B', 'passed', [step('a', 'passed')], rehearsal);
  await project.poll();
  assert.deepEqual(await attention(), ['B']);
});

test('a fixture with several sites asks for each unit, and a rerun tests one at its site', async () => {
  project.defaults.default_fixture = 'dual';
  project.lists.fixture = [{ id: 'dual', sites: [{ name: 'left' }, {}] }, { id: 'single', sites: [] }];
  project.choose({ serial: 'KEPT' });
  state.answers = ['A', 'B'];
  await project.start();
  assert.deepEqual(state.shown.map((s) => s.options.prompt), ['Serial number of the unit at site left', 'Serial number of the unit at site 1']);
  assert.deepEqual(state.tasks[0].execution.args.slice(3, 5), ['--uut-serial-numbers', '0=A,1=B']);
  assert.ok(state.shown[1].options.validateInput('A'), 'one unit is not at two sites');
  ran('B', 'failed', [step('a', 'failed')], { site_index: 1, profile_id: 'dev', fixture_definition: 'dual' });
  project.defaults.default_fixture = 'single';
  state.answers = ['B'];
  await project.rerunFailed(runs[0]);
  let { args } = state.tasks[1].execution;
  assert.deepEqual(args.slice(3, 7), ['--uut-serial-number', 'B', '--site', '1']);
  assert.equal(args[args.indexOf('--fixture-definition') + 1], 'dual', 'the run\'s fixture, not today\'s default');
  project.defaults.default_fixture = 'dual';
  ran('B', 'failed', [step('a', 'failed')], { fixture_definition: 'single' });
  state.answers = ['B'];
  await project.rerunFailed(runs[0]);
  ({ args } = state.tasks[2].execution);
  assert.ok(!args.includes('--site') && args.includes('single'));
  project.lists.profile = [{ id: 'dev', config: { sequence: 'rail', fixture: 'single' } }];
  assert.deepEqual(project.sites('dev'), [], 'the profile\'s fixture comes first');
});

test('a rerun keeps the phase of its run, and asks for the unit unless it was development', async () => {
  project.lists.profile = [];
  project.choose({ serial: 'A' });
  ran('A', 'failed', [step('a', 'failed')], { test_phase: 'production' });
  state.answers = ['A'];
  await project.rerunFailed(runs[0]);
  assert.equal(state.shown.length, 1);
  const { args } = state.tasks[0].execution;
  assert.equal(args[args.indexOf('--test-phase') + 1], 'production');
});

test('nothing starts while TesterKit is updated', async () => {
  project.updating = true;
  state.answers = ['A'];
  await assert.rejects(project.start(), /being updated/);
  await assert.rejects(project.command(), /being updated/);
  assert.equal(state.tasks.length, 0);
});

test('without the serial number of every site nothing runs', async () => {
  project.defaults.default_fixture = 'dual';
  project.lists.fixture = [{ id: 'dual', sites: [{}, {}] }];
  state.answers = ['A'];
  await project.start();
  assert.equal(state.tasks.length, 0);
});

test('rerunning another unit\'s failure asks, with that unit and its own part number', async () => {
  project.lists.profile[0].config.test_phase = 'development';
  project.choose({ serial: 'A', part: 'PN-1' });
  ran('B', 'failed', [step('a', 'failed')], { profile_id: 'dev', uut_part_number: 'PN-2' });
  state.answers = ['B'];
  await project.rerunFailed(runs[0]);
  assert.equal(state.shown[0].options.value, 'B');
  const { args } = state.tasks[0].execution;
  assert.equal(args[args.indexOf('--uut-part-number') + 1], 'PN-2');
});

test('a refused run of some steps offers the whole sequence', async () => {
  state.answers = ['A'];
  await project.start({ sequence: 'rail', step: 'a' });
  state.answers = ['Run Whole Sequence', 'A'];
  await project.refused(state.tasks[0].name);
  const [, message, input] = state.shown;
  assert.match(message.text, /did not start/);
  assert.equal(input.options.value, 'A');
  assert.ok(!state.tasks[1].execution.args.some((a) => a.includes('::')));
  await project.refused(state.tasks[1].name);
  assert.deepEqual(state.shown.at(-1).buttons, [], 'a whole sequence has nothing more to offer');
});

test('a run that ended before it started says so; one that was going or was stopped does not', async () => {
  project.pause = async () => {};
  const watching = project.watchTasks();
  window.terminals = [{ processId: Promise.resolve(7), sendText() {} }];
  const end = async (then) => {
    state.answers = ['A'];
    await project.start({ sequence: 'rail', step: 'a' });
    const execution = { task: state.tasks.at(-1) };
    state.started.fire({ execution, processId: 7 });
    await then?.();
    state.shown = [];
    state.ended.fire({ execution, exitCode: 2 });
    await project.ending;
    return state.shown.map((s) => s.text);
  };
  ran('A', 'passed', [], { started_at: '2020-01-01T00:00:00Z' });
  const [said] = await end();
  assert.match(said, /did not start/);
  assert.deepEqual(state.shown[0].buttons, [], 'the whole sequence would not load either');
  assert.deepEqual(await end(() => ran('A', 'terminated', [], { started_at: new Date().toISOString() })), []);
  assert.deepEqual(await end(() => project.stop()), []);
  watching.forEach((w) => w.dispose());
});

test('Copilot is told of TesterKit\'s tools once there is a project to ask', async (t) => {
  t.mock.method(setup, 'look', async () => ({ python: '/env/bin/python', version: setup.NEEDS }));
  t.mock.method(Project.prototype, 'open', async () => {});
  t.mock.method(Project.prototype, 'command', async () => '/env/bin/testerkit');
  state.folders = [{ uri: { fsPath: root } }];
  let last;
  const ask = () => { last = state.providers.testerkit.provideMcpServerDefinitions(); };
  const starting = activate({ subscriptions: [], asAbsolutePath: (p) => p, workspaceState: { get: (_, d) => d, update() {} } });
  ask();
  state.providers.testerkit.onDidChangeMcpServerDefinitions(ask);
  await starting;
  assert.deepEqual((await last).map((s) => s.command), ['/env/bin/testerkit']);
  assert.ok(state.watched.some((w) => w.pattern.includes('sequences')));
  for (const { pattern } of state.watched) assert.doesNotMatch(pattern, /\{[^}]*\{/, 'VS Code never matches braces inside braces');
});

test('the Step view shows what the paused step is working with', async () => {
  const paused = {
    step: 'test_rail', section: 'setup', vector_index: 2, step_retry: 0, vector_retry: 1,
    inputs: [{ name: 'load', value: 0.5, unit: 'A' }],
    limits: [{ name: 'rail', limit: { low: 3.2, high: 3.4, unit: 'V' }, note: null }, { name: 'ripple', limit: null, note: 'no limit' }],
    outputs: [{ name: 'temperature', value: 24.5, unit: 'degC' }, { name: 'trace', value: 'channel://scope/1', unit: null }],
    connection: { uut_pin: 'VOUT', net: null, instrument_role: 'dmm', instrument_channel: '1' },
    station: 'bench', part: 'board', profile: 'dev', mocked: ['dmm', 'psu'],
  };
  const answer = (text) => ({ frameId: 7, session: { type: 'debugpy', customRequest: async () => ({ result: `'${Buffer.from(text).toString('hex')}'` }) } });
  const show = async (frame) => {
    debug.activeStackItem = frame;
    await project.showStep(frame);
    return project.stepRows.map((r) => [r.label, r.children ? r.children.map((c) => `${c.label} ${c.description}`) : r.description]);
  };
  project.context.globalState = { get: () => true };
  project.step = { view: {}, refresh() {} };

  assert.deepEqual(await show(answer(JSON.stringify(paused))), [
    ['Inputs', ['load 0.5 A']],
    ['Limits', ['rail 3.2 to 3.4 V', 'ripple no limit']],
    ['Outputs', ['temperature 24.5 degC', 'trace in Channels']],
    ['Vector', '2'], ['Vector retry', '1'], ['Connection', 'VOUT · dmm 1'],
    ['Station', 'bench · mocked: dmm, psu'], ['Part', 'board'], ['Profile', 'dev'], ['Section', 'setup'],
  ]);
  const again = await show(answer(JSON.stringify({ ...paused, step_retry: 2, vector_retry: null })));
  assert.deepEqual(again.find(([label]) => label.includes('retry')), ['Step retry', '2']);
  assert.equal(project.step.view.description, 'test_rail');
  assert.equal(state.contexts['testerkit.paused'], true);

  assert.deepEqual(await show(answer('')), [], 'nothing outside a step');
  assert.equal(state.contexts['testerkit.paused'], false);
});

test('a page opens as a tab where the user is, never in a split, and only once', async () => {
  const tabs = () => state.panels.map((p) => [p.title, p.column, p.shown]);
  project.server = async () => 8000;
  await project.openPage('Results', 'results');
  assert.deepEqual(tabs(), [['Results', -1, 1]]);
  await project.openPage('SN-1', 'results/1');
  const before = state.panels[0].webview.html;
  await new Promise((resolve) => setTimeout(resolve, 2));
  await project.openPage('Results', 'results');
  assert.notEqual(state.panels[0].webview.html, before, 'it loads its page again: the user can have left it in the tab');
  assert.deepEqual(tabs(), [['Results', -1, 2], ['SN-1', -1, 1]], 'the open tab comes to the front');
  state.panels[0].dispose();
  await project.openPage('Results', 'results');
  assert.deepEqual(tabs().slice(2), [['Results', -1, 1]], 'a closed one opens again');
});

test('a page is told the theme of VS Code, and of a change', async () => {
  project.server = async () => 8000;
  await project.openPage('Results', 'results?a="</script>');
  const { html } = state.panels[0].webview;
  const [, nonce, script] = html.match(/<script nonce="(\w+)">([^]*?)<\/script><\/body>/);
  assert.ok(html.includes(`script-src 'nonce-${nonce}'`));
  const told = [];
  const frame = { contentWindow: { postMessage: (...message) => told.push(message) } };
  const body = { dataset: { vscodeThemeKind: 'vscode-dark' }, append: (added) => assert.equal(added.name, 'testerkit-dark', 'named first') };
  let changed;
  vm.runInNewContext(script, {
    document: { body, createElement: () => frame },
    MutationObserver: class { constructor(then) { changed = then; } observe() {} },
  });
  assert.match(frame.src, /:8000\/results\?a="<\/script>$/);
  for (const kind of ['vscode-light', 'vscode-high-contrast', 'vscode-high-contrast-light']) {
    body.dataset.vscodeThemeKind = kind;
    changed();
  }
  frame.onload();
  assert.deepEqual(told.map(([name]) => name), ['testerkit-light', 'testerkit-dark', 'testerkit-light', 'testerkit-light'], 'also each page that loads');
  assert.ok(told.every(([, origin]) => origin === 'http://outside'), 'only the page hears it');
});

test('a page that did not open leaves no tab, so the next click tries again', async () => {
  project.server = async () => { throw new Error('no server'); };
  await project.openPage('Results', 'results');
  assert.equal(state.shown.at(-1).text, 'The page did not open: no server');
  assert.equal(project.pages.size, 0);
});

test('the Step view reads only what TesterKit answers', () => {
  const source = fs.readFileSync(path.join(__dirname, '../../../src/testerkit/execution/paused_step.py'), 'utf8');
  const answered = [...source.match(/class PausedStep\(BaseModel\):\n((?: {4}.*\n|\n(?! {0,3}\S))+)/)[1].matchAll(/^ {4}(\w+):/gm)].map((m) => m[1]);
  const read = new Set([...Project.prototype.stepItems.toString().matchAll(/\bnow\.(\w+)/g)].map((m) => m[1]));
  assert.ok(read.size > 5 && answered.length > 5);
  assert.deepEqual([...read].filter((name) => !answered.includes(name)), []);
});

test('Stop interrupts the chosen run only, and is offered only while one is going', async () => {
  const watching = project.watchTasks();
  const typed = [];
  window.terminals = [1, 2].map((pid) => ({ processId: Promise.resolve(pid), sendText: (text) => typed.push([pid, text]) }));
  for (const [i, unit] of ['A', 'B'].entries()) {
    state.answers = [unit];
    await project.start();
    state.started.fire({ execution: { task: state.tasks[i] }, processId: i + 1 });
  }
  assert.equal(state.contexts['testerkit.live'], true);
  state.answers = [state.tasks[1].name];
  await project.stop();
  assert.deepEqual(typed, [[2, '\x03']]);
  state.ended.fire({ execution: { task: state.tasks[1] }, exitCode: 2 });
  await project.stop();
  assert.deepEqual(typed[1], [1, '\x03'], 'one left: no question');
  state.ended.fire({ execution: { task: state.tasks[0] }, exitCode: 2 });
  assert.equal(state.contexts['testerkit.live'], false);
  watching.forEach((w) => w.dispose());
});

test('another sequence runs without the default profile', async () => {
  state.answers = ['A'];
  await project.start({ sequence: 'burn_in' });
  const { args } = state.tasks[0].execution;
  assert.ok(args.includes('--no-test-profile'));
  assert.equal(args[args.indexOf('--sequence') + 1], 'burn_in');
});

test('a sequence in the tree lists its steps, whichever word its file uses', async () => {
  const file = path.join(root, 'rail.yaml');
  for (const word of ['main', 'steps']) {
    fs.writeFileSync(file, `setup:\n- {name: on, test: t.py::a}\n${word}:\n- {name: rail, test: t.py::b}\n`);
    project.call = async () => ({ setup: [{ name: 'on' }], [word]: [{ name: 'rail' }] });
    const items = await project.parts('sequence', 'rail', file)();
    assert.deepEqual(items.map((i) => [i.label, i.description]), [['on', 'setup'], ['rail', '']]);
  }
});

test('each step is found on the line it starts, wherever its name is', () => {
  const lines = [
    'description: a', 'setup:', '- name: on', 'steps:', '  - name: "first"  # why', '    mocks:', '      - name: no', '  - test: t.py::b',
    '    limits:', '      name: {low: 1}', '    name: second', '  - {test: t.py::c, name: third}', '  - {name: fourth, test: t.py::d}', 'other:', '  - name: no',
  ];
  const found = stepLines(lines).flatMap((name, line) => (name ? [[line, name]] : []));
  assert.deepEqual(found, [[2, 'on'], [4, 'first'], [7, 'second'], [11, 'third'], [12, 'fourth']]);
  assert.deepEqual(stepLines(lines.map((line) => (line === 'steps:' ? 'main:' : line))), stepLines(lines));
});

test('every command in the manifest exists, and every command the code runs is in it', () => {
  const manifest = JSON.stringify(require('../package.json'));
  const code = fs.readFileSync(path.join(__dirname, '../extension.js'), 'utf8');
  for (const { command } of JSON.parse(manifest).contributes.commands) {
    assert.match(code, new RegExp(`\\b${command.split('.')[1]}\\b`), command);
  }
  const known = new Set([...manifest.matchAll(/"command":"(testerkit\.\w+)"/g)].map((m) => m[1]));
  for (const [, used] of manifest.matchAll(/command:(testerkit\.\w+)/g)) assert.ok(known.has(used), used);
});

test('setup is in the menu of the first section too: VS Code keeps the one above it to itself', () => {
  const menu = require('../package.json').contributes.menus['view/title'];
  for (const name of ['install', 'choosePython', 'setupAssistant', 'showLog']) {
    const { when } = menu.find((entry) => entry.command === `testerkit.${name}`);
    const shown = new RegExp(when.match(/^view =~ \/(.*)\/$/)[1]);
    assert.ok(shown.test('testerkit.next') && shown.test('testerkit.project') && !shown.test('testerkit.runs'), name);
  }
});
