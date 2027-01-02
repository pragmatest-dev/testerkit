'use strict';
const cp = require('child_process');
const crypto = require('crypto');
const fs = require('fs');
const net = require('net');
const path = require('path');
const vscode = require('vscode');
const { Mcp } = require('./mcp');
const assistants = require('./assistants');
const setup = require('./setup');

const RUN_POLL_MS = 2000;
const GIT_RETRY_MS = 30000;  // After git did not answer, or there was no repository.
const MARK_RUNS = 10;
const LISTED_RUNS = 10;  // The Results page has the rest.
const PYTEST_INTERRUPTED = 2;  // pytest's exit code for a stopped run, and for files that do not load
const PYTEST_REFUSED = 4;  // pytest's exit code for a run that was not started
const KINDS = [
  ['sequence', 'Sequences', 'list-ordered'],
  ['profile', 'Profiles', 'settings'],
  ['part', 'Parts', 'circuit-board'],
  ['station', 'Stations', 'server-environment'],
  ['fixture', 'Fixtures', 'plug'],
  ['instrument', 'Instruments', 'dashboard'],
];
// The colours of Y326 (src/testerkit/data/outcome_colors.py) in the user's theme. VS Code's own
// `testing.iconErrored` is red, so errored and terminated take the theme's warning colour.
const OUTCOMES = {
  passed: ['pass', 'testing.iconPassed'],
  failed: ['error', 'testing.iconFailed'],
  errored: ['warning', 'list.warningForeground'],
  skipped: ['debug-step-over', 'testing.iconSkipped'],
  done: ['circle-filled', 'descriptionForeground'],
  terminated: ['debug-stop', 'list.warningForeground'],
  aborted: ['debug-disconnect', 'testing.iconFailed'],
};
// The mark in the margin of a sequence file; `other` is an outline: the step did not run.
const MARKS = { passed: 'passed', done: 'done', failed: 'failed', aborted: 'failed', errored: 'errored', terminated: 'errored' };
const BAD = new Set(['failed', 'errored', 'terminated', 'aborted']);

let output;
const log = (text) => output?.appendLine(text);

function item(label, options = {}) {
  const { children, icon, color, open, ...rest } = options;
  const state = vscode.TreeItemCollapsibleState;
  const it = new vscode.TreeItem(label, children ? (open ? state.Expanded : state.Collapsed) : state.None);
  Object.assign(it, rest);
  if (rest.description?.includes('\n')) {  // A row is one line; the tooltip has the rest.
    it.description = rest.description.split('\n')[0];
    const more = rest.description.slice(it.description.length);
    if (!rest.tooltip?.includes(more)) it.tooltip = [rest.tooltip, rest.description].filter(Boolean).join('\n\n');
  }
  if (icon) it.iconPath = new vscode.ThemeIcon(icon, color && new vscode.ThemeColor(color));
  it.children = children;
  return it;
}

/** A tree whose items carry their own children: an array, or a function that gets them. */
class Tree {
  constructor(id, roots) {
    this.roots = roots;
    this.changed = new vscode.EventEmitter();
    this.onDidChangeTreeData = this.changed.event;
    this.view = vscode.window.createTreeView(id, { treeDataProvider: this });
  }
  getTreeItem(it) { return it; }
  getParent() { return undefined; }  // Only top rows are ever revealed.
  async getChildren(it) {
    if (!it) return this.roots();
    try {
      return typeof it.children === 'function' ? await it.children() : it.children;
    } catch (e) {
      return [item(e.message, { icon: 'warning', tooltip: e.message })];
    }
  }
  refresh() { this.changed.fire(); }
}

/** The word for a run or a step, as on the run page. `over`: the run has ended. Until then a step
 * with an outcome but no end is still running; after that, one without either was cut off. */
function status(row, over) {
  if (!row.ended_at && row.started_at && !over && row.outcome !== 'aborted') return 'running';
  return row.outcome || (row.started_at ? (row.ended_at ? 'ended' : 'aborted') : 'not started');
}

function outcomeIcon(row, over) {
  const word = status(row, over);
  const [icon, color] = word === 'running' ? ['sync~spin', 'charts.blue'] : OUTCOMES[word] || ['circle-outline'];
  return { icon, color };
}

/** The word stands in the line unless it is one of `unsaid`, such as "passed" (Y330); pointing at
 * the line always shows it. */
function worded(label, word, about, why, unsaid = ['passed']) {
  return {
    description: [unsaid.includes(word) ? '' : word, ...about, why].filter(Boolean).join(' · '),
    tooltip: [word ? `${label}: ${word}` : label, why].filter(Boolean).join('\n'),
  };
}

// A run narrowed to some steps records the others as skipped, with this reason.
const notSelected = (step) => step.outcome === 'skipped' && (step.message || '').startsWith('not selected');
const partial = (view) => view.steps.some(notSelected);
// TesterKit stores a step stopped with Ctrl-C with Python's word for it. The outcome says it already.
// Of a step that did not start, "not started" says what the saved message starts with.
const reason = (step) => {
  const message = step.message || '';
  if (message.startsWith('KeyboardInterrupt')) return '';
  return step.outcome || step.started_at ? message : message.replace(/^not started: /, '');
};
const topStep = (step) => (step.step_path || step.step_name).split('/')[0];
const sequenceId = (file) => path.basename(file).replace(/\.ya?ml$/, '');

/** A step's name in a run, with its file when a test of another file has the same one. */
function stepName(step, steps) {
  const name = step.step_path || step.step_name;
  const file = (s) => (s.step_target || '').split('::')[0];
  const shared = steps.some((s) => (s.step_path || s.step_name) === name && file(s) !== file(step));
  return shared && file(step) ? `${name} (${file(step)})` : name;
}

/** The bad readings of an attempt that still count. A sweep's vectors share one attempt, and only the one
 * that went wrong is tried again: its new readings take the place of the old ones, the others stay. */
function badReadings(step, later) {
  const again = new Set(later.flatMap((s) => s.measurements.map((m) => m.vector_index)));
  return step.measurements.filter((m) => BAD.has(m.measurement_outcome) && !again.has(m.vector_index));
}
const laterTries = (step, steps) => steps.filter((s) => s.step_path === step.step_path && s.step_target === step.step_target && s.vector_outer_index === step.vector_outer_index && s.step_retry > step.step_retry);
const stayedBad = (step, steps) => {
  const later = laterTries(step, steps);
  return BAD.has(step.outcome) && (!later.length || badReadings(step, later).length > 0);
};

/** The steps whose last attempt failed. Setup and cleanup run with any step, so they are not picked. */
function failedSteps(steps) {
  const failed = [...new Set(steps.filter((s) => s.step_section === 'main' && stayedBad(s, steps)).map((s) => s.step_path || s.step_name))];
  return failed.filter((name) => !failed.some((other) => other.startsWith(name + '/')));  // A call step: its own failed steps.
}

/** In a page's tab: names the frame after the editor's theme, which the page reads, and tells it of a change. */
const FOLLOW_THEME = `
  const frame = document.createElement('iframe');
  const theme = () => 'testerkit-' + (/light$/.test(document.body.dataset.vscodeThemeKind) ? 'light' : 'dark');
  function show(url, origin) {
    frame.name = theme();
    frame.src = url;
    frame.style = 'border:0;width:100%;height:100%';
    document.body.append(frame);  // After its name: a later one does not reach the page.
    const tell = () => frame.contentWindow.postMessage(theme(), origin);
    frame.onload = tell;  // A page that was still loading when the theme changed missed it.
    new MutationObserver(tell)
      .observe(document.body, { attributes: true, attributeFilter: ['data-vscode-theme-kind'] });
  }
`;
/** A double-quoted YAML text. What JSON does not know of it stays as it is written. */
const unescaped = (text) => { try { return JSON.parse(`"${text}"`); } catch (_) { return text; } };
const number = (v) => (typeof v === 'number' ? String(Number(v.toPrecision(5))) : String(v ?? 'no value'));

function limitText(m) {
  const unit = m.measurement_unit ? ' ' + m.measurement_unit : '';
  if (m.limit_low != null && m.limit_high != null) return `limit ${number(m.limit_low)} to ${number(m.limit_high)}${unit}`;
  if (m.limit_low != null) return `limit at least ${number(m.limit_low)}${unit}`;
  if (m.limit_high != null) return `limit at most ${number(m.limit_high)}${unit}`;
  return m.limit_nominal != null ? `limit ${number(m.limit_nominal)}${unit}` : '';
}

function when(iso) {
  const at = new Date(iso);
  const today = at.toDateString() === new Date().toDateString();
  const time = at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  return today ? time : at.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + time;
}

/** When a file was last written; null when there is none. */
function modified(file) {
  try { return fs.statSync(file).mtimeMs; } catch (_) { return null; }
}

class Project {
  constructor(root, context) {
    this.root = root;
    this.context = context;
    this.runs = [];
    this.lists = {};
    this.defaults = {};
    this.problems = [];
    this.failing = [];
    this.details = new Map();
    this.debugging = new Map();
    this.live = new Map();  // The runs started here that are still going: name to process id.
    this.stopped = new Set();  // Those of them stopped from here.
    this.ending = null;
    this.whole = new Map();  // By run: how to start its whole sequence, when only some steps were picked.
    this.pages = new Map();  // The open tabs: page address to tab.
    this.stepRows = [];
    this.lastRuns = '';
    this.asked = '';  // Whose runs they are.
    this.git = null;  // The project's repository.
    this.chosen = context.workspaceState.get('next', {});
    this.next = new Tree('testerkit.next', () => this.nextItems());
    this.attention = new Tree('testerkit.attention', () => this.attentionItems());
    this.project = new Tree('testerkit.project', () => this.projectItems());
    this.calm = new Tree('testerkit.calm', () => []);  // Needs Attention, collapsed while it is empty.
    this.tree = new Tree('testerkit.runs', () => this.runRows());
    this.step = new Tree('testerkit.step', () => this.stepRows);
    this.bar = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
    this.lenses = new vscode.EventEmitter();
    this.marks = Object.fromEntries(['passed', 'done', 'failed', 'errored', 'running', 'other'].map((kind) => [kind, vscode.window.createTextEditorDecorationType({
      gutterIconPath: context.asAbsolutePath(`media/${kind}.svg`), gutterIconSize: '80%',
      rangeBehavior: vscode.DecorationRangeBehavior.ClosedClosed,
    })]));
  }

  // --- TesterKit -----------------------------------------------------------------------------

  python() { return setup.pythonOf(this.root); }

  /** Nothing may start while the package is replaced. */
  ready() { if (this.updating) throw new Error('TesterKit is being updated. Try again when that is done.'); }

  async command() {
    this.ready();
    const python = await this.python();
    return path.isAbsolute(python) ? setup.program(python) : 'testerkit';
  }

  async call(tool, args) {
    if (!this.starting || this.mcp?.dead) {
      this.mcp = null;
      this.starting = this.command().then((command) => { this.mcp = new Mcp(command, this.root, log); });
    }
    await this.starting;
    return this.mcp.call(tool, { ...args, project: this.root });
  }

  /** Every definition file, checked. The MCP tool needs a path, and the whole folder includes the `.venv`. */
  async validate() {
    const command = await this.command();
    return new Promise((resolve, reject) => {
      cp.execFile(command, ['validate', '--json'], { cwd: this.root, windowsHide: true, maxBuffer: 1 << 26 }, (error, stdout, stderr) => {
        try { resolve(JSON.parse(stdout)); } catch (_) { reject(error ? new Error(stderr.trim() || error.message) : _); }
      });
    });
  }

  /** Reads the project again, one reading at a time: a change meanwhile is read at the end, so the newest stays. */
  refresh() {
    this.again = true;
    this.refreshing ||= (async () => {
      try {
        while (this.again && !this.closed) {
          this.again = false;
          await this.read();
        }
      } finally { this.refreshing = null; }
    })();
    return this.refreshing;
  }

  async read() {
    this.gitStale = true;
    this.readDefaults();
    this.project.refresh();
    this.next.refresh();
    try {
      const [checked, ...lists] = await Promise.all([
        this.validate(),
        ...KINDS.map(([kind]) => this.call('testerkit_project', { action: 'list', type: kind })),
      ]);
      if (this.closed) return;
      this.problems = checked.files.filter((f) => f.errors.length);
      KINDS.forEach(([kind], i) => { this.lists[kind] = lists[i][kind + 's']; });
      this.unavailable = null;
    } catch (e) {
      if (this.closed) return;
      log(e.stack || e.message);
      this.unavailable = e.message;
      vscode.commands.executeCommand('setContext', 'testerkit.ready', false);
    }
    this.project.refresh();
    this.next.refresh();
    this.showAttention().catch((e) => log(e.message));
    this.showBar();
    this.lenses.fire();
  }

  /** The project file's `default_…` lines, to show what a run uses when nothing is chosen. */
  readDefaults() {
    const written = this.written();
    const text = fs.readFileSync(path.join(this.root, 'testerkit.yaml'), 'utf8').replace(/^\uFEFF/, '');  // Windows PowerShell writes that mark.
    this.defaults = {};
    this.readAt = written;
    for (const [, key, double, single, plain] of text.matchAll(/^["']?(name|data_dir|default_\w+|mock_instruments)["']?[ \t]*:(?=\s|$)[ \t]*(?:"((?:[^"\\\n]|\\.)*)"|'((?:[^'\n]|'')*)'|([^\s"'#].*?)?)[ \t]*(?:[ \t]#.*)?$/gm)) {
      this.defaults[key] = (double === undefined ? undefined : unescaped(double)) ?? single?.replace(/''/g, "'") ?? plain ?? '';
    }
    this.project.view.description = this.defaults.name;
  }

  /** When the project file was last written. */
  written() { return modified(path.join(this.root, 'testerkit.yaml')); }

  /** Reads what a run saves of the repository, as TesterKit does: without the variables that name another one. */
  async readGit() {
    const env = Object.fromEntries(Object.entries(process.env).filter(([name]) => !name.toUpperCase().startsWith('GIT_')));
    // null: git was too slow, which says nothing about the repository.
    const git = (...args) => new Promise((resolve) => {
      cp.execFile('git', args, { cwd: this.root, env, windowsHide: true, timeout: 5000 }, (error, stdout) => resolve(error ? (error.killed ? null : '') : stdout.trim()));
    });
    const [remote, places] = await Promise.all([git('remote', 'get-url', 'origin'), git('rev-parse', '--absolute-git-dir', '--git-path', 'config')]);
    if (this.git?.config && (remote === null || places === null)) return { ...this.git, again: Date.now() + GIT_RETRY_MS };
    const [folder, config] = (places || '').split(/\r?\n/);
    const settings = config && path.resolve(this.root, config);
    return { remote: remote || '', folder, config: settings, changed: modified(settings), again: remote === null || !config ? Date.now() + GIT_RETRY_MS : Infinity };
  }

  /** The branch that is checked out: '' for none, null when that is not known. Read at every poll, so without starting git. */
  branch() {
    try {
      const [, name] = fs.readFileSync(path.resolve(this.root, this.git.folder, 'HEAD'), 'utf8').match(/^ref: refs\/heads\/(.+)$/m) || [];
      return name === '.invalid' ? null : name || '';  // What git writes when it keeps its branches in another format.
    } catch (_) {
      return null;
    }
  }

  /** What tells this project's runs from those of other projects with the same results folder. Worktrees and branches are one project. */
  ownRuns() {
    return {
      ...(this.defaults.name && { project_name: this.defaults.name }),
      ...(this.git.remote && { git_remote: this.git.remote }),
    };
  }

  /** What the next run uses. The profile names its own sequence. */
  upNext() {
    const profile = this.chosen.sequence ? null : (this.chosen.profile ?? (this.defaults.default_profile || null));
    const config = (this.lists.profile || []).find((p) => p.id === profile)?.config;
    return {
      profile,
      sequence: this.chosen.sequence || config?.sequence || (this.defaults.default_sequence || null),
      station: this.chosen.station || (this.defaults.default_station || null),
      mock: this.chosen.mock ?? this.defaults.mock_instruments === 'true',
      part: this.chosen.part || null,
      serial: this.develops(profile) && !this.sites(profile).length ? this.chosen.serial || null : null,
    };
  }

  profile(id) { return (this.lists.profile || []).find((p) => p.id === id)?.config; }

  /** Whether a run with this profile is development. Only there may a serial number be kept for the next
   * run (Y33): elsewhere it could save one unit's results under another. */
  develops(profile) {
    if (!profile) return true;
    const config = this.profile(profile);
    return Boolean(config) && (config.test_phase || 'development') === 'development';
  }

  /** The sites of the fixture that a run uses, by default the profile's or else the project's, if it has several. */
  sites(profile, fixture = this.profile(profile)?.fixture || this.defaults.default_fixture) {
    const sites = (this.lists.fixture || []).find((e) => e.id === fixture)?.sites || [];
    return sites.length > 1 ? sites : [];
  }

  choose(change) {
    this.chosen = { ...this.chosen, ...change };
    this.context.workspaceState.update('next', this.chosen);
    this.next.refresh();
    this.showBar();
  }

  // --- the four views ------------------------------------------------------------------------

  nextItems() {
    const { profile, sequence, station, mock, part, serial } = this.upNext();
    const row = (label, value, command, icon) => item(label, {
      description: value, icon, command: { command: 'testerkit.' + command, title: 'Change' },
      tooltip: 'Click to change',
    });
    return [
      row('Profile', profile || 'none', 'chooseProfile', 'settings'),
      row('Sequence', sequence || 'none', 'chooseSequence', 'list-ordered'),
      row('Station', station || 'none', 'chooseStation', 'server-environment'),
      row('Instruments', mock ? 'Mock' : 'Real', 'chooseInstruments', mock ? 'beaker' : 'zap'),
      row('Part', part || 'none', 'choosePart', 'circuit-board'),
      row('UUT', serial || (this.sites(profile).length ? 'asked for each site' : 'asked at each run'), 'chooseUut', 'tag'),
    ];
  }

  units() {
    const units = new Map();
    for (const run of this.runs) {
      const key = run.uut_serial_number || '';
      units.set(key, [...(units.get(key) || []), run]);
    }
    return units;
  }

  attentionItems() {
    if (this.unavailable) {
      return [item('TesterKit did not start', {
        description: this.unavailable, tooltip: this.unavailable, icon: 'warning', color: 'testing.iconErrored',
        command: { command: 'testerkit.showLog', title: 'Show Log' },
      })];
    }
    const files = this.problems.map((f) => {
      const first = f.errors[0];
      const said = typeof first === 'string' ? first : first.message || first.msg || JSON.stringify(first);
      const words = said.replace(path.resolve(this.root, f.file) + ': ', '').split('\n')[0];
      return item(path.basename(f.file), {
        description: words, tooltip: `${f.file}\n\n${words}`, icon: 'warning', color: 'testing.iconErrored',
        command: this.openFile(f.file),
      });
    });
    return [...files, ...this.failing.map((run) => (
      this.runItem(run, `${run.uut_serial_number || 'No serial'} ${run.outcome}`, this.failure(this.details.get(run.run_id)))))];
  }

  /** Each unit's runs that failed a sequence it has not passed since. Passing only some of the steps does not count, nor does a rehearsal. */
  async findFailing() {
    const failing = [];
    for (const [, all] of this.units()) {
      const runs = all.filter((r) => !r.run_rehearsal);
      const settled = new Set();
      for (const [i, run] of runs.entries()) {
        if (!run.ended_at || settled.has(run.sequence_id)) continue;
        const bad = BAD.has(run.outcome);
        const failedBefore = () => runs.slice(i + 1).some((r) => r.sequence_id === run.sequence_id && BAD.has(r.outcome));
        // Of a run that cannot be read, nobody knows whether it was whole: the failure stays listed.
        const some = () => this.detail(run).then(partial, (e) => { log(e.message); return true; });
        if (!bad && failedBefore() && await some()) continue;
        settled.add(run.sequence_id);
        if (bad) failing.push(run);
      }
    }
    return failing;
  }

  /** The first reading outside its limit, else why a step ended badly. */
  failure(view) {
    const steps = view?.steps || [];
    for (const step of steps) {
      const [bad] = badReadings(step, laterTries(step, steps));
      if (bad) return `${bad.measurement_name} ${number(bad.measurement_value)} ${bad.measurement_unit || ''}, ${limitText(bad)}`;
      if (stayedBad(step, steps) && reason(step)) return reason(step);
    }
    return undefined;
  }

  async showAttention() {
    this.failing = await this.findFailing();
    this.tree.refresh();
    const items = this.attentionItems();
    const count = items.length;
    vscode.commands.executeCommand('setContext', 'testerkit.needsAttention', count > 0);
    this.attention.view.badge = count ? { value: count, tooltip: count === 1 ? '1 needs attention' : count + ' need attention' } : undefined;
    this.attention.refresh();
    const unread = items.filter((it) => it.run && !this.details.has(it.run.run_id));
    if (unread.length) {
      await Promise.all(unread.map((it) => this.detail(it.run)));
      this.attention.refresh();
    }
  }

  openFile(file, line = 0) {
    const uri = vscode.Uri.file(path.resolve(this.root, file));
    return { command: 'vscode.open', title: 'Open', arguments: [uri, { selection: new vscode.Range(line, 0, line, 0) }] };
  }

  /** Files of one kind: the folder convention gives the names before TesterKit has started. */
  files(kind) {
    const found = [];
    const walk = (folder) => {
      let entries = [];
      try { entries = fs.readdirSync(folder, { withFileTypes: true }); } catch (_) { return; }
      for (const entry of entries) {
        const at = path.join(folder, entry.name);
        if (entry.isDirectory()) walk(at);
        else if (/\.ya?ml$/.test(entry.name)) found.push(at);
      }
    };
    walk(path.join(this.root, kind + 's'));
    return found.sort();
  }

  projectItems() {
    const broken = new Set(this.problems.map((f) => path.resolve(this.root, f.file)));
    const kinds = KINDS.map(([kind, title, icon]) => {
      const files = this.files(kind);
      return item(title, {
        icon, description: String(files.length), open: kind === 'sequence',
        children: files.length ? files.map((file) => this.fileItem(kind, file, broken.has(file))) : undefined,
      });
    });
    const assistant = assistants.toSetUp(this.root);
    return assistant ? [item('Set Up AI Assistant', {  // First: at the end, a longer project hides it.
      icon: 'sparkle', description: assistant.label, tooltip: `${assistant.label} is not set up for TesterKit in this project.`,
      command: { command: 'testerkit.setupAssistant', title: 'Set Up AI Assistant' },
    }), ...kinds] : kinds;
  }

  fileItem(kind, file, broken) {
    const id = path.basename(file).replace(/\.ya?ml$/, '');
    const known = (this.lists[kind] || []).find((e) => e.id === id);
    const about = kind === 'profile' ? known?.config.test_phase : known?.description || known?.name;
    const isDefault = this.defaults['default_' + kind] === id;
    return item(id, {
      description: [isDefault ? 'default' : '', about].filter(Boolean).join(' · '),
      tooltip: path.relative(this.root, file),
      icon: broken ? 'warning' : undefined, color: broken ? 'testing.iconErrored' : undefined,
      contextValue: kind, entity: id, command: this.openFile(file),
      children: this.parts(kind, id, file, known),
    });
  }

  parts(kind, id, file, known) {
    if (kind === 'sequence') return () => this.sequenceSteps(id, file);
    if (kind === 'station' && known && Object.keys(known.instruments || {}).length) {
      return Object.entries(known.instruments).map(([role, slot]) => item(role, {
        description: [slot.type, slot.resource_name].filter(Boolean).join(' · '), icon: 'plug',
      }));
    }
    return undefined;
  }

  async sequenceSteps(id, file) {
    const lines = fs.readFileSync(file, 'utf8').split('\n');
    const found = await this.call('testerkit_project', { action: 'get', type: 'sequence', id });
    // The answer names the main list by the word the file uses.
    const lists = { setup: found.setup, main: found.main || found.steps, cleanup: found.cleanup };
    return Object.entries(lists).flatMap(([section, steps]) => (steps || []).map((step) => {
      const line = Math.max(0, stepLines(lines).findIndex((name) => name === step.name));
      return item(step.name, {
        description: [section === 'main' ? '' : section, step.description].filter(Boolean).join(' · '),
        icon: step.prompt ? 'comment' : step.sequence ? 'list-ordered' : 'symbol-method',
        command: this.openFile(file, line),
      });
    }));
  }

  runRows() {
    if (!this.runs.length) return [];
    return [...this.runs.filter((run, i) => i < LISTED_RUNS || !run.ended_at).map((run) => this.runItem(run)), item('All Runs', {
      icon: 'list-unordered', tooltip: 'Open the Results page', command: { command: 'testerkit.openResults', title: 'All Runs' },
    })];
  }

  runItem(run, label, about) {
    const seen = this.details.get(run.run_id);
    const some = !BAD.has(run.outcome) && seen && partial(seen) ? ' (some steps)' : '';
    const word = (run.ended_at ? run.outcome || 'ended' : 'running') + some;
    const unit = run.uut_serial_number || 'No serial number';
    return item(label || unit, {
      description: about || [word === 'passed' ? '' : word, run.profile_id || run.sequence_id, when(run.started_at), run.run_rehearsal && `Rehearsal of ${run.test_phase}`].filter(Boolean).join(' · '),
      tooltip: [`${unit}: ${word}`, run.uut_part_number, run.station_definition, run.message].filter(Boolean).join('\n'), id: run.run_id, contextValue: BAD.has(run.outcome) ? 'badRun' : 'run', run, ...outcomeIcon(run.ended_at ? run : { started_at: run.started_at }),
      children: () => this.runSteps(run),
    });
  }

  async detail(run) {
    let view = this.details.get(run.run_id);
    if (!view) {
      view = await this.call('testerkit_project', { action: 'get', type: 'run', id: run.run_id, include_incomplete: true });
      if (run.ended_at) this.details.set(run.run_id, view);
    }
    return view;
  }

  async runSteps(run) {
    const view = await this.detail(run);
    const mocked = view.steps.some((s) => s.instruments.some((i) => i.mocked));
    const over = run.ended_at || view.ended_at;  // the list can be older than the run just read
    const steps = view.steps.map((step) => {
      const label = stepName(step, view.steps);
      return item(label, {
        // A step still to come says nothing in its line while the run is going, as on the run page.
        ...worded(label, status(step, over), [step.step_retry ? 'attempt ' + (step.step_retry + 1) : ''], reason(step),
          over ? ['passed'] : ['passed', 'not started']),
        ...outcomeIcon(step, over), open: BAD.has(step.outcome),
        children: step.measurements.length ? step.measurements.map((m) => this.readingItem(m)) : undefined,
      });
    });
    return mocked ? [item('Mock instruments', { icon: 'beaker' }), ...steps] : steps;
  }

  readingItem(m) {
    const inputs = Object.entries(m.inputs || {}).map(([k, v]) => `${k}=${number(v)}`).join(', ');
    const [icon, color] = OUTCOMES[m.measurement_outcome] || ['circle-outline'];
    const label = `${m.measurement_name}  ${number(m.measurement_value)} ${m.measurement_unit || ''}`.trimEnd();
    return item(label, { ...worded(label, m.measurement_outcome, [inputs, limitText(m)]), icon, color });
  }

  // --- runs as they happen ---------------------------------------------------------------------

  async poll() {
    if (this.unavailable) return;
    const written = this.written();
    if (written && written !== this.readAt) this.readDefaults();
    if (!this.git || this.gitStale || Date.now() > this.git.again || this.git.changed !== modified(this.git.config)) {
      this.gitStale = false;
      this.git = await this.readGit();
    }
    const own = this.ownRuns();
    const asked = JSON.stringify([own, this.defaults.data_dir]);
    const { runs } = await this.call('testerkit_runs', { action: 'list', limit: 100, ...own });
    const now = JSON.stringify([asked, this.branch(), runs]);
    // Last, so an empty list is not called empty while it is being filled.
    const ready = () => vscode.commands.executeCommand('setContext', 'testerkit.ready', true);
    if (now === this.lastRuns) {
      ready();
      return;
    }
    const first = !this.lastRuns || asked !== this.asked;  // Runs of another name or folder are not news.
    this.lastRuns = now;
    this.asked = asked;
    this.tree.view.message = !Object.keys(own).length ? 'These are the runs of every project, because this one has no name. Set name in testerkit.yaml.' : undefined;
    // Told once per run that ended since the last check, also when it started and ended between two.
    const ended = new Set(this.runs.filter((r) => r.ended_at).map((r) => r.run_id));
    this.runs = runs;
    if (!first) {
      for (const run of runs) {
        if (run.ended_at && !ended.has(run.run_id) && BAD.has(run.outcome)) this.tell(run).catch((e) => log(e.message));
      }
    }
    this.tree.refresh();
    this.markAll();
    this.lenses.fire();
    this.showBar();
    await this.showAttention().catch((e) => log(e.message));
    ready();
  }

  async tell(run) {
    if (run.outcome === 'terminated') return;  // Someone stopped it, so they know.
    const unit = run.uut_serial_number || 'The run';
    const why = this.failure(await this.detail(run)) || run.message;
    const open = await vscode.window.showErrorMessage(`${unit} ${run.outcome}${why ? ': ' + why : ''}`, 'Open');
    if (open) this.openRun(run);
  }

  showBar() {
    const running = this.runs.find((r) => !r.ended_at);
    const { station, mock } = this.upNext();
    if (running) {
      this.bar.text = `$(sync~spin) ${running.uut_serial_number || 'Run'} · ${running.sequence_id || 'running'}`;
      this.bar.tooltip = 'Open the run in progress';
      this.bar.command = { command: 'testerkit.openRun', title: 'Open', arguments: [{ run: running }] };
    } else {
      this.bar.text = `$(${mock ? 'beaker' : 'zap'}) ${station || 'No station'} · ${mock ? 'Mock' : 'Real'}`;
      this.bar.tooltip = 'What the next run uses';
      this.bar.command = 'testerkit.next.focus';
    }
    this.bar.show();
  }

  async start(target, debug = false) {
    const { profile, sequence, station, mock, part, fixture, rehearse, phase, ...next } = { ...this.upNext(), ...target?.as };
    const chosen = target?.sequence || sequence;
    const ofProfile = profile && (!target?.sequence || target.sequence === sequence);
    const what = target?.step ? `${chosen} › ${target.step}`
      : target?.steps ? `${chosen} › ${target.steps.join(', ')}` : chosen || 'the project\'s tests';
    // A rerun names the fixture of its run, null if it had none: another one may be the default by now.
    const sites = this.sites(ofProfile && profile, fixture);
    const one = sites.length && target?.site !== undefined;  // A rerun tests one unit again, at its site.
    const each = sites.length && !one;
    const develops = phase ? phase === 'development' : this.develops(ofProfile && profile);
    const kept = !sites.length && !rehearse && develops && next.serial;
    const quiet = kept && (target?.serial || kept) === kept;
    const serials = quiet ? [kept] : [];
    for (let i = 0; !quiet && i < (each ? sites.length : 1); i++) {
      const at = one ? target.site : i;
      const serial = await vscode.window.showInputBox({
        title: `${debug ? 'Debug' : 'Run'} ${what}${part ? ', part ' + part : ''} on ${station || 'no station'} with ${mock ? 'mock' : 'REAL'} instruments${rehearse ? ', as a rehearsal' : ''}`,
        prompt: 'Serial number of the unit' + (sites.length ? ` at site ${sites[at]?.name || at}` : ''),
        placeHolder: 'SN-0001', value: each ? target?.serials?.[i] : target?.serial, ignoreFocusOut: true,
        validateInput: (text) => {
          if (!text.trim()) return 'Type the serial number of the unit on the bench';
          if (each && text.includes(',')) return 'With several sites, a serial number cannot have a comma';
          return serials.includes(text.trim()) ? 'This unit is already at another site' : null;
        },
      });
      if (!serial?.trim()) return;
      serials.push(serial.trim());
    }
    const args = ['-m', 'pytest', mock ? '--mock-instruments' : '--no-mock-instruments',
      ...(each ? ['--uut-serial-numbers', serials.map((serial, i) => `${i}=${serial}`).join(',')] : ['--uut-serial-number', serials[0]])];
    if (one) args.push('--site', String(target.site));
    if (part) args.push('--uut-part-number', part);
    if (ofProfile) args.push('--test-profile', profile);
    else {
      args.push('--no-test-profile');
      if (chosen) args.push('--sequence', chosen);
    }
    if (station) args.push('--station-definition', station);
    if (fixture) args.push('--fixture-definition', fixture);
    // Nobody was asked for this unit, so the run must not count, whatever phase the environment sets.
    if (quiet) args.push('--test-phase', 'development');
    else if (phase && phase !== (ofProfile && this.profile(profile)?.test_phase)) args.push('--test-phase', phase);
    if (rehearse) args.push('--rehearse');
    for (const step of target?.steps || (target?.step ? [target.step] : [])) args.push(`sequences/${chosen}.yaml::${step}`);
    const name = `${serials.join(' + ')} ${what}`;
    const some = target?.step || target?.steps;
    this.whole.set(name, some && (() => this.start({ ...target, step: undefined, steps: undefined, serial: serials[0], serials }, debug)));
    this.ready();
    if (debug) await this.debug(name, args.slice(2));
    else await this.inTerminal(name, args);
  }

  /** A run TesterKit refused (a phase that requires every step, a wrong name): nothing ran. pytest prints the reason first. */
  async refused(name, whole = this.whole.get(name)) {
    const all = 'Run Whole Sequence';
    // TesterKit takes the only fixture when a step needs one, which is known only after the start.
    const unnamed = !this.defaults.default_fixture && (this.lists.fixture || []).some((f) => this.sites(null, f.id).length);
    const got = await vscode.window.showErrorMessage(
      `The run did not start: ${name}. Scroll up in its terminal for the reason.${unnamed ? ' For a fixture with several sites, set default_fixture in testerkit.yaml.' : ''}`, ...(whole ? [all] : []));
    if (got === all) await whole();
  }

  /** Follows the runs started here, to stop them. */
  watchTasks() {
    const show = () => vscode.commands.executeCommand('setContext', 'testerkit.live', this.live.size > 0);
    const began = new Map();
    const ours = (task) => task.definition.type === 'testerkit' && this.whole.has(task.name);
    return [
      vscode.tasks.onDidStartTaskProcess((e) => {
        const { name } = e.execution.task;
        if (!ours(e.execution.task)) return;
        this.live.set(name, e.processId);
        began.set(name, Date.now());
        this.stopped.delete(name);
        show();
      }),
      vscode.tasks.onDidEndTaskProcess((e) => {
        const { name } = e.execution.task;
        if (!ours(e.execution.task)) return;
        this.live.delete(name);
        show();
        if (e.exitCode === PYTEST_REFUSED) this.refused(name);
        else if (e.exitCode === PYTEST_INTERRUPTED && !this.stopped.has(name)) {
          this.ending = this.neverStarted(name, began.get(name)).catch((error) => log(error.message));
        }
      }),
    ];
  }

  /** pytest ends a stopped run and one whose files do not load with the same code. Only the stopped one left a run. */
  async neverStarted(name, since) {
    for (let looks = 0; looks < 5; looks++) {
      if (looks) await this.pause(500);  // A run that just ended may still be on its way in.
      await this.poll();
      if (this.unavailable || this.runs.some((r) => name.startsWith(r.uut_serial_number + ' ') && Date.parse(r.started_at) >= since - 1000)) return;
    }
    await this.refused(name, null);  // Nor would the whole sequence load.
  }

  pause(ms) { return new Promise((resolve) => setTimeout(resolve, ms)); }

  /** Ctrl+C in the run's terminal: the step ends and the cleanup runs. More of them never skip the cleanup. */
  async interrupt(name) {
    this.stopped.add(name);
    for (const terminal of vscode.window.terminals) {
      if (await terminal.processId === this.live.get(name)) terminal.sendText('\x03', false);
    }
  }

  async stop() {
    const names = [...this.live.keys()];
    const name = names.length > 1 ? await vscode.window.showQuickPick(names, { title: 'Stop which run?' }) : names[0];
    if (name) await this.interrupt(name);
    else if (!names.length) vscode.window.showInformationMessage('No run started from this window is going. Stop a run where it was started.');
  }

  /** The failed steps of a run again: same unit, sequence, profile, phase, station, fixture and site. */
  async rerunFailed(run) {
    const { steps } = await this.detail(run);
    const failed = run.sequence_id ? failedSteps(steps) : [];
    if (!failed.length) {
      vscode.window.showInformationMessage(run.sequence_id
        ? 'No step of this run failed by itself. Run the whole sequence again.'
        : 'This run did not follow a sequence, so its steps cannot be picked. Run it again.');
      return;
    }
    await this.start({
      sequence: run.sequence_id, steps: failed, serial: run.uut_serial_number, site: run.site_index ?? 0,
      as: {
        sequence: run.sequence_id, profile: run.profile_id, station: run.station_definition, part: run.uut_part_number,
        fixture: run.fixture_definition || null, rehearse: run.run_rehearsal, phase: run.test_phase,
      },
    });
  }

  // --- each step's last result, beside it in the sequence file -----------------------------------

  /** For each step of a sequence, its last result, from as many runs as it takes. */
  async lastResults(sequence, names) {
    const found = new Map();
    for (const run of this.runs.filter((r) => r.sequence_id === sequence).slice(0, MARK_RUNS)) {
      if (names.every((name) => found.has(name))) break;
      const { steps } = await this.detail(run);
      for (const name of names) {
        const own = steps.filter((s) => topStep(s) === name && !notSelected(s));
        const step = own.filter((s) => s.step_path === name).pop() || own.pop();
        if (step && !found.has(name) && (step.outcome || step.started_at)) found.set(name, { run, step, own });
      }
    }
    return found;
  }

  async mark(editor) {
    const folder = path.join(this.root, 'sequences') + path.sep;
    if (!editor.document.uri.fsPath.startsWith(folder)) return;
    const lines = stepLines(editor.document.getText().split('\n'));
    const found = await this.lastResults(sequenceId(editor.document.uri.fsPath), lines.filter(Boolean));
    const branch = this.branch();
    const marks = Object.fromEntries(Object.keys(this.marks).map((kind) => [kind, []]));
    lines.forEach((name, line) => {
      const last = found.get(name);
      if (!last || line >= editor.document.lineCount) return;
      const { run, step, own } = last;
      const word = status(step, run.ended_at);
      const bad = BAD.has(word);
      const mocked = own.some((s) => s.instruments.some((i) => i.mocked));
      const ranOn = run.git_branch?.replace(/^heads\//, '');  // git's own word for a branch that shares its name with a tag.
      const elsewhere = ranOn && branch !== null && ranOn !== branch ? ' on ' + ranOn : '';
      const text = [word + (mocked ? ' (mocked)' : '') + elsewhere, bad && this.failure({ steps: own }), run.uut_serial_number,
        when(run.started_at)].filter(Boolean).join(' · ');
      const kind = word === 'running' ? word : MARKS[word] || 'other';
      marks[kind].push({
        range: editor.document.lineAt(line).range, hoverMessage: new vscode.MarkdownString().appendText(text),
        renderOptions: { after: { contentText: text, margin: '0 0 0 3em', color: new vscode.ThemeColor(bad ? OUTCOMES[word][1] : 'editorCodeLens.foreground') } },
      });
    });
    for (const [kind, ranges] of Object.entries(marks)) editor.setDecorations(this.marks[kind], ranges);
  }

  markAll() {
    if (this.unavailable) return;
    for (const editor of vscode.window.visibleTextEditors) this.mark(editor).catch((e) => log(e.message));
  }

  /** Runs Python in a terminal of its own that stays open when the run ends. */
  async inTerminal(name, args) {
    const task = new vscode.Task(
      { type: 'testerkit' }, vscode.TaskScope.Workspace, name, 'TesterKit',
      new vscode.ProcessExecution(await this.python(), args, { cwd: this.root }),
    );
    task.presentationOptions = { reveal: vscode.TaskRevealKind.Always, panel: vscode.TaskPanelKind.Dedicated, clear: true };
    return vscode.tasks.executeTask(task);
  }

  /** The same pytest command under Python's debugger, so breakpoints in tests and drivers stop. */
  async debug(name, args) {
    if (!vscode.extensions.getExtension('ms-python.debugpy')) {
      const install = 'Show Extension';
      const got = await vscode.window.showErrorMessage('Debugging needs the Python Debugger extension.', install);
      if (got) vscode.commands.executeCommand('workbench.extensions.search', 'ms-python.debugpy');
      return;
    }
    // Attached, not launched: a debugger that launched the run kills it on Stop, without its cleanup.
    await vscode.debug.startDebugging(vscode.workspace.getWorkspaceFolder(vscode.Uri.file(this.root)), {
      type: 'debugpy', request: 'attach', name, listen: { host: '127.0.0.1', port: 0 }, justMyCode: true,
      redirectOutput: false, internalConsoleOptions: 'neverOpen', testerkit: args,
    });
  }

  /** Starts the run when the debugger listens for it. Stop in the debugger is Ctrl+C in the run's terminal: the step ends and the cleanup runs. */
  debugSession(session) {
    const { name, configuration: { testerkit: args } } = session;
    let over = false;
    const launch = async ({ host, port }) => {
      await this.debugging.get(name)?.ended;  // Restart: the last run finishes its cleanup first.
      const debugpy = await vscode.extensions.getExtension('ms-python.debugpy').activate();
      const run = {};
      const watching = [];
      run.ended = new Promise((resolve) => {
        watching.push(
          vscode.tasks.onDidEndTask((e) => { if (e.execution.task.name === name) resolve(); }),
        );
      });
      this.debugging.set(name, run);
      run.ended.then(() => {
        watching.forEach((w) => w.dispose());
        this.debugging.delete(name);
        if (!over) vscode.debug.stopDebugging(session);
      });
      // Output is not captured, so a breakpoint shows what the test printed so far.
      await this.inTerminal(name, ['-Xfrozen_modules=off', await debugpy.debug.getDebuggerPackagePath(), '--connect', `${host}:${port}`, '-m', 'pytest', ...args, '--capture=no']);
    };
    return {
      onDidSendMessage: (m) => {
        if (m.event === 'debugpyWaitingForServer') launch(m.body).catch((e) => { vscode.window.showErrorMessage('The run did not start: ' + e.message); vscode.debug.stopDebugging(session); });
        if (m.event === 'terminated' || m.event === 'exited') over = true;
      },
      onWillReceiveMessage: (m) => {
        if (m.command !== 'disconnect' || over) return;
        over = true;
        this.interrupt(name);
      },
    };
  }

  /** Asks the paused run what its step is working with. The answer travels as hex, so no quoting can change it. */
  async showStep(frame) {
    let paused = null;
    if (frame?.session.type === 'debugpy' && frame.frameId !== undefined) {
      const ask = "(lambda now: now.model_dump_json().encode().hex() if now else '')(__import__('testerkit.execution.paused_step', fromlist=['_']).paused_step())";
      try {
        const { result } = await frame.session.customRequest('evaluate', { expression: ask, frameId: frame.frameId, context: 'clipboard' });
        const hex = result.replace(/['"]/g, '');
        if (hex) paused = JSON.parse(Buffer.from(hex, 'hex').toString());
      } catch (e) {
        log('Step: ' + e.message);  // Not a TesterKit run, or the run went on meanwhile.
      }
      if (vscode.debug.activeStackItem?.frameId !== frame.frameId) return;
    }
    this.paused = paused;
    this.stepRows = this.stepItems();
    this.step.refresh();
    await vscode.commands.executeCommand('setContext', 'testerkit.paused', !!paused);
    // VS Code adds the section closed. Open it once; after that it stays as the user leaves it.
    if (paused && !this.context.globalState.get('stepShown')) {
      await this.step.view.reveal(this.stepRows[0], { select: false, focus: false });
      this.context.globalState.update('stepShown', true);
    }
  }

  stepItems() {
    const now = this.paused;
    if (!now) return [];
    this.step.view.description = now.step;
    // Arrays and waveforms are kept in Channels; what is here is only their address.
    const text = (v) => (String(v.value).startsWith('channel://') ? 'in Channels' : number(v.value) + (v.unit ? ' ' + v.unit : ''));
    const value = (v) => item(v.name, { description: text(v), tooltip: `${v.name} = ${v.value}${v.unit ? ' ' + v.unit : ''}` });
    const group = (label, icon, rows) => (rows.length ? [item(label, { icon, open: true, children: rows })] : []);
    const line = (label, icon, text) => (text ? [item(label, { icon, description: text, tooltip: text })] : []);
    const limit = ({ name, limit: l, note }) => {
      const text = note || limitText({ limit_low: l.low, limit_high: l.high, limit_nominal: l.nominal, measurement_unit: l.unit }).replace(/^limit /, '');
      return item(name, { description: text, tooltip: [text, l?.spec_ref].filter(Boolean).join('\n') });
    };
    const c = now.connection;
    return [
      ...group('Inputs', 'symbol-parameter', now.inputs.map(value)),
      ...group('Limits', 'law', now.limits.map(limit)),
      ...group('Outputs', 'eye', now.outputs.map(value)),
      ...line('Vector', 'symbol-array', now.vector_index > 0 ? String(now.vector_index) : ''),
      // The attempt of the vector, else that of the step, as on the run page.
      ...line(now.vector_retry ? 'Vector retry' : 'Step retry', 'refresh', String(now.vector_retry || now.step_retry || '')),
      ...line('Connection', 'plug', c && [c.uut_pin, c.net, [c.instrument_role, c.instrument_channel].filter(Boolean).join(' ')].filter(Boolean).join(' · ')),
      ...line('Station', 'server-environment', now.station && now.station + (now.mocked.length ? ` · mocked: ${now.mocked.join(', ')}` : '')),
      ...line('Part', 'circuit-board', now.part),
      ...line('Profile', 'settings', now.profile),
      ...line('Section', 'list-ordered', now.section && now.section !== 'main' ? now.section : ''),
    ];
  }

  // --- pages in a tab --------------------------------------------------------------------------

  async server() {
    if (!this.serving) {
      // Another program can take the free port before the server does: try again on a new one.
      this.serving = this.serve().catch(() => this.serve()).catch(() => this.serve());
      this.serving.catch(() => { this.serving = null; });
    }
    return this.serving;
  }

  async serve() {
    const port = await new Promise((resolve, reject) => {
      const probe = net.createServer().on('error', reject).listen(0, '127.0.0.1', () => {
        const free = probe.address().port;
        probe.close(() => resolve(free));
      });
    });
    const child = cp.spawn(await this.command(), ['serve', '--host', '127.0.0.1', '--port', String(port)], { cwd: this.root, windowsHide: true });
    this.page = child;
    let ended = null;
    let up = false;
    child.stdout.on('data', (chunk) => log(String(chunk).trimEnd()));
    child.stderr.on('data', (chunk) => log(String(chunk).trimEnd()));
    child.on('error', (e) => { ended = e; });
    child.on('exit', (code) => {
      ended = ended || new Error('testerkit serve ended (' + code + ')');
      if (up) this.serving = null;
    });
    while (!ended) {
      up = await new Promise((resolve) => {
        const socket = net.connect(port, '127.0.0.1', () => { socket.end(); resolve(true); });
        socket.on('error', () => resolve(false));
      });
      if (up) return port;
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
    throw ended;
  }

  openRun(run) {
    const title = [run.uut_serial_number || 'Run', run.sequence_id].filter(Boolean).join(' · ');
    return this.openPage(title, 'results/' + run.run_id);
  }

  /** One of TesterKit's own pages, in a tab of its own. A click never splits the editor: that halves the width of both. */
  async openPage(title, where) {
    let panel = this.pages.get(where);
    if (panel) {
      panel.reveal();
    } else {
      panel = vscode.window.createWebviewPanel('testerkit.page', title, vscode.ViewColumn.Active, { enableScripts: true, retainContextWhenHidden: true });
      panel.webview.html = '<body style="font-family:var(--vscode-font-family);padding:2em">Opening…</body>';
      this.pages.set(where, panel);
      panel.onDidDispose(() => this.pages.delete(where));
    }
    try {
      const port = await this.server();
      // The outside address of the server: WSL, Codespaces and a browser each give their own.
      const outside = await vscode.env.asExternalUri(vscode.Uri.parse(`http://127.0.0.1:${port}/`));
      const url = outside.toString(true).replace(/\/?$/, '/') + where;
      log('page: ' + url);
      // The time makes the text new: VS Code ignores the same text, and the user can have gone to another page in the tab.
      const nonce = crypto.randomBytes(16).toString('hex');
      panel.webview.html = `<!DOCTYPE html><!-- ${Date.now()} --><html><head><meta http-equiv="Content-Security-Policy" content="default-src 'none'; frame-src ${outside.scheme}://${outside.authority}; style-src 'unsafe-inline'; script-src 'nonce-${nonce}'"></head><body style="padding:0;margin:0;height:100vh;overflow:hidden"><script nonce="${nonce}">${FOLLOW_THEME}show(${JSON.stringify(url).replace(/</g, '\\u003c')}, ${JSON.stringify(outside.scheme + '://' + outside.authority)});</script></body></html>`;
    } catch (e) {
      panel.dispose();
      vscode.window.showErrorMessage('The page did not open: ' + e.message);
    }
  }

  /** Reads the project and follows its runs, with the Python it uses now. */
  async open() {
    this.close();
    this.closed = false;
    await this.refresh();
    let polling = false;
    const poll = async () => {
      if (polling) return;
      polling = true;
      try { await this.poll(); } catch (e) { log(e.message); } finally { polling = false; }
    };
    await poll();
    clearInterval(this.timer);
    this.timer = setInterval(poll, RUN_POLL_MS);
  }

  close() {
    this.closed = true;
    clearInterval(this.timer);
    this.bar.hide();
    this.mcp?.dispose();
    this.mcp = null;
    this.starting = null;
  }

  dispose() {
    clearInterval(this.timer);
    this.mcp?.dispose();
    this.page?.kill();
  }
}

/** For each line, the name of the step that starts there, if any. Steps are the list items of setup, main (or steps) and cleanup. */
function stepLines(lines) {
  const found = lines.map(() => null);
  let inside = false;
  let indent = null;
  let start = null;
  lines.forEach((line, at) => {
    const key = /^(\w+):/.exec(line);
    if (key) { inside = ['setup', 'main', 'steps', 'cleanup'].includes(key[1]); indent = start = null; return; }
    const dash = inside && /^( *)- +/.exec(line);
    if (dash && (indent ?? dash[1].length) === dash[1].length) {
      indent = dash[1].length;
      start = { at, keys: dash[0].length };
    }
    if (!start) return;
    // The step's own keys line up with the first one; a `name:` further in belongs to something else.
    const inline = start.at === at && /^ *- +\{(?:[^{}]*,)? *name: *["']?([^"',#}]+?)["']? *(?:[,#}].*)?$/.exec(line);
    const own = start.at === at ? line.slice(start.keys) : line.search(/\S/) === start.keys ? line.trimStart() : '';
    const name = inline || /^name: *["']?([^"',#}]+?)["']? *(?:[,#}].*)?$/.exec(own);
    if (name) { found[start.at] = name[1]; start = null; }
  });
  return found;
}

async function activate(context) {
  output = vscode.window.createOutputChannel('TesterKit');
  context.subscriptions.push(output);
  const folders = () => vscode.workspace.workspaceFolders || [];
  const projectFolder = () => folders().find((f) => fs.existsSync(path.join(f.uri.fsPath, 'testerkit.yaml')));
  const empty = vscode.window.createTreeView('testerkit.empty', { treeDataProvider: { getTreeItem: (it) => it, getChildren: () => [] } });
  let project = null;
  let using = null;
  let version;
  const tools = new vscode.EventEmitter();  // What Copilot gets has changed.
  if (vscode.lm?.registerMcpServerDefinitionProvider) {  // From VS Code 1.101 on.
    context.subscriptions.push(vscode.lm.registerMcpServerDefinitionProvider('testerkit', {
      onDidChangeMcpServerDefinitions: tools.event,
      provideMcpServerDefinitions: async () => (using ? assistants.copilotServers(project.root, await project.command(), version) : []),
    }));
  }

  /** Shows the project, or what is missing before there is one. */
  const look = async () => {
    if (project?.updating) return;  // The end of the update looks again.
    const folder = projectFolder();
    const found = folder && await setup.look(folder.uri.fsPath);
    const state = folder ? setup.stateOf(found) : folders().length ? 'none' : 'closed';
    const env = found && path.dirname(path.dirname(found.python));
    const where = env && (path.dirname(env) === folder.uri.fsPath ? path.basename(env) : env);
    // Buttons need the message's text to be fixed, so the part that varies is the panel's title.
    empty.title = !folder ? 'TesterKit' : !found ? 'No Python found'
      : state === 'old' ? `${found.version} (${where})` : where;
    vscode.commands.executeCommand('setContext', 'testerkit.setup', state);
    vscode.commands.executeCommand('setContext', 'testerkit.project', state === 'ready');
    if (state !== 'ready') {
      if (using) project.close();
      using = null;
      tools.fire();
      return;
    }
    const now = `${found.python} ${found.version}`;
    if (now === using) return;
    using = now;
    if (!project) {
      project = new Project(folder.uri.fsPath, context);
      context.subscriptions.push(project);
      follow(folder);
    }
    version = found.version;
    tools.fire();  // Now that there is a project to ask.
    await project.open();
    await setup.showTests(folder);
  };
  let checking = Promise.resolve();
  const check = () => (checking = checking.then(look).catch((e) => log(e.stack || e.message)));

  /** One of the panel's buttons, for the project's folder or the one to make a project in. */
  const button = (run) => async () => {
    const folder = projectFolder() || (folders().length > 1 ? await vscode.window.showWorkspaceFolderPick() : folders()[0]);
    if (!folder) return;
    try { await run(folder.uri.fsPath); } catch (e) { vscode.window.showErrorMessage(e.message); }
    await check();
  };
  const buttons = {
    createProject: (root) => setup.create(root, () => assistants.pickForNew(root)),
    install: (root) => {
      if (project?.live.size) throw new Error('A run is going. Update TesterKit when it has ended.');
      return setup.install(root, assistants.copilotSkills(root), () => {
        if (!project) return;
        if (project.live.size) throw new Error('A run is going. Update TesterKit when it has ended.');
        project.updating = true;
        project.close();
        project.page?.kill();
        using = null;
        tools.fire();
      }).finally(() => { if (project) project.updating = false; });
    },
    choosePython: setup.choosePython,
  };
  for (const [name, run] of Object.entries(buttons)) {
    context.subscriptions.push(vscode.commands.registerCommand('testerkit.' + name, button(run)));
  }

  const pick = async (kind, title, none) => {
    const ids = (project.lists[kind] || []).map((e) => e.id);
    const options = [...(none ? [{ label: none, id: null }] : []), ...ids.map((id) => ({
      label: id, id, description: project.defaults['default_' + kind] === id ? 'default' : '',
    }))];
    return vscode.window.showQuickPick(options, { title });
  };
  const sequenceOf = (arg) => {
    if (arg?.entity) return { sequence: arg.entity };
    const file = arg?.fsPath;
    return file ? { sequence: path.basename(file).replace(/\.ya?ml$/, '') } : undefined;
  };
  const commands = {
    run: (arg) => project.start(sequenceOf(arg)),
    runStep: (sequence, step) => project.start({ sequence, step }),
    stop: () => project.stop(),
    debug: (arg) => project.start(sequenceOf(arg), true),
    debugStep: (sequence, step) => project.start({ sequence, step }, true),
    chooseProfile: async () => {
      const got = await pick('profile', 'Profile for the next run', 'No profile');
      if (got) project.choose({ profile: got.id ?? '', sequence: undefined });
    },
    chooseSequence: async () => {
      const got = await pick('sequence', 'Sequence for the next run (runs without a profile)');
      if (got) project.choose({ sequence: got.id });
    },
    chooseStation: async () => {
      const got = await pick('station', 'Station for the next run');
      if (got) project.choose({ station: got.id });
    },
    chooseInstruments: async () => {
      const got = await vscode.window.showQuickPick([
        { label: '$(beaker) Mock', description: 'mock instruments', mock: true },
        { label: '$(zap) Real', description: 'drives the instruments on the bench', mock: false },
      ], { title: 'Instruments for the next run' });
      if (got) project.choose({ mock: got.mock });
    },
    choosePart: async () => {
      const other = { label: '$(edit) Another part number…', other: true };
      const known = (project.lists.part || []).map((p) => ({ label: p.part_number, description: p.name || '' }));
      const got = await vscode.window.showQuickPick([{ label: 'No part', none: true }, ...known, other], { title: 'Part for the next runs' });
      if (!got) return;
      const part = got.other ? await vscode.window.showInputBox({ title: 'Part for the next runs', prompt: 'Part number', value: project.chosen.part }) : got.none ? '' : got.label;
      if (part === undefined || part.trim() === (project.chosen.part || '')) return;
      project.choose({ part: part.trim(), serial: '' });  // The kept unit is one of the other part.
    },
    chooseUut: async () => {
      if (!project.develops(project.upNext().profile)) {
        vscode.window.showInformationMessage('This profile is not for development, so each run asks for its UUT.');
        return;
      }
      const serial = await vscode.window.showInputBox({
        title: 'UUT for the next development runs', prompt: 'Serial number. Runs use it without asking. Empty: ask at each run.',
        placeHolder: 'SN-0001', value: project.chosen.serial,
      });
      if (serial !== undefined) project.choose({ serial: serial.trim() });
    },
    openRun: (it) => project.openRun(it.run),
    openResults: () => project.openPage('Results', 'results'),
    openLastRun: () => project.runs[0] && project.openRun(project.runs[0]),
    openLastFailure: () => {
      const run = project.runs.find((r) => BAD.has(r.outcome));
      return run ? project.openRun(run) : vscode.window.showInformationMessage('No failed run in the last 100.');
    },
    rerunFailed: (arg) => {
      const sequence = arg?.fsPath && sequenceId(arg.fsPath);
      const run = arg?.run || project.runs.find((r) => BAD.has(r.outcome) && (!sequence || r.sequence_id === sequence));
      return run ? project.rerunFailed(run) : vscode.window.showInformationMessage('No failed run in the last 100.');
    },
    setupAssistant: async () => {
      await assistants.setUp(project.root, await project.command());
      project.project.refresh();
    },
    copyRunId: (it) => vscode.env.clipboard.writeText(it.run.run_id),
    refresh: () => project.refresh(),
    showLog: () => output.show(),
  };
  for (const [name, run] of Object.entries(commands)) {
    context.subscriptions.push(vscode.commands.registerCommand('testerkit.' + name, (...args) => project && run(...args)));
  }

  const follow = (folder) => {
    context.subscriptions.push(vscode.debug.onDidChangeActiveStackItem((it) => project.showStep(it)));
    context.subscriptions.push(...project.watchTasks());
    context.subscriptions.push(vscode.debug.registerDebugAdapterTrackerFactory('debugpy', {
      createDebugAdapterTracker: (session) => (session.configuration.testerkit && !session.parentSession ? project.debugSession(session) : undefined),
    }));

    context.subscriptions.push(vscode.languages.registerCodeLensProvider({ pattern: new vscode.RelativePattern(folder, 'sequences/**/*.{yaml,yml}') }, {
      onDidChangeCodeLenses: project.lenses.event,
      provideCodeLenses(document) {
        const { sequence } = sequenceOf(document.uri);
        const lens = (line, title, command, args) => new vscode.CodeLens(new vscode.Range(line, 0, line, 0), { title, command: 'testerkit.' + command, arguments: args });
        return [
          lens(0, '▶ Run sequence', 'run', [document.uri]),
          lens(0, 'Debug', 'debug', [document.uri]),
          ...(BAD.has(project.runs.find((r) => r.ended_at && r.sequence_id === sequence)?.outcome) ? [lens(0, 'Rerun failed', 'rerunFailed', [document.uri])] : []),
          ...stepLines(document.getText().split('\n')).flatMap((name, line) => (name ? [
            lens(line, '▶ Run step', 'runStep', [sequence, name]), lens(line, 'Debug', 'debugStep', [sequence, name]),
          ] : [])),
        ];
      },
    }));

    let soon;
    let typing;
    context.subscriptions.push(
      vscode.window.onDidChangeVisibleTextEditors(() => project.markAll()),
      vscode.workspace.onDidChangeTextDocument(() => { clearTimeout(typing); typing = setTimeout(() => project.markAll(), 300); }),
    );
    const changed = () => { clearTimeout(soon); soon = setTimeout(() => project.refresh().catch((e) => log(e.message)), 300); };
    // Several patterns: VS Code never matches one with braces inside braces. Of a new folder with files in it, it names only the folder.
    const kinds = `{${KINDS.map(([kind]) => kind + 's').join(',')}}`;
    for (const files of ['testerkit.yaml', kinds, kinds + '/**/*.{yaml,yml}']) {
      const watcher = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(folder, files));
      for (const event of [watcher.onDidChange, watcher.onDidCreate, watcher.onDidDelete]) event(changed);
      context.subscriptions.push(watcher);
    }
  };

  // TesterKit can also arrive from a terminal: the project file, its environment, or another choice of Python.
  let later;
  const again = () => { clearTimeout(later); later = setTimeout(check, 1000); };
  for (const what of ['testerkit.yaml', '.venv/pyvenv.cfg', '.venv/{lib/python*,Lib}/site-packages/testerkit-*.dist-info/METADATA']) {
    for (const folder of folders()) {
      const arrivals = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(folder, what), false, true, false);
      arrivals.onDidCreate(again);
      arrivals.onDidDelete(again);
      context.subscriptions.push(arrivals);
    }
  }
  for (const folder of folders()) {
    const list = vscode.workspace.createFileSystemWatcher(new vscode.RelativePattern(folder, '.vscode/mcp.json'));
    for (const event of [list.onDidCreate, list.onDidChange, list.onDidDelete]) event(() => tools.fire());
    context.subscriptions.push(list);
  }
  context.subscriptions.push(empty, tools,
    vscode.extensions.onDidChange(() => project?.project.refresh()),
    vscode.workspace.onDidChangeConfiguration((e) => { if (e.affectsConfiguration('testerkit.python')) check(); }),
    vscode.workspace.onDidChangeWorkspaceFolders(check));
  await check();
}

module.exports = { activate, deactivate() {}, Project, failedSteps, stepLines };
