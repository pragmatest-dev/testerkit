'use strict';
// Whether this folder can run TesterKit, and the commands that make it so. TesterKit is never
// bundled: the project's tests, drivers and plugins need the one in the project's own Python.
const cp = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');
const vscode = require('vscode');

const NEEDS = '0.8.0';
const PACKAGE = 'testerkit>=' + NEEDS;
const windows = process.platform === 'win32';
const TIERS = [
  { label: 'Blank', detail: 'No example test. For your own part and instruments, by hand or with an AI assistant.' },
  { label: 'Bringup', tier: 'bringup', detail: 'One test with its limit in the code, and mock instruments.' },
  { label: 'Bench', tier: 'bench', detail: 'A station, a part, a fixture and a swept test, with mock instruments.' },
  { label: 'Factory', tier: 'factory', detail: 'Bench, plus production, validation and characterization profiles.' },
];

const inside = (env, name) => path.join(env, windows ? 'Scripts' : 'bin', windows ? name + '.exe' : name);
const setting = () => vscode.workspace.getConfiguration('testerkit').get('python');

/** The `testerkit` command beside a Python. On Windows conda keeps `python.exe` one folder above `Scripts`. */
function program(python) {
  const folder = path.dirname(python);
  if (!windows) return path.join(folder, 'testerkit');
  return path.join(path.basename(folder).toLowerCase() === 'scripts' ? folder : path.join(folder, 'Scripts'), 'testerkit.exe');
}

/** The Python a project uses: the setting, its `.venv`, the Python extension's choice, the PATH. */
async function pythonOf(root) {
  if (setting()) return setting();
  const own = inside(path.join(root, '.venv'), 'python');
  if (fs.existsSync(own)) return own;
  const extension = vscode.extensions.getExtension('ms-python.python');
  if (extension) {
    const api = await extension.activate();
    const active = api?.environments?.getActiveEnvironmentPath?.(vscode.Uri.file(root));
    if (active?.path && path.isAbsolute(active.path)) return active.path;
  }
  return windows ? 'python' : 'python3';
}

const PROBE = `
import importlib.metadata as m, json, os, sys
found = {"python": sys.executable, "own": sys.prefix != sys.base_prefix or os.path.isdir(os.path.join(sys.prefix, "conda-meta"))}
try:
    d = m.distribution("testerkit")
    found["version"] = d.version
    found["source"] = json.loads(d.read_text("direct_url.json") or "{}").get("dir_info", {}).get("editable", False)
except m.PackageNotFoundError:
    pass
print(json.dumps(found))`;

/** What that Python has: `{python, own, version, source}`; null when it does not start. */
async function look(root) {
  const python = await pythonOf(root);
  return new Promise((resolve) => {
    // Not in the project's folder: a file of its own named json.py would be imported.
    cp.execFile(python, ['-c', PROBE], { cwd: __dirname, windowsHide: true, timeout: 20000 }, (error, stdout) => {
      try { resolve(error ? null : JSON.parse(stdout)); } catch (_) { resolve(null); }
    });
  });
}

function older(version, than) {
  const [a, b] = [version, than].map((v) => v.split('.').map((n) => parseInt(n, 10) || 0));
  for (let i = 0; i < 3; i++) if ((a[i] || 0) !== b[i]) return (a[i] || 0) < b[i];
  return false;
}

/** 'ready', 'missing' or 'old'. A source checkout is taken as it is: its number is the last release's. */
function stateOf(found) {
  if (!found?.version) return 'missing';
  return !found.source && older(found.version, NEEDS) ? 'old' : 'ready';
}

/** uv, also where its installer puts it: an editor started from the desktop may not have that on its PATH. */
function findUv() {
  const name = windows ? 'uv.exe' : 'uv';
  if ((process.env.PATH || '').split(path.delimiter).some((dir) => dir && fs.existsSync(path.join(dir, name)))) return 'uv';
  return ['.local', '.cargo'].map((dir) => path.join(os.homedir(), dir, 'bin', name)).find((file) => fs.existsSync(file));
}

const read = (file) => { try { return fs.readFileSync(file, 'utf8'); } catch (_) { return ''; } };

/** The commands that put the newest TesterKit in the project's Python; null: there is no Python. */
function installSteps(root, found, uv) {
  const own = inside(path.join(root, '.venv'), 'python');
  const usesUv = fs.existsSync(path.join(root, 'uv.lock')) || read(path.join(root, 'pyproject.toml')).includes('[tool.uv');
  const env = path.join(root, '.venv');
  const inOwn = !setting() && (!found?.own || path.dirname(found.python) === path.dirname(own));
  // uv keeps a version that is new enough, unless it is told.
  const newest = found?.version ? ['--upgrade-package', 'testerkit'] : [];
  // `uv add` would replace the project's own limit on the version; `--inexact` keeps drivers installed by hand.
  // uv does not know of a TesterKit that was installed by hand: that one is updated the same way, below.
  if (uv && usesUv && inOwn) {
    if (stateOf(found) !== 'ready') return [[uv, 'add', PACKAGE]];
    if (/^name = "testerkit"\r?$/m.test(read(path.join(root, 'uv.lock')))) return [[uv, 'sync', '--inexact', ...newest]];
  }
  const steps = [];
  let python = found?.python;
  if (!found?.own && !setting()) {  // Never into the system's Python.
    if (!uv && !found) return null;
    if (!fs.existsSync(own)) steps.push(uv ? [uv, 'venv', env] : [found.python, '-m', 'venv', env]);
    python = own;
  }
  if (!python) return null;
  steps.push(uv ? [uv, 'pip', 'install', '--python', python, ...newest, PACKAGE] : [python, '-m', 'pip', 'install', '--upgrade', PACKAGE]);
  return steps;
}

const shown = (step) => step.map((word) => (/[\s>]/.test(word) ? `"${word}"` : word)).join(' ');

/** Shows the commands, and runs them in a terminal one after the other once the user agrees.
 * `more` is a second button, `{button, about, steps}`, which runs its own steps after the others.
 * `before` is called once they agreed. */
async function runSteps(root, title, button, steps, about, more, before) {
  const lines = (list) => list.map(shown).join('\n');
  const detail = `${about ? about + '\n\n' : ''}In ${root}:\n\n${lines(steps)}${more ? `\n\n${more.button} also runs:\n\n${lines(more.steps)}\n\n${more.about}` : ''}`;
  const got = await vscode.window.showInformationMessage(title, { modal: true, detail }, button, ...(more ? [more.button] : []));
  if (!got) return false;
  before?.();
  for (const [command, ...args] of more && got === more.button ? [...steps, ...more.steps] : steps) {
    const name = path.basename(command).replace(/\.exe$/, '') + ' ' + args.slice(0, 3).filter((a) => !path.isAbsolute(a)).join(' ');
    const task = new vscode.Task({ type: 'testerkit', step: shown([command, ...args]) }, vscode.TaskScope.Workspace, name, 'TesterKit',
      new vscode.ProcessExecution(command, args, { cwd: root }));
    task.presentationOptions = { reveal: vscode.TaskRevealKind.Always, panel: vscode.TaskPanelKind.Shared, clear: false };
    const code = await new Promise((resolve, reject) => {
      const watching = vscode.tasks.onDidEndTaskProcess((e) => {
        if (e.execution.task.definition.step !== task.definition.step) return;
        watching.dispose();
        resolve(e.exitCode);
      });
      vscode.tasks.executeTask(task).then(undefined, (e) => { watching.dispose(); reject(e); });
    });
    if (code !== 0) {
      vscode.window.showErrorMessage(`"${shown([command, ...args])}" did not finish. The terminal says why.`);
      return false;
    }
  }
  return true;
}

async function noPython() {
  const get = 'Get uv';
  const got = await vscode.window.showErrorMessage('No Python was found. uv installs one for the project.', get);
  if (got) vscode.env.openExternal(vscode.Uri.parse('https://docs.astral.sh/uv/getting-started/installation/'));
}

/** Installs or updates TesterKit. `skills` are Copilot's, `{there, args, about}`: renewed where they are, else offered.
 * `release` stops the TesterKit that this window runs: Windows does not replace a program in use. */
async function install(root, skills, release) {
  const found = await look(root);
  if (found?.source) {
    vscode.window.showInformationMessage('This project uses TesterKit from a source folder. Update that folder instead.');
    return false;
  }
  if (found?.version && !found.own && !setting()) {  // A new `.venv` would lack the drivers installed beside it.
    vscode.window.showInformationMessage(`TesterKit ${found.version} is installed in ${found.python}, which this project shares with others. Update it there, or choose another Python.`);
    return false;
  }
  const steps = installSteps(root, found, findUv());
  if (!steps) return noPython();
  const python = setting() || (found?.own ? found.python : inside(path.join(root, '.venv'), 'python'));
  const more = withSkills(skills, program(python));
  if (skills?.there) steps.push(...more.steps);
  if (!found?.version) return runSteps(root, 'Install TesterKit in this project?', 'Install', steps, '', offered(skills, 'Install', more));
  const done = await runSteps(root, `Update TesterKit ${found.version} in this project?`, 'Update', steps, '', offered(skills, 'Update', more), release);
  const now = done && await look(root);
  if (now?.version === found.version) {
    vscode.window.showInformationMessage(`TesterKit stays at ${now.version}: there is no newer version that this project accepts.`);
  }
  return done;
}

const withSkills = (skills, command) => (skills ? { about: skills.about, steps: [[command, ...skills.args]] } : undefined);
const offered = (skills, button, more) => (skills && !skills.there ? { button: `${button} with Copilot Skills`, ...more } : undefined);

/** `ask` lets the user pick an assistant, `{label, detail, args}`: null for none, undefined when they closed the list. */
async function create(root, ask) {
  const chosen = await vscode.window.showQuickPick(TIERS, { title: `Create a TesterKit project in ${path.basename(root)}`, placeHolder: 'What to start with' });
  if (!chosen) return;
  const assistant = await ask();
  if (assistant === undefined) return;
  // A new project gets its own `.venv`: the Python found may be another project's.
  const own = inside(path.join(root, '.venv'), 'python');
  let found = await look(root);
  if (!setting() && found && !fs.existsSync(own)) found = { ...found, own: false, version: undefined };
  const steps = stateOf(found) === 'ready' ? [] : installSteps(root, found, findUv());
  if (!steps) return noPython();
  const command = program(setting() || own);
  const where = setting() ? `the Python you chose, ${setting()}` : 'this folder\'s own .venv';
  const installs = steps.length ? `Installs TesterKit in ${where}, and adds` : 'Adds';
  const about = [`${installs} the project's files${chosen.tier ? ' with an example test' : ''}.`];
  steps.push([command, 'init', ...(chosen.tier ? ['--tier', chosen.tier] : []), '--no-input', '--no-ai']);
  if (assistant) {
    steps.push([command, ...assistant.args]);
    about.push(`${assistant.label}: ${assistant.detail}`);
  }
  return runSteps(root, 'Create a TesterKit project in this folder?', 'Create', steps, about.join('\n\n'));
}

/** Sets `testerkit.python` for this workspace, from the Python extension's list or a file. */
async function choosePython(root) {
  const api = await vscode.extensions.getExtension('ms-python.python')?.activate();
  const known = (api?.environments?.known || []).map((env) => ({
    label: env.environment?.name || path.basename(path.dirname(path.dirname(env.path))), description: env.path, file: env.path,
  }));
  const browse = { label: '$(folder-opened) Browse…' };
  const got = known.length ? await vscode.window.showQuickPick([browse, ...known], { title: 'The Python that has TesterKit', matchOnDescription: true }) : browse;
  if (!got) return;
  const file = got.file || (await vscode.window.showOpenDialog({ title: 'The Python that has TesterKit', defaultUri: vscode.Uri.file(root) }))?.[0].fsPath;
  if (!file) return;
  await vscode.workspace.getConfiguration('testerkit').update('python', file, vscode.ConfigurationTarget.Workspace);
  await api?.environments?.updateActiveEnvironmentPath?.(file, vscode.Uri.file(root));  // The Testing view runs with that one.
}

/** Lists the project's tests in VS Code's Testing view, as `testerkit init` does, unless someone chose there already. */
async function showTests(folder) {
  if (!vscode.extensions.getExtension('ms-python.python') || !fs.existsSync(path.join(folder.uri.fsPath, 'tests'))) return;
  const testing = vscode.workspace.getConfiguration('python.testing', folder.uri);
  const chosen = (key) => {
    const { globalValue, workspaceValue, workspaceFolderValue } = testing.inspect(key) || {};
    return [globalValue, workspaceValue, workspaceFolderValue].some((v) => v !== undefined);
  };
  if (chosen('pytestEnabled') || chosen('unittestEnabled')) return;
  if (!chosen('pytestArgs')) await testing.update('pytestArgs', ['tests'], vscode.ConfigurationTarget.WorkspaceFolder);
  await testing.update('pytestEnabled', true, vscode.ConfigurationTarget.WorkspaceFolder);  // Last: this starts the search.
  vscode.window.showInformationMessage('The Testing view now lists this project\'s tests. TesterKit turned on pytest in .vscode/settings.json. A test started there follows the project\'s settings, not the Run section.');
}

module.exports = { NEEDS, choosePython, create, inside, install, installSteps, look, older, program, pythonOf, runSteps, showTests, stateOf };
